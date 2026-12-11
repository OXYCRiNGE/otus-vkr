"""Manual integration smoke test: run inside backend, never against production.

All fixture writes are in explicit transactions and rolled back. No secrets printed.
"""
from uuid import uuid4

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

from app.config import get_settings


REL_TYPES = ("HAS_CHUNK", "MENTIONS", "REFERENCES", "EXPLAINS", "HAS_DECISION", "DEPENDS_ON")
NODE_CONSTRAINTS = {
    "dk_component_key": ("Component", ["project_id", "entity_id"]),
    "dk_decision_key": ("Decision", ["project_id", "entity_id"]),
    "dk_document_version_key": ("Document", ["project_id", "document_id", "version"]),
    "dk_chunk_key": ("Chunk", ["chunk_id"]),
}


def check_schema(session):
    constraints = {r["name"]: r for r in session.run(
        "SHOW CONSTRAINTS YIELD name, type, entityType, labelsOrTypes, properties RETURN *"
    )}
    for name, (label, props) in NODE_CONSTRAINTS.items():
        r = constraints[name]
        assert r["entityType"] == "NODE" and r["type"] == "UNIQUENESS"
        assert r["labelsOrTypes"] == [label] and r["properties"] == props
    for rel in REL_TYPES:
        r = constraints[f"dk_{rel.lower()}_evidence"]
        assert r["entityType"] == "RELATIONSHIP" and r["type"] == "RELATIONSHIP_UNIQUENESS"
        assert r["labelsOrTypes"] == [rel] and r["properties"] == ["evidence_id"]
    indexes = {r["name"]: r for r in session.run(
        "SHOW INDEXES YIELD name, type, state, entityType, labelsOrTypes, properties RETURN *"
    )}
    expected = {"dk_chunk_version": ("NODE", "Chunk", ["project_id", "document_id", "version"])}
    expected.update({
        f"dk_{rel.lower()}_source": ("RELATIONSHIP", rel, ["source_chunk_id"])
        for rel in REL_TYPES
    })
    for name, (entity_type, label, props) in expected.items():
        r = indexes[name]
        assert r["state"] == "ONLINE" and r["type"] == "RANGE"
        assert r["entityType"] == entity_type and r["labelsOrTypes"] == [label]
        assert r["properties"] == props
    print("Schema: 10 constraints and 7 explicit indexes verified")


def check_independent_evidence(session, project):
    tx = session.begin_transaction()
    try:
        doc1, doc2, c1, c2, e1, e2, h1, h2 = [str(uuid4()) for _ in range(8)]
        tx.run(
            """CREATE (a:Component {project_id:$p, entity_id:'report-service'})
            CREATE (b:Decision {project_id:$p, entity_id:'ADR-017'})
            CREATE (d1:Document {project_id:$p, document_id:$doc1, version:1})
            CREATE (d2:Document {project_id:$p, document_id:$doc2, version:1})
            CREATE (c1:Chunk {project_id:$p, document_id:$doc1, version:1, chunk_id:$c1, text:'fixture public'})
            CREATE (c2:Chunk {project_id:$p, document_id:$doc2, version:1, chunk_id:$c2, text:'fixture restricted'})
            CREATE (d1)-[:HAS_CHUNK {evidence_id:$h1, project_id:$p, document_id:$doc1,
                version:1, source_chunk_id:$c1, allowed_roles:['developer','employee'], acl_revision:0}]->(c1)
            CREATE (d2)-[:HAS_CHUNK {evidence_id:$h2, project_id:$p, document_id:$doc2,
                version:1, source_chunk_id:$c2, allowed_roles:['developer'], acl_revision:0}]->(c2)
            CREATE (a)-[:HAS_DECISION {evidence_id:$e1, project_id:$p, document_id:$doc1,
                version:1, source_chunk_id:$c1, allowed_roles:['developer','employee'], acl_revision:0}]->(b)
            CREATE (a)-[:HAS_DECISION {evidence_id:$e2, project_id:$p, document_id:$doc2,
                version:1, source_chunk_id:$c2, allowed_roles:['developer'], acl_revision:0}]->(b)""",
            p=project, doc1=doc1, doc2=doc2, c1=c1, c2=c2, e1=e1, e2=e2, h1=h1, h2=h2
        ).consume()
        count_query = """MATCH (:Component {project_id:$p})-[r:HAS_DECISION]->(:Decision {project_id:$p})
                         RETURN count(r) AS n"""
        assert tx.run(count_query, p=project).single()["n"] == 2
        tx.run("MATCH ()-[r:HAS_DECISION {project_id:$p, source_chunk_id:$c}]->() DELETE r",
               p=project, c=c2).consume()
        assert tx.run(count_query, p=project).single()["n"] == 1
    finally:
        tx.rollback()
    print("Independent evidence: parallel edges and source-specific removal verified")


def expect_constraint_failure(session, query, **params):
    tx = session.begin_transaction()
    try:
        try:
            tx.run(query, **params).consume()
            tx.commit()
        except Neo4jError as exc:
            assert exc.code == "Neo.ClientError.Schema.ConstraintValidationFailed", exc.code
        else:
            # The unique fixture project is cleaned by main() even on failure.
            raise AssertionError("Expected uniqueness violation")
    finally:
        tx.close()


def main():
    settings = get_settings()
    project = "__schema_smoke_" + uuid4().hex
    with GraphDatabase.driver(settings.neo4j_uri,
                              auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
                              connection_timeout=settings.dependency_timeout,
                              connection_acquisition_timeout=settings.dependency_timeout,
                              max_transaction_retry_time=0) as driver:
        with driver.session(database="neo4j") as session:
            check_schema(session)
            try:
                check_independent_evidence(session, project)
                expect_constraint_failure(session,
                    """CREATE (:Component {project_id:$p, entity_id:'same'})
                       CREATE (:Component {project_id:$p, entity_id:'same'})""", p=project)
                expect_constraint_failure(session,
                    """CREATE (a:Component {project_id:$p, entity_id:'a'})
                       CREATE (b:Decision {project_id:$p, entity_id:'ADR-017'})
                       CREATE (a)-[:HAS_DECISION {project_id:$p, evidence_id:$e}]->(b)
                       CREATE (a)-[:HAS_DECISION {project_id:$p, evidence_id:$e}]->(b)""",
                    p=project, e=str(uuid4()))
                assert session.run("MATCH (n {project_id:$p}) RETURN count(n) AS n",
                                   p=project).single()["n"] == 0
            finally:
                # Only this unique test project; defensive cleanup if a constraint is broken.
                session.run("MATCH (n {project_id:$p}) DETACH DELETE n", p=project).consume()
            print("Neo4j schema smoke test PASSED")


if __name__ == "__main__":
    main()
