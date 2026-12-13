# ADR-013 — Local Observability and Safe Telemetry

## Status
Accepted — implemented and merged into main on 2026-12-13. Local transport and initial operator acceptance confirmed; remaining verification is explicitly deferred.

## Context
DevKnowledge AI is a protected, local multimodal GraphRAG MVP. It already has a controlled LangGraph workflow, source-based ACL, three local vLLM instances (shared LLM/VLM, embedding, reranker) on one RTX 4070, and automated Compose bootstrap. Existing agent traces are in-memory node names, not distributed telemetry. OTUS requires OpenTelemetry tracing, Prometheus/Grafana metrics, a trace demonstration and a subsequent load report. The observability subsystem must not disclose protected evidence or consume GPU resources.

Related ADRs: 006 (provenance ACL), 009 (agent workflow), 010 (retrieval), 011 (IAM), 012 (model serving).

## Alternatives
| Option | Advantages | Trade-offs |
| --- | --- | --- |
| Docker logs and existing vLLM metrics only | Minimal overhead | No correlated agent traces; insufficient for assignment |
| Self-hosted Langfuse | LLM-specific traces and evaluation UI | Additional storage/services; content capture requires careful suppression |
| Direct OTel SDK to Jaeger, Prometheus scrape of app | Fewer containers | Separate exporters, less centralized filtering and routing |
| OTel SDK + Collector + Jaeger + Prometheus + Grafana | Vendor-neutral telemetry; existing vLLM metrics; local trace UI and dashboards | Extra CPU/RAM, configuration and retention management |

## Decision
Use the fourth option. Keep business logic and ACL behavior unchanged. All telemetry is local. Implement on feature/observability; merge only after acceptance. Add Compose services to the standalone demo so the normal one-command launch remains sufficient. Existing development Compose and remote inference configuration remain unchanged.

### Signal paths
- Backend OpenTelemetry Python SDK emits explicitly instrumented spans and aggregated metrics via OTLP to a local Collector.
- Collector forwards traces via OTLP to Jaeger, exports application metrics through a Prometheus-compatible scrape endpoint.
- Prometheus scrapes Collector and the three existing vLLM /metrics endpoints directly, with distinct service labels. Do not double-count metrics or assume pooling servers produce generation-specific metrics.
- Grafana queries Prometheus; Jaeger UI is used to inspect traces. No cloud exporters, LangSmith or external dashboards. No claim of distributed spans inside vLLM unless propagation and server instrumentation are actually validated: backend client spans represent observed model call latency.
- Initial demo uses one Collector, one Jaeger instance with bounded ephemeral trace retention, one Prometheus and one Grafana. No GPU reservation for these containers. Use separate observability network, backend/model scrape access only as needed; no database or identity-db network membership, no host-published OTLP or scrape endpoints. UI bindings loopback only (proposed Jaeger 16686, Prometheus 9090, Grafana 3001); preserve frontend 3000. Grafana credentials provisioned locally, no anonymous access. Jaeger/Prometheus UIs are operator-only by local machine boundary, not multi-tenant production security.
- Docker Desktop integration correction: a separate ordinary operator_ui bridge is required for loopback host port publication. This gives the UI containers potential outbound connectivity; strict air-gap depends on external egress controls or a disconnected host, not on this bridge. Collector and model networks remain internal. No change to local-only exporter policy.
- Pin compatible image and Python package versions at implementation, pre-stage artifacts for disconnected environments. Disable optional usage telemetry and external callbacks. Use bounded export queues, timeouts, memory limits and retention; telemetry outage must not relax ACL or prevent answering an otherwise authorized request. Initial targets: Prometheus retention 24 h and 512 MB storage limit, bounded in-memory traces, 100% trace sampling for synthetic demo only. Validate resource overhead before fixing production settings.

### Trace contract
One server root span per query, including authentication, project authorization, agent execution and response. Use manual spans at trusted code boundaries; verify context propagation through synchronous FastAPI endpoints and LangGraph execution. Do not instrument arbitrary payloads.
- HTTP request: route template, method, status code, duration.
- AuthN / AuthZ: operation, outcome (allowed/denied/error), duration; do not record issuer, subject, project membership or credentials.
- Agent: plan, initial, assess, select_evidence, verify, coverage, refine, followup, terminal outcome and bounded iteration count.
- Retrieval: vector_search, lookup_entity, graph_search, merge/rerank; operation duration, sanitized outcome. No query text, entity identifiers, candidate IDs, source names, graph paths or access-dependent document counts.
- Model clients: fixed role (llm/vlm/embedding/reranker), bounded operation name, duration and outcome. Token totals are obtained from vLLM metrics; do not collect prompts or completions.
- Ingestion: stage duration and outcome, aggregate processed/published/failed counts for operator metrics. No source-level attributes.
- Correlation uses random trace IDs, not business identifiers. Treat inbound tracing headers as untrusted at the public boundary; start a local trace, do not propagate baggage to model/data services.

