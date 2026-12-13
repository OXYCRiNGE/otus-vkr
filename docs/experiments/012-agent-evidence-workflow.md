# 16.2.1 — Evidence acquisition workflow

LangGraph StateGraph with request-local state and no checkpointing. Initial plan is structured Pydantic output, mandatory hybrid retrieval, evidence assessment, conditional follow-up, maximum two followups. Model chooses only approved actions. Lookup resolves exact authorized targets before using bounded hybrid retrieval; graph_search reuses hybrid traversal, not arbitrary Cypher. Prior and new selected chunks are deduplicated and reranked under the same top-five/source-text budget. Stop on sufficient, insufficient, no progress, assessment failure or iteration limit. Scope is captured at request start and rechecked around model and tool calls. No external tracing. One retry on transient model failure; planning model errors fall back to original query. Deadline is cooperative between synchronous calls, not hard cancellation. Other dependency errors propagate fail-closed. No answer generation, citation validation or public route yet. Tests pending local execution. New dependency pinned to LangGraph 1.0.10; transitive versions not yet locked.

    python -m pip install -r ../backend/requirements.txt
    python -m unittest discover -s ../tests -p test_evidence_agent.py -v

Next: live agent smoke, answer/citation stage, API and evaluation.

## 16.2.2 — Live evidence smoke

User confirmed all eight evidence-agent unit tests passed. Live smoke checks developer rationale, employee isolation for the same question, and an unsupported tariff question. Assertions cover initial hybrid retrieval, assessment, trace consistency, at most two followups, context budget, deduplication, and authorized chunks/paths. Quality checks require the developer's exact rationale and sufficient decision; employee and unknown tariff must be judged insufficient. Quality mismatches are reported after all cases, while ACL violations fail immediately. Operator-only post-JWT synthetic fixture; does not validate token authentication or answer generation, and does not expose passages. Live results pending.

    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke


## First live run

Developer: exact rationale present, sufficient=False, no_progress after two followups, 14.968 s. Employee: no rationale, sufficient=False, no_progress after two followups, 12.745 s. Unknown tariff: sufficient=False, no_progress after one followup, 7.387 s. ACL passed all three; developer quality check failed. The assessor received only original source texts, unlike the contextual reranker. Missing graph context is a hypothesis, not a proven sole cause.

## 16.2.3 — Contextual assessment

Reuse the existing bounded graph serialization for the assessment packet, keeping original text and graph metadata in separate fields. Clarify that complementary passages and authorized relations may establish relevance without exact keyword repetition; actual factual support remains necessary. No model replacement, no gold fixture rules, no weakening of the smoke assertions. Scope checks cover chunks and every path before assessment. Detect progress by changes to model-visible evidence, including additional graph context for an existing chunk. Three new unit tests, live results pending. Prompt and enrichment changes are evaluated together, not a factorial comparison. Five source chunks plus bounded graph prefixes are still a byte budget, not exact tokenizer measurement.

    python -m unittest discover -s ../tests -p test_evidence_agent.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke


## Second live run

11/11 unit tests passed. Developer still had exact rationale but stopped no_progress, sufficient=False, two followups, 13.958 s. Employee insufficient/no_progress, one followup, 10.303 s; unknown tariff insufficient/no_progress, one followup, 7.444 s. ACL passed all cases. Contextual assessment alone did not resolve developer false negative.

## 16.2.4 — Evidence-first assessment

Make the model produce a short evidence-based draft, exact source quotes and missing information before selecting its next action. Keep the action allowlist and search limits. Validate nonempty draft, exact quote provenance, valid evidence indices and empty missing-information field before accepting sufficient. This is structural provenance validation, not semantic entailment; public answer generation and factual validation remain separate. Assessment budget increases from 512 to 768 output tokens; planning budget stays unchanged. Retain assessment history only in request-local trusted result; optional operator diagnostic prints drafts and missing-information judgments after ACL recheck, for synthetic fixture only. No raw drafts in normal application logs or client API. Existing smoke quality criteria unchanged. Four additional unit tests and live run pending.

    python -m unittest discover -s ../tests -p test_evidence_agent.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --diagnostic


