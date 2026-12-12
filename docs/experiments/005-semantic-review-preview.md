# Semantic review preview

Implements the LLM-as-a-Judge stage from ADR-007. A separate inference call reviews each resolved candidate against the original chunk or prepared original image. Original entity aliases are retained in the claim; canonical identity is not substituted for source evidence. Only SUPPORTED is eligible for later publication. UNCERTAIN, UNSUPPORTED and unavailable review cannot authorize publication. The preview does not publish or persist reports yet.

The visual observation is used for provenance checks, but its description is not passed to the image judge as proof. The same Qwen3.5-4B model is used for extraction and review; errors may correlate. The prepared image is resized, and semantic review is not independent human verification. The synthetic negative control changes writes_to to publishes_to for the ADR-019 text while retaining both names and the actual evidence. This bypasses extraction only in the smoke script to isolate the judge. No expected graph answers are passed to the judge. Unit tests use stubs; live accuracy remains unverified.

From infra:

    $env:PYTHONPATH = (Resolve-Path ../backend).Path
    python -m unittest discover -s ../tests -p test_fact_judge.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend
    docker compose -f compose.yaml exec backend python -m app.ingestion.judge_smoke

## First observed run and consistency correction

Operator run: 10/10 unit tests passed. Text: 2 SUPPORTED, 1 UNCERTAIN. Visual: 7 SUPPORTED, 1 UNSUPPORTED. All 4 expected architecture relations were supported and the false publishes_to control was UNSUPPORTED. Independent identity reviews contradicted supported relations (API Gateway and Report Service). Review each source's semantic relations first, derive matching endpoint identity only from SUPPORTED facts in the same source with matching original and canonical names and valid evidence. Other identities use a separate focused prompt. Derived results explicitly record method and supporting relation, not an independent model verdict. Shorten the requested review reason. New live verification is pending; no full corpus evaluation or publication yet.

## Second observed run

17/17 unit tests passed; ADR-019 sample 3/3 and architecture.png 8/8 supported; all 4 expected architecture relations; negative control UNSUPPORTED. Five direct review calls and six derived identity reviews instead of eleven calls, a 54.5% reduction excluding negative control. These are pilot results, not corpus-level accuracy.
