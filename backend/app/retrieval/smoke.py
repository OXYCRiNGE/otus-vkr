"""Read-only post-JWT retrieval test using the actual demo corpus."""
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.registration import SourceRegistry
from app.repositories.registry import RegistryRepository
from app.repositories.graph import GraphRepository
from app.repositories.vector import VectorRepository
from app.security.authorization import AuthorizationService
from app.security.identity import AuthenticatedIdentity
from app.retrieval.search import RetrievalService, SearchTarget


def require(condition,message):
    if not condition:
        raise RuntimeError(message)


def main():
    s = get_settings()
    with SourceRegistry(s)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute("""SELECT u.issuer,u.subject,array_agg(r.role_id ORDER BY r.role_id)
            FROM users u JOIN project_member_roles r ON r.user_id=u.user_id
            WHERE r.project_id='reporthub' AND u.is_active GROUP BY u.issuer,u.subject""").fetchall()
        private = conn.execute("""SELECT document_id FROM documents WHERE project_id='reporthub'
            AND filename='ADR-017.pdf' AND active_version IS NOT NULL""").fetchall()
    require(len(private)==1,"Expected active restricted source")
    private_id = private[0][0]
    registry = RegistryRepository(s)
    auth = AuthorizationService(registry)
    models = ModelClients.from_settings(s)
    retrieval = RetrievalService(auth,GraphRepository(s,auth),VectorRepository(s,auth),
                                 models.embedding,models.reranker,registry=registry)
    question = "Почему Report Service перешёл на асинхронную обработку отчётов?"
    target = SearchTarget(entity_type="Component",identifier="ReportService")
    for role in ("developer","employee"):
        match = [(i,sub) for i,sub,roles in rows if list(roles)==[role]]
        require(len(match)==1,"Expected seeded demo role")
        identity = AuthenticatedIdentity(issuer=match[0][0],subject=match[0][1])
        project = "reporthub"
        doc = retrieval.lookup(identity,project,SearchTarget(entity_type="Document",
                                     identifier="file:reporthub-demo:ADR-017"))
        require((doc is not None)==(role=="developer"),"Document lookup ACL mismatch")
        baseline = retrieval.retrieve(identity,project,question,graph_enabled=False)
        hybrid = retrieval.retrieve(identity,project,question,targets=(target,))
        for result in (baseline,hybrid):
            if role=="employee":
                require(not any(c.chunk.document_id==private_id for c in result.candidates),
                        "Restricted candidate reached retrieval")
                require(not any(h.document_id==private_id for c in result.candidates
                                for path in c.paths for h in path),"Restricted path reached retrieval")
        def rationale(c):
            return c.chunk.document_id==private_id and any(
                path and path[-1].kind=="EXPLAINS" and path[-1].source_chunk_id==c.chunk.chunk_id
                for path in c.paths)
        proof = any(rationale(c) for c in hybrid.candidates)
        selected = any(rationale(c) for c in hybrid.context)
        require(proof==(role=="developer"),"Expected authorized graph rationale mismatch")
        require(selected==(role=="developer"),"Expected rationale missing from final context or leaked")
        require(len(hybrid.context)<=5,"Context size exceeded")
        retrieval.recheck(identity,project,baseline.scope)
        retrieval.recheck(identity,project,hybrid.scope)
        print(role,"vector candidates:",len(baseline.candidates),
              "hybrid candidates:",len(hybrid.candidates),"nodes:",hybrid.nodes,"edges:",hybrid.edges)
        print("Rationale in graph candidates:",proof,
              "| private source in vector-only context:",any(c.chunk.document_id==private_id for c in baseline.context),
              "| exact rationale in hybrid context:",selected)
        print("Selected chunk IDs:",[c.chunk.chunk_id for c in hybrid.context])
    print("Hybrid retrieval smoke PASSED (read-only; no answer generation)")


if __name__=="__main__":
    main()
