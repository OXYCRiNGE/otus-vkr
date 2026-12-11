# Qdrant storage (14.4–14.5)

Qdrant v1.13.4 REST API using existing httpx. One unnamed dense cosine vector per chunk; point UUID equals the versioned chunk UUID from VersionGraph. Payload: chunk_id, project_id, document_id, version, allowed_roles, acl_revision. Text and source locator stay in Neo4j. Six payload indexes: keyword or integer. No vector or raw payload returned to the LLM.

QDRANT_COLLECTION=knowledge_chunks_v1 and EMBEDDING_DIMENSION=768 are provisional defaults; choose the actual embedding model before ingestion. A change of model (even with identical dimension) requires a new collection and reindexing. Initializer checks dimensions, distance and index types without replacing a collection. Run explicitly before ingestion.

Privileged stage_version validates the entire batch before writes, writes with wait=true in batches of 64, and supports identical immutable retries. Partial writes must remain unpublished; lifecycle service must serialize, authorize and verify pending/retired versions and completeness across both stores. No user-facing write API.

Search uses fresh AuthorizationService scope, filters project, role intersection and exact (document_id, version, acl_revision) tuples BEFORE vector scoring. Responses are independently checked against that scope and scope is fetched again before returning. Empty scope returns no hits, invalid or changed scope fails closed. MVP limit 2000 authorized versions per query; exceeding it fails closed. No raw vector returned. GraphRepository.get_chunk reauthorizes before reading text. Final context reauthorization and lifecycle orchestration remain pending.

## Local checks

From project root: git pull origin main, cd infra.

```powershell
docker compose up -d --build --no-deps backend
docker compose exec backend python -m app.repositories.vector
Get-Content -Raw ../tests/test_vector_repository.py | docker compose exec -T backend python -
Get-Content -Raw ../tests/vector_repository_smoke.py | docker compose exec -T backend python -
```

Smoke test uses actual Qdrant with a uniquely named temporary collection (3D synthetic vectors) and synthetic scopes. It removes only the temporary collection. No embedding model, volume reset, password change or SQL migration needed. Checks exact pairs, projects, roles, stale ACL, unpublished versions, repeat upsert, initialization and deletion. Unit and live tests authored; execution pending. Actual PostgreSQL integration and end-to-end retrieval are separate increments.
