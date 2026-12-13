# 17 — Local user interface

Decision: static HTML/CSS/JavaScript served by an Nginx container, using the locally bundled official keycloak-js adapter (pinned package version 26.2.0). No frontend framework or server-side session store is required for the MVP. Initial build needs access to approved image/npm registries or an internal mirror; runtime does not use CDN scripts. Docker image tags are not digest-pinned yet.

Frontend listens on localhost:3000 via loopback binding and proxies /api/v1/ to backend:8000 over the existing entry network. No public CORS changes and no direct connection to data/inference networks. Keycloak public client devknowledge-web already allows http://localhost:3000/callback. Authorization Code + PKCE S256; tokens in adapter memory, refreshed before requests, not written to localStorage. Adapter may temporarily store callback state/PKCE verifier as required by OIDC. Logout uses the IdP end-session endpoint; clear chat on project change, session reset and logout. Frontend is not an authorization boundary; API rechecks project ACL on each query. Previously displayed answers are not retroactively revocable. No source download, persistent history or conversational memory. User-visible texts and citation metadata are rendered as plain text.

GET /api/v1/projects returns only project memberships with roles for the active authenticated identity, using parameterized PostgreSQL query. No global project list or document counts. No database migration.

## Local checks (pending)

From infra:

    python -m unittest discover -s ../tests -p test_projects_api.py -v
    python -m unittest discover -s ../tests -p test_query_api.py -v
    docker compose -f compose.yaml config --quiet
    docker compose -f compose.yaml up -d --build --no-deps backend frontend

Existing Keycloak realm must have the exact redirect URI http://localhost:3000/callback and web origin http://localhost:3000. For logout, add http://localhost:3000/ to Valid post logout redirect URIs for devknowledge-web in the admin console (existing imported realms are not automatically updated). Open http://localhost:3000/ (not 127.0.0.1). Sign in as developer, select ReportHub, submit rationale question and check 95/30 and ADR-017.pdf source card. Sign out, sign in as employee, check absence of restricted source and insufficient evidence. Test unknown question, empty/overbudget input, clear chat, reload, and switching project if another permitted project exists. Confirm browser network uses only local endpoints and tokens are not in persistent browser storage. No screenshots or live results yet.

Existing agent and retrieval unchanged. Local HTTP is not suitable for production; TLS, pinned images/dependencies and security review remain deployment requirements.
