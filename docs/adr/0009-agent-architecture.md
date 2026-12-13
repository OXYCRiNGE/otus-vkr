# ADR-009 — Controlled Agentic Workflow

## Status
Accepted — implemented and smoke-tested for the MVP query agent (2026-12-13). Public answer/citation API implemented and operator-tested; the bounded comparative evaluation and load series are recorded below.

## Context
DevKnowledge AI answers questions about software development using a protected multimodal knowledge graph. OTUS requires a stateful agent with conditional transitions rather than a linear chain. The MVP must retrieve relevant evidence from Qdrant and Neo4j, enforce source-based ACL (ADR-006), and stop safely when evidence is insufficient. Ingestion remains a deterministic Python pipeline independent of the query agent.

## Alternatives
- Autonomous ReAct: flexible tool selection, but harder to bound execution and enforce mandatory checks.
- Plan-and-Execute: useful for long tasks, additional planning and replanning overhead.
- Multi-agent: specialization at the cost of more orchestration, state and access-control complexity.
- Controlled single-agent workflow with ReAct elements: explicit state, permitted actions and bounded observation/action cycle.

## Decision
Use a single agent implemented as a LangGraph state machine. LLM interprets the question, assesses authorized evidence, chooses an allowed follow-up search action or proposes a query refinement, and drafts a grounded answer. Backend controls authorization, transitions, tool arguments, resource budgets and output validation. Mandatory initial retrieval includes vector search, authorized graph expansion and reranking. Follow-up actions are read-only and use fixed, parameterized queries; no arbitrary Cypher, SQL, shell or external network tools are exposed to the model. User identity, roles and project scope originate in trusted authentication and authorization code, not in model output or user-supplied role fields.

Each retrieval validates source visibility and active version against PostgreSQL (ADR-008). The vector index is filtered by permitted document/version scope and ACL; each graph hop requires authorized active evidence and visible endpoints. Evidence is rechecked before any model/reranker consumption, including context assessment, and before returning an answer. Missing authorization information fails closed. Citations may reference only authorized evidence in the final context. Do not expose hidden paths, source metadata or counts. Historical messages and checkpoints must not bypass current permissions; MVP may omit persistent conversational memory. Logs/traces record identifiers and timings only as permitted, not raw restricted content or credentials.

### Operation-oriented tool interface (2026-12-10)
The model may select `vector_search` (semantic retrieval), `lookup_entity` (exact entity lookup) and `graph_search` (bounded traversal of authorized relations). `get_chunk` is an internal backend operation for authorized evidence retrieval and citation, not a model-selectable tool. A dedicated `lookup_adr` is not part of the interface. Use one typed list `search_targets` with `entity_type` and `identifier` in Agent State instead of separate component and ADR target fields. Validate `next_action` and tool arguments using a closed allowlist and typed schemas; identity and project scope are injected by trusted backend code, never supplied by the LLM.

`lookup_entity` accepts only Component, Decision, Document and Chunk in the MVP. Component resolution uses normalized exact matching and the approved alias dictionary (ADR-005); Decision resolution uses strict identifier matching (ADR-001); Document uses internal or source-qualified external ID; Chunk uses its unique ID. Ambiguous and inaccessible results cannot be used as traversal seeds. Return a neutral no-accessible-match result rather than revealing hidden entities. Lookup resolves authorized entities and, where applicable, returns authorized evidence references through the same retrieval layer. All tools reuse the authorization and version checks above. Extensions require registering new types and explicit resolution/traversal rules; no runtime ontology expansion or arbitrary query generation is introduced.

## Consequences
Advantages: bounded execution, easier debugging and testing, traceable tool use, clear control/data plane separation, smaller implementation scope. Drawbacks: restricted tool flexibility, additional model calls for context assessment, dependence on retrieval quality. A model's sufficiency judgment is not a factual correctness guarantee. The implemented workflow and resource limits are specified in the implementation refinement below. If evidence remains insufficient or retrieval fails, return a safe qualified response rather than inventing facts. No multi-agent supervisor or write tools in MVP. Operation-oriented tools reduce duplication when the ontology expands, but each added entity type still requires explicit resolver and access rules.

## Verification
Demonstrate conditional execution and a bounded repeat-search branch in LangGraph traces. Test sufficient evidence, insufficient evidence, invalid tool action, iteration exhaustion, tool failure, stale ACL and User A/User B isolation. Verify context and citations, not only generated text. Test the same lookup interface with Decision, Component, Document and Chunk; reject unsupported types and ambiguous identifiers; ensure direct lookup cannot bypass ACL or expose restricted identifiers. The implemented agent has passed 31 mocked unit tests and one live run of three synthetic smoke scenarios; see the implementation refinement and experiment report. Broader verification remains pending.


