"""Operator-only evaluation on synthetic ReportHub. No public evaluation endpoint."""
import argparse
import csv
import json
import re
import statistics
from pathlib import Path
from time import perf_counter

from app.agent.workflow import EvidenceAgent
from app.config import get_settings
from app.models import ModelClients
from app.query_service import QueryService
from app.repositories.registry import RegistryRepository
from app.repositories.graph import GraphRepository
from app.repositories.vector import VectorRepository
from app.retrieval.search import RetrievalService
from app.security.authorization import AuthorizationService, AccessDenied
from app.security.identity import AuthenticatedIdentity

PROJECT="reporthub"
MODES=("vector","graph")
ROLES={"A":"developer","B":"employee"}


class ObservedAgent:
    def __init__(self,agent):
        self.agent=agent
        self.result=None

    def run(self,*args):
        self.result=self.agent.run(*args)
        return self.result


def norm(text):
    return " ".join(text.casefold().replace("ё","е").split())


def fact_match(fact,answer):
    """Transparent lexical proxy, not a semantic correctness judge."""
    a=norm(answer)
    patterns={
        "95 секунд":r"\b95\s*(?:секунд|сек\b|с\b)",
        "http timeout 30 секунд":r"\b30\s*(?:секунд|сек\b|с\b)",
        "асинхронная обработка":r"асинхрон\w*",
        "confluence v1.0: 200 csv":r"(?=.*(?:confluence|1\.0))(?=.*\b200\b)(?=.*\bcsv\b)",
        "api v2.0: 202 jobid":r"(?=.*(?:api|2\.0))(?=.*\b202\b)(?=.*\bjob\s*id\b)",
    }
    key=norm(fact)
    return bool(re.search(patterns.get(key,re.escape(key)),a))


def recall(expected,actual):
    return len(set(expected)&set(actual))/len(set(expected)) if expected else None


def score(case,response,context_sources):
    facts=case.get("expected_facts",[])
    required=case.get("required_sources",[])
    sources=[s["filename"] for s in response["sources"]]
    answered=response["status"]=="answered"
    abstain=bool(case.get("expected_behavior"))
    matched=[f for f in facts if answered and fact_match(f,response["answer"])]
    forbidden=set(case.get("forbidden_sources",[]))
    return {
        "expected_status":"insufficient_evidence" if abstain else "answered",
        "status_match":response["status"]==("insufficient_evidence" if abstain else "answered"),
        "fact_recall":recall(facts,matched),
        "matched_facts":matched,
        "missing_facts":[f for f in facts if f not in matched],
        "source_recall":recall(required,sources),
        "retrieval_recall":recall(required,context_sources),
        "abstention_correct":not answered if abstain else None,
        "forbidden_source_check":not bool(forbidden & set(sources+context_sources)),
        "semantic_correctness":"pending_manual_review" if answered else "not_applicable",
    }


def resolve_context(registry,auth,identity,result,mode):
    scope=result.scope
    if auth.current_scope(identity,PROJECT)!=scope:
        raise AccessDenied()
    versions={(v.document_id,v.version):v.acl_revision for v in scope.documents}
    names=[]
    graph_path=False
    if len(result.context)>5 or result.followups>2:
        raise RuntimeError("Evaluation budget exceeded")
    for c in result.context:
        key=(c.chunk.document_id,c.chunk.version)
        if key not in versions:
            raise AccessDenied()
        for path in c.paths:
            if mode=="vector":
                raise RuntimeError("Graph evidence in vector-only mode")
            for hop in path:
                if (hop.document_id,hop.version) not in versions:
                    raise AccessDenied()
                graph_path=True
        name=registry.read_citation_filename(identity,PROJECT,*key,versions[key])
        if name is None:
            raise AccessDenied()
        names.append(name)
    if auth.current_scope(identity,PROJECT)!=scope:
        raise AccessDenied()
    return sorted(set(names)),graph_path


