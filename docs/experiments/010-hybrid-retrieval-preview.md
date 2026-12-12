# Hybrid retrieval preview (16.1)

Implements the retrieval substrate of ADR-009/010 without LangGraph or answer generation. Identity and project are trusted inputs; exact targets are typed and limited to eight. Component aliases use the approved project dictionary; Decision uses strict IDs; Document supports internal UUID or source_type:source_instance:external_id via an authorized registry query; Chunk uses canonical UUID. Missing/hidden identities return no accessible result. Graph lookup uses the existing provenance filters. Vector retrieval and bounded multi-seed BFS merge by chunk_id, record edge provenance with original direction and rank by the original question. The per-node graph relation filter is applied in Neo4j; traversal prioritizes semantic evidence over document fanout. Retain a shortest discovery path per node plus independent encountered evidence edges; not an exhaustive enumeration of alternate paths. Graph candidate cap applies to additional chunks. Before and after reranking, compare the current full authoritative scope to the initial snapshot; repository reads independently authorize their contents. No client-visible internal candidate/state serialization.

Limits: vector 10, depth 3, nodes 100, unique edges 300, additional graph chunks 20, rerank 5. Conservative provisional UTF-8 budgets (384 bytes per question/query, 512 per chunk, 2560 context text bytes) rather than measured tokenizer lengths. Deadline checks between calls, not hard cancellation of in-flight HTTP/database calls. No LLM planning or conditional loop yet. Real reranker recall and latency are not measured; smoke checks presence of graph rationale in candidates and reports whether selected, not full answer accuracy. Post-JWT test uses seeded synthetic identities, not token validation.

From infra:

    docker compose -f compose.yaml exec backend python -m app.ingestion.corpus_status
    python -m unittest discover -s ../tests -p test_hybrid_retrieval.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.smoke

All new tests pending. No changes to active versions or source ACL.
