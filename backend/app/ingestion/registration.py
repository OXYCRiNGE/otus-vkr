"""Privileged initial registration only. No client-facing upload or publication."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
import psycopg
from app.ingestion.contracts import Source, RegisteredSource

PIPELINE_VERSION = "ingestion-v1"


class RegistrationConflict(Exception):
    """Existing source requires the future lifecycle/ACL update operation."""


def store_original(root, document_id, source):
    # Content-addressed immutable original within a specific document, not filename.
    relative = f"{document_id}/{source.content_hash}.bin"
    target = Path(root)/relative
    target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if target.exists():
        if target.read_bytes() != source.content:
            raise RegistrationConflict("original content mismatch")
        return relative
    temporary = None
    try:
        with NamedTemporaryFile(dir=target.parent,delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(source.content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary,target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return relative


class SourceRegistry:
    def __init__(self, settings):
        self.settings = settings

    def _connection(self):
        s = self.settings
        return psycopg.connect(host=s.postgres_host,port=s.postgres_port,dbname=s.postgres_db,
            user=s.postgres_user,password=s.postgres_password.get_secret_value(),
            connect_timeout=s.dependency_timeout,
            options=f"-c statement_timeout={s.dependency_timeout * 1000}")

    def register(self, source: Source) -> RegisteredSource:
        """Create version 1 PENDING, or return an identical existing version.

        Operator-only; changed content/ACL/metadata is rejected until lifecycle
        orchestration exists. Never set an active pointer here.
        """
        roles = tuple(sorted(source.allowed_roles))
        identity = (source.project_id,source.source_type,source.source_instance,source.external_id)
        with self._connection() as conn:
            created = conn.execute("""INSERT INTO documents(document_id,project_id,source_type,
                source_instance,external_id,filename) VALUES(%s,%s,%s,%s,%s,%s)
                ON CONFLICT(project_id,source_type,source_instance,external_id) DO NOTHING
                RETURNING document_id""",(uuid4(),*identity,source.filename)).fetchone()
            row = conn.execute("""SELECT document_id,filename,active_version,pending_version,
                acl_revision,lifecycle_status FROM documents WHERE project_id=%s AND source_type=%s
                AND source_instance=%s AND external_id=%s FOR UPDATE""",identity).fetchone()
            if row is None:
                raise RegistrationConflict("source registration conflict")
            doc,filename,active,pending,revision,status = row
            if status!="ACTIVE" or filename!=source.filename:
                raise RegistrationConflict("source metadata changed")
            if created:
                for role in roles:
                    conn.execute("INSERT INTO document_acl VALUES(%s,%s)",(doc,role))
                ref = store_original(self.settings.originals_dir,doc,source)
                conn.execute("""INSERT INTO document_versions(document_id,version,content_hash,
                    pipeline_version,file_ref,indexing_status) VALUES(%s,1,%s,%s,%s,'PENDING')""",
                    (doc,source.content_hash,PIPELINE_VERSION,ref))
                conn.execute("UPDATE documents SET pending_version=1 WHERE document_id=%s",(doc,))
                version = 1
            else:
                actual_roles = tuple(r[0] for r in conn.execute(
                    "SELECT role_id FROM document_acl WHERE document_id=%s ORDER BY role_id",(doc,)))
                version = pending if pending is not None else active
                old = conn.execute("""SELECT content_hash,pipeline_version,file_ref,indexing_status
                    FROM document_versions WHERE document_id=%s AND version=%s""",(doc,version)).fetchone()
                if actual_roles != roles or old is None or old[:2] != (source.content_hash,PIPELINE_VERSION):
                    raise RegistrationConflict("source changed; lifecycle update required")
                if old[3] not in ("PENDING","READY"):
                    raise RegistrationConflict("source indexing or failed; lifecycle recovery required")
                ref = store_original(self.settings.originals_dir,doc,source)
                if ref!=old[2]:
                    raise RegistrationConflict("original reference mismatch")
            return RegisteredSource(project_id=source.project_id,document_id=doc,
                source_type=source.source_type,version=version,acl_revision=revision,
                allowed_roles=roles,file_ref=ref,content_hash=source.content_hash,
                pipeline_version=PIPELINE_VERSION)
