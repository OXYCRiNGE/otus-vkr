"""Read-only extraction preview on registered ReportHub sources."""
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.contracts import normalize
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual, observe
from app.ingestion.chunking import chunk_document
from app.ingestion.extraction import FactExtractor

EXPECTED = {
    ("DEPENDS_ON", "API Gateway", "Report Service", "calls"),
    ("DEPENDS_ON", "Report Service", "RabbitMQ", "publishes_to"),
    ("DEPENDS_ON", "Report Service", "PostgreSQL", "writes_to"),
    ("HAS_DECISION", "Report Service", "ADR-017", None),
}


def signature(f):
    return (f.kind, f.subject.key if f.subject else None, f.target.key, f.interaction_type)


def display(result):
    for item in result.accepted:
        print(item.fact.model_dump_json(), "origin:", item.origin, "evidence:", item.evidence)
    print("Accepted candidates:", len(result.accepted), "| rejected:", result.rejected)
    for row in result.diagnostics:
        print("REJECTED:", row.candidate.model_dump_json(), "| reason:", row.reason)


def main():
    settings = get_settings()
    clients = ModelClients.from_settings(settings)
    extractor = FactExtractor(clients.llm)
    found = set()
    for registered, source in pending_sources(settings, "reporthub"):
        if source.filename not in ("architecture.png", "ADR-019.md"):
            continue
        found.add(source.filename)
        parsed = normalize(registered, parse_source(source))
        print("\n===", source.filename, "===")
        if source.filename == "architecture.png":
            block = next(b for b in parsed.blocks if b.kind == "visual")
            observation = observe(prepare_visual(source, parsed, block), clients.vision)
            print("Unverified VLM observation:", observation.result.model_dump_json())
            # Preview only: ordinal 0 is not a published chunk identifier.
            result = extractor.extract(observation.result.description, 0,
                uncertain_visual=bool(observation.result.uncertainties))
            display(result)
            actual = {signature(x.fact) for x in result.accepted}
            print("Expected architecture relations:", len(actual & EXPECTED), "/", len(EXPECTED))
            for missing in sorted(EXPECTED - actual, key=str):
                print("MISSING:", missing)
            for extra in sorted(actual - EXPECTED, key=str):
                if extra[0] in ("DEPENDS_ON", "HAS_DECISION"):
                    print("REVIEW EXTRA:", extra)
        else:
            plan = chunk_document(parsed)
            # A bounded sample, not the complete document/corpus benchmark.
            selected = [c for c in plan.chunks if "PostgreSQL" in c.text]
            if not selected:
                raise RuntimeError("Expected ADR text fragment missing")
            for chunk in selected:
                print("Chunk:", chunk.ordinal, chunk.location)
                print("Source text:", chunk.text)
                display(extractor.extract(chunk.text, chunk.ordinal))
    if found != {"architecture.png", "ADR-019.md"}:
        raise RuntimeError("Required pending sources not found")
    print("Extraction preview completed (read-only; semantic review required)")


if __name__ == "__main__":
    main()
