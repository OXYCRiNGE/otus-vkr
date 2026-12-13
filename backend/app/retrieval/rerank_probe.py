"""Operator-only read-only diagnostic on synthetic ReportHub data.

Hold the authorized candidate set fixed, vary only the reranker query.
Do not use this script for customer data or expose its output via an API.
"""
from time import perf_counter
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.registration import SourceRegistry
from app.repositories.registry import RegistryRepository
from app.repositories.graph import GraphRepository
from app.repositories.vector import VectorRepository
from app.security.authorization import AuthorizationService, AccessDenied
from app.security.identity import AuthenticatedIdentity
from app.retrieval.search import RetrievalService, SearchTarget

PROJECT = "reporthub"
QUESTIONS = (
    ("original", "Почему Report Service перешёл на асинхронную обработку отчётов?"),
    ("simplified", "Каковы причины перехода на асинхронное формирование отчётов?"),
    ("search_terms", "Причины и ограничения синхронного формирования отчётов, архитектурное обоснование асинхронной обработки"),
    ("english", "Why was report generation changed from synchronous to asynchronous processing in Report Service?"),
)


def load_fixture():
    settings = get_settings()
    with SourceRegistry(settings)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        identities = conn.execute("""SELECT u.issuer,u.subject,array_agg(r.role_id ORDER BY r.role_id)
            FROM users u JOIN project_member_roles r ON r.user_id=u.user_id
            WHERE r.project_id=%s AND u.is_active GROUP BY u.issuer,u.subject""",(PROJECT,)).fetchall()
    matches = [(i,s) for i,s,roles in identities if list(roles)==["developer"]]
    if len(matches)!=1:
        raise RuntimeError("Expected exactly one seeded developer identity")
    identity = AuthenticatedIdentity(issuer=matches[0][0],subject=matches[0][1])
    registry = RegistryRepository(settings)
    auth = AuthorizationService(registry)
    models = ModelClients.from_settings(settings)
    service = RetrievalService(auth,GraphRepository(settings,auth),VectorRepository(settings,auth),
                               models.embedding,models.reranker,registry=registry)
    result = service.retrieve(identity,PROJECT,QUESTIONS[0][1],
        targets=(SearchTarget(entity_type="Component",identifier="ReportService"),),
        contextual_ranking=False)
    candidates = result.candidates
    service.recheck(identity,PROJECT,result.scope)
    # Resolve names using the actual authorized registry view, not a global catalog.
    with registry._connection() as conn:
        rows = conn.execute("""SELECT DISTINCT d.document_id,d.filename,v.version
            FROM authorized_document_versions v JOIN documents d
            ON d.document_id=v.document_id AND d.project_id=v.project_id
            WHERE v.issuer=%s AND v.subject=%s AND v.project_id=%s""",
            (identity.issuer,identity.subject,PROJECT)).fetchall()
    names = {(doc,ver):name for doc,name,ver in rows}
    service.recheck(identity,PROJECT,result.scope)
    for c in candidates:
        if (c.chunk.document_id,c.chunk.version) not in names:
            raise AccessDenied()
        for path in c.paths:
            for hop in path:
                if not result.scope.permits(hop.document_id,hop.version):
                    raise AccessDenied()
    expected = {i for i,c in enumerate(candidates)
        if names[(c.chunk.document_id,c.chunk.version)]=="ADR-017.pdf"
        and any(p[-1].kind=="EXPLAINS" and p[-1].source_chunk_id==c.chunk.chunk_id
                for p in c.paths)}
    if not expected:
        raise RuntimeError("Expected explanation absent from candidate set")
    return identity, service, models, result, names, expected


def main():
    identity, service, models, result, names, expected = load_fixture()
    candidates = result.candidates
    texts = [c.chunk.text for c in candidates]
    print("Candidates:",len(candidates),"expected explanations:",len(expected))
    print("Model:",models.reranker.transport.model)
    summary = []
    for label,query in QUESTIONS:
        service.recheck(identity,PROJECT,result.scope)
        start = perf_counter()
        ranked = models.reranker.rerank(query,texts,len(texts))
        elapsed = perf_counter()-start
        service.recheck(identity,PROJECT,result.scope)
        if {r.index for r in ranked} != set(range(len(texts))) or len(ranked)!=len(texts):
            raise RuntimeError("Incomplete ranking")
        print("\n===",label,"===")
        print("Query:",query)
        positions = []
        for position,row in enumerate(ranked,1):
            c = candidates[row.index]
            name = names[(c.chunk.document_id,c.chunk.version)]
            mark = "EXPECTED" if row.index in expected else ""
            if mark:
                positions.append(position)
            methods = "+".join(sorted(c.retrieval_methods))
            print(f"{position:02d} | {row.score:.8f} | {name} | {c.chunk.locator} | {methods} | {mark}")
            # Full authorized synthetic text only for baseline, to inspect false positives.
            if label=="original":
                print("    "+c.chunk.text.replace("\n"," "))
        summary.append((label,positions,elapsed))
    service.recheck(identity,PROJECT,result.scope)
    print("\n=== SUMMARY ===")
    print("Current selected:",[c.chunk.chunk_id for c in result.context])
    for label,positions,elapsed in summary:
        print(label,"expected ranks:",positions,"top5:",min(positions)<=5,
              "top10:",min(positions)<=10,"seconds:",round(elapsed,3))
    print("Diagnostic complete (read-only; unchanged retrieval policy)")


if __name__=="__main__":
    main()
