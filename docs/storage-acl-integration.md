# Storage ACL integration (14.6–14.7)

Development-only verification of the existing AuthorizationService, RegistryRepository,
GraphRepository and VectorRepository against PostgreSQL, Neo4j and Qdrant.

The script creates two unique temporary projects, two synthetic registry identities, two
unique roles (developer/employee semantics), three documents and four document versions.
It uses a disposable 3D Qdrant collection and project-scoped Neo4j fixtures. It does not
change reporthub, Keycloak users, existing roles or the configured collection. Synthetic
AuthenticatedIdentity objects represent the trusted post-JWT boundary; Keycloak login
and actual JWT validation are not exercised by this test. The earlier authentication
and RBAC tests cover a different layer.

The test verifies staged/unpublished versions, missing ACL even with stale permissive
index metadata, real per-project RBAC, vector-to-graph chunk reads, private relationships
between visible endpoints, private-only identities, independent proof edges, project
isolation, active-version switch, ACL revision mismatch, authoritative revocation,
disabled identities and role revocation. PostgreSQL connection failure is injected via
the adapter's connect hook, and downstream access is forbidden during that check.
No actual database shutdown.

All fixture writes are committed where necessary to be visible to repository connections.
A finally block independently attempts cleanup in all three stores, first deactivating
registry documents. The script prints a unique fixture namespace for diagnostics.
An interrupted process or infrastructure failure may leave isolated fixtures; do not
remove unrelated data or run docker compose down -v. No schema or production behavior
changes are needed for this increment.

## Local execution

From the repository root:

```powershell
git pull origin main
cd infra
Get-Content -Raw ../tests/storage_acl_integration.py | docker compose exec -T backend python -
```

The existing backend image must contain the already tested graph and vector repositories.
No rebuild needed if the preceding increment was applied. Expected final line:
Storage ACL integration test PASSED. The actual execution is pending in the development
environment. This verifies the storage authorization layer, not full GraphRAG, LLM
context, user-facing retrieval, automatic lifecycle/ACL synchronization or in-flight
revocation guarantees.
