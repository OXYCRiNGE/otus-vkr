# 16.2.1 — Evidence acquisition workflow

LangGraph StateGraph with request-local state and no checkpointing. Initial plan is structured Pydantic output, mandatory hybrid retrieval, evidence assessment, conditional follow-up, maximum two followups. Model chooses only approved actions. Lookup resolves exact authorized targets before using bounded hybrid retrieval; graph_search reuses hybrid traversal, not arbitrary Cypher. Prior and new selected chunks are deduplicated and reranked under the same top-five/source-text budget. Stop on sufficient, insufficient, no progress, assessment failure or iteration limit. Scope is captured at request start and rechecked around model and tool calls. No external tracing. One retry on transient model failure; planning model errors fall back to original query. Deadline is cooperative between synchronous calls, not hard cancellation. Other dependency errors propagate fail-closed. No answer generation, citation validation or public route yet. Tests pending local execution. New dependency pinned to LangGraph 1.0.10; transitive versions not yet locked.

    python -m pip install -r ../backend/requirements.txt
    python -m unittest discover -s ../tests -p test_evidence_agent.py -v

Next: live agent smoke, answer/citation stage, API and evaluation.