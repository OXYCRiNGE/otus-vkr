# Reranker diagnostic (16.1.2)

Observed: all eight hybrid retrieval unit tests passed. All 15 registered sources READY, 91 chunks, 23 facts, 15 extraction rejections, 22 unsupported reviews, no unresolved entities or uncertain reviews/visual observations. The real hybrid retrieval test returns 30 candidates per role; the restricted rationale is found for developer but not selected in either top-five context. Employee candidate/path isolation passed. This establishes a selection-quality problem, not its cause.

Before introducing graph-aware selection, hold the actual developer-authorized hybrid candidate set fixed and obtain all scores from the existing Qwen3-Reranker-0.6B endpoint. Compare the original Russian question, simplified wording, search-oriented wording and English translation. Report positions of the graph-confirmed ADR-017 explanation, Top 5/10 inclusion and rerank latency. No answer-bearing numbers are inserted into alternative queries. Inspect baseline passage text and source locator to identify false positives. The expected explanation is an evaluation label only, never passed into ranking or used to select context. Scores are model relevance outputs, not calibrated probabilities. This is one diagnostic question, not a corpus-level evaluation.

Run from infra after updating the branch:

    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.rerank_probe

Operator-only synthetic fixture; uses the seeded developer identity at the trusted post-JWT boundary, authorized registry metadata and scope rechecks before/after scoring. Outputs restricted synthetic passages to the operator console, not application logs or client responses. Do not use this diagnostic on real customer material. No database writes, model replacement, template changes or retrieval policy changes. Results pending local execution. Later experiments can evaluate instruction changes and alternative models with a frozen candidate set; neither is implemented here.

## Observed results

Original, simplified, search-terms and English queries ranked the correct explanation 29th, 24th, 28th and 23rd of 30 respectively. Scores 0.00377233, 0.00995981, 0.01277318, 0.01733563; elapsed 0.538, 0.506, 0.517, 0.496 seconds. All missed top 5 and top 10. The first-ranked task names the change but does not explain its reason. One question only; does not establish model-wide quality.

## Factorial follow-up

Hold the candidate set and original query fixed in one run. Compare baseline, custom instruction, graph-enriched passages, and both changes. Enrichment uses already-authorized graph paths, preserves direction, limits graph context to 384 UTF-8 bytes and retains original chunk. No gold labels are used in model inputs. No production policy changes. The optional instruction is sent through vLLM's instruction request field; installed-version forwarding remains to be verified. Equal score vectors trigger a warning rather than a claim about instruction quality. API failure is reported separately. Graph enrichment may add noise; shortest discovery paths may omit useful alternatives. No inference that the 0.6B model is adequate across questions from this experiment alone.

    python -m unittest discover -s ../tests -p test_model_clients.py -v
    python -m unittest discover -s ../tests -p test_rerank_context_probe.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.rerank_context_probe

All new tests and live comparisons pending. No reindexing, GPU changes, model restarts or additional models required.

## Observed factorial comparison

12/12 model-client and 4/4 enrichment tests passed. Fixed set 30 candidates, 13 enriched. Correct explanation rank/score/time: baseline 29/0.00377233/0.527 s; A 26/0.05201186/0.533 s; B 5/0.72694087/0.515 s; AB 2/0.79922509/0.538 s. Instruction score changes were observed (maximum absolute differences 0.40983831882476807 and 0.3105064630508423). AB improves evidence inclusion for this question without an additional model or forced reservation. This is a pilot measurement, not a statistically reliable latency comparison or general quality estimate. Enrichment also promoted some merely related passages; additional evaluation is required.

## Provisional integration

Promote the tested AB policy to the normal retrieval service: generic graph-path enrichment for relevance scoring only, use the same evidence-oriented instruction for both vector-only and hybrid runs. Original chunk content and path provenance are kept separately; enriched strings are not substitutes for source quotes. Existing scope validation and pre/post-reranking rechecks remain mandatory. No special ADR or role-specific ranking rule, no context slot reservation, no changed graph/embedding models, no changes to storage. A trusted internal diagnostic switch retains the previous baseline. Smoke now requires the exact authorized explanation in developer's final context and its absence for employee. New integration tests are pending. This is a provisional selection until multi-question evaluation; graph path noise and missing path coverage remain limitations.

    python -m unittest discover -s ../tests -p test_hybrid_retrieval.py -v
    python -m unittest discover -s ../tests -p test_rerank_context_probe.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.smoke

## Integrated smoke (2026-12-13)

12/12 hybrid and 4/4 enrichment unit tests passed. Actual developer search: 10 vector / 30 hybrid candidates, 63 nodes / 78 edges; rationale absent from vector-only context, present in hybrid final top 5 (chunk 31581ff7-08bd-51ed-bffe-c7ade240daec). Employee: 10 / 30, 61 nodes / 76 edges; rationale absent from candidates and final context. Read-only smoke PASSED. No answer generation tested yet. Stage 16.1 complete for the pilot.