### Metric contract
Names below are proposed logical names; freeze exported metric names/units after inspecting the actual Collector and vLLM endpoints.
| Metric | Instrument / dimensions | Purpose |
| --- | --- | --- |
| dk_http_requests | Counter; route, method, status class | RPS, error rate |
| dk_http_request_duration | Histogram, seconds; route | p50/p95/p99 latency |
| dk_query_outcomes | Counter; bounded outcome enum | answered/insufficient/denied/technical failure |
| dk_agent_node_duration | Histogram, seconds; node | Per-node latency |
| dk_agent_followups | Histogram; count | Iteration distribution |
| dk_retrieval_duration | Histogram, seconds; operation | Vector/graph/rerank time |
| dk_model_call_duration | Histogram, seconds; role, outcome | Client-side model latency |
| dk_access_checks | Counter; operation, outcome | Aggregate ACL decisions |
| dk_ingestion_duration / dk_ingestion_documents | Histogram/counter; stage/outcome | Indexing time and progress |
| vLLM generation/prompt tokens | Native counters where present | Token rates via Prometheus rate() |
| vLLM TTFT, request latency, queue | Native histograms/gauges where present | Model latency/saturation |
| vLLM KV-cache usage | Native gauge where present | KV-cache pressure |

RPS counts completed HTTP requests per second; load testing will additionally report offered load, successful query throughput and technical errors. Insufficient evidence is a valid domain response, not an HTTP failure. TTFT is a model-server measurement, not time-to-first-token shown in the current non-streaming UI. KV-cache utilization is not total GPU VRAM utilization; use nvidia-smi separately for physical GPU measurements. No synthetic metric values.

### Security and privacy
- Attribute allowlist at source and Collector defense-in-depth. Never export question/answer, document text, embedding vectors, source IDs/filenames, JWT, passwords, headers, cookies, SQL/Cypher text, full URLs, exception messages/stack traces or raw request bodies. Suppress auto-recorded exceptions; sanitized error codes only.
- Avoid unbounded metric labels (user, project, request or trace ID). No raw prompts/completions in model logs; review existing vLLM logging flags and all error paths.
- Metrics and traces are privileged operator data; not exposed to developer/employee UI, not used as a source of knowledge or audit-proof evidence. Production requires TLS, authenticated RBAC for telemetry UIs, secure storage and explicit retention policy. The demo is for synthetic ReportHub only.
- No automatic external fallback. Telemetry network and export configuration must support disconnected runtime after provisioning. Failed telemetry export must be bounded and non-blocking; preserve all current fail-closed checks on data access.

## Consequences
Benefits: observable agent decisions and latency breakdown, reproducible load measurements, local diagnostics for the defense, no LLM vendor-specific telemetry lock-in. Costs: additional CPU/RAM/disk, instrumentation overhead, operational complexity, possible lost traces during overload or restart. No changes to GraphRAG retrieval, model selection, authorization or API contracts. Logs are not a centralized audit system in this stage.

## Implementation stages and acceptance
1. 20.2: Compose, Collector config, Jaeger, Prometheus, Grafana provisioning; check image compatibility, network bindings and resource limits. All start without manual UI configuration.
2. 20.3: safe instrumentation and unit tests (successful, refused, invalid token, ACL failure, model failure, telemetry disabled/unavailable). Explicitly test attributes against synthetic secrets/PII canaries and verify exported data contains none.
3. 20.4: provision application/agent and inference dashboards; validate metric names and units against actual scrape output. Verify all scrape targets and generated token rates using real requests.
4. 20.5: run developer/employee question through UI, inspect both sanitized traces, confirm authorization isolation unchanged, verify exporter outage behavior and repeat demo launch. Record evidence and measured resource overhead; no claim of passed tests until operator confirms.
5. Load testing and full air-gap verification follow in stage 21. Update C4/Deployment/Data Flow/Sequence and ADD after implementation, clearly separating MVP and target production.

References:
- https://opentelemetry.io/docs/collector/configuration/
- https://www.jaegertracing.io/docs/2.23/architecture/
- https://docs.vllm.ai/en/latest/usage/metrics/ (verify actual v0.35.0 endpoint before dashboard finalization)

## MVP acceptance disposition (2026-12-13)

Implementation accepted for merge by the project owner. Local OTLP smoke, trace
inspection, dashboard provisioning, five scrape targets and application counter
export were observed; the authenticated load series completed 38/38 requests.
See [observability](../observability.md) and [load results](../load-test-results.md).
Collector-outage/recovery, ingestion-preview retry, UTF-8 corpus regression retry,
complete dashboard validation and disconnected runtime remain unverified. This is
acceptance of the architecture and implemented MVP, not certification of all tests.

## Итоговая ревизия MVP — 2026-12-13

**Итоговый runtime:** OTel Collector contrib 0.146.0 → Jaeger 2.23.0 для traces; Prometheus 3.17.0 scrape Collector :9464 и трёх vLLM; Grafana 13.4.0, пять provisioned dashboards. OTLP HTTP от Backend и операторского ingestion; фильтрация span/resource/metric attributes и событий. Не экспортируются промпты, исходный текст, ответы, JWT и source IDs через предусмотренные атрибуты; это allowlist, не универсальный PII sanitizer. Jaeger хранит до 1000 traces в памяти, Prometheus retention 24h/512MB, контейнерные memory ceilings. Порты оператора loopback; полноценный production access control ещё не реализован.

**Проверка:** [observability](../observability.md) фиксирует PASS OTLP→Jaeger и OTLP→Collector→Prometheus, наблюдение трейсов, пяти scrape targets и пяти дашбордов, появление application counter после запроса. [Load results](../load-test-results.md) — 38/38 валидных ответов. Тесты отключения Collector/recovery, ingestion preview, повторная проверка кириллицы в corpus regression, полный набор populated dashboard panels и disconnected runtime не закрыты. Измеренная стоимость телеметрии под нагрузкой не заявляется. Решение Accepted не означает прохождение всей программы приёмки.
