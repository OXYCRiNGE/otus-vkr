"""Read-only post-JWT storage verification for the actual synthetic corpus."""
import argparse
import json
from pathlib import Path
from app.config import get_settings
from app.graph_models import NodeRef
from app.ingestion.registration import SourceRegistry
from app.repositories.registry import RegistryRepository
from app.repositories.graph import GraphRepository
from app.repositories.vector import VectorRepository
from app.security.authorization import AuthorizationService
from app.security.identity import AuthenticatedIdentity
from app.models import ModelClients
from app.ingestion.extraction_smoke import EXPECTED


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--require-adr",action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    with SourceRegistry(settings)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        identities = conn.execute("""SELECT u.issuer,u.subject,array_agg(r.role_id ORDER BY r.role_id)
            FROM users u JOIN project_member_roles r ON r.user_id=u.user_id
            WHERE r.project_id='reporthub' AND u.is_active
            GROUP BY u.issuer,u.subject""").fetchall()
        docs = conn.execute("""SELECT d.filename,d.document_id,d.active_version,v.indexing_status
            FROM documents d JOIN document_versions v ON v.document_id=d.document_id
            AND v.version=d.active_version WHERE d.project_id='reporthub'
            AND d.lifecycle_status='ACTIVE'""").fetchall()
    def identity(role):
        matches = [(i,s) for i,s,r in identities if list(r)==[role]]
        require(len(matches)==1,"Expected exactly one seeded identity per demo role")
        return AuthenticatedIdentity(issuer=matches[0][0],subject=matches[0][1])
    a,b = identity("developer"),identity("employee")
    auth = AuthorizationService(RegistryRepository(settings))
    graph,vector = GraphRepository(settings,auth),VectorRepository(settings,auth)
    by_name = {n:(d,v,status) for n,d,v,status in docs}
    def active_report(name):
        require(name in by_name,"Required document not active: "+name)
        doc,version,status = by_name[name]
        require(status=="READY","Unexpected document state")
        path = Path(settings.originals_dir)/str(doc)/f"index-v{version}.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        require(report["source"]["document_id"]==str(doc) and report["source"]["version"]==version,
                "Report version mismatch")
        ids = {c["chunk_id"] for c in report["chunks"]}
        require(bool(ids),"No chunks in report")
        return doc,version,ids

    doc,version,ids = active_report("architecture.png")
    models = ModelClients.from_settings(settings)
    query = models.embedding.embed_query("Report Service RabbitMQ PostgreSQL API Gateway ADR-017")
    for label,user in (("developer",a),("employee",b)):
        auth.require_version(user,"reporthub",doc,version)
        for cid in ids:
            chunk = graph.get_chunk(user,"reporthub",cid)
            require(chunk is not None and chunk.document_id==doc and chunk.version==version,
                    "Architecture chunk not accessible")
        edges = graph.neighbors(user,"reporthub",NodeRef(kind="Component",key="Report Service"),limit=100)
        relations = {(e.kind,e.start.key,e.end.key,e.interaction_type) for e in edges
                     if e.document_id==doc and e.source_chunk_id in ids}
        require(EXPECTED <= relations,"Expected architecture relations missing")
        hits = vector.search(user,"reporthub",query,limit=100)
        require(bool(ids.intersection(str(h.chunk_id) for h in hits)),"No architecture vector hit")
        for h in hits:
            c=graph.get_chunk(user,"reporthub",str(h.chunk_id))
            require(c is not None and c.document_id==h.document_id and c.version==h.version,
                    "Vector-to-graph handoff mismatch")
        print("PASS:",label,"architecture graph and vector access")
    if args.require_adr:
        private,ver,private_ids = active_report("ADR-017.pdf")
        auth.require_version(a,"reporthub",private,ver)
        require(not any(d.document_id==private for d in auth.current_scope(b,"reporthub").documents),
                "Employee has restricted ADR scope")
        for cid in private_ids:
            require(graph.get_chunk(a,"reporthub",cid) is not None,"Developer lacks private chunk")
            require(graph.get_chunk(b,"reporthub",cid) is None,"Employee sees private chunk")
        decision = NodeRef(kind="Decision",key="ADR-017")
        def explanations(user):
            return {h.source_chunk_id for h in graph.neighbors(user,"reporthub",decision,100)
                    if h.kind=="EXPLAINS" and h.document_id==private}
        require(bool(explanations(a)),"No supported private ADR explanation")
        require(not explanations(b),"Employee sees private explanation")
        for h in vector.search(b,"reporthub",query,100):
            require(h.document_id!=private,"Employee sees private vector")
        print("PASS: restricted ADR-017 graph, scope and vector isolation")
    print("Published corpus verification PASSED (post-JWT, read-only)")


if __name__=="__main__":
    main()
