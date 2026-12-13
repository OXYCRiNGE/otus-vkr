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

### Observed runs — 2026-12-13

Operator provided the initial 12-run export and a separate 36-run export (three repeats). The combined analysis below uses all 48 measured runs on the six synthetic cases, four observations per case and mode. The five non-optional cases contribute 20 observations per mode to primary aggregates; T-09 contributes four additional observations per mode and is reported separately. No technical errors and no failed or unknown ACL checks in either export. The text of each public answer and its complete source list were identical across all four observations for each case/mode pair. This establishes observed reproducibility on these fixed inputs, not statistical independence, generalization or deterministic behavior on arbitrary questions.

| Metric | Vector RAG | GraphRAG |
|---|---:|---:|
| Primary runs | 20 | 20 |
| Status accuracy | 12/20 (60%) | 20/20 (100%) |
| Fact recall (lexical macro mean) | 33.33% | 77.78% |
| Citation source recall | 33.33% | 66.67% |
| Final-context source recall | 66.67% | 100% |
| Correct abstentions on expected refusal cases | 8/8 | 8/8 |
| ACL checks, including optional case | 24/24 | 24/24 |
| Technical errors, including optional case | 0 | 0 |
| Mean primary latency (s) | 7.1335 | 12.4332 |
| Median primary latency (s) | 7.0555 | 12.165 |
| Additional mean latency (s) | — | 5.2997 (+74.29%) |

First-run mean latency: vector 7.299 s, graph 12.583 s. Separate three-repeat batch: vector 7.078 s, graph 12.383 s. All quality aggregates unchanged between batches.

| Case | Vector outcome (4/4 consistent) | Graph outcome (4/4 consistent) | Vector mean s | Graph mean s |
|---|---|---|---:|---:|
| T-01 | Insufficient; required ADR absent | Correct cause (95 s vs 30 s HTTP timeout), cites ADR-017.pdf v1 page 1 | 8.819 | 12.156 |
| T-03 | Insufficient despite architecture.png in context | Partial: RabbitMQ and PostgreSQL, omits API Gateway and diagram citation | 7.199 | 19.343 |
| T-04 | FAILED and DLQ; cites ADR-018.pdf and test_cases.docx | Same correct answer against gold facts and sources | 6.089 | 10.038 |
| T-05 | Correct refusal | Correct refusal | 4.803 | 7.607 |
| T-01-B | Correct refusal; restricted source absent | Correct refusal; restricted source absent | 8.759 | 13.022 |
| T-09 (optional) | Insufficient despite both gold sources in context | Partial: HTTP 200 CSV versus proposed job identifier; omits explicit API versions and HTTP 202, no API specification citation | 9.344 | 12.826 |

The T-01 graph answer contains both timing facts and describes the transition to a queue, but lacks a literal asynchronous-processing phrase; the lexical metric gives 2/3. T-03 has 2/3 facts, 0 source recall and 1 final-context source recall in graph mode. Vector T-03 has 0 fact/citation recall despite 1 source-level retrieval recall. Do not conclude that the exact necessary passage was present just from a filename. T-09 graph has 0 lexical fact recall, 0.5 citation source recall and 0.5 retrieval recall; vector has 0 fact/citation recall and 1 retrieval recall. The graph answer acknowledges conflicting behaviors but does not establish the current versioned contract.

Qualitative comparison against the specified gold facts: for the five primary cases, vector has three correct outcomes (T-04 and two refusals) and two false abstentions; graph has four correct outcomes (T-01, T-04 and two refusals) and one partial response. This is an answer-level review against the case expectations, not a complete claim-by-claim faithfulness audit of original cited passages. Status accuracy is not semantic accuracy. No evidence of restricted ADR leakage on the tested employee case; no invented tariff. These checks are not a general security certification.

Decision: retain GraphRAG for the MVP because the improvement in authorized evidence retrieval and coverage outweighs the additional latency for this interactive knowledge workload. Preserve unresolved T-03 and T-09 limitations rather than tuning to the evaluation questions. Expand independent test cases and improve multi-relation coverage and version-aware conflict handling in later work. Regression tests were subsequently confirmed by the operator's local verbose unittest output (see below). Raw exports remain with the operator.


## Regression verification — 2026-12-13

Local PowerShell / Python virtual environment, evaluation branch:

| Test suite | Passed | Duration (s) |
|---|---:|---:|
| test_evidence_agent.py | 34/34 | 0.414 |
| test_evaluation.py | 7/7 | 0.001 |
| test_query_api.py | 21/21 | 0.121 |
| Total | 62/62 | 0.536 |

All individual tests in the supplied output are marked ok; the agent and evaluation suites also show the final OK summary. The supplied query API output ends after the 21-test timing line. These are targeted regression tests, not the entire project test suite. Together with the 48 observed evaluation runs, they satisfy the evaluation-stage acceptance check. The documented limitations remain unchanged.