## Implementation refinement — decomposed evidence workflow (2026-12-13)

### Context and alternatives

The initial implementation combined drafting, citation selection, sufficiency assessment and follow-up planning in one structured LLM call. Experiments with the selected Qwen3.5-4B-AWQ checkpoint revealed truncated structured output, empty citation lists despite a correct draft, and incorrect acceptance of an implementation description as the motivation for an architectural decision. The larger-model experiment did not fit the available GPU memory (ADR-012).

Alternatives considered: retain a single assessment and tune its prompt/output budget; increase model size or hardware capacity; decompose the assessment into specialized nodes using the existing model. The first two approaches did not resolve the observed issues within the MVP hardware constraints.

### Decision

Retain the controlled single-agent architecture and implement separate LangGraph nodes:

| Node | Responsibility | Maximum output tokens |
|---|---|---:|
| plan | Initial query and typed search targets | 512 |
| initial | Mandatory hybrid retrieval, including reranking | Not a generation call |
| assess | Draft a short answer from authorized excerpts, or return an empty draft | 512 |
| select_evidence | Select distinct numeric references to the current evidence | 128 |
| verify | Check claims and adequacy against the selected original excerpts and authorized graph context | 256 |
| coverage | Check whether the draft supplies the requested information, using only question and draft | 64 |
| refine | Select an allowed follow-up action or stop | 384 |
| followup | Execute bounded retrieval, merge and rerank | Not a generation call |

The successful path is plan → initial → assess → select_evidence → verify → coverage. The backend accepts a draft only when source references are valid and nonempty, verification returns supported, and question coverage returns complete. Verification and coverage are separate tasks executed using the same model, not independent models or a formal correctness guarantee. A model may not declare sufficiency directly through the search-action schema.

An empty draft, empty selection, rejected verification or missing question coverage may trigger refinement. Refinement permits only vector_search, lookup_entity, graph_search or insufficient. Follow-up retrieval repeats the assessment with refreshed local evidence references. Stop on no progress, no evidence, explicit insufficiency, iteration exhaustion or technical failure; invalid references and failed validation must not become sufficient answers. Identity and scope remain backend-controlled. Recheck authorization before and after model calls and before returning the internal result. No persistent agent checkpoints or external LangSmith traces are used.

The backend limits additional searches to two and uses a cooperative 120-second request budget checked between operations. This is not a hard interruption of a blocking inference call. One retry is allowed per transient ModelUnavailable generation failure; malformed model responses are not retried by that policy. The LangGraph recursion limit is 32. Retrieval limits are specified in ADR-010.

The public API implements this boundary at POST /api/v1/query: return the final verified draft without a second unrestricted generation, resolve citations from authorized active source records, recheck permissions, and do not expose rejected drafts or internal diagnostics. The contract exposes status, answer and sources (filename, version, locator and nullable page). Insufficient evidence returns a neutral answer with no sources; known technical failures return HTTP 503. See [query API verification](../experiments/015-query-api.md) for operator-confirmed checks.

### Consequences and verification

Smaller structured contracts simplify individual tasks and diagnostics, at the cost of additional model calls and potentially greater latency. Semantic errors remain possible because all checks use the same model. ACL enforcement and citation validation are deterministic backend responsibilities, separate from semantic judgments.

On commit 6f90487, 31/31 agent unit tests passed. All three synthetic live scenarios passed (developer with authorized rationale: 14.094 s; employee without accessible rationale: 22.797 s; unknown tariff: 7.398 s). ACL passed in all three. The coverage gate caught an employee draft incorrectly accepted by the source verifier. These results support the MVP decision, not a general reliability estimate. See [agent experiments](../experiments/012-agent-evidence-workflow.md).

## Итоговая ревизия MVP — 2026-12-13

**Итог MVP:** восемь узлов LangGraph, точные переходы на [State Machine](../schemas/langgraph-state-machine.drawio), до двух дополнительных поисков, cooperative 120 s и recursion_limit 32. Guard и final_recheck остаются детерминированной границей. Ответ — уже проверенный draft, без отдельной свободной генерации. Нормальная недостаточность evidence даёт HTTP 200 с пустыми sources; технические stop_reason/ошибки — 503, AccessDenied — 403. Нет persistent checkpointer, streaming или межзапросной памяти агента.

**Результаты:** [evaluation 017](../experiments/017-evaluation.md) — GraphRAG status accuracy 20/20 основных прогонов, но ручной разбор 4 корректных + 1 частичный из 5 кейсов, не 100% семантическая точность. [Load results](../load-test-results.md) — 38/38 валидных ответов API; developer при 2 одновременных запросах 0,0967 RPS, среднее 19,6492 с. Расширение independent evaluation и production SLA остаются задачами развития.
