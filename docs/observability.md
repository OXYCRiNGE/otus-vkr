# Observability infrastructure (stage 20.2)

Status: operator confirmed transport smoke PASSED on 2026-12-13 after the fix.
Stage 20.3a query instrumentation and ACL span-volume unit tests verified by operator;
stage 20.3b ingestion instrumentation authored, acceptance and dashboards pending. The existing model parameters, application
code, ACL and demo corpus are unchanged. Existing volumes are reused on the same Compose
project; stop conflicting external stacks first. No new GPU reservations.

From the repository root (PowerShell). Set UTF-8 output encoding before piping
Python test files (Windows PowerShell may otherwise corrupt Cyrillic literals):

    $OutputEncoding = [System.Text.UTF8Encoding]::new($false)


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
Grafana: http://localhost:3001 — admin credentials can be specified in the
optional local infra/.env (ignored by Git). Add these settings using your own
unique non-empty password (no surrounding whitespace; no application-imposed minimum length):

    GRAFANA_ADMIN_USER=admin
    GRAFANA_ADMIN_PASSWORD='your-unique-local-password'

Use --env-file infra/.env from the repo root:

    docker compose --env-file infra/.env -f infra/compose.demo.yaml up -d

Without an override secrets-init keeps the persisted password, or generates
a random one on a fresh volume. The configured password is written to the
dedicated local secret volume and Grafana consumes it through __FILE.
The init container environment is visible to local Docker admins; do not
share docker compose config output or the local .env.

For an existing Grafana database, initial admin settings do not rename users
or change passwords. Keep the existing login admin. To apply a new password
without deleting dashboards or users, run:

    docker compose --env-file infra/.env -f infra/compose.demo.yaml run --rm --no-deps secrets-init
    docker compose --env-file infra/.env -f infra/compose.demo.yaml exec -T grafana sh -c 'grafana cli --homepath /usr/share/grafana --config /etc/grafana/grafana.ini --configOverrides cfg:default.paths.data=/var/lib/grafana admin reset-admin-password --password-from-stdin < /secrets/grafana/value'

The reset targets the existing default admin account; it does not change the
login name. The secret is not passed as a CLI argument. Changing .env later
requires repeating the reset for an existing database. Retrieve the configured
initial/reset secret only locally if needed:

    docker compose -f infra/compose.demo.yaml exec -T grafana cat /secrets/grafana/value

Do not paste passwords into chat, screenshots or logs. The file may differ
from the actual account password if changed separately in the Grafana UI.
Prometheus and Jaeger data sources and the five dashboards are pre-provisioned.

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
    Get-Content -Raw -Encoding UTF8 tests/test_telemetry.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw -Encoding UTF8 tests/test_query_api.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw -Encoding UTF8 tests/test_evidence_agent.py | docker compose -f infra/compose.demo.yaml exec -T backend python -

Run both demo roles in the UI; check service devknowledge-backend in Jaeger,
actual span parentage and Prometheus metric names via {__name__=~"dk_.*"}.
No Docker execution by author. Test exporter outage and canaries before merge.

### Operator verification and trace-volume refinement (2026-12-13)

Operator supplied results for commit 4e295a7: telemetry 5/5, query API 21/21,
evidence agent 34/34 (60/60 total). Jaeger screenshot shows four traces, with
332 and 1007 spans in two longer traces (7.0 s and 26.9 s). Prometheus screenshot
shows 373 matching time series, four successful authentication checks and 1198
successful current_scope calls. This confirms real application telemetry; not a
load test or proof that every exported span arrived. High span volume motivates
retaining all current_scope/require_version counters and duration histograms but
omitting spans for successful hot-path checks. Failure events still create sanitized
spans (duration of the check is recorded in the histogram, not the failure span).
Authentication, final rechecks, agent nodes, retrieval and model spans stay visible.
No change to ACL enforcement or model inputs. Added a synthetic 1000-check
regression asserting all checks counted and no successful scope spans emitted.
Refinement not yet executed by author; rerun telemetry/API/agent tests and a fresh
query to compare trace sizes. Existing Jaeger history is not changed. Remaining:
all-target scrape check, exporter outage, ingestion telemetry, dashboards and final
integration acceptance.

## Stage 20.3b — ingestion telemetry

Operator verified 6/6 telemetry tests for 78ceb81, including the 1000-check
regression. A new live query's span count was not yet supplied.

Fresh bootstrap enables telemetry for its registration/publication CLI children;
completed bootstrap still skips registration and publication. Instrumentation
uses the original calls and existing publication gate, with fixed stage labels:
parse, normalize, register, chunk, visual_prepare, visual_observe, extract,
resolve, review, embed, publish, document and preview. Real CLI publication uses
service devknowledge-ingestion. Model HTTP spans remain nested where applicable.
No filename, source ID, text, facts, embeddings, ACL contents or exception messages
are exported. Aggregate counts mean publication attempts by outcome, committed
chunks, committed supported Fact objects (not graph evidence edge counts), and
failed attempts. CLI metrics are process-lifetime counters; successive CLI runs
can reset them, the Collector can expire them after 5 minutes, and short runs
between scrapes may not be fully counted. PostgreSQL remains the source of truth
for corpus inventory. Never treat these counters as lifetime corpus totals.

