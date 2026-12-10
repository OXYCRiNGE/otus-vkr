# ADR-009 — Controlled Agentic Workflow

## Status
Accepted — architecture decision, implementation and tests pending.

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
Advantages: bounded execution, easier debugging and testing, traceable tool use, clear control/data plane separation, smaller implementation scope. Drawbacks: restricted tool flexibility, additional model calls for context assessment, dependence on retrieval quality. A model's sufficiency judgment is not a factual correctness guarantee. Exact state fields, retry limits and timeouts are implementation-design parameters to be finalized separately. If evidence remains insufficient or retrieval fails, return a safe qualified response rather than inventing facts. No multi-agent supervisor or write tools in MVP. Operation-oriented tools reduce duplication when the ontology expands, but each added entity type still requires explicit resolver and access rules.

## Verification
Demonstrate conditional execution and a bounded repeat-search branch in LangGraph traces. Test sufficient evidence, insufficient evidence, invalid tool action, iteration exhaustion, tool failure, stale ACL and User A/User B isolation. Verify context and citations, not only generated text. Test the same lookup interface with Decision, Component, Document and Chunk; reject unsupported types and ambiguous identifiers; ensure direct lookup cannot bypass ACL or expose restricted identifiers. No results are claimed before execution.
