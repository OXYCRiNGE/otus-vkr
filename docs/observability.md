# Observability infrastructure (stage 20.2)

Status: operator confirmed transport smoke PASSED on 2026-12-13 after the fix.
Stage 20.3a query instrumentation authored; runtime acceptance and dashboards pending. The existing model parameters, application
code, ACL and demo corpus are unchanged. Existing volumes are reused on the same Compose
project; stop conflicting external stacks first. No new GPU reservations.

From the repository root (PowerShell):

    git fetch origin
    git switch feature/observability
    git pull --ff-only origin feature/observability
    docker compose -f infra/compose.demo.yaml config --quiet
    docker compose -f infra/compose.demo.yaml up -d

Services: otel-collector 0.146.0, Jaeger 2.23.0, Prometheus 3.17.0, Grafana 13.4.0.
Tags pinned, not digests. Images must be pre-staged for a disconnected installation.
First run can pull images. Do not run down -v.

## First operator run (2026-12-13)

Operator logs confirmed all existing application/model services remained healthy,
bootstrap exited 0, Jaeger and Prometheus started and Grafana registered both data
sources. Collector rejected retry configuration (max elapsed shorter than default
max interval), UI ports were not published, and the whole-directory Grafana mount
hid built-in provisioning directories. Fix: explicit retry intervals, separate
operator_ui bridge, and file-level datasource mount. Retest confirmed the OTLP transport smoke passed; browser and all-target checks remain pending.

## Local checks

    docker compose -f infra/compose.demo.yaml ps -a
    docker compose -f infra/compose.demo.yaml logs --tail=80 otel-collector jaeger prometheus grafana

Prometheus: http://localhost:9090/targets — five targets (self, Collector exporter,
three vLLM servers). After a scrape, expect up=1 for all five; the application
exporter can be empty until instrumentation starts. In Prometheus run
up{job="vllm"} and inspect actual exposed names (no assumption that pooling
models emit generation metrics).

Jaeger: http://localhost:16686 — after a query, select devknowledge-backend.
Grafana: http://localhost:3001 — admin password is generated and retained in
a dedicated local volume; retrieve only in the operator's terminal:

    docker compose -f infra/compose.demo.yaml exec -T grafana cat /secrets/grafana/value

Do not paste the password into chat, screenshots or logs. On first boot Grafana
initializes admin with this secret; subsequent boots preserve Grafana's database.
Prometheus and Jaeger data sources are pre-provisioned. Test using Grafana Explore
or Data sources; dashboards arrive at stage 20.4.

## Synthetic OTLP transport smoke check

After the stack is ready, run the one-off service, which joins observability only,
without app credentials or a host OTLP port:

    docker compose -f infra/compose.demo.yaml --profile diagnostics run --rm --no-deps telemetry-smoke

This command sends one synthetic span
and gauge via OTLP HTTP, polls Jaeger and Prometheus, and fails on timeout. No
user input, actual source data or fake performance numbers. Synthetic metric is
named dk_observability_smoke and is not a query latency measure.

## Network and retention

Collector and scrape endpoints not published on host. Prometheus joins the existing
inference network to scrape vLLM (therefore it can also reach inference HTTP APIs;
trusted operator component). No monitoring service joins data or identity_db.
UI host bindings are loopback. The observability network is internal; operator_ui
is a separate ordinary bridge to support Docker Desktop port publishing. The UI
containers can have outbound network connectivity on this bridge, so network-level
air-gap requires external egress controls or a disconnected host. No remote
exporters or optional Grafana usage reporting are configured.
Jaeger and Prometheus have no application-user authentication: strictly local
operator-only synthetic demo. Grafana requires login. No remote exporters,
no log pipeline. Jaeger retains at most 1000 traces in memory; restart loses traces.
Prometheus has 24-hour/512 MB retention targets (WAL/head can exceed size target).
Grafana and Prometheus data volumes persist. Four memory limits total 1408 MiB;
these are ceilings, not measured consumption. Resource and network verification pending.

Collector drops span events and filters attribute keys; this is defense in depth
only, not a content scrubber for arbitrary span names, links or attribute values.
Do not connect generic auto-instrumentation or untrusted senders. Stage 20.3 must
enforce fixed span/metric names and safe bounded values at producer, test canaries,
disable exception recording, and review model logging before real telemetry is sent.
The smoke test does not certify the security of the final telemetry subsystem.

References:
- https://opentelemetry.io/docs/collector/configuration/
- https://www.jaegertracing.io/docs/2.23/getting-started/
- https://prometheus.io/docs/prometheus/latest/storage/
- https://grafana.com/docs/grafana/latest/administration/provisioning/

## Stage 20.3a — query telemetry

Operator supplied PASS: OTLP -> Jaeger, PASS: OTLP -> Collector -> Prometheus,
Observability transport smoke PASSED. This confirms transport, not every scrape
or browser check. The SDK is enabled in demo backend only. Manual spans cover
POST /api/v1/query, authentication, scope, final rechecks, LangGraph nodes,
retrieval, vector search, graph neighbors, and model HTTP calls including rerank.
No raw inputs, outputs, credentials, exception events or dynamic identifiers.
No remote exporters. The request root ignores incoming trace headers; the
in-memory test checks context propagation into a synchronous LangGraph node.
Model-call spans measure HTTP transport, not all semantic validation.
Other routes and ingestion remain uninstrumented; no claim of verified
security or air-gap yet. Telemetry is not a readiness dependency.

    docker compose -f infra/compose.demo.yaml up -d --build --no-deps backend
    Get-Content -Raw tests/test_telemetry.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw tests/test_query_api.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw tests/test_evidence_agent.py | docker compose -f infra/compose.demo.yaml exec -T backend python -

Run both demo roles in the UI; check service devknowledge-backend in Jaeger,
actual span parentage and Prometheus metric names via {__name__=~"dk_.*"}.
No Docker execution by author. Test exporter outage and canaries before merge.
