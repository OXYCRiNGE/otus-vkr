"""Read-only assembly smoke on two complete registered sources."""
from collections import Counter
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES, registered_decisions
from app.ingestion.batch import BatchBuilder
from app.ingestion.extraction_smoke import EXPECTED, signature


def main():
    settings = get_settings()
    sources = list(pending_sources(settings, "reporthub"))
    resolver = EntityResolver(REPORTHUB_ALIASES, registered_decisions(sources))
    builder = BatchBuilder(ModelClients.from_settings(settings), resolver, settings.embedding_dimension)
    found = set()
    for registered, source in sources:
        if source.filename not in ("architecture.png", "ADR-019.md"):
            continue
        found.add(source.filename)
        prepared = builder.build(registered, source)
        graph = prepared.graph
        print("\n===", source.filename, "===")
        print("Chunks:", len(graph.chunks), "Embeddings:", len(prepared.embeddings))
        print("Facts:", len(graph.facts), "Graph evidence:", len(graph.evidence()))
        print("Review verdicts:", dict(Counter(row["result"]["verdict"]
            for report in prepared.reports for row in report["review"])))
        print("Unresolved:", sum(len(r["resolution_unresolved"]) for r in prepared.reports))
        for chunk in graph.chunks:
            print("CHUNK", chunk.ordinal, chunk.locator, graph.chunk_ref(chunk.ordinal).key)
            if source.filename == "architecture.png":
                print(chunk.text)
        for fact in graph.facts:
            print("FACT", fact.source_ordinal, signature(fact))
        if source.filename == "architecture.png":
            actual = {signature(f) for f in graph.facts}
            print("Expected architecture relations:", len(actual & EXPECTED), "/", len(EXPECTED))
            for missing in sorted(EXPECTED - actual, key=str):
                print("MISSING:", missing)
    if found != {"architecture.png", "ADR-019.md"}:
        raise RuntimeError("Required pending sources not found")
    print("Batch assembly complete (read-only; no publication)")


if __name__ == "__main__":
    main()
