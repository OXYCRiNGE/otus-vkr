"""Operator-only live evidence workflow check on the synthetic demo corpus."""
import argparse
import json
from time import perf_counter

from app.agent.workflow import EvidenceAgent
from app.config import get_settings
from app.ingestion.registration import SourceRegistry
from app.models import ModelClients
from app.repositories.graph import GraphRepository
from app.repositories.registry import RegistryRepository
from app.repositories.vector import VectorRepository
from app.retrieval.search import RetrievalService
from app.security.authorization import AuthorizationService
from app.security.identity import AuthenticatedIdentity

PROJECT = "reporthub"
QUESTION = "Почему Report Service перешёл на асинхронную обработку отчётов?"
CASES = (
    ("developer_rationale", "developer", QUESTION, True),
    ("employee_rationale", "employee", QUESTION, False),
    ("unknown_tariff", "developer", "Какой тариф на платные отчёты?", False),
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case",choices=[case[0] for case in CASES],
        help="Run one synthetic smoke scenario")
    parser.add_argument("--diagnostic",action="store_true",
        help="Print model drafts and missing-information judgments for synthetic demo data only")
    args=parser.parse_args()
    settings = get_settings()
    with SourceRegistry(settings)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute("""SELECT u.issuer,u.subject,array_agg(r.role_id ORDER BY r.role_id)
            FROM users u JOIN project_member_roles r ON r.user_id=u.user_id
            WHERE r.project_id=%s AND u.is_active GROUP BY u.issuer,u.subject""",
            (PROJECT,)).fetchall()
        private = conn.execute("""SELECT document_id FROM documents
            WHERE project_id=%s AND filename='ADR-017.pdf' AND active_version IS NOT NULL""",
            (PROJECT,)).fetchall()
    require(len(private)==1,"Expected active restricted fixture")
    private_id = private[0][0]
    registry = RegistryRepository(settings)
    auth = AuthorizationService(registry)
    models = ModelClients.from_settings(settings)
    retrieval = RetrievalService(auth,GraphRepository(settings,auth),
        VectorRepository(settings,auth),models.embedding,models.reranker,registry=registry)
    agent = EvidenceAgent(retrieval,models.llm)
    failures = []
    for case,role,question,expected_sufficient in CASES:
        if args.case and case!=args.case:
            continue
        matches = [(i,s) for i,s,roles in rows if list(roles)==[role]]
        require(len(matches)==1,"Expected exactly one seeded identity per role")
        identity = AuthenticatedIdentity(issuer=matches[0][0],subject=matches[0][1])
        print("\nCASE:",case,flush=True)
        start = perf_counter()
        result = agent.run(identity,PROJECT,question)
        elapsed = perf_counter()-start
        retrieval.recheck(identity,PROJECT,result.scope)
        # Security and resource assertions fail immediately.
        require(len(result.context)<=5,"Context size exceeded")
        require(sum(len(c.chunk.text.encode("utf-8")) for c in result.context)<=2560,
                "Context budget exceeded")
        require(len({c.chunk.chunk_id for c in result.context})==len(result.context),
                "Duplicate evidence")
        require(0<=result.followups<=2,"Followup limit exceeded")
        require(result.trace[:2]==("plan","initial_hybrid"),"Mandatory hybrid search absent")
        require(result.trace.count("assess")>=1,"Assessment absent")
        require(sum(result.trace.count(a) for a in ("vector_search","graph_search","lookup_entity"))
                ==result.followups,"Followup trace mismatch")
        for c in result.context:
            require(result.scope.permits(c.chunk.document_id,c.chunk.version),"Unauthorized chunk")
            for path in c.paths:
                for h in path:
                    require(result.scope.permits(h.document_id,h.version),"Unauthorized path")
            if role=="employee":
                require(c.chunk.document_id!=private_id,"Restricted chunk reached employee")
                require(not any(h.document_id==private_id for p in c.paths for h in p),
                        "Restricted path reached employee")
        rationale = any(c.chunk.document_id==private_id and any(
            p and p[-1].kind=="EXPLAINS" and p[-1].source_chunk_id==c.chunk.chunk_id
            for p in c.paths) for c in result.context)
        print("Trace:"," -> ".join(result.trace))
        print("Stop:",result.stop_reason,"sufficient:",result.sufficient,
              "followups:",result.followups,"context:",len(result.context),
              "seconds:",round(elapsed,3))
        print("Exact rationale:",rationale,"ACL: PASS")
        # Only the trusted operator sees synthetic fixture IDs and diagnostic labels.
        # Do not print source text, user subjects or credentials.
        print("Selected chunk IDs:",[c.chunk.chunk_id for c in result.context],flush=True)
        if args.diagnostic:
            retrieval.recheck(identity,PROJECT,result.scope)
            print("LLM transport timeout:",models.llm.transport.timeout,"seconds")
            for event in result.model_errors:
                print("Model diagnostic:",json.dumps(event,ensure_ascii=False),flush=True)
            for i,a in enumerate(result.assessments,1):
                print(f"Assessment {i}: action={a.next_action} support_ids="
                      f"{[s.evidence for s in a.support]}")
                print("  draft:",a.draft_answer)
                print("  missing:",a.missing_information)
                print("  query:",a.query,flush=True)
            for i,v in enumerate(result.verifications,1):
                print(f"Verification {i}: {v.verdict} — {v.reason}",flush=True)
            for i,v in enumerate(result.coverage,1):
                print(f"Question coverage {i}: {v.verdict}",flush=True)
        if result.sufficient!=expected_sufficient:
            failures.append(case+": unexpected sufficiency")
        if case=="developer_rationale" and not rationale:
            failures.append(case+": missing exact explanation")
        if result.sufficient:
            require(bool(result.verifications) and result.verifications[-1].verdict=="supported",
                    "Sufficient result lacks successful verification")
            require(result.trace[-3:]==("select_evidence","verify","coverage"),
                    "Sufficient result lacks final source selection and verification")
            require(bool(result.coverage) and result.coverage[-1].verdict=="complete",
                    "Sufficient result lacks successful question coverage")
            final=result.assessments[-1]
            require(bool(final.support),"Sufficient result lacks source references")
            cited=[result.context[s.evidence-1] for s in final.support]
            if case=="developer_rationale":
                if not any(c.chunk.document_id==private_id and any(
                    p and p[-1].kind=="EXPLAINS" and p[-1].source_chunk_id==c.chunk.chunk_id
                    for p in c.paths) for c in cited):
                    failures.append(case+": rationale not cited")
                if not all(n in final.draft_answer for n in ("95","30")):
                    failures.append(case+": expected timing facts absent from draft")
        if result.stop_reason in ("assessment_failed","verification_failed"):
            failures.append(case+": "+result.stop_reason)
    if failures:
        print("\nQUALITY CHECK FAILED:", "; ".join(failures),flush=True)
        raise SystemExit(1)
    print("\nAgent evidence smoke PASSED (post-JWT; no answer generation)")


if __name__=="__main__":
    main()
