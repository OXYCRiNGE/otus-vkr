# 16.3 — Authenticated Query API

POST /api/v1/query uses existing Keycloak JWT authentication, project ACL and LangGraph. Request: project_id and question only (384 UTF-8 bytes). No additional generation. Return final verified draft with authorized filename, version, locator and nullable page. Resolve only selected final references using PostgreSQL authorized_document_versions and exact ACL revision. Recheck scope after agent, around citation reads and before return. Check all context and path permissions. No raw state or rejected drafts. No database migration.

200 answered or insufficient_evidence (empty sources); 401 missing/invalid JWT; 403 denied; 422 invalid input; 503 known dependency/technical failure. No-store on successful and handled query errors. Cooperative timeout remains, not hard cancellation. Rate limiting, persistent chat and source download are outside this increment.

## Verification (pending)

From infra:

    python -m unittest discover -s ../tests -p test_query_api.py -v
    docker compose -f compose.yaml up -d --build --no-deps backend

Open http://localhost:8000/docs and authorize via existing Keycloak PKCE. Check /api/v1/me and project access. Execute POST /api/v1/query with reporthub and "Почему Report Service перешёл на асинхронную обработку отчётов?" as developer: expected 95/30 rationale and ADR-017.pdf citation. Sign out of Swagger and Keycloak before testing employee: expected insufficient_evidence, no restricted metadata. Unknown tariff: insufficient_evidence. Without JWT: 401. Never share tokens. Record actual results before acceptance. Unit tests and live verification pending.