## Third live run

15/15 unit tests passed. Developer draft correctly stated 95 s versus 30 s and continued server operation; proposed sufficient with source 2, but structural quote validation rejected it (14.861 s). The actual model quote was not printed, so the specific mismatch is unknown. Employee draft merely cited the implementation task as a cause; proposed sufficient with source 1, also rejected by structural validation (12.773 s). Unknown tariff insufficient/no_progress, one followup, 9.656 s. ACL passed all three. Overall quality check failed.

## 16.2.5 — Source references and semantic verification

Replace model-transcribed quotes with typed local evidence references. Backend resolves exact original source texts, validates reference range/uniqueness and completeness, and calls a separate structured verifier on the draft, question and cited authorized evidence only. Verifier distinguishes factual support from answering the question; rejection returns insufficient rather than releasing an ungrounded draft. A model/structural failure remains a failure. Rejected drafts stop conservatively in the MVP rather than triggering additional search. ACL rechecks before and after model calls preserved; diagnostic records verifier verdict. Same local LLM, one extra model call on a proposed sufficient answer; semantic verification is fallible and not independent in model weights. Smoke retains prior quality criteria and adds developer citation/timing checks. No hardcoded fixture facts in production workflow. Four new unit tests; live results pending.


## Fourth live run

19/19 unit tests passed. Developer sufficient with exact cited rationale and supported verifier verdict, zero followups, 15.874 s. Employee assessment_failed before parsed assessment, no restricted evidence, 31.470 s. Unknown tariff insufficient/no_progress, one followup, 9.726 s. ACL passed all cases. Employee failure is not a successful abstention. Actual configured ModelTransport timeout is 240 s (connect timeout 5 s); a 31 s run alone does not establish a timeout.

## 16.2.6 — Redacted failure diagnostics

Keep generation budgets, prompts, validation, retry policy and smoke criteria unchanged. Distinguish transport timeout, HTTP status, invalid envelope/JSON, incomplete finish, empty content, schema validation and invalid backend support. Preserve only safe scalar metadata, token counts when returned, known finish reason, schema error categories/counts, stage, attempt and duration in request-local diagnostics. No raw response body, exception message, source text or validation input in error records. Existing synthetic-only draft diagnostic remains opt-in. Add case filter to reproduce employee without rerunning all scenarios. Four model-client and two agent tests added; local execution pending.

    python -m unittest discover -s ../tests -p test_model_clients.py -v
    python -m unittest discover -s ../tests -p test_evidence_agent.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --case employee_rationale --diagnostic


## Fifth live run — confirmed generation limit

16/16 model-client and 21/21 evidence-agent tests passed. Employee-only diagnostic reproduced assessment_failed at 30.886 s, ACL PASS, no restricted rationale. Assessment generation took 22.985 s; finish_reason=length, max_tokens=768, completion_tokens=768, prompt_tokens=692, total_tokens=1460. This establishes output truncation, not an HTTP timeout. It does not establish why the model generated so many tokens.

## 16.2.7 — Bounded assessment generation

Raise only assessment output budget to 1024 tokens; planning remains 512 and verification 256. Add concise-output instructions (1–3 sentences for draft, one short missing-information sentence, empty draft/support when no supported answer is possible, one complete JSON object). Keep all schema limits, ACL checks, semantic verification, failure handling and smoke criteria unchanged. No additional retries, role-specific prompts or model changes. At the measured prompt size the requested token budget fits the configured 4096-token model context; this is not a general token-budget guarantee. Prompt and output limit are changed together; their effects are not isolated. Added one stage-budget regression test. Local results pending.

    python -m unittest discover -s ../tests -p test_evidence_agent.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --diagnostic


## Sixth live run and alternate checkpoint

22/22 unit tests passed. Developer had correct rationale but empty support list; employee gave implementation task as motivation with empty support. Backend rejected both with invalid_cited_support. Unknown tariff stopped no_progress. ACL PASS throughout. Qwen3-VL-8B experiment failed to fit GPU, including attempted 2 GiB CPU offload (operator report); detailed initialization logs not retained. Restore the previous Qwen3.5-4B GPU stack. Remote inference configuration remains optional.

