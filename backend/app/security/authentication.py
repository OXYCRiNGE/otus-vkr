from functools import lru_cache

import jwt
from jwt.exceptions import (
    InvalidTokenError, PyJWKClientConnectionError, PyJWKClientError,
    PyJWKSetError, PyJWKError, InvalidKeyError,
)

from app.config import Settings
from app.security.identity import AuthenticatedIdentity


class AuthenticationError(Exception):
    """The supplied credential cannot establish an identity."""


class IdentityProviderUnavailable(Exception):
    """Trusted signing keys could not be obtained or used."""


@lru_cache(maxsize=8)
def jwks_client(url: str, timeout: int) -> jwt.PyJWKClient:
    # Cache the key set, not individual keys indefinitely. Unknown kid refreshes it.
    return jwt.PyJWKClient(url, cache_keys=False, cache_jwk_set=True,
                           lifespan=300, timeout=timeout)


class AuthenticationAdapter:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = jwks_client(
            settings.oidc_internal_url.rstrip("/") + "/protocol/openid-connect/certs",
            settings.dependency_timeout,
        )

    def authenticate(self, token: str) -> AuthenticatedIdentity:
        # Token header is untrusted. Never use a token-supplied key URL or algorithm.
        if not token or len(token) > 16384 or token.count(".") != 2:
            raise AuthenticationError()
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not 1 <= len(kid) <= 128:
                raise AuthenticationError()
            if any(field in header for field in ("jku", "jwk", "x5u", "crit")):
                raise AuthenticationError()
            key = self.client.get_signing_key(kid)
            claims = jwt.decode(
                token, key.key, algorithms=["RS256"],
                issuer=self.settings.oidc_issuer,
                audience=self.settings.oidc_audience,
                options={"require": ["iss", "sub", "aud", "exp", "iat", "typ"]},
            )
            # Keycloak's default signed access-token claim is typ=Bearer.
            # ID/refresh tokens are not accepted as API credentials.
            if claims.get("typ") != "Bearer":
                raise AuthenticationError()
            subject = claims.get("sub")
            if not isinstance(subject, str) or not subject.strip():
                raise AuthenticationError()
            username = claims.get("preferred_username")
            return AuthenticatedIdentity(
                issuer=self.settings.oidc_issuer, subject=subject,
                username=username if isinstance(username, str) else None,
            )
        except (PyJWKClientConnectionError, PyJWKSetError, PyJWKError, InvalidKeyError) as exc:
            raise IdentityProviderUnavailable() from exc
        except (InvalidTokenError, PyJWKClientError, ValueError, TypeError, RecursionError, OverflowError) as exc:
            raise AuthenticationError() from exc
