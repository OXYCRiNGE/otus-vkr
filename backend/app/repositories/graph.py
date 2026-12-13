"""Neo4j adapter. Only fixed, parameterized queries; no user-facing write API.

Staging and cleanup are privileged lifecycle operations. The caller must serialize
per-document writes and confirm the pending/retired version in PostgreSQL first.
"""
from app.telemetry import observed
from app.graph_models import NodeRef, VersionGraph, GraphHop, StoredChunk
from app.security.authorization import AccessDenied


class GraphUnavailable(Exception):
    """Graph read/write failed. Do not expose underlying errors to clients."""


LABELS = {"Component", "Decision", "Document", "Chunk"}
TYPES = {"HAS_CHUNK", "MENTIONS", "REFERENCES", "EXPLAINS", "HAS_DECISION", "DEPENDS_ON"}


def _pattern(alias, ref, param):
    # Labels are from validated NodeRef and an explicit allowlist. No arbitrary Cypher.
    if ref.kind not in LABELS:
        raise ValueError("unsupported label")
    key = {"Document": "document_id", "Chunk": "chunk_id"}.get(ref.kind, "entity_id")
    version = f", version:${param}.version" if ref.kind == "Document" else ""
    return f"({alias}:{ref.kind} {{project_id:$project, {key}:${param}.key{version}}})"


def _params(ref):
    return ref.model_dump()


def _acl(alias):
    return f"""any(v IN $versions WHERE v.document_id={alias}.document_id
           AND v.version={alias}.version AND v.acl_revision={alias}.acl_revision)
           AND any(role IN $roles WHERE role IN {alias}.allowed_roles)"""


def _source_matches(rel, chunk):
    return f"""{chunk}.project_id=$project AND {rel}.project_id=$project
          AND {chunk}.chunk_id={rel}.source_chunk_id
          AND {chunk}.document_id={rel}.document_id AND {chunk}.version={rel}.version
          AND {chunk}.acl_revision={rel}.acl_revision
          AND ({_acl(chunk)}) AND ({_acl(rel)})"""


def _visible(node):
    # Separate identity evidence; an isolated canonical node is not visible.
    return f"""({node}.project_id=$project AND (
      ({node}:Document AND any(v IN $versions WHERE v.document_id={node}.document_id
                                AND v.version={node}.version))
      OR ({node}:Chunk AND ({_acl(node)}))
      OR (({node}:Component OR {node}:Decision) AND EXISTS {{
        MATCH (pc:Chunk)-[proof:MENTIONS|REFERENCES|EXPLAINS]->({node})
        WHERE (({node}:Component AND type(proof)='MENTIONS')
            OR ({node}:Decision AND type(proof) IN ['REFERENCES','EXPLAINS']))
          AND {_source_matches("proof", "pc")}
      }})))"""


def _projection(node):
    return f"""{{kind: CASE WHEN {node}:Component THEN 'Component'
                    WHEN {node}:Decision THEN 'Decision'
                    WHEN {node}:Document THEN 'Document' ELSE 'Chunk' END,
                 key: coalesce({node}.entity_id,{node}.chunk_id,{node}.document_id),
                 version: CASE WHEN {node}:Document THEN {node}.version ELSE null END}}"""


