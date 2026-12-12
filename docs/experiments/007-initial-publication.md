# Initial publication (15.8.2)

Operator-only initial version publication. Build outside the lock; lock and revalidate the pending document and version row in PostgreSQL, purge only that pending version's previous staging, stage and verify Neo4j and Qdrant, write the protected report on the originals volume, revalidate and atomically set READY and the active pointer. A savepoint rolls back PostgreSQL state on error; FAILED staging stays invisible, can be retried. Commit outcome uncertainty must be checked in PostgreSQL before retry; no unconditional cleanup after commit. All future lifecycle writers must use the same row-lock protocol. No ACL update/delete/reindex of an active document is implemented here. INDEXING is not separately committed; a crash rolls back the transaction, leaving the prior pending/failed status. No background worker. Report is operator-only filesystem data, not a user-facing source or report API. No schema migration needed. Build errors before staging leave PENDING or FAILED unchanged.

From infra:

    python -m unittest discover -s ../tests -p test_publication.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.publish_demo --source architecture.png --apply

This last command actually publishes the synthetic architecture source with its registered ACL. Run only after the unit tests pass. It does not publish other sources. A second invocation refuses if already active. New unit and live tests pending. Existing ACL tests should be repeated after publication. Qdrant readback checks cosine-normalized vectors with tolerance; Neo4j readback checks exact chunk and relation identities/metadata. No full distributed atomicity or production durability guarantee.
