# Entity resolution preview

Implements the deterministic part of ADR-005 and ADR-001. A trusted project-specific component catalog includes only the four known synthetic architecture names and Report Service aliases specified in ADR-005. Normalization uses NFKC, casefold, whitespace and agreed separators; colliding normalized aliases remain unresolved. Unknown components are held for operator review rather than automatically creating canonical nodes in this first MVP implementation. Known Decision IDs come from matching registered external ID and filename in the pending source snapshot; duplicate IDs are unresolved. This is trusted inventory matching, not OCR correction or proof of document semantics. Full publication must include eligible active versions and revalidate metadata.

Original evidence, source ordinal and extraction origin remain attached; no ACL is changed. Catalog is internal and does not provide user-facing identity discovery. No graph writes, no semantic matching, no LLM calls in the resolver. The preview reuses real extraction on two sources. The LLM/VLM judge mandated by ADR-007 and protected unresolved reports are still pending, as are publication and corpus indexing.

From infra:

    $env:PYTHONPATH = (Resolve-Path ../backend).Path
    python -m unittest discover -s ../tests -p test_entity_resolution.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.resolution_smoke

New tests pending execution.

## Observed results

Operator run: 10/10 unit tests passed (0.004 s), 3/3 candidates resolved for the ADR-019 sample and 8/8 for architecture.png. No unresolved candidates in these samples; 4/4 expected canonical architecture relations. No publication.
