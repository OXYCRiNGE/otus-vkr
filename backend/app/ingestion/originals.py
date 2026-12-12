"""Read trusted pending originals, not paths or ACL supplied by clients."""
from hashlib import sha256
from pathlib import Path
from app.ingestion.contracts import MAX_SOURCE_BYTES, Source, RegisteredSource
from app.ingestion.registration import SourceRegistry, PIPELINE_VERSION


class OriginalError(Exception):
    """Missing, corrupt or inconsistent original."""


def read_original(root, registered: RegisteredSource):
    expected = f"{registered.document_id}/{registered.content_hash}.bin"
    if registered.file_ref != expected:
        raise OriginalError("unexpected original reference")
    try:
        base = Path(root).resolve(strict=True)
        path = (base / expected).resolve(strict=True)
        if not path.is_relative_to(base) or not path.is_file():
            raise OriginalError("original outside storage")
        with path.open("rb") as stream:
            raw = stream.read(MAX_SOURCE_BYTES + 1)
        if not raw or len(raw)>MAX_SOURCE_BYTES or sha256(raw).hexdigest()!=registered.content_hash:
            raise OriginalError("original checksum or size mismatch")
        return raw
    except OriginalError:
        raise
    except OSError as exc:
        raise OriginalError("original unavailable") from exc


def pending_sources(settings, project, *, retry=False):
    """Operator-only snapshot. Lifecycle must revalidate before actual indexing."""
    registry = SourceRegistry(settings)
    with registry._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute("""SELECT d.project_id,d.document_id,d.source_type,
            d.source_instance,d.external_id,d.filename,d.acl_revision,
            v.version,v.content_hash,v.pipeline_version,v.file_ref,
            ARRAY(SELECT role_id FROM document_acl a WHERE a.document_id=d.document_id
                  ORDER BY role_id)
            FROM documents d JOIN document_versions v ON v.document_id=d.document_id
            AND v.version=d.pending_version
            WHERE d.project_id=%s AND d.lifecycle_status='ACTIVE'
              AND v.indexing_status=ANY(%s)
            ORDER BY d.document_id""",(project,["PENDING","FAILED"] if retry else ["PENDING"])).fetchall()
    for p,doc,kind,instance,external,filename,revision,version,digest,pipeline,ref,roles in rows:
        if not roles or not external or pipeline!=PIPELINE_VERSION:
            raise OriginalError("unsupported pending source metadata")
        registered = RegisteredSource(project_id=p,document_id=doc,source_type=kind,
            version=version,acl_revision=revision,allowed_roles=tuple(roles),
            file_ref=ref,content_hash=digest,pipeline_version=pipeline)
        raw = read_original(settings.originals_dir,registered)
        yield registered,Source(project_id=p,source_type=kind,source_instance=instance,
            external_id=external,filename=filename,allowed_roles=tuple(roles),content=raw)
