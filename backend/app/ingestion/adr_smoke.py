"""Read-only check of ADR reasoning chunks before publishing restricted source."""
from app.config import get_settings
from app.models import ModelClients
from app.ingestion.originals import pending_sources
from app.ingestion.publish_demo import decision_inventory
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES
from app.ingestion.batch import BatchBuilder


def main():
    settings = get_settings()
    resolver = EntityResolver(REPORTHUB_ALIASES, decision_inventory(settings))
    builder = BatchBuilder(ModelClients.from_settings(settings),resolver,settings.embedding_dimension)
    found = set()
    for registered,source in pending_sources(settings,"reporthub",retry=True):
        if source.filename not in ("ADR-017.pdf","ADR-019.md"):
            continue
        found.add(source.filename)
        prepared = builder.build(registered,source)
        print("\n===",source.filename,"===")
        print("Chunks:",len(prepared.graph.chunks),"Facts:",len(prepared.graph.facts))
        explanations = [f for f in prepared.graph.facts if f.kind=="EXPLAINS"
                        and f.target.key==source.external_id]
        for fact in explanations:
            chunk = next(c for c in prepared.graph.chunks if c.ordinal==fact.source_ordinal)
            # Synthetic operator fixture only. No real customer contents.
            print("EXPLAINS",chunk.locator,chunk.text)
        print("EXPLAINS count:",len(explanations))
        for report in prepared.reports:
            for row in report["review"]:
                if row["origin"]=="adr_document_context":
                    print("ADR review:",report["locator"],row["result"]["verdict"],row["result"]["reason"])
        if not explanations:
            print("REVIEW REQUIRED: no supported reasoning chunks")
    if found != {"ADR-017.pdf","ADR-019.md"}:
        raise RuntimeError("Expected pending ADR sources missing")
    print("ADR context preview complete (read-only)")


if __name__=="__main__":
    main()
