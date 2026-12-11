"""Development-only integration: real PostgreSQL, Neo4j and Qdrant.

Synthetic authenticated identities enter at the post-JWT boundary. No Keycloak
users or reporthub data are changed. Only UUID-scoped fixtures are cleaned up.
"""
from uuid import uuid4

import httpx
import psycopg
from neo4j import GraphDatabase

from app.config import get_settings
from app.graph_models import ChunkInput, Fact, NodeRef, VersionGraph
from app.repositories.graph import GraphRepository
from app.repositories.registry import RegistryRepository, RegistryUnavailable
from app.repositories.vector import VectorRepository
from app.security.authorization import AccessDenied, AuthorizationService
from app.security.identity import AuthenticatedIdentity


def denied(error, action):
    try:
        action()
    except error:
        return
    raise AssertionError(f"Expected {error.__name__}")


def main():
    settings = get_settings()
    suffix = uuid4().hex
    project = "__storage_test_" + suffix
    foreign = "__storage_foreign_" + suffix
    issuer = "urn:storage-test:" + suffix
    developer = "__developer_" + suffix
    employee = "__employee_" + suffix
    collection = "storage_smoke_" + suffix
    vector_settings = settings.model_copy(update={
        "qdrant_collection": collection, "embedding_dimension": 3})
    user_a, user_b, public, private, empty_acl = [uuid4() for _ in range(5)]
    a = AuthenticatedIdentity(issuer=issuer, subject="a")
    b = AuthenticatedIdentity(issuer=issuer, subject="b")
    auth = AuthorizationService(RegistryRepository(settings))
    graph = GraphRepository(settings, auth)
    vector = VectorRepository(vector_settings, auth)
    component = NodeRef(kind="Component", key="report-service")
    queue = NodeRef(kind="Component", key="queue")
    decision = NodeRef(kind="Decision", key="ADR-017")
    hidden = NodeRef(kind="Component", key="hidden-component")
    shared = Fact(kind="HAS_DECISION", source_ordinal=0, subject=component, target=decision)
    closed = Fact(kind="DEPENDS_ON", source_ordinal=0, subject=component, target=queue,
                  interaction_type="publishes_to")

    def connection():
        return psycopg.connect(
            host=settings.postgres_host, port=settings.postgres_port,
            dbname=settings.postgres_db, user=settings.postgres_user,
            password=settings.postgres_password.get_secret_value(),
            connect_timeout=settings.dependency_timeout,
            options=f"-c statement_timeout={settings.dependency_timeout * 1000}")

    def sql(statement, params=()):
        with connection() as conn:
            conn.execute(statement, params)

    def fixture(doc, version, roles, text, facts=(), revision=0):
        return VersionGraph(project_id=project, document_id=doc, version=version,
            acl_revision=revision, allowed_roles=roles, facts=facts,
            chunks=(ChunkInput(ordinal=0, text=text, locator="fixture"),))

    pub = fixture(public, 1, (developer, employee), "public evidence",
                  (shared, Fact(kind="MENTIONS", source_ordinal=0, target=queue)))
    sec = fixture(private, 1, (developer,), "restricted evidence",
                  (shared, closed, Fact(kind="EXPLAINS", source_ordinal=0, target=decision),
                   Fact(kind="DEPENDS_ON", source_ordinal=0, subject=queue, target=hidden,
                        interaction_type="calls")))
    pending = fixture(public, 2, (developer, employee), "pending evidence")
    no_acl = fixture(empty_acl, 1, (developer, employee), "stale ACL copy")
    batches = (pub, sec, pending, no_acl)

    def cid(batch):
        return batch.chunk_ref(0).key

    def stage(batch):
        graph.stage_version(batch)
        vector.stage_version(batch, {0: [1.0, 0.0, 0.0]})

    def hits(identity):
        rows = vector.search(identity, project, [1.0, 0.0, 0.0])
        result = set()
        for hit in rows:
            # Exercise the actual vector -> graph handoff, including reauthorization.
            chunk = graph.get_chunk(identity, project, str(hit.chunk_id))
            assert chunk is not None, "Authorized vector lacks authorized chunk"
            assert chunk.document_id == hit.document_id and chunk.version == hit.version
            result.add(str(hit.chunk_id))
        return result

    def edges(identity, seed, kind):
        return {h.source_chunk_id for h in graph.neighbors(identity, project, seed)
                if h.kind == kind}

    def seed():
        with connection() as conn:
            for role in (developer, employee):
                conn.execute("INSERT INTO roles(role_id,name) VALUES(%s,%s)", (role, role))
            for p in (project, foreign):
                conn.execute("INSERT INTO projects(project_id,name) VALUES(%s,%s)", (p, p))
            for uid, sub in ((user_a, "a"), (user_b, "b")):
                conn.execute("INSERT INTO users(user_id,issuer,subject) VALUES(%s,%s,%s)",
                             (uid, issuer, sub))
            for p, uid, role in ((project, user_a, developer), (project, user_b, employee),
                                 (foreign, user_b, developer)):
                conn.execute("INSERT INTO project_members(project_id,user_id) VALUES(%s,%s)",
                             (p, uid))
                conn.execute("INSERT INTO project_member_roles VALUES(%s,%s,%s)", (p, uid, role))
            for doc in (public, private, empty_acl):
                conn.execute("""INSERT INTO documents(document_id,project_id,source_type,filename)
                                VALUES(%s,%s,'test','fixture.md')""", (doc, project))
            for batch in batches:
                conn.execute("""INSERT INTO document_versions(document_id,version,content_hash,
                                pipeline_version,file_ref,indexing_status)
                                VALUES(%s,%s,%s,'test','fixture.md','INDEXING')""",
                             (batch.document_id, batch.version, "a" * 64))
            for doc in (public, private, empty_acl):
                conn.execute("UPDATE documents SET pending_version=1 WHERE document_id=%s", (doc,))
            for doc, role in ((public, developer), (public, employee), (private, developer)):
                conn.execute("INSERT INTO document_acl VALUES(%s,%s)", (doc, role))

    def publish_initial():
        # Only after both indices have been written, in a single registry transaction.
        with connection() as conn:
            for doc in (public, private, empty_acl):
                conn.execute("""UPDATE document_versions SET indexing_status='READY'
                                WHERE document_id=%s AND version=1""", (doc,))
                conn.execute("""UPDATE documents SET active_version=1,pending_version=NULL
                                WHERE document_id=%s""", (doc,))
            conn.execute("UPDATE documents SET pending_version=2 WHERE document_id=%s", (public,))

    def cleanup_registry():
        with connection() as conn:
            conn.execute("""UPDATE documents SET active_version=NULL,pending_version=NULL,
                            lifecycle_status='DELETING' WHERE project_id=%s""", (project,))
            conn.execute("""DELETE FROM document_versions WHERE document_id IN
                            (SELECT document_id FROM documents WHERE project_id=%s)""", (project,))
            conn.execute("DELETE FROM documents WHERE project_id=%s", (project,))
            conn.execute("DELETE FROM projects WHERE project_id IN (%s,%s)", (project, foreign))
            conn.execute("DELETE FROM users WHERE issuer=%s AND user_id IN (%s,%s)",
                         (issuer, user_a, user_b))
            conn.execute("DELETE FROM roles WHERE role_id IN (%s,%s)", (developer, employee))

    def cleanup_graph():
        with GraphDatabase.driver(settings.neo4j_uri,
                auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value())) as driver:
            with driver.session(database="neo4j") as session:
                session.run("MATCH (n {project_id:$p}) DETACH DELETE n", p=project).consume()

    print("Fixture namespace:", suffix)
    try:
        seed()
        vector.initialize()
        for batch in (pub, sec, no_acl):
            stage(batch)
        assert hits(a) == set() and hits(b) == set()
        assert graph.get_chunk(a, project, cid(sec)) is None
        publish_initial()
        stage(pending)
        assert hits(a) == {cid(pub), cid(sec)}
        assert hits(b) == {cid(pub)}
        assert graph.get_chunk(a, project, cid(sec)).text == "restricted evidence"
        assert graph.get_chunk(b, project, cid(sec)) is None
        for identity in (a, b):
            assert graph.get_chunk(identity, project, cid(pending)) is None
            assert graph.get_chunk(identity, project, cid(no_acl)) is None
        print("PASS: active versions, project-scoped roles, empty ACL, vector-to-graph reads")

        assert graph.lookup_entity(b, project, component) == component
        assert graph.lookup_entity(b, project, queue) == queue
        assert graph.lookup_entity(b, project, hidden) is None
        assert graph.neighbors(b, project, hidden) == []
        assert edges(a, component, "DEPENDS_ON") == {cid(sec)}
        assert edges(b, component, "DEPENDS_ON") == set()
        assert edges(a, component, "HAS_DECISION") == {cid(pub), cid(sec)}
        assert edges(b, component, "HAS_DECISION") == {cid(pub)}
        assert edges(b, decision, "EXPLAINS") == set()
        denied(AccessDenied, lambda: graph.lookup_entity(a, foreign, component))
        denied(AccessDenied, lambda: vector.search(a, foreign, [1, 0, 0]))
        assert graph.lookup_entity(b, foreign, component) is None
        assert vector.search(b, foreign, [1, 0, 0]) == []
        print("PASS: private edges, hidden identity, independent evidence, cross-project isolation")

        # Publish the next version: old data physically remains in both indices.
        with connection() as conn:
            conn.execute("""UPDATE document_versions SET indexing_status='READY'
                            WHERE document_id=%s AND version=2""", (public,))
            conn.execute("""UPDATE documents SET active_version=2,pending_version=NULL
                            WHERE document_id=%s""", (public,))
        assert hits(a) == {cid(pending), cid(sec)}
        assert hits(b) == {cid(pending)}
        assert graph.get_chunk(a, project, cid(pub)) is None
        assert graph.lookup_entity(b, project, component) is None
        print("PASS: version switch excludes old chunks and their identity evidence")

        # Change the ACL revision while retaining developer access in PostgreSQL.
        sql("UPDATE documents SET acl_revision=1 WHERE document_id=%s", (private,))
        assert auth.current_scope(a, project).permits(private, 1)
        assert hits(a) == {cid(pending)}
        assert graph.get_chunk(a, project, cid(sec)) is None
        assert graph.lookup_entity(a, project, hidden) is None
        print("PASS: stale ACL revision fails closed in both indices")

        # Restore a matching ACL copy for the fixture, then revoke authoritative ACL.
        refreshed = sec.model_copy(update={"acl_revision": 1})
        stage(refreshed)
        assert hits(a) == {cid(pending), cid(sec)}
        with connection() as conn:
            conn.execute("DELETE FROM document_acl WHERE document_id=%s", (private,))
            conn.execute("UPDATE documents SET acl_revision=2 WHERE document_id=%s", (private,))
        assert hits(a) == {cid(pending)}
        assert graph.get_chunk(a, project, cid(sec)) is None
        print("PASS: authoritative ACL revocation despite stale physical data")

        # Revoke project role and disable identity. The other project's role remains.
        sql("DELETE FROM project_member_roles WHERE project_id=%s AND user_id=%s",
            (project, user_b))
        denied(AccessDenied, lambda: vector.search(b, project, [1, 0, 0]))
        denied(AccessDenied, lambda: graph.get_chunk(b, project, cid(pending)))
        sql("UPDATE users SET is_active=false WHERE user_id=%s", (user_a,))
        denied(AccessDenied, lambda: vector.search(a, project, [1, 0, 0]))
        denied(AccessDenied, lambda: graph.neighbors(a, project, component))
        print("PASS: role revocation and disabled identity")

        # Inject a connection failure at the real RegistryRepository adapter boundary.
        # No actual database shutdown and no downstream queries allowed.
        downstream = []
        def broken_connect(**kwargs):
            raise psycopg.OperationalError("synthetic connection failure")
        def forbidden_query(*args, **kwargs):
            downstream.append(True)
            raise AssertionError("Downstream queried without authorization")
        broken_auth = AuthorizationService(RegistryRepository(settings, connect=broken_connect))
        broken_graph = GraphRepository(settings, broken_auth, driver_factory=forbidden_query)
        broken_vector = VectorRepository(vector_settings, broken_auth,
                                         transport=httpx.MockTransport(forbidden_query))
        denied(RegistryUnavailable, lambda: broken_graph.get_chunk(a, project, cid(pending)))
        denied(RegistryUnavailable, lambda: broken_vector.search(a, project, [1, 0, 0]))
        assert not downstream
        print("PASS: injected registry connection failure prevents downstream reads")
    finally:
        # Each cleanup attempt is independent. Never delete the configured collection
        # or a project outside this run's unique namespace.
        failures = []
        for name, action in (
            ("PostgreSQL", cleanup_registry),
            ("Neo4j", cleanup_graph),
            ("Qdrant", lambda: vector._request("DELETE", vector.collection, missing_ok=True)),
        ):
            try:
                action()
            except Exception:
                failures.append(name)
        if failures:
            raise RuntimeError("Fixture cleanup failed for " + ", ".join(failures)
                               + "; namespace: " + suffix)
        print("PASS: isolated fixtures cleaned up")
    print("Storage ACL integration test PASSED")


if __name__ == "__main__":
    main()