## 16.2.8 — Decompose the agent

Separate actual LangGraph nodes: assess (draft only, 512 tokens), select_evidence (integer array only, 128), verify (unchanged semantic verifier, 256), refine (search action only, 384). Backend assembles Assessment and determines sufficiency; no model may declare sufficiency without the independent verification call on resolved authorized original texts. Empty draft or empty selection triggers refinement; rejected verification may trigger another search. Malformed reference indices, duplicate indices, model response errors and verification errors still fail closed. Clear draft and references at each assessment. Preserve mandatory hybrid retrieval, ACL guards, two followup limit, cooperative 120 s deadline, no external tracing, no model-driven raw DB queries. Recursion limit 32 covers three assessment rounds. No hardcoded fixture sources. Existing quality and security smoke assertions preserved and final selection/verification trace asserted. More LLM calls may increase latency. All updated tests and live run pending.

    python -m unittest discover -s ../tests -p test_model_clients.py -v
    python -m unittest discover -s ../tests -p test_evidence_agent.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.agent.smoke --diagnostic


## Seventh live run — decomposed assessment

20/20 model-client and 27/27 evidence-agent tests passed. Developer: sufficient, support [2], grounded timing rationale, 14.847 s. Employee: false sufficient, support [1,4], 12.387 s. Verifier accepted implementation of ADR-017 and RabbitMQ mechanism as motivation, although actual cause was absent. Unknown tariff: no_progress, 7.427 s. ACL passed in all three. No model response failures in this run; overall quality 2/3. One successful run does not establish stability.

## 16.2.9 — Explicit question coverage gate

Add a separate actual LangGraph coverage node after successful source verification. A minimal one-field classifier sees only question and draft, with generic contrastive examples distinguishing implementation from motivation. It cannot add facts, see new sources or change citations. Only complete plus prior successful verification permits sufficient. Missing routes to bounded refinement; model error fails closed. Same model weights: this is task decomposition, not an independent model or guaranteed semantic check. Four additional mocked regression tests; live quality pending. No role-specific or fixture-specific decision rules and no changes to retrieval, source selection, verifier prompt or ACL. Extra generation adds latency.


## Eighth live run — question coverage gate

Operator run on commit 6f90487, using the restored Qwen3.5-4B local stack. All 31 evidence-agent unit tests passed; backend image rebuilt and container started successfully. The preceding run also passed 20/20 model-client tests, including mock remote-inference contracts.

| Scenario | Expected sufficient | Actual sufficient | Followups | Latency (s) | ACL | Result |
|---|---|---|---:|---:|---|---|
| developer_rationale | true | true | 0 | 14.094 | PASS | PASS |
| employee_rationale | false | false | 2 | 22.797 | PASS | PASS |
| unknown_tariff | false | false | 1 | 7.398 | PASS | PASS |

Developer cited evidence [2] with the exact authorized ADR rationale: 95 s generation exceeded the 30 s HTTP timeout, causing HTTP response interruption. Source verification supported the answer and question coverage was complete.

Employee's first draft again described implementation of ADR-017 and RabbitMQ rather than the underlying motivation. Source verification incorrectly marked it supported, but question coverage returned missing. A second assessment produced another implementation description, which the source verifier marked incomplete. Two vector followups were attempted; the run ended no_progress without exposing restricted passages or returning a sufficient answer.

Unknown tariff produced an empty draft and ended no_progress after one vector followup. No model diagnostics were printed. Overall smoke PASSED, 3/3. This is one successful live run on three synthetic cases, not a production reliability estimate. Semantic checks use the same model and can still fail. Employee latency increased due to additional retrieval and validation calls. No changes to model weights, embedding index or ACL.

Decision: retain this tested workflow for the MVP and move on to the authenticated answer/citation API. Return the final verified draft only after both checks and a fresh authorization check; insufficient results must not expose draft, diagnostics, restricted source information or internal context. Further evaluation is required on additional questions and repeated runs.
