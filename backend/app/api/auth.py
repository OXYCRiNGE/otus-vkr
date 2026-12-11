from fastapi import APIRouter, Depends

from app.security.dependencies import identity_dependency
from app.security.identity import AuthenticatedIdentity


def auth_router(issuer: str) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["authentication"])
    current_identity = identity_dependency(issuer)

    @router.get("/me", response_model=AuthenticatedIdentity,
                responses={401: {"description": "Invalid or missing access token"},
                           503: {"description": "Identity provider unavailable"}})
    def me(identity: AuthenticatedIdentity = Depends(current_identity)) -> AuthenticatedIdentity:
        return identity

    return router
