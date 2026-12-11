// DevKnowledge AI: Neo4j 5.26 Community. Safe to rerun; no data writes.
CREATE CONSTRAINT dk_component_key IF NOT EXISTS FOR (n:Component) REQUIRE (n.project_id, n.entity_id) IS UNIQUE;
CREATE CONSTRAINT dk_decision_key IF NOT EXISTS FOR (n:Decision) REQUIRE (n.project_id, n.entity_id) IS UNIQUE;
CREATE CONSTRAINT dk_document_version_key IF NOT EXISTS FOR (n:Document) REQUIRE (n.project_id, n.document_id, n.version) IS UNIQUE;
CREATE CONSTRAINT dk_chunk_key IF NOT EXISTS FOR (n:Chunk) REQUIRE n.chunk_id IS UNIQUE;

CREATE CONSTRAINT dk_has_chunk_evidence IF NOT EXISTS FOR ()-[r:HAS_CHUNK]-() REQUIRE r.evidence_id IS UNIQUE;
CREATE CONSTRAINT dk_mentions_evidence IF NOT EXISTS FOR ()-[r:MENTIONS]-() REQUIRE r.evidence_id IS UNIQUE;
CREATE CONSTRAINT dk_references_evidence IF NOT EXISTS FOR ()-[r:REFERENCES]-() REQUIRE r.evidence_id IS UNIQUE;
CREATE CONSTRAINT dk_explains_evidence IF NOT EXISTS FOR ()-[r:EXPLAINS]-() REQUIRE r.evidence_id IS UNIQUE;
CREATE CONSTRAINT dk_has_decision_evidence IF NOT EXISTS FOR ()-[r:HAS_DECISION]-() REQUIRE r.evidence_id IS UNIQUE;
CREATE CONSTRAINT dk_depends_on_evidence IF NOT EXISTS FOR ()-[r:DEPENDS_ON]-() REQUIRE r.evidence_id IS UNIQUE;

CREATE INDEX dk_chunk_version IF NOT EXISTS FOR (n:Chunk) ON (n.project_id, n.document_id, n.version);
CREATE INDEX dk_has_chunk_source IF NOT EXISTS FOR ()-[r:HAS_CHUNK]-() ON (r.source_chunk_id);
CREATE INDEX dk_mentions_source IF NOT EXISTS FOR ()-[r:MENTIONS]-() ON (r.source_chunk_id);
CREATE INDEX dk_references_source IF NOT EXISTS FOR ()-[r:REFERENCES]-() ON (r.source_chunk_id);
CREATE INDEX dk_explains_source IF NOT EXISTS FOR ()-[r:EXPLAINS]-() ON (r.source_chunk_id);
CREATE INDEX dk_has_decision_source IF NOT EXISTS FOR ()-[r:HAS_DECISION]-() ON (r.source_chunk_id);
CREATE INDEX dk_depends_on_source IF NOT EXISTS FOR ()-[r:DEPENDS_ON]-() ON (r.source_chunk_id);

CALL db.awaitIndexes(30);
