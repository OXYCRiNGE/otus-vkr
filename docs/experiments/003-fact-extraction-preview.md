# Fact extraction preview

The model returns semantic candidates with exact supporting quotations. Trusted code binds the chunk ordinal, validates ontology shape, exact identifiers and quote membership, rejects uncertain visual observations, and applies conservative lexical relation gates. These gates do not prove entailment, direction, or VLM transcription accuracy. Model output cannot be directly published. Entity resolution and version lifecycle remain separate tasks.

The preview processes architecture.png and selected text chunks of ADR-019.md from pending ReportHub sources. It reports expected relation coverage, missing relations and extra candidates for review. It does not write to PostgreSQL, Qdrant or Neo4j. Visual ordinal 0 is temporary; actual visual chunk provenance and publication are subsequent work.

From infra:

    $env:PYTHONPATH = (Resolve-Path ../backend).Path
    python -m unittest discover -s ../tests -p test_fact_extraction.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.extraction_smoke

The previous model-client integration was verified by the operator: 11 unit tests passed and live backend smoke passed for all four roles. Fact extraction tests are pending.

## Iteration 2 — task decomposition

Initial live run: all 10 unit tests passed; the visual description contained the four expected interactions, but only HAS_DECISION was extracted (1/4). No candidates were emitted for the sampled ADR-019 text. The validator rejected zero. Replace the combined generation prompt with focused dependency, component-mention and conditional ADR passes. Add a conservative same-clause subject/action/target order check for dependency candidates. This can reduce recall on unusual syntax and does not prove semantic entailment. No facts are hard-coded into extraction; the smoke expected set is evaluation-only. Re-run the preview and new unit tests; quality improvement is not yet measured.