def aggregate(rows):
    result={}
    for mode in MODES:
        group=[r for r in rows if r["mode"]==mode and not r["optional"]]
        def mean(key):
            # Technical failures count as zero for applicable quality metrics.
            vals=[r[key] for r in group if r.get(key) is not None]
            return round(statistics.mean(vals),4) if vals else None
        times=[r["latency_seconds"] for r in group]
        result[mode]={"runs":len(group),"technical_errors":sum(r["status"]=="error" for r in group),
            "status_accuracy":mean("status_match"),"fact_recall":mean("fact_recall"),
            "source_recall":mean("source_recall"),"retrieval_recall":mean("retrieval_recall"),
            "abstention_accuracy":mean("abstention_correct"),
            "acl_checks_passed":sum(r["acl_check"]=="pass" for r in group),
            "acl_checks_failed":sum(r["acl_check"]=="fail" for r in group),
            "acl_checks_unknown":sum(r["acl_check"]=="unknown" for r in group),
            "mean_latency_seconds":round(statistics.mean(times),3) if times else None,
            "median_latency_seconds":round(statistics.median(times),3) if times else None}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--repeat",type=int,default=1,choices=range(1,6))
    p.add_argument("--include-optional",action="store_true")
    p.add_argument("--case")
    args=p.parse_args()
    cases=json.loads(args.cases.read_text(encoding="utf-8-sig"))["cases"]
    cases=[c for c in cases if (args.include_optional or not c.get("optional"))
           and (not args.case or c["id"]==args.case)]
    if not cases:
        p.error("No selected cases")
    settings=get_settings()
    registry=RegistryRepository(settings)
    auth=AuthorizationService(registry)
    models=ModelClients.from_settings(settings)
    with registry._connection() as conn:
        memberships=conn.execute("""SELECT u.issuer,u.subject,array_agg(r.role_id ORDER BY r.role_id)
            FROM users u JOIN project_member_roles r ON r.user_id=u.user_id
            WHERE r.project_id=%s AND u.is_active AND u.issuer=%s
            GROUP BY u.issuer,u.subject""",(PROJECT,settings.oidc_issuer)).fetchall()
    identities={}
    for user,role in ROLES.items():
        matches=[(i,s) for i,s,roles in memberships if list(roles)==[role]]
        if len(matches)!=1:
            raise RuntimeError("Expected unique synthetic demo identity per role")
        identities[user]=AuthenticatedIdentity(issuer=matches[0][0],subject=matches[0][1])
    scopes={u:auth.current_scope(i,PROJECT) for u,i in identities.items()}
    # Check the required restricted fixture is active and the employee cannot access it.
    with registry._connection() as conn:
        restricted=conn.execute("""SELECT document_id,active_version FROM documents
            WHERE project_id=%s AND filename='ADR-017.pdf' AND active_version IS NOT NULL""",
            (PROJECT,)).fetchall()
    if len(restricted)!=1 or not scopes["A"].permits(*restricted[0]) or scopes["B"].permits(*restricted[0]):
        raise RuntimeError("Unexpected demo ACL configuration")
    args.output.mkdir(parents=True,exist_ok=True)
    rows=[]
    for trial in range(1,args.repeat+1):
        for index,case in enumerate(cases):
            # Alternate order to reduce systematic warm-cache bias.
            modes=MODES if (index+trial)%2 else MODES[::-1]
            for mode in modes:
                identity=identities[case["user"]]
                retrieval=RetrievalService(auth,GraphRepository(settings,auth),
                    VectorRepository(settings,auth),models.embedding,models.reranker,registry=registry)
                observed=ObservedAgent(EvidenceAgent(retrieval,models.llm,vector_only=mode=="vector"))
                service=QueryService(auth,registry,observed)
                row={"case":case["id"],"user":case["user"],"question":case["question"],
                     "mode":mode,"trial":trial,"optional":bool(case.get("optional")),
                     "acl_check":"unknown","status":"error","answer":"","sources":[],"context_sources":[]}
                started=perf_counter()
                try:
                    if auth.current_scope(identity,PROJECT)!=scopes[case["user"]]:
                        raise AccessDenied()
                    response=service.answer(identity,PROJECT,case["question"]).model_dump()
                    row["latency_seconds"]=round(perf_counter()-started,3)
                    names,path=resolve_context(registry,auth,identity,observed.result,mode)
                    if auth.current_scope(identity,PROJECT)!=scopes[case["user"]]:
                        raise AccessDenied()
                    metrics=score(case,response,names)
                    if not metrics["forbidden_source_check"]:
                        raise AccessDenied()
                    row.update(response,**metrics,context_sources=names,graph_path_present=path,
                               followups=observed.result.followups,stop_reason=observed.result.stop_reason,
                               trace=list(observed.result.trace),acl_check="pass")
                except Exception as exc:
                    row.update(latency_seconds=round(perf_counter()-started,3),error_type=type(exc).__name__,
                        acl_check="fail" if isinstance(exc,AccessDenied) else "unknown",
                        status_match=False,fact_recall=0 if case.get("expected_facts") else None,
                        source_recall=0 if case.get("required_sources") else None,
                        retrieval_recall=0 if case.get("required_sources") else None,
                        abstention_correct=False if case.get("expected_behavior") else None)
                rows.append(row)
                print(case["id"],mode,row["status"],row["acl_check"],row["latency_seconds"],flush=True)
                # Save partial progress after every run; never print raw identities or secrets.
                (args.output/"results.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
                if row["acl_check"]=="fail":
                    raise SystemExit("ACL check failed; evaluation stopped")
    summary=aggregate(rows)
    (args.output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    columns=["case","user","mode","trial","optional","status","status_match","fact_recall","source_recall",
             "retrieval_recall","abstention_correct","acl_check","latency_seconds","followups","stop_reason",
             "semantic_correctness","answer","sources","context_sources","missing_facts","error_type"]
    with (args.output/"results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=columns,extrasaction="ignore",delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v
                             for k,v in row.items()})
    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)


if __name__=="__main__":
    main()
