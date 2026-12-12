"""Operator-only, read-only preview of canonical entity resolution."""
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.contracts import normalize
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual, observe
from app.ingestion.chunking import chunk_document
from app.ingestion.extraction import FactExtractor
from app.ingestion.extraction_smoke import EXPECTED, signature
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES, registered_decisions


def main():
    settings = get_settings()
    sources = list(pending_sources(settings, "reporthub"))
    resolver = EntityResolver(REPORTHUB_ALIASES, registered_decisions(sources))
    models = ModelClients.from_settings(settings)
    extractor = FactExtractor(models.llm)
    found = set()
    for registered, source in sources:
        if source.filename not in ("architecture.png", "ADR-019.md"):
            continue
        found.add(source.filename)
        parsed = normalize(registered, parse_source(source))
        print("\n===", source.filename, "===")
        if source.filename == "architecture.png":
            block = next(b for b in parsed.blocks if b.kind == "visual")
            observation = observe(prepare_visual(source, parsed, block), models.vision)
            results = [extractor.extract(observation.result.description, 0,
                uncertain_visual=bool(observation.result.uncertainties))]
        else:
            results = [extractor.extract(c.text, c.ordinal) for c in chunk_document(parsed).chunks
                       if "PostgreSQL" in c.text]
        actual = set()
        for result in results:
            resolved = resolver.resolve(registered.project_id, result.accepted)
            for row in resolved.resolved:
                print(row.fact.model_dump_json(), "evidence:", row.original.evidence)
                actual.add(signature(row.fact))
            for row in resolved.unresolved:
                print("UNRESOLVED:", row.original.fact.model_dump_json(), row.reason)
            print("Resolved:", len(resolved.resolved), "| unresolved:", len(resolved.unresolved))
        if source.filename == "architecture.png":
            print("Canonical expected relations:", len(actual & EXPECTED), "/", len(EXPECTED))
            for missing in sorted(EXPECTED - actual, key=str):
                print("MISSING:", missing)
    if found != {"architecture.png", "ADR-019.md"}:
        raise RuntimeError("Required pending sources not found")
    print("Resolution preview completed (read-only; judge and publication pending)")


if __name__ == "__main__":
    main()
