"""Explicitly publish one initial registered ReportHub source."""
import argparse
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.registration import SourceRegistry
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES
from app.ingestion.batch import BatchBuilder
from app.ingestion.publication import Publisher, PublicationError


def decision_inventory(settings):
    # One row per eligible logical source, regardless of active/pending version.
    with SourceRegistry(settings)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute("""SELECT project_id,external_id,filename FROM documents
            WHERE project_id='reporthub' AND lifecycle_status='ACTIVE' AND source_type='file'
            AND (active_version IS NOT NULL OR pending_version IS NOT NULL)
            AND external_id ~ '^ADR-[0-9]+$'""").fetchall()
    return [(p,i) for p,i,n in rows if n in (i+".pdf",i+".md",i+".docx")]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source",required=True,help="Exact registered filename")
    parser.add_argument("--apply",action="store_true",required=True)
    args = parser.parse_args()
    settings = get_settings()
    sources = [(r,s) for r,s in pending_sources(settings,"reporthub",retry=True)
               if s.filename == args.source]
    if len(sources) != 1:
        raise PublicationError("Expected exactly one pending/failed source; no write performed")
    registered, source = sources[0]
    resolver = EntityResolver(REPORTHUB_ALIASES,decision_inventory(settings))
    builder = BatchBuilder(ModelClients.from_settings(settings),resolver,settings.embedding_dimension)
    prepared = builder.build(registered,source)
    print("Prepared:",source.filename,"chunks:",len(prepared.graph.chunks),
          "evidence:",len(prepared.graph.evidence()),flush=True)
    Publisher(settings).publish(registered,source,prepared)
    print("Published READY:",source.filename,"version:",registered.version)


if __name__ == "__main__":
    main()
