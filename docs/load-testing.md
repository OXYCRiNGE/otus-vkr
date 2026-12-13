# 21 — Local GraphRAG load testing

Status: five exploratory runs completed on 13 December 2026. See [measured results](load-test-results.md). Synthetic ReportHub demo only.
Do not run against external systems or production data. The load runner uses the
real authenticated HTTP API, no database access, no manufactured JWT, no new
Keycloak client or password grant, no weakening ACL or changing inference settings.
It uses the Python standard library, fixed localhost:8000, no proxy or redirect,
and does not persist access tokens, answer bodies or citation filenames.

## Procedure

Keep the entire demo stack (including monitoring) running and stop unrelated
GPU workloads. Use the same corpus, model parameters and question mix across levels.
Warm the model and caches with one normal UI query before measurements; wait for
it to finish. Record GPU/CPU/RAM and Docker memory limit, model settings and
commit SHA. Do not count warmup as a measured request.

The demo realm issues five-minute access tokens; acquire a fresh token for each
run. In the browser, log in as developer, open Developer Tools > Network,
submit a normal query and select POST /api/v1/query. In Request Headers copy
only the value after Bearer in Authorization. Paste into the hidden prompt of
the local Python script. Do not paste into chat, screenshots, command line,
environment files or reports. Use the same approach after logging in as employee.
The token's unverified expiry and preferred_username claims are used only for
local scheduling; actual auth remains server-side. A skipped request due to
expiry invalidates the complete planned workload. Re-run that level with a fresh
token and fewer requests if necessary. No automatic login or refresh.

From repository root, test the harness:

    python tests/load/test_runner.py

Run developer levels separately (fresh token each time):

    python tests/load/run.py --role developer --users 1 --requests 8 --output reports/load/dev-1.json
    python tests/load/run.py --role developer --users 2 --requests 8 --output reports/load/dev-2.json
    python tests/load/run.py --role developer --users 4 --requests 8 --output reports/load/dev-4.json
    python tests/load/run.py --role developer --users 8 --requests 8 --output reports/load/dev-8.json

Begin with one level. Stop escalation on repeated technical failures or significant
GPU/host saturation. Eight total requests is a short exploratory sample, not a
stable production percentile. For repeat runs choose new output filenames. Use
more requests only if token lifetime and latency permit; compare like workloads.
Optional 16 users only after successful 8-user run. Run employee separately:

    python tests/load/run.py --role employee --users 2 --requests 6 --output reports/load/employee-2.json

Developer workload rotates T-01, T-03, T-05; employee rotates T-01-B, T-04,
T-02, T-07, T-08, T-10 from existing fixtures. Same user token across virtual
clients means concurrent requests from one authenticated identity, not distinct
accounts. Employee test checks known restricted source and literal fact fixtures
in HTTP responses; this is a narrow leakage smoke check, not exhaustive semantic
security or model-context proof. An ACL violation stops new work when detected;
in-flight requests may finish. Successful insufficient_evidence is valid protocol
response, not evidence of quality. Do not equate successful HTTP requests with
semantic accuracy. Prior evaluation remains separate.

## Measurements

Closed-loop fixed request counts and concurrency, not open-loop arrival rate.
Wall time includes worker execution, excludes login and warmup. Attempt RPS =
completed client attempts / wall time (including failed attempts/timeouts).
HTTP response RPS counts actual HTTP responses; successful RPS counts valid
answered/insufficient_evidence responses without detected fixture leaks.
Error rate includes non-200 responses, transport failures, timeouts, invalid
response contracts and detected security violations. Skips are reported separately.
Latency includes network and response receipt; report all attempts and successful
requests separately. Nearest-rank p50/p95/p99: with 8 requests p95 and p99 are
the maximum, not stable tail estimates. Timeouts are observed client latency;
server tasks may continue. No SLA claims without a larger sample and target.
No results or numbers are fabricated.

Observe Grafana API Performance, Agent & GraphRAG and vLLM Inference during each
run. Record queue pressure, TTFT, tokens/sec and latency. GPU memory snapshot:

    nvidia-smi
    docker stats --no-stream

Keep unrelated requests out of the benchmark window. Save aggregate reports
and screenshots for the final report, never tokens or source content.
Compare concurrency levels and identify saturation. If there are errors, preserve
the reports, diagnose before escalating. Existing observability branch is kept
until final acceptance; outstanding ingestion/collector-outage checks remain
explicitly pending until verified. Full air-gap check is a separate step.
