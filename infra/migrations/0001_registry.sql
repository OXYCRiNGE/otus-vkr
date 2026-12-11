-- Initial application registry, PostgreSQL 16. Never run against Keycloak DB.
-- Run once with psql -v ON_ERROR_STOP=1; transaction rolls back on errors.
BEGIN;
CREATE TABLE schema_migrations (
    version integer PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE users (
    user_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    issuer text NOT NULL CHECK (issuer <> ''),
    subject text NOT NULL CHECK (subject <> ''),
    is_active boolean NOT NULL DEFAULT true,
    UNIQUE (issuer, subject)
);
CREATE TABLE roles (
    role_id text PRIMARY KEY CHECK (role_id <> ''),
    name text NOT NULL UNIQUE
);
CREATE TABLE projects (
    project_id text PRIMARY KEY CHECK (project_id <> ''),
    name text NOT NULL
);
CREATE TABLE project_members (
    project_id text REFERENCES projects(project_id) ON DELETE CASCADE,
    user_id uuid REFERENCES users(user_id) ON DELETE CASCADE,
    PRIMARY KEY (project_id, user_id)
);
CREATE TABLE project_member_roles (
    project_id text NOT NULL,
    user_id uuid NOT NULL,
    role_id text REFERENCES roles(role_id),
    PRIMARY KEY (project_id, user_id, role_id),
    FOREIGN KEY (project_id, user_id) REFERENCES project_members(project_id, user_id) ON DELETE CASCADE
);
CREATE TABLE documents (
    document_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id text NOT NULL REFERENCES projects(project_id),
    source_type text NOT NULL,
    source_instance text NOT NULL DEFAULT 'local',
    external_id text,
    filename text NOT NULL,
    active_version integer,
    pending_version integer,
    acl_revision bigint NOT NULL DEFAULT 0 CHECK (acl_revision >= 0),
    lifecycle_status text NOT NULL DEFAULT 'ACTIVE' CHECK (lifecycle_status IN ('ACTIVE','DELETING','DELETED')),
    UNIQUE (project_id, source_type, source_instance, external_id),
    CHECK (active_version IS NULL OR pending_version IS NULL OR active_version <> pending_version),
    CHECK (lifecycle_status = 'ACTIVE' OR (active_version IS NULL AND pending_version IS NULL))
);
CREATE TABLE document_versions (
    document_id uuid REFERENCES documents(document_id),
    version integer CHECK (version > 0),
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    pipeline_version text NOT NULL,
    file_ref text NOT NULL,
    indexing_status text NOT NULL DEFAULT 'PENDING' CHECK (indexing_status IN ('PENDING','INDEXING','READY','FAILED')),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, version),
    UNIQUE (document_id, version, indexing_status)
);
-- Active pointer may reference only READY rows, even on direct SQL updates.
ALTER TABLE documents ADD COLUMN active_version_status text GENERATED ALWAYS AS ('READY'::text) STORED;
ALTER TABLE documents ADD CONSTRAINT active_version_ready_fk
    FOREIGN KEY (document_id, active_version, active_version_status)
    REFERENCES document_versions(document_id, version, indexing_status);
ALTER TABLE documents ADD CONSTRAINT pending_version_fk
    FOREIGN KEY (document_id, pending_version) REFERENCES document_versions(document_id, version);
CREATE TABLE document_acl (
    document_id uuid REFERENCES documents(document_id) ON DELETE CASCADE,
    role_id text REFERENCES roles(role_id),
    PRIMARY KEY (document_id, role_id)
);
CREATE TABLE sessions (
    session_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id text NOT NULL,
    user_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (project_id,user_id) REFERENCES project_members(project_id,user_id) ON DELETE CASCADE
);
-- No persistent conversation text in this increment (ADR-006/009).
CREATE INDEX project_members_user_idx ON project_members(user_id);
CREATE INDEX documents_project_idx ON documents(project_id);
CREATE INDEX document_acl_role_idx ON document_acl(role_id,document_id);
-- Authoritative scope: never use a union of roles across projects.
-- No row for disabled identities, missing memberships, empty ACL, non-ready or deleting sources.
CREATE VIEW authorized_document_versions AS
SELECT DISTINCT u.issuer, u.subject, u.user_id, d.project_id, d.document_id, d.active_version AS version, d.acl_revision
FROM users u
JOIN project_members pm ON pm.user_id = u.user_id
JOIN project_member_roles pr ON pr.project_id = pm.project_id AND pr.user_id = pm.user_id
JOIN documents d ON d.project_id = pm.project_id
JOIN document_acl a ON a.document_id = d.document_id AND a.role_id = pr.role_id
JOIN document_versions v ON v.document_id = d.document_id AND v.version = d.active_version
WHERE u.is_active AND d.lifecycle_status = 'ACTIVE' AND v.indexing_status = 'READY';
INSERT INTO schema_migrations(version) VALUES (1);
COMMIT;
