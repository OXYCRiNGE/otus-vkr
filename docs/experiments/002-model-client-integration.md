# Model client integration

Create the shared network once, if absent:

    docker network create --driver bridge --internal devknowledge_inference

Copy model settings from infra/.env.example into the existing local .env without changing secrets. Start model services sequentially (llm, embedding, reranker), waiting for each to be ready. Both Compose projects reference the same external network. The model default network and localhost ports remain available for the lab; this is not full egress isolation.

From infra:

    docker compose -f compose.yaml config --quiet
    docker compose -f compose.models.yaml config --quiet
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.models.smoke

The smoke uses the pending architecture.png fixture in ReportHub and is read-only. Run before publishing that fixture. It checks output contracts and provenance, not semantic correctness. No public inference endpoint is added to FastAPI.

Unit tests (from repository root, with backend requirements installed):

    python -m unittest discover -s tests -p test_model_clients.py

Set PYTHONPATH to backend before running (PowerShell: $env:PYTHONPATH = (Resolve-Path backend).Path).

Synchronous clients use explicit timeouts, no redirects or proxies, no payload logging, and no automatic retries. Model endpoints are trusted deployment configuration, not user input. Token-budget management, concurrency, observability and publication are subsequent tasks. Live backend smoke and unit tests are pending execution.