class GraphRepository:
    def __init__(self, settings, authorization, driver_factory=None):
        self.settings = settings
        self.authorization = authorization
        self.driver_factory = driver_factory

    def _driver(self):
        factory = self.driver_factory
        if factory is None:
            from neo4j import GraphDatabase
            factory = GraphDatabase.driver
        s = self.settings
        return factory(s.neo4j_uri, auth=(s.neo4j_user, s.neo4j_password.get_secret_value()),
                       connection_timeout=s.dependency_timeout,
                       connection_acquisition_timeout=s.dependency_timeout,
                       max_transaction_retry_time=0)

    def _run(self, write, work):
        try:
            with self._driver() as driver, driver.session(database="neo4j") as session:
                return (session.execute_write if write else session.execute_read)(work)
        except Exception as exc:
            raise GraphUnavailable() from exc

    def _read(self, identity, project, work):
        scope = self.authorization.current_scope(identity, project)
        if not scope.documents:
            return []
        params = {"project": project, "roles": list(scope.roles),
                  "versions": [{"document_id": str(d.document_id), "version": d.version,
                                "acl_revision": d.acl_revision} for d in scope.documents]}
        result = self._run(False, lambda tx: work(tx, params))
        # Fail closed if rights changed during the database read. No stale fallback.
        if self.authorization.current_scope(identity, project) != scope:
            raise AccessDenied()
        return result

    def stage_version(self, batch: VersionGraph):
        """Privileged upsert of a pending version. No publication in PostgreSQL."""
        project = batch.project_id
        common = {"document_id": str(batch.document_id), "version": batch.version,
                  "allowed_roles": sorted(batch.allowed_roles), "acl_revision": batch.acl_revision}

        def write(tx):
            tx.run("MERGE " + _pattern("n", batch.document, "node"),
                   project=project, node=_params(batch.document)).consume()
            for chunk in batch.chunks:
                ref = batch.chunk_ref(chunk.ordinal)
                tx.run("MERGE " + _pattern("n", ref, "node") +
                       " SET n += $props", project=project, node=_params(ref),
                       props={**common, "text": chunk.text, "locator": chunk.locator}).consume()
            for evidence in batch.evidence():
                for ref in (evidence.start, evidence.end):
                    if ref.kind in ("Component", "Decision"):
                        tx.run("MERGE " + _pattern("n", ref, "node"),
                               project=project, node=_params(ref)).consume()
                if evidence.kind not in TYPES:
                    raise ValueError("unsupported relationship")
                query = ("MATCH " + _pattern("a", evidence.start, "start") +
                         " MATCH " + _pattern("b", evidence.end, "end") +
                         f" MERGE (a)-[r:{evidence.kind} {{evidence_id:$eid}}]->(b)"
                         " SET r += $props RETURN count(r) AS n")
                props = {**common, "project_id": project,
                         "source_chunk_id": evidence.source_chunk_id,
                         "interaction_type": evidence.interaction_type}
                row = tx.run(query, project=project, start=_params(evidence.start),
                             end=_params(evidence.end), eid=evidence.evidence_id, props=props).single()
                if row is None or row["n"] != 1:
                    raise ValueError("invalid evidence endpoints")
        self._run(True, write)

    def verify_version(self, batch: VersionGraph):
        """Privileged exact readback of chunk and evidence metadata before activation."""
        params = {"project": batch.project_id, "doc": str(batch.document_id),
                  "version": batch.version}
        roles = sorted(batch.allowed_roles)
        def read(tx):
            docs = list(tx.run("""MATCH (n:Document {project_id:$project,document_id:$doc,version:$version})
                RETURN n.document_id AS id""", **params))
            if len(docs) != 1:
                raise ValueError("Document readback mismatch")
            chunks = [dict(r) for r in tx.run("""MATCH (n:Chunk {project_id:$project,document_id:$doc,version:$version})
                RETURN n.chunk_id AS id,n.text AS text,n.locator AS locator,
                n.acl_revision AS revision,n.allowed_roles AS roles""", **params)]
            expected = {batch.chunk_ref(c.ordinal).key: (c.text,c.locator,batch.acl_revision,roles)
                        for c in batch.chunks}
            actual = {r["id"]: (r["text"],r["locator"],r["revision"],r["roles"]) for r in chunks}
            if len(chunks) != len(expected) or actual != expected:
                raise ValueError("Chunk readback mismatch")
            rows = [dict(r) for r in tx.run("""MATCH (a)-[r]->(b)
                WHERE r.project_id=$project AND r.document_id=$doc AND r.version=$version
                RETURN r.evidence_id AS id,type(r) AS kind,r.source_chunk_id AS source,
                r.interaction_type AS interaction,r.acl_revision AS revision,r.allowed_roles AS roles,
                a.project_id AS ap,b.project_id AS bp, """ + _projection("a") +
                " AS start, " + _projection("b") + " AS end", **params)]
            expected = {e.evidence_id: (e.kind,e.source_chunk_id,e.interaction_type,
                        batch.acl_revision,roles,batch.project_id,batch.project_id,
                        e.start.model_dump(),e.end.model_dump()) for e in batch.evidence()}
            actual = {r["id"]: (r["kind"],r["source"],r["interaction"],r["revision"],r["roles"],
                      r["ap"],r["bp"],r["start"],r["end"]) for r in rows}
            if len(rows) != len(expected) or actual != expected:
                raise ValueError("Evidence readback mismatch")
        self._run(False, read)

    def purge_version(self, project: str, document_id, version: int):
        """Privileged cleanup after authoritative deactivation, not a user tool."""
        params = {"project": project, "doc": str(document_id), "version": version}
        def write(tx):
            tx.run("""MATCH ()-[r]->() WHERE type(r) IN $types AND r.project_id=$project
                      AND r.document_id=$doc AND r.version=$version DELETE r""",
                   **params, types=sorted(TYPES)).consume()
            # No DETACH DELETE: unexpected remaining relations cause rollback.
            tx.run("""MATCH (n:Chunk {project_id:$project, document_id:$doc, version:$version})
                      DELETE n""", **params).consume()
            tx.run("""MATCH (n:Document {project_id:$project, document_id:$doc, version:$version})
                      DELETE n""", **params).consume()
        self._run(True, write)

    @observed("retrieval", "lookup_entity")
    def lookup_entity(self, identity, project: str, ref: NodeRef):
        """Exact canonical lookup; alias resolution is a separate ingestion/search layer."""
        if ref.kind not in LABELS:
            raise ValueError("unsupported entity type")
        query = ("MATCH " + _pattern("n", ref, "node") +
                 " WHERE " + _visible("n") + " RETURN " + _projection("n") + " AS node LIMIT 1")
        rows = self._read(identity, project, lambda tx, p: [
            NodeRef.model_validate(r["node"]) for r in tx.run(query, **p, node=_params(ref))])
        return rows[0] if rows else None

    @observed("retrieval", "graph_neighbors")
    def neighbors(self, identity, project: str, seed: NodeRef, limit: int = 50, *, relation_types=None):
        """One authorized hop in either direction. No hidden intermediate traversal."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit outside 1..100")
        types = set(TYPES if relation_types is None else relation_types)
        if not types or not types <= TYPES:
            raise ValueError("unsupported relationship filter")
        query = ("MATCH " + _pattern("seed", seed, "node") +
                 """ MATCH (seed)-[r]-(other)
                     MATCH (source:Chunk {chunk_id:r.source_chunk_id})
                     WHERE type(r) IN $types AND """ + _source_matches("r", "source") +
                 " AND " + _visible("seed") + " AND " + _visible("other") +
                 """ WITH r, startNode(r) AS a, endNode(r) AS b
                     RETURN DISTINCT r.evidence_id AS evidence_id, type(r) AS kind,
                     """ + _projection("a") + " AS start, " + _projection("b") +
                 """ AS end, r.source_chunk_id AS source_chunk_id,
                     r.document_id AS document_id, r.version AS version,
                     r.interaction_type AS interaction_type
                     ORDER BY evidence_id LIMIT $limit""")
        return self._read(identity, project, lambda tx, p: [
            GraphHop.model_validate(dict(r)) for r in tx.run(
                query, **p, node=_params(seed), types=sorted(types), limit=limit)])

    def get_chunk(self, identity, project: str, chunk_id: str):
        ref = NodeRef(kind="Chunk", key=chunk_id)
        query = ("MATCH " + _pattern("n", ref, "node") +
                 " WHERE " + _visible("n") +
                 """ RETURN n.chunk_id AS chunk_id, n.document_id AS document_id,
                     n.version AS version, n.text AS text, n.locator AS locator LIMIT 1""")
        rows = self._read(identity, project, lambda tx, p: [
            StoredChunk.model_validate(dict(r)) for r in tx.run(query, **p, node=_params(ref))])
        return rows[0] if rows else None
