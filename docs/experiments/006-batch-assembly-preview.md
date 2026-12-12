# Batch assembly preview

Step 15.8.1 prepares a full pending source version without writing to databases. Deterministic text chunks retain original content. Extraction, resolution and semantic review are applied per source chunk. Only SUPPORTED facts enter the graph batch. Visual chunks are generated from individual reviewed propositions, not the raw unverified VLM description. Identity evidence is derived by VersionGraph for relation endpoints. Visual facts are remapped from a temporary ordinal to their actual generated chunk ordinal; operator reports retain the original observation and mapping. All embeddings must have the expected dimension and count. Unknown/unverified visual-only sources with no indexable chunks fail the build and remain unpublished.

Reports are currently in memory only, not a durable or user-accessible report. If a build fails, no report persistence is guaranteed. Next step must persist protected provenance before publication, check version/ACL state, purge stale staging on retry, verify both stores, and atomically switch the authoritative pointer. Model-derived visual chunk order is deterministic for a fixed supported fact set, not necessarily across repeated inference. This is initial indexing only, not full update/delete/ACL lifecycle. The ADR explanation path needs corpus evaluation, including ADR-017 PDF; no claim of retrieval readiness.

From infra:

    $env:PYTHONPATH = (Resolve-Path ../backend).Path
    python -m unittest discover -s ../tests -p test_ingestion_batch.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.batch_smoke

New tests and full-source smoke pending.

## Observed results

5/5 unit tests passed. ADR-019: 8 chunks and embeddings, 3 facts, 11 evidence edges. Architecture: 4 chunks and embeddings, 4 facts, 16 evidence edges, all 4 expected relations. No unresolved candidates. ADR-019 has no EXPLAINS link; ADR explanation association is still to be evaluated and fixed before GraphRAG acceptance.
