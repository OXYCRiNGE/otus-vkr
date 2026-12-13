# Automated demo bootstrap (stage 19)

Local synthetic ReportHub only. No PowerShell script, .env, external Compose network,
manual database migrations, model provisioning or Keycloak administration required.
From the repository root:

```sh
docker compose -f infra/compose.demo.yaml up -d --build
```

Requirements: Docker Compose v2, Linux containers, NVIDIA GPU with 12 GB VRAM
(the validated MVP configuration), supported NVIDIA driver/container GPU access,
sufficient RAM/disk, and Internet or approved mirrors for image/package/model
provisioning on first start. On Windows use Docker Desktop with WSL2 GPU support.
Existing devknowledge/devknowledge-models containers must be stopped first: the
demo uses the same host ports 3000, 8000, 8080 and GPU. Do not delete their volumes.
The demo uses its own named networks, volumes and model cache.

Open http://localhost:3000 (not 127.0.0.1). Demo-only accounts:

| User | Password | Project role |
| --- | --- | --- |
| developer | DeveloperDemo2026! | developer |
| employee | EmployeeDemo2026! | employee |

Observe:

```sh
docker compose -f infra/compose.demo.yaml ps -a
docker compose -f infra/compose.demo.yaml logs --tail=100 bootstrap
docker compose -f infra/compose.demo.yaml logs --tail=100 model-download llm embedding reranker
```

Expected: secrets-init, model-download and bootstrap exit 0; backend and frontend
run. Bootstrap waits for authenticated database/discovery checks; the model servers
initialize sequentially and expose health checks. It applies the existing migration,
reads real Keycloak user IDs through the local admin API, seeds once transactionally,
initializes graph/vector schema, registers the 15 manifest sources, publishes the
architecture and restricted ADR, checks ACL, indexes the remaining sources and checks
the corpus and ACL again. The final completion marker is committed to PostgreSQL.
Fresh indexing is model-dependent; counts and extraction quality can differ from
earlier experiments, and the required evidence gate may fail closed.

After success, repeat the same up command. No re-seeding, re-registration or
re-indexing; existing ACL changes are preserved. Stop with
`docker compose -f infra/compose.demo.yaml down` (preserves data). On a failed initial
indexing run, correct the underlying issue, then rerun up; the registered marker
skips re-registration, and existing publication CLI retries PENDING/FAILED sources.
Do not delete volumes as a normal recovery step. A deliberately fresh demo requires
deleting *only* this project's volumes after confirming they contain nothing needed;
this also removes the downloaded weights.

Random infrastructure passwords are kept in separate local named volumes and mounted
read-only by the consuming services; local Docker administrators can read them.
Public demo passwords and Keycloak start-dev/HTTP are for localhost only. Do not
use this Compose file with corporate data or expose it externally. The model download
cache is separate from the development cache; model revisions and container digests
are not locked. The existing development Compose/configuration, including explicitly
approved remote inference support, is unchanged. This demo uses local inference only.

Acceptance pending: clean-volume launch on the actual NVIDIA/Windows environment,
two browser logins/logout, developer rationale with ADR-017, employee denial without
restricted metadata, restart persistence, and negative/retry tests. This change has
not been run with Docker in the authoring environment.

## Local login recovery

Chat uses the canonical http://localhost:3000 origin. Opening 127.0.0.1:3000
redirects to that address before beginning PKCE; Swagger on port 8000 accepts
both exact loopback callback addresses. Keycloak issuer stays localhost:8080.
No wildcard redirect origins, password grants or authentication bypass.
Existing realm imports are not overwritten on restart. If the existing web
client needs its redirect configuration repaired, run from the repository root:

    docker compose -f infra/compose.demo.yaml run --rm --no-deps bootstrap python /demo/repair_oidc.py
    docker compose -f infra/compose.demo.yaml up -d --build --no-deps frontend

The one-shot operator script updates only web-client redirect URIs, origins and
PKCE/logout attributes, verifying the result. It uses the persisted demo admin
secret and does not reset passwords, recreate users, change subject IDs, or
reseed/reindex any database. If admin credentials were manually changed or the
client's security configuration differs, it fails instead of resetting the realm.
Close any stale login tabs and start a new browser session at localhost:3000.
Browser and OAuth flow acceptance after this repair remain pending.

## Operator acceptance update (2026-12-13)

The prepared demo was used for browser authentication and 38 successful
[authenticated load requests](load-test-results.md), including both roles.
Clean-volume repeat acceptance and disconnected restart are not established by
these reports. See [offline acceptance protocol](air-gap-testing.md).
