"""Read-only live semantic review preview; no publication or ACL modifications."""
from collections import Counter
from app.config import get_settings
from app.models import ModelClients
from app.graph_models import Fact, NodeRef
from app.ingestion.originals import pending_sources
from app.ingestion.contracts import normalize
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual, observe
from app.ingestion.chunking import chunk_document
from app.ingestion.extraction import FactExtractor, AcceptedCandidate
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES, registered_decisions
from app.ingestion.extraction_smoke import EXPECTED, signature
from app.ingestion.judge import FactJudge


def display(rows):
    for row in rows:
        print(row.result.verdict, signature(row.candidate.fact), "|", row.method, "|", row.result.reason)
    print("Verdicts:", dict(Counter(row.result.verdict for row in rows)))
    print("Review methods:", dict(Counter(row.method for row in rows)))
    return {signature(row.candidate.fact) for row in rows if row.result.verdict == "SUPPORTED"}


def main():
    settings = get_settings()
    sources = list(pending_sources(settings, "reporthub"))
    resolver = EntityResolver(REPORTHUB_ALIASES, registered_decisions(sources))
    models = ModelClients.from_settings(settings)
    extractor = FactExtractor(models.llm)
    judge = FactJudge(models.llm, models.vision.llm)
    found = set()
    for registered, source in sources:
        if source.filename not in ("architecture.png", "ADR-019.md"):
            continue
        found.add(source.filename)
        parsed = normalize(registered, parse_source(source))
        print("\n===", source.filename, "===")
        if source.filename == "architecture.png":
            block = next(b for b in parsed.blocks if b.kind == "visual")
            image = prepare_visual(source, parsed, block)
            observation = observe(image, models.vision)
            result = extractor.extract(observation.result.description, 0,
                uncertain_visual=bool(observation.result.uncertainties))
            resolved = resolver.resolve(registered.project_id, result.accepted)
            rows = judge.review_image(resolved.resolved, image, observation, 0)
            supported = display(rows)
            print("Supported expected architecture relations:", len(supported & EXPECTED), "/", len(EXPECTED))
            for missing in sorted(EXPECTED - supported, key=str):
                print("NOT SUPPORTED:", missing)
        else:
            for chunk in chunk_document(parsed).chunks:
                if "PostgreSQL" not in chunk.text:
                    continue
                result = extractor.extract(chunk.text, chunk.ordinal)
                resolved = resolver.resolve(registered.project_id, result.accepted)
                rows = judge.review_text(resolved.resolved, chunk.text, chunk.ordinal)
                display(rows)
                # Deliberately false relation with both entity names present.
                # Bypass extraction only here to isolate the judge's behavior.
                false_fact = Fact(kind="DEPENDS_ON", source_ordinal=chunk.ordinal,
                    subject=NodeRef(kind="Component", key="Report Service"),
                    target=NodeRef(kind="Component", key="PostgreSQL"),
                    interaction_type="publishes_to")
                false_candidate = AcceptedCandidate(false_fact,
                    "Report Service хранит CSV и метаданные задания в PostgreSQL", "negative_fixture")
                negative = resolver.resolve(registered.project_id, [false_candidate]).resolved[0]
                verdict = judge.text(negative, chunk.text, chunk.ordinal)
                print("NEGATIVE CONTROL:", verdict.result.verdict, "|", verdict.result.reason)
                if verdict.result.verdict == "SUPPORTED":
                    print("REVIEW FAILED: false relation accepted by judge")
    if found != {"architecture.png", "ADR-019.md"}:
        raise RuntimeError("Required pending sources not found")
    print("Judge preview completed (read-only; inspect verdicts before publication)")


if __name__ == "__main__":
    main()
