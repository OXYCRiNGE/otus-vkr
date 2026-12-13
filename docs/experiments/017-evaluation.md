# 18 — Evaluation of Vector RAG versus GraphRAG

## Protocol

Synthetic ReportHub only; operator CLI, never an HTTP endpoint. Existing gold questions in tests/evaluation/test_cases.json are unchanged, with T-01-B added to mirror T-01 under employee. T-09 remains optional and excluded from primary aggregates even when run. A is developer, B is employee. Preflight checks unique active identities and the restricted ADR fixture. No JWT is manufactured; this is a trusted post-authentication evaluation, not a test of OIDC.

Both modes execute the same EvidenceAgent and QueryService with the same checkpoints, generation stages, source verification, coverage gate, authorization and limits. Vector mode disables exact entity lookup, graph expansion and graph enrichment throughout, including follow-ups; uses the same reranking instruction and vector top-k=10. Graph mode uses production hybrid retrieval, bounded traversal and contextual reranking. Both use top-5 / 2560-byte original evidence budget, at most two followups, cooperative 120 s deadline. Neo4j still serves authorized chunk text in vector mode; no semantic traversal is used. The vector refinement schema excludes graph tools. Initial planner is identical, but independent generations can differ; the comparison measures full agent configurations, not an isolated reranker intervention.

Run sequentially, alternate mode order by case/trial; recommend three repeats when time permits. Do not change model settings, corpus or permissions during a run. Output contains synthetic answers and source filenames; never run this utility against real confidential data or distribute output from such a run. No external traces, model judge or new inference endpoint.

## Metrics

- Fact recall: fraction of expected facts matched by transparent lexical patterns; not semantic correctness.
- Source recall: expected filenames cited / expected filenames.
- Retrieval recall: expected filenames present in final context / expected filenames; source-level, not passage-level.
- Status accuracy and abstention accuracy: expected answered/insufficient outcome and expected refusal cases respectively. Technical failure is not a valid refusal.
- ACL checks: current scope and final context/path permission checks; forbidden fixture checks. Pass/fail/unknown reported separately. Stops on access violation. Prior retrieval and model-consumption checks remain in force.
- Latency: wall time of QueryService including agent and citation resolution, excluding post-run evaluation metadata reads on successful runs. Includes failed attempt duration in summaries; not browser/network latency.
- Manual semantic review: assess material claims against source passages, completeness, unsupported assertions and contradictions. The automated script deliberately leaves semantic correctness pending. Required architecture.png citation may be absent even when text independently supports the facts; report as source recall failure separately.
- Graph path presence is a diagnostic only, not exact proof of the expected rationale path. Existing smoke test verifies exact EXPLAINS provenance.

Report per-mode macro averages for applicable cases, including failures as zero where applicable; optional cases excluded. Preserve per-case results and distinguish lexical matches from human-reviewed correctness. Small synthetic sample is not a production benchmark.

## Run (PowerShell, from infra)

```powershell
$env:PYTHONPATH = (Resolve-Path ../backend).Path
python -m unittest discover -s ../tests -p "test_evidence_agent.py" -v
python -m unittest discover -s ../tests -p "test_evaluation.py" -v
python -m unittest discover -s ../tests -p "test_query_api.py" -v
docker compose -f compose.yaml up -d --build --no-deps backend
docker compose -f compose.yaml cp ../tests/evaluation/test_cases.json backend:/tmp/eval-cases.json
docker compose -f compose.yaml exec backend python -m app.evaluation.run --cases /tmp/eval-cases.json --output /tmp/dk-evaluation --repeat 1 --include-optional
New-Item -ItemType Directory -Force ../evaluation-results | Out-Null
docker compose -f compose.yaml cp backend:/tmp/dk-evaluation/. ../evaluation-results/
```

Expect 12 runs (six cases, two modes); primary aggregate five runs per mode. For a later repeated experiment change --repeat to 3 and use a different output directory. Optional --case T-01 runs a focused pair. results.json updates after each run; results.csv and summary.json written at completion. Preserve output before rebuilding container. If ACL fails stop, inspect partial JSON rather than continuing. No raw identities, tokens or source text in report.

## Results

Pending execution. The prior frontend pilot missed API Gateway for both roles; do not pre-fill new evaluation results from that run.
