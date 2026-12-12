"""Operator-only initial publication. PostgreSQL is the visibility commit point."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from app.ingestion.registration import SourceRegistry
from app.repositories.graph import GraphRepository
from app.repositories.vector import VectorRepository


class PublicationError(RuntimeError):
    pass


def snapshot(conn, registered, source):
    # All lifecycle writers must lock this same document row before mutation.
    row = conn.execute("""SELECT d.project_id,d.source_type,d.source_instance,d.external_id,d.filename,
        d.active_version,d.pending_version,d.acl_revision,d.lifecycle_status,
        v.content_hash,v.pipeline_version,v.file_ref,v.indexing_status
        FROM documents d JOIN document_versions v ON v.document_id=d.document_id
        AND v.version=%s WHERE d.document_id=%s FOR UPDATE OF d,v""",
        (registered.version, registered.document_id)).fetchone()
    roles = tuple(r[0] for r in conn.execute(
        "SELECT role_id FROM document_acl WHERE document_id=%s ORDER BY role_id",
        (registered.document_id,)))
    expected = (registered.project_id, registered.source_type, source.source_instance,
        source.external_id, source.filename, None, registered.version, registered.acl_revision,
        "ACTIVE", registered.content_hash, registered.pipeline_version, registered.file_ref)
    if (row is None or tuple(row[:-1]) != expected
        or row[-1] not in ("PENDING","FAILED","INDEXING")
        or roles != tuple(sorted(registered.allowed_roles))
        or source.content_hash != registered.content_hash
        or set(source.allowed_roles) != set(registered.allowed_roles)):
        raise PublicationError("Initial publication snapshot changed")
    return row[-1]


def persist_report(root, registered, prepared):
    """Internal file on existing protected originals volume. No HTTP endpoint."""
    directory = Path(root).resolve(strict=True) / str(registered.document_id)
    directory = directory.resolve(strict=True)
    if directory.parent != Path(root).resolve(strict=True):
        raise PublicationError("Report directory mismatch")
    target = directory / f"index-v{registered.version}.json"
    data = {"source": registered.model_dump(mode="json"),
            "chunks": [{"ordinal":c.ordinal,"chunk_id":prepared.graph.chunk_ref(c.ordinal).key,
                        "locator":c.locator} for c in prepared.graph.chunks],
            "facts": [f.model_dump(mode="json") for f in prepared.graph.facts],
            "reports": prepared.reports}
    temporary = None
    try:
        with NamedTemporaryFile(mode="w",encoding="utf-8",dir=directory,delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(data,stream,ensure_ascii=False,allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary,target)
        # Linux container: ensure the rename reaches the filesystem before publication.
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Publisher:
    def __init__(self, settings, registry=None, graph=None, vector=None):
        self.settings = settings
        self.registry = registry or SourceRegistry(settings)
        self.graph = graph or GraphRepository(settings, None)
        self.vector = vector or VectorRepository(settings)

    def publish(self, registered, source, prepared):
        batch = prepared.graph
        if (batch.project_id,batch.document_id,batch.version,batch.acl_revision,
            set(batch.allowed_roles)) != (registered.project_id,registered.document_id,
            registered.version,registered.acl_revision,set(registered.allowed_roles)):
            raise PublicationError("Batch metadata mismatch")
        # Initial only: no active version is touched. Model inference runs outside lock.
        args = (registered.project_id,registered.document_id,registered.version)
        failed = False
        with self.registry._connection() as conn:
            status = snapshot(conn,registered,source)
            try:
                # Nested transaction = savepoint, keeping outer row lock on failure.
                with conn.transaction():
                    conn.execute("""UPDATE document_versions SET indexing_status='INDEXING'
                        WHERE document_id=%s AND version=%s""",args[1:])
                    # Retry removes old partial staging; only the locked pending version.
                    self.graph.purge_version(*args)
                    self.vector.purge_version(*args)
                    self.graph.stage_version(batch)
                    self.vector.stage_version(batch,prepared.embeddings)
                    self.graph.verify_version(batch)
                    self.vector.verify_version(batch,prepared.embeddings)
                    persist_report(self.settings.originals_dir,registered,prepared)
                    snapshot(conn,registered,source)
                    conn.execute("""UPDATE document_versions SET indexing_status='READY'
                        WHERE document_id=%s AND version=%s""",args[1:])
                    updated = conn.execute("""UPDATE documents SET active_version=%s,pending_version=NULL
                        WHERE document_id=%s AND pending_version=%s AND active_version IS NULL
                        AND lifecycle_status='ACTIVE' AND acl_revision=%s""",
                        (registered.version,registered.document_id,registered.version,
                         registered.acl_revision))
                    if updated.rowcount != 1:
                        raise PublicationError("Activation compare-and-set failed")
            except Exception:
                # Savepoint rollback prevents a partially activated version.
                # Do not expose upstream payload or delete potentially committed data.
                conn.execute("""UPDATE document_versions SET indexing_status='FAILED'
                    WHERE document_id=%s AND version=%s""",args[1:])
                failed = True
        if failed:
            raise PublicationError("Staging failed; pending version remains invisible. Retry explicitly.")
