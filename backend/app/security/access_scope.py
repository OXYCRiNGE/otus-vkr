"""Trusted authorization contracts. Not model input or client-supplied data."""
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthorizedVersion:
    document_id: UUID
    version: int
    acl_revision: int


@dataclass(frozen=True, slots=True)
class AccessScope:
    user_id: UUID
    project_id: str
    roles: tuple[str, ...]
    documents: tuple[AuthorizedVersion, ...]

    def permits(self, document_id: UUID, version: int) -> bool:
        return any(d.document_id == document_id and d.version == version
                   for d in self.documents)
