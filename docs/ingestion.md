# Initial ingestion (15.1–15.2)

Operator-only initial registration and deterministic parsing, following ADR-002/008.
No HTTP upload endpoint, inference, chunking, graph writes, embedding or publication.

- Demo manifest is trusted operator input: only explicit entries under documents/mocks,
  no test fixtures or evaluation answers. development -> developer; project -> developer
  and employee. Unknown/ambiguous group mappings reject the import.
- The 10 file entries and five Bitrix24 tasks become 15 logical sources. Task JSON is
  canonicalized per task; IDs are external source identifiers, not content hashes.
- PostgreSQL stable document UUID, version 1 PENDING and authoritative ACL. Identical
  re-registration is idempotent; changed content, ACL, metadata or failed/in-progress
  version requires the future lifecycle service and is rejected. No active pointer set.
- Originals are stored under document UUID/content hash in the existing volume.
  Filesystem and SQL are not atomic together; an interrupted registration may leave
  an orphan original. No user-facing file serving. Registration is an internal operator
  operation, not callable by the model or end user.
- PyMuPDF: page text/lines and table cell rows; word centers inside extracted tables
  are excluded from prose. Image/graphics/empty pages get visual_pending blocks with
  original page locator. Full-page visual review may overlap text; deduplication of
  later VLM output is still required. PDF layout heuristics are not guaranteed perfect.
- python-docx: body paragraphs/headings/tables in order; embedded PNG/JPEG references.
  No download of external images. Complex layouts, nested tables, header/footer,
  tracked revisions and other advanced Word features are not fully supported.
- Markdown headings/sections and fenced code preserved. Bitrix24 classic result.tasks
  schema, one canonical original per task; title/description only for text extraction.
  PNG/JPEG validated with Pillow; visual_pending has empty text.
- Block contract: stable block ID, kind, text, location, extraction_method, optional
  section/bbox, original_ref. ACL inherited from registered document, never from model.
- Limits: 25 MiB input, 200 PDF pages, 100 MiB expanded DOCX, 40M image pixels,
  10,000 blocks. These are preliminary local MVP limits, not a sandbox for malicious
  arbitrary uploads. Production-grade document isolation is future work.
- No visual facts are claimed; rendering and VLM are next increment. Parsed blocks
  are currently in memory; later pipeline re-parses immutable originals.

## Run locally (PowerShell)

From repository root:

```powershell
git pull origin main
cd infra
docker compose up -d --build --no-deps backend
Get-Content -Raw ../tests/test_ingestion_parsers.py | docker compose exec -T backend python -
$data = (Resolve-Path ../data).Path
docker compose run --rm --no-deps -v "${data}:/app/demo-data:ro" backend python -m app.ingestion.demo --root /app/demo-data
docker compose run --rm --no-deps -v "${data}:/app/demo-data:ro" backend python -m app.ingestion.demo --root /app/demo-data --register
```

Dry run should show 15 logical sources and Corpus parsing PASSED.
Register only after dry-run succeeds, with project reporthub and roles seeded.
Repeat registration should not create duplicates. No migration or password change.
The one-off container shares the originals volume and data network, mounts the
corpus read-only and does not expose service ports. Actual tests and corpus parsing
confirmed successful by the user.


## Increment 15.3–15.4: read-only preparation

Original reader uses the authoritative pending registry snapshot, checks the exact document/hash path,
size and SHA-256. No user-supplied file references. Visual preparation renders the original PDF
page, extracts the referenced embedded DOCX image or decodes PNG/JPEG. Images are normalized to
RGB PNG, maximum side 2048 pixels, with image hash and original provenance. No network calls.
VLM protocol binds observation to trusted block metadata; description remains unverified and must
not become an accepted fact automatically. Real model and visual deduplication remain pending.

Chunk planning is per structured block, preserves section context and table headers when within
budget; oversized headers are emitted separately and long rows/text split with overlap.
The provisional budget is 512 UTF-8 bytes and 64 bytes overlap (conservative, NOT measured model
tokens); actual tokenizer/configuration must be chosen at model integration. No token-limit claim
for arbitrary tokenizers. Chunk UUID matches VersionGraph's deterministic ID. Each plan includes
block ID, original reference, location and part. Full structured provenance persistence is
a later indexing task. Visual blocks are excluded and explicitly listed as pending; the plan is
not a complete indexable batch. No publication or graph/vector writes.

Local PowerShell (from root):

```powershell
git pull origin main
cd infra
docker compose up -d --build --no-deps backend
Get-Content -Raw ../tests/test_ingestion_preparation.py | docker compose exec -T backend python -
docker compose exec backend python -m app.ingestion.prepare --project reporthub
```

Expected 9 unit tests, 15 pending sources, nonzero deterministic chunks and prepared visual
inputs, then Preparation PASSED. Actual counts depend on parsed corpus. No model required.
Existing originals and registry are read only. Tests authored, actual execution pending.
