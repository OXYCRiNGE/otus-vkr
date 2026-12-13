"""Project authorization; independent from token validation and graph traversal."""
from app.telemetry import observed
from typing import Protocol, TYPE_CHECKING
from uuid import UUID
from app.security.access_scope import AccessScope, AuthorizedVersion

if TYPE_CHECKING:
    from app.security.identity import AuthenticatedIdentity


class AccessDenied(Exception):
    """No authorized membership or active document version."""


class ScopeReader(Protocol):
    def read_scope(self, identity: 'AuthenticatedIdentity', project_id: str) -> AccessScope | None: ...


class AuthorizationService:
    def __init__(self, registry: ScopeReader):
        self.registry = registry

    @observed("access", "current_scope")
    def current_scope(self, identity: 'AuthenticatedIdentity', project_id: str) -> AccessScope:
        scope = self.registry.read_scope(identity, project_id)
        if scope is None or scope.project_id != project_id or not scope.roles:
            raise AccessDenied()
        return scope

    @observed("access", "require_version")
    def require_version(self, identity: 'AuthenticatedIdentity', project_id: str,
                        document_id: UUID, version: int) -> AuthorizedVersion:
        # Fetch current rights every time; never authorize against a prior snapshot.
        scope = self.current_scope(identity, project_id)
        for document in scope.documents:
            if document.document_id == document_id and document.version == version:
                return document
        raise AccessDenied()
