"""Diagnostic endpoint for the authenticated user's own project access."""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel
from app.config import Settings, get_settings
from app.repositories.registry import RegistryRepository, RegistryUnavailable
from app.security.authorization import AuthorizationService, AccessDenied
from app.security.dependencies import identity_dependency
from app.security.identity import AuthenticatedIdentity


class ProjectAccess(BaseModel):
    project_id: str
    roles: list[str]


class ProjectSummary(ProjectAccess):
    name: str


def authorization_service(settings: Annotated[Settings, Depends(get_settings)]) -> AuthorizationService:
    return AuthorizationService(RegistryRepository(settings))


def access_router(issuer: str) -> APIRouter:
    router = APIRouter(prefix='/api/v1', tags=['authorization'])
    current_identity = identity_dependency(issuer)

    @router.get('/projects', response_model=list[ProjectSummary])
    def projects(
        response: Response,
        identity: Annotated[AuthenticatedIdentity, Depends(current_identity)],
        service: Annotated[AuthorizationService, Depends(authorization_service)],
    ) -> list[ProjectSummary]:
        response.headers["Cache-Control"]="no-store"
        try:
            rows=service.registry.list_projects(identity)
            return [ProjectSummary(project_id=p,name=n,roles=list(r)) for p,n,r in rows]
        except RegistryUnavailable:
            raise HTTPException(503,"Authorization service unavailable") from None

    @router.get('/projects/{project_id}/access', response_model=ProjectAccess,
                responses={401: {'description': 'Authentication required'},
                           403: {'description': 'Access denied'},
                           503: {'description': 'Authorization dependency unavailable'}})
    def project_access(
        project_id: Annotated[str, Path(min_length=1, max_length=128)],
        identity: Annotated[AuthenticatedIdentity, Depends(current_identity)],
        service: Annotated[AuthorizationService, Depends(authorization_service)],
    ) -> ProjectAccess:
        try:
            scope = service.current_scope(identity, project_id)
        except AccessDenied:
            raise HTTPException(403, 'Access denied') from None
        except RegistryUnavailable:
            raise HTTPException(503, 'Authorization service unavailable') from None
        # No document IDs, counts, ACL revision or other users' data in this endpoint.
        return ProjectAccess(project_id=scope.project_id, roles=list(scope.roles))

    return router
