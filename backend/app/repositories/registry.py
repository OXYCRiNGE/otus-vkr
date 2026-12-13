"""Read-only access to the authoritative PostgreSQL registry."""
from collections.abc import Callable
from typing import TYPE_CHECKING

from app.security.access_scope import AccessScope, AuthorizedVersion

if TYPE_CHECKING:
    from app.config import Settings
    from app.security.identity import AuthenticatedIdentity


class RegistryUnavailable(Exception):
    """Registry could not establish the current access scope."""


# One statement gives a consistent snapshot of membership, roles and active ACL.
# A member without roles is denied; a member with roles but no documents is valid.
SCOPE_SQL = """
WITH membership AS (
    SELECT u.user_id, pm.project_id,
           array_agg(pr.role_id ORDER BY pr.role_id) AS roles
    FROM users u
    JOIN project_members pm ON pm.user_id = u.user_id
    JOIN project_member_roles pr
      ON pr.project_id = pm.project_id AND pr.user_id = pm.user_id
    WHERE u.issuer = %s AND u.subject = %s AND pm.project_id = %s
      AND u.is_active
    GROUP BY u.user_id, pm.project_id
)
SELECT m.user_id, m.project_id, m.roles,
       v.document_id, v.version, v.acl_revision
FROM membership m
LEFT JOIN authorized_document_versions v
  ON v.user_id = m.user_id AND v.project_id = m.project_id
ORDER BY v.document_id, v.version
"""


class RegistryRepository:
    def __init__(self, settings: 'Settings', connect: Callable | None = None):
        self.settings = settings
        self._connect = connect

    def _connection(self):
        if self._connect is None:
            from psycopg import connect
        else:
            connect = self._connect
        s = self.settings
        return connect(host=s.postgres_host, port=s.postgres_port,
                       dbname=s.postgres_db, user=s.postgres_user,
                       password=s.postgres_password.get_secret_value(),
                       connect_timeout=s.dependency_timeout,
                       options=f'-c statement_timeout={s.dependency_timeout * 1000} -c default_transaction_read_only=on')

    def read_scope(self, identity: 'AuthenticatedIdentity', project_id: str) -> AccessScope | None:
        try:
            with self._connection() as conn:
                rows = conn.execute(SCOPE_SQL, (identity.issuer, identity.subject, project_id)).fetchall()
            if not rows:
                return None
            user_id, resolved_project, roles = rows[0][:3]
            if resolved_project != project_id or not roles:
                return None
            docs = tuple(AuthorizedVersion(row[3], row[4], row[5])
                         for row in rows if row[3] is not None)
            return AccessScope(user_id, resolved_project, tuple(roles), docs)
        except Exception as exc:
            # Never fall back to stale roles, or expose database error details.
            raise RegistryUnavailable() from exc


    def lookup_document_id(self, identity, project, source_type, source_instance, external_id):
        """Authorized exact source-qualified identity; absence is intentionally neutral."""
        try:
            with self._connection() as conn:
                rows = conn.execute("""SELECT DISTINCT d.document_id
                    FROM documents d JOIN authorized_document_versions v
                      ON v.document_id=d.document_id AND v.project_id=d.project_id
                    WHERE v.issuer=%s AND v.subject=%s AND v.project_id=%s
                      AND d.source_type=%s AND d.source_instance=%s AND d.external_id=%s
                    LIMIT 2""",(identity.issuer,identity.subject,project,
                                 source_type,source_instance,external_id)).fetchall()
            return rows[0][0] if len(rows)==1 else None
        except Exception:
            raise RegistryUnavailable() from None


    def read_citation_filename(self, identity, project, document_id, version, acl_revision):
        """Resolve metadata only for the requested currently authorized version/revision."""
        try:
            with self._connection() as conn:
                rows = conn.execute("""SELECT d.filename
                    FROM documents d JOIN authorized_document_versions v
                      ON v.document_id=d.document_id AND v.project_id=d.project_id
                    WHERE v.issuer=%s AND v.subject=%s AND v.project_id=%s
                      AND v.document_id=%s AND v.version=%s AND v.acl_revision=%s
                    LIMIT 2""",(identity.issuer,identity.subject,project,
                                 document_id,version,acl_revision)).fetchall()
            if not rows:
                return None
            if len(rows)!=1 or not isinstance(rows[0][0],str) or not rows[0][0].strip():
                raise ValueError("Invalid citation metadata")
            return rows[0][0]
        except Exception:
            raise RegistryUnavailable() from None


    def list_projects(self, identity):
        """List only active memberships with project roles, not document metadata."""
        try:
            with self._connection() as conn:
                return conn.execute("""SELECT p.project_id,p.name,array_agg(r.role_id ORDER BY r.role_id)
                    FROM users u JOIN project_members m ON m.user_id=u.user_id
                    JOIN projects p ON p.project_id=m.project_id
                    JOIN project_member_roles r ON r.project_id=m.project_id AND r.user_id=m.user_id
                    WHERE u.issuer=%s AND u.subject=%s AND u.is_active
                    GROUP BY p.project_id,p.name ORDER BY p.project_id""",
                    (identity.issuer,identity.subject)).fetchall()
        except Exception:
            raise RegistryUnavailable() from None
