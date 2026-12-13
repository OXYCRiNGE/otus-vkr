# Optional corporate inference endpoint

Local vLLM remains the default. Each role has independent BASE_URL, MODEL and API_KEY variables in infra/.env (ignored by Git). No automatic remote fallback. Explicit ALLOW_REMOTE_INFERENCE=true is required for non-local hostnames. Remote keys require HTTPS; TLS verification remains enabled, redirects and environment proxies disabled. Use only an approved corporate inference service within the data security perimeter. Do not send private corporate data to unapproved SaaS.

Example: change only LLM in existing infra/.env, preserve database secrets and other model settings:

    ALLOW_REMOTE_INFERENCE=true
    LLM_BASE_URL=https://inference.example.invalid/v1
    LLM_MODEL=your-served-model-id
    LLM_API_KEY=your-local-secret
    LLM_VLLM_EXTENSIONS=false

BASE_URL accepts server origin or /v1 suffix; no arbitrary gateway path prefix. For corporate vLLM keep extensions true if supported. The server must accept OpenAI-style chat completions and response_format json_schema, max_tokens and temperature. VLM must additionally accept image_url data URLs. Embeddings must accept /v1/embeddings and return indexed float vectors; EMBEDDING_SEND_DIMENSIONS=false omits optional dimensions, EMBEDDING_QUERY_STYLE=plain disables Qwen-specific query prefix. Reranker must implement /rerank or /v1/rerank with results/index/relevance_score; RERANKER_SEND_INSTRUCTION=false omits vLLM instruction. Not all OpenAI-compatible APIs support all these contracts.

Changing embedding model, revision or encoding recipe requires rebuilding the vector index in a new collection and switching only after verified publication; same dimensionality does not imply compatibility. Do not change embedding config for an existing corpus unless the embedding space is identical. LLM/reranker changes do not require re-embedding; VLM/LLM changes in ingestion affect future extraction quality.

Backend must reach corporate service from Docker (DNS, VPN, TLS trust). No real corporate endpoint or credentials supplied; remote integration untested. Existing local smoke failures remain separate. Use synthetic fixtures for validation.

    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --diagnostic

For fully remote setup the existing external inference network must still exist; local model containers need not run for roles moved remotely.