Update the Collector (stage attribute allowlist) and rebuild only backend:

    docker compose -f infra/compose.demo.yaml up -d --no-deps --force-recreate otel-collector
    docker compose -f infra/compose.demo.yaml up -d --build --no-deps backend
    Get-Content -Raw -Encoding UTF8 tests/test_ingestion_telemetry.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw -Encoding UTF8 tests/test_ingestion_batch.py | docker compose -f infra/compose.demo.yaml exec -T backend python -
    Get-Content -Raw -Encoding UTF8 tests/test_corpus_indexing.py | docker compose -f infra/compose.demo.yaml exec -T backend python -

Read-only preview with the real local model clients (no corpus or ACL writes):

    docker compose -f infra/compose.demo.yaml exec -T backend python /demo/run_app.py python -m app.ingestion.telemetry_preview

Select devknowledge-ingestion-preview in Jaeger; look for ingestion.preview and
its child stages. Query dk_ingestion_duration_seconds_count in Prometheus after
a scrape. Preview intentionally does not emit successful-publication counters.
Full publication/visual-stage integration is not proven by this text preview;
mocked tests cover publication success/failure and existing tests cover visual
batch assembly. Author did not run Docker. Do not reset the corpus merely to
create monitoring data. Dashboard design must distinguish preview from real jobs.

## Stage 20.4 — provisioned Grafana dashboards

Five version-controlled dashboards in folder DevKnowledge AI are loaded from JSON
by a file provider. Grafana keeps existing database and generated admin credentials.
No UI import, public dashboard sharing, new network or GPU dependency. Dashboard
queries use the provisioned Prometheus datasource UID dk-prometheus and Jaeger UI
link. Query telemetry selects exported_job=devknowledge-backend; ingestion and
preview are distinct. Rates use $__rate_interval; histogram quantiles are
estimates, and missing telemetry stays No data rather than invented values.

Dashboard UIDs: dk-api, dk-agent, dk-inference, dk-security, dk-ingestion.
Native vLLM metric names follow https://docs.vllm.ai/en/stable/usage/metrics/;
exact v0.35.0 names and histogram suffixes must be checked against local scrape.
Pooling services may not expose generation metrics. No DCGM or GPU utilization
exporter is installed; KV cache does not measure GPU memory occupancy. API
throughput is completed queries per second, not capacity certification.

    docker compose -f infra/compose.demo.yaml up -d --no-deps --force-recreate grafana

Open http://localhost:3001/dashboards and the DevKnowledge AI folder. Generate
queries under both roles, select last 30 minutes, check panels and units. Run
previous ingestion tests and read-only preview; no forced re-index. Ingestion CLI
series expire and reset; dashboards are diagnostics, not authoritative inventory.
Use Prometheus up to verify five targets; inspect metric names with
{__name__=~"vllm:.*|dk_.*"}. Dashboard provisioning and live PromQL validation remain
operator acceptance tasks; no successful runtime test claimed for stage 20.4.

## Stage 20.5 — operator acceptance, first pass

Operator screenshots show all five provisioned dashboards rendered, five of five
Prometheus targets up, native vLLM queue/token/cache series present and idle,
and an ingestion preview error series. API and agent panels showed No data in
the selected 30-minute window; fresh query activity must be checked before
accepting the live application dashboards. Tests: ingestion telemetry 5/5,
ingestion batch 7/7, corpus indexing 3/4. The failed corpus test has Cyrillic
literals and the actual exclusion logic is unchanged; Windows PowerShell pipe
encoding is a hypothesis, not a verified root cause. Retest with explicit UTF-8.
Read-only preview failed at Settings initialization because docker exec does not
inherit secret variables injected by run_app.py into PID 1. Corrected the preview
command to use the same existing launcher, without printing secrets or writing
to the corpus. Both retests remain pending. No application code changed.

After sending fresh questions, use Prometheus instant queries dk_http_requests_total
and dk_http_requests_total{job="dk-application",exported_job="devknowledge-backend"}
to distinguish missing export from a dashboard selector mismatch. A rate needs
multiple scrapes; idle generation rate zero is normal, and TTFT is undefined
without new generations in the rate window. Publication panels intentionally have
no data when only a read-only preview runs. Do not replace missing data with zero.

### Local credential validation

Project-level minimum length checks have been removed from Settings and demo
secret initialization. Existing non-empty secrets are preserved, including short
ones; new automatically generated secrets still use 24 random bytes (48 hex
characters). Placeholders and empty required secrets remain invalid. An empty
optional Grafana override still means keep/generate the persisted secret. Native
service password policies are unchanged. Do not use weak credentials outside the
isolated synthetic demo. This change does not rotate any existing account.

## MVP closure — 2026-12-13

Operator confirmed an application counter appeared after an HTTP request, and
subsequently reported general operation. Five dashboards rendered; OTLP smoke
passed; Jaeger traces and five Prometheus targets were observed. The later
[authenticated load tests](load-test-results.md) completed all 38 requests.
The project owner accepted merging the implementation and proceeding to final
documentation. Not verified: full live panel-by-panel validation, optimized trace
volume, corrected ingestion preview and corpus UTF-8 retests, collector outage
and recovery, and offline restart/runtime. Do not treat these as passed tests.
