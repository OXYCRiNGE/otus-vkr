"""Local integration smoke test: real Neo4j, synthetic authoritative scopes."""
from uuid import uuid4
from app.config import get_settings
from app.graph_models import NodeRef, Fact, ChunkInput, VersionGraph
from app.repositories.graph import GraphRepository
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AuthorizationService, AccessDenied
from app.security.identity import AuthenticatedIdentity
from neo4j import GraphDatabase


def main():
    settings = get_settings()
    project = "__graph_smoke_" + uuid4().hex
    public, private, user_a, user_b = [uuid4() for _ in range(4)]
    a = AuthenticatedIdentity(issuer="fixture",subject="a")
    b = AuthenticatedIdentity(issuer="fixture",subject="b")
    comp = NodeRef(kind="Component", key="report-service")
    dec = NodeRef(kind="Decision", key="ADR-017")
    hidden = NodeRef(kind="Component", key="hidden-component")
    shared = Fact(kind="HAS_DECISION",source_ordinal=0,subject=comp,target=dec)
    class Registry:
        scopes = {
            "a": AccessScope(user_a,project,("developer",),
                    (AuthorizedVersion(public,1,0),AuthorizedVersion(private,1,0))),
            "b": AccessScope(user_b,project,("employee",),(AuthorizedVersion(public,1,0),))
        }
        def read_scope(self, identity, project_id):
            return self.scopes.get(identity.subject) if project_id == project else None

    registry = Registry()
    repo = GraphRepository(settings, AuthorizationService(registry))
    open_batch = VersionGraph(project_id=project,document_id=public,version=1,acl_revision=0,
        allowed_roles=("developer","employee"),
        chunks=(ChunkInput(ordinal=0,text="public fixture",locator="p1"),),
        facts=(Fact(kind="MENTIONS",source_ordinal=0,target=comp),
               Fact(kind="REFERENCES",source_ordinal=0,target=dec)))
    secret_batch = VersionGraph(project_id=project,document_id=private,version=1,acl_revision=0,
        allowed_roles=("developer",),
        chunks=(ChunkInput(ordinal=0,text="restricted fixture",locator="p1"),),
        facts=(shared,Fact(kind="EXPLAINS",source_ordinal=0,target=dec),
               Fact(kind="DEPENDS_ON",source_ordinal=0,subject=comp,target=hidden,
                    interaction_type="calls")))
    try:
        repo.stage_version(open_batch)
        repo.stage_version(secret_batch)
        repo.stage_version(secret_batch)
        assert repo.lookup_entity(b,project,comp) == comp
        assert repo.lookup_entity(b,project,dec) == dec
        assert repo.lookup_entity(b,project,hidden) is None
        ah = repo.neighbors(a,project,comp)
        bh = repo.neighbors(b,project,comp)
        assert sum(h.kind=="HAS_DECISION" for h in ah)==1
        assert not any(h.kind in ("HAS_DECISION","DEPENDS_ON") for h in bh)
        assert repo.neighbors(b,project,hidden)==[]
        secret_id = secret_batch.chunk_ref(0).key
        assert repo.get_chunk(a,project,secret_id).text=="restricted fixture"
        assert repo.get_chunk(b,project,secret_id) is None
        # Stale ACL copy cannot expand rights; a changed revision also denies.
        registry.scopes["a"] = AccessScope(user_a,project,("developer",),
                    (AuthorizedVersion(public,1,0),AuthorizedVersion(private,1,1)))
        assert repo.get_chunk(a,project,secret_id) is None
        assert not any(h.kind=="HAS_DECISION" for h in repo.neighbors(a,project,comp))
        registry.scopes["a"] = AccessScope(user_a,project,("developer",),
                    (AuthorizedVersion(public,1,0),))
        repo.purge_version(project,private,1)
        assert repo.lookup_entity(a,project,comp)==comp
        assert repo.lookup_entity(a,project,hidden) is None
        print("GraphRepository smoke test PASSED")
    finally:
        # Isolated random fixture project only. Never run on production.
        with GraphDatabase.driver(settings.neo4j_uri,
            auth=(settings.neo4j_user,settings.neo4j_password.get_secret_value())) as driver:
            with driver.session(database="neo4j") as session:
                session.run("MATCH (n {project_id:$p}) DETACH DELETE n",p=project).consume()


if __name__ == "__main__":
    main()
