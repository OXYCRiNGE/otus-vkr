"""Operator-only local corpus dry-run and initial registration."""
from app.telemetry import ingestion_step, ingestion_session
import argparse
from collections import Counter
from pathlib import Path
from app.ingestion.manifest import load_demo
from app.ingestion.parsers import parse_source
from app.ingestion.contracts import normalize


def main():
    with ingestion_session():
        _main()


def _main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--register",action="store_true",
                        help="Create pending documents; does not index or publish")
    args = parser.parse_args()
    parsed = [(s,ingestion_step("parse", parse_source, s)) for s in load_demo(args.root)]
    counts = Counter(b.kind for _,blocks in parsed for b in blocks)
    print("Logical sources:",len(parsed))
    print("Blocks:",dict(sorted(counts.items())))
    if args.register:
        from app.config import get_settings
        from app.ingestion.registration import SourceRegistry
        registry = SourceRegistry(get_settings())
        for source,blocks in parsed:
            registered = ingestion_step("register", registry.register, source)
            ingestion_step("normalize", normalize, registered, blocks)
        print("Registration PASSED (no new active versions)")
    else:
        print("Corpus parsing PASSED (dry-run; no database writes)")


if __name__=="__main__":
    main()
