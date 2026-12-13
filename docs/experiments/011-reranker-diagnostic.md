# Reranker diagnostic (16.1.2)

Observed: all eight hybrid retrieval unit tests passed. All 15 registered sources READY, 91 chunks, 23 facts, 15 extraction rejections, 22 unsupported reviews, no unresolved entities or uncertain reviews/visual observations. The real hybrid retrieval test returns 30 candidates per role; the restricted rationale is found for developer but not selected in either top-five context. Employee candidate/path isolation passed. This establishes a selection-quality problem, not its cause.

Before introducing graph-aware selection, hold the actual developer-authorized hybrid candidate set fixed and obtain all scores from the existing Qwen3-Reranker-0.6B endpoint. Compare the original Russian question, simplified wording, search-oriented wording and English translation. Report positions of the graph-confirmed ADR-017 explanation, Top 5/10 inclusion and rerank latency. No answer-bearing numbers are inserted into alternative queries. Inspect baseline passage text and source locator to identify false positives. The expected explanation is an evaluation label only, never passed into ranking or used to select context. Scores are model relevance outputs, not calibrated probabilities. This is one diagnostic question, not a corpus-level evaluation.

Run from infra after updating the branch:

    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.retrieval.rerank_probe

Operator-only synthetic fixture; uses the seeded developer identity at the trusted post-JWT boundary, authorized registry metadata and scope rechecks before/after scoring. Outputs restricted synthetic passages to the operator console, not application logs or client responses. Do not use this diagnostic on real customer material. No database writes, model replacement, template changes or retrieval policy changes. Results pending local execution. Later experiments can evaluate instruction changes and alternative models with a frozen candidate set; neither is implemented here.
