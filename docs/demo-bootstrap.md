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
