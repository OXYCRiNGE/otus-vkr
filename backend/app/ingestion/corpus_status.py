"""Operator-only read-only corpus inventory, no inference or source text output."""
from collections import Counter
from pathlib import Path
import json
from app.config import get_settings
from app.ingestion.registration import SourceRegistry


def main():
    settings = get_settings()
    with SourceRegistry(settings)._connection() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        rows = conn.execute("""SELECT d.filename,d.document_id,d.active_version,d.pending_version,
            a.indexing_status,p.indexing_status,d.lifecycle_status
            FROM documents d
            LEFT JOIN document_versions a ON a.document_id=d.document_id AND a.version=d.active_version
            LEFT JOIN document_versions p ON p.document_id=d.document_id AND p.version=d.pending_version
            WHERE d.project_id='reporthub' ORDER BY d.filename,d.document_id""").fetchall()
    counts = Counter()
    for name,doc,active,pending,astatus,pstatus,lifecycle in rows:
        if lifecycle != "ACTIVE":
            status = lifecycle
        elif pending is not None:
            status = pstatus
        else:
            status = astatus or "UNREGISTERED_VERSION"
        counts[status] += 1
        print(name,"|",status,"| active:",active,"pending:",pending)
        if active is not None and astatus == "READY":
            path = Path(settings.originals_dir)/str(doc)/f"index-v{active}.json"
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
                if (report["source"]["document_id"] != str(doc)
                    or report["source"]["version"] != active):
                    raise ValueError("Report mismatch")
                counts["chunks"] += len(report["chunks"])
                counts["facts"] += len(report["facts"])
                counts["unresolved"] += sum(len(r["resolution_unresolved"]) for r in report["reports"])
                counts["rejected"] += sum(len(r["extraction_rejected"]) for r in report["reports"])
                counts["uncertain_review"] += sum(
                    x["result"]["verdict"] == "UNCERTAIN"
                    for r in report["reports"] for x in r["review"])
                counts["unsupported_review"] += sum(
                    x["result"]["verdict"] == "UNSUPPORTED"
                    for r in report["reports"] for x in r["review"])
                counts["uncertain_visuals"] += sum(
                    bool(r.get("observation",{}).get("uncertainties"))
                    for r in report["reports"])
            except (OSError,ValueError,KeyError,TypeError):
                counts["report_errors"] += 1
                print("  REVIEW REPORT MISSING OR INVALID")
    print("Registered sources:",len(rows))
    print("SUMMARY:",dict(sorted(counts.items())))
    if not rows or counts["READY"] != len(rows) or counts["report_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
