"""Read-only preparation check of already registered pending sources."""
import argparse
from collections import Counter
from app.config import get_settings
from app.ingestion.originals import pending_sources
from app.ingestion.contracts import normalize
from app.ingestion.parsers import parse_source
from app.ingestion.visual import prepare_visual
from app.ingestion.chunking import chunk_document


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",default="reporthub")
    args=parser.parse_args()
    counts=Counter()
    for registered,source in pending_sources(get_settings(),args.project):
        parsed=normalize(registered,parse_source(source))
        plan=chunk_document(parsed)
        counts["sources"]+=1
        counts["text_chunks"]+=len(plan.chunks)
        for block in parsed.blocks:
            if block.kind=="visual":
                image=prepare_visual(source,parsed,block)
                assert image.block_id in plan.pending_visuals
                counts["visual_inputs"]+=1
    if not counts["sources"]:
        raise RuntimeError("No pending sources")
    print("Pending sources:",counts["sources"])
    print("Deterministic chunks:",counts["text_chunks"])
    print("Prepared visual inputs:",counts["visual_inputs"])
    print("Preparation PASSED (read-only; visual inference and publication pending)")


if __name__=="__main__":
    main()
