"""Read-only, real-model ingestion preview; no registry, graph or vector writes."""
from uuid import uuid4
from app.config import get_settings
from app.ingestion.batch import BatchBuilder
from app.ingestion.contracts import Source, RegisteredSource
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES
from app.models import ModelClients
from app.telemetry import ingestion_session, observed


@observed("ingestion","preview")
def preview():
    settings = get_settings()
    source = Source(project_id="reporthub", source_type="file",
        source_instance="telemetry-preview", external_id="preview",
        filename="preview.md", allowed_roles=("developer",),
        content=b"Report Service stores CSV in PostgreSQL.")
    registered = RegisteredSource(project_id=source.project_id, document_id=uuid4(),
        source_type=source.source_type, version=1, acl_revision=0,
        allowed_roles=source.allowed_roles, file_ref="preview-only",
        content_hash=source.content_hash, pipeline_version="ingestion-v1")
    builder = BatchBuilder(ModelClients.from_settings(settings),
                           EntityResolver(REPORTHUB_ALIASES, []), settings.embedding_dimension)
    batch = builder.build(registered, source)
    print("Read-only preview PASSED:", len(batch.graph.chunks), "chunks;",
          len(batch.graph.facts), "supported facts; no publication", flush=True)


def main():
    with ingestion_session("devknowledge-ingestion-preview"):
        preview()


if __name__ == "__main__":
    main()
