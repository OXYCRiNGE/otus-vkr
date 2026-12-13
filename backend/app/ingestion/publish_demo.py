"""Explicitly publish one initial registered ReportHub source."""
from app.telemetry import observed, ingestion_step, ingestion_session, record_ingestion_result
import argparse
from collections import Counter
from time import perf_counter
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


@observed("ingestion","document")
def publish_one(registered, source, builder, publisher):
    prepared = builder.build(registered, source)
    # Existing acceptance gate, before any publication.
    if source.external_id == "ADR-017" and not any(
        f.kind == "EXPLAINS" and f.target.key == "ADR-017"
        for f in prepared.graph.facts
    ):
        raise PublicationError("Required demo explanation absent")
    ingestion_step("publish", publisher.publish, registered, source, prepared)
    return prepared


def publish_sources(sources, builder, publisher):
    """Sequential initial indexing; continue after per-document failures."""
    counts = Counter()
    for registered, source in sources:
        started = perf_counter()
        print("INDEXING:", source.filename, flush=True)
        try:
            prepared = publish_one(registered, source, builder, publisher)
        except Exception as exc:
            # Do not leak source text, database errors or model response content.
            counts["failed"] += 1
            record_ingestion_result("failed")
            print("FAILED:", source.filename, type(exc).__name__, flush=True)
            continue
        counts["published"] += 1
        record_ingestion_result("published", chunks=len(prepared.graph.chunks),
                                facts=len(prepared.graph.facts))
        counts["chunks"] += len(prepared.graph.chunks)
        counts["evidence"] += len(prepared.graph.evidence())
        print("Published READY:", source.filename, "version:", registered.version,
              "chunks:", len(prepared.graph.chunks), "evidence:", len(prepared.graph.evidence()),
              "seconds:", round(perf_counter()-started,2), flush=True)
    return counts


def main():
    with ingestion_session():
        _main()


def _main():
    parser = argparse.ArgumentParser()
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--source",help="Exact registered filename")
    selection.add_argument("--all",action="store_true",help="All remaining pending/failed demo sources")
    parser.add_argument("--apply",action="store_true",required=True)
    args = parser.parse_args()
    settings = get_settings()
    sources = list(pending_sources(settings,"reporthub",retry=True))
    if args.source:
        sources = [(r,s) for r,s in sources if s.filename == args.source]
        if len(sources) != 1:
            raise PublicationError("Expected exactly one pending/failed source; no write performed")
    if not sources:
        print("No pending/failed sources; no write performed")
        return
    # Critical restricted reasoning source first, then stable filename order.
    sources.sort(key=lambda row: (row[1].external_id != "ADR-017", row[1].filename,
                                  str(row[0].document_id)))
    resolver = EntityResolver(REPORTHUB_ALIASES,decision_inventory(settings))
    builder = BatchBuilder(ModelClients.from_settings(settings),resolver,settings.embedding_dimension)
    counts = publish_sources(sources,builder,Publisher(settings))
    print("SUMMARY:", "published",counts["published"],"failed",counts["failed"],
          "chunks",counts["chunks"],"evidence",counts["evidence"])
    if counts["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
