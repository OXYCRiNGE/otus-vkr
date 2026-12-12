# Initial corpus indexing (15.9)

The operator CLI now accepts --all --apply to process remaining PENDING/FAILED registered ReportHub sources sequentially. Already active sources are not reprocessed; Publisher refuses active versions. The CLI first loads the pending originals snapshot; if that fails, no writes occur. Per-document build or publication failures are counted, subsequent sources are attempted, and exit code 1 signals an incomplete run. Build failure can leave the source PENDING; staging failure can mark FAILED. Retry uses the same command. No automatic deletion of active versions. ADR-017 has a demo-specific acceptance gate: no publication without a supported EXPLAINS for its exact registered ID. The gate does not generate evidence. Corpus status prints aggregate protected-report counts, not content. No full corpus accuracy claim, no production lifecycle or automatic recovery worker.

From infra:

    python -m unittest discover -s ../tests -p test_corpus_indexing.py -v
    python -m unittest discover -s ../tests -p test_ingestion_batch.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.publish_demo --source ADR-017.pdf --apply
    docker compose -f compose.yaml exec backend python -m app.ingestion.verify_demo --require-adr
    docker compose -f compose.yaml exec backend python -m app.ingestion.publish_demo --all --apply
    docker compose -f compose.yaml exec backend python -m app.ingestion.corpus_status

Stop before bulk indexing if the restricted ADR ACL verification fails. Status checks READY and report presence for registered sources, not manifest completeness or independent storage readback; initial registered demo count should be 15. No new tests have been executed yet.

## Observed initial indexing results

4/4 corpus-indexing and 7/7 batch unit tests passed. ADR-017 published in 23.37 s (11 chunks, 12 evidence edges). Real-corpus post-JWT ACL verification passed for both roles and private explanation isolation. Remaining 13 sources: 76 chunks, 94 evidence edges, zero failures. Including prior architecture publication (4 chunks, 16 evidence edges), totals calculated from runs: 15 sources, 91 chunks and 122 evidence edges. Remaining 13 processing times sum to 152.74 s; plus ADR-017 = 176.11 s, excluding architecture. Final corpus_status output not yet supplied. No claim of complete semantic recall or full lifecycle implementation.
