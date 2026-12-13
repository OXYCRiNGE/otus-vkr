from app.telemetry import observed
from typing import Annotated

from fastapi import Depends, HTTPException, Security
from fastapi.security import OAuth2AuthorizationCodeBearer

from app.config import Settings, get_settings
from app.security.authentication import (
    AuthenticationAdapter, AuthenticationError, IdentityProviderUnavailable,
)
from app.security.identity import AuthenticatedIdentity


def identity_dependency(issuer: str):
    """Construct an OpenAPI scheme from the trusted public issuer."""
    base = issuer.rstrip("/") + "/protocol/openid-connect"
    oauth2 = OAuth2AuthorizationCodeBearer(
        authorizationUrl=base + "/auth", tokenUrl=base + "/token",
        scheme_name="KeycloakOIDC", scopes={"openid": "Authenticate with Keycloak"},
        auto_error=False,
    )

    @observed("access", "authenticate")
    def current_identity(
        token: Annotated[str | None, Security(oauth2, scopes=["openid"])],
        settings: Annotated[Settings, Depends(get_settings)],
    ) -> AuthenticatedIdentity:
        if not token:
            raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
        try:
            return AuthenticationAdapter(settings).authenticate(token)
        except AuthenticationError:
            raise HTTPException(401, "Invalid access token", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from None
        except IdentityProviderUnavailable:
            raise HTTPException(503, "Identity provider unavailable") from None

    return current_identity
