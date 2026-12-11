from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError

from app.config import get_settings
from app.main import app
from app.security import authentication


@pytest.fixture(scope="module")
def private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def client(monkeypatch, private_key):
    for env in ("POSTGRES_PASSWORD", "NEO4J_PASSWORD", "QDRANT_API_KEY"):
        monkeypatch.setenv(env, "unit-test-secret-123")
    get_settings.cache_clear()

    def fake_jwks(url, timeout):
        assert url == "http://keycloak:8080/realms/devknowledge/protocol/openid-connect/certs"
        return SimpleNamespace(get_signing_key=lambda kid: SimpleNamespace(key=private_key.public_key()))

    monkeypatch.setattr(authentication, "jwks_client", fake_jwks)
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def issue(key, *, overrides=None, remove=(), algorithm="RS256", headers=None):
    now = datetime.now(timezone.utc)
    claims = {"iss": "http://localhost:8080/realms/devknowledge", "sub": "demo-subject",
              "aud": ["account", "devknowledge-api"], "iat": now,
              "exp": now + timedelta(minutes=5), "typ": "Bearer",
              "preferred_username": "developer", "scope": "openid"}
    claims.update(overrides or {})
    for field in remove:
        claims.pop(field)
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": "test-key", **(headers or {})})


def get_me(client, token):
    return client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})


@pytest.mark.parametrize("username,subject", [("developer", "user-a"), ("employee", "user-b")])
def test_valid_identity(client, private_key, username, subject):
    token = issue(private_key, overrides={"preferred_username": username, "sub": subject})
    response = get_me(client, token)
    assert response.status_code == 200
    assert response.json() == {"issuer": "http://localhost:8080/realms/devknowledge", "subject": subject, "username": username}
    assert token not in response.text


def test_missing_token(client):
    r = client.get("/api/v1/me")
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("overrides", [
    {"iss": "http://keycloak:8080/realms/devknowledge"},
    {"aud": "account"},
    {"exp": 1},
    {"typ": "ID"},
    {"typ": "Refresh"},
    {"sub": " "},
    {"nbf": 4102444800},
])
def test_invalid_claims(client, private_key, overrides):
    assert get_me(client, issue(private_key, overrides=overrides)).status_code == 401


@pytest.mark.parametrize("field", ["exp", "sub", "iat", "typ", "aud", "iss"])
def test_required_claims(client, private_key, field):
    assert get_me(client, issue(private_key, remove=(field,))).status_code == 401


def test_bad_signature(client):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert get_me(client, issue(other)).status_code == 401


def test_wrong_algorithm(client):
    assert get_me(client, issue("a" * 32, algorithm="HS256")).status_code == 401


def test_token_supplied_jwks_url_rejected(client, private_key):
    assert get_me(client, issue(private_key, headers={"jku": "https://untrusted.invalid/jwks"})).status_code == 401


def test_malformed_token(client):
    assert get_me(client, "not.a.jwt").status_code == 401


def test_unknown_key(client, private_key, monkeypatch):
    def fail(kid):
        raise PyJWKClientError("unknown kid")
    monkeypatch.setattr(authentication, "jwks_client", lambda *args: SimpleNamespace(get_signing_key=fail))
    assert get_me(client, issue(private_key)).status_code == 401


def test_keycloak_unavailable(client, private_key, monkeypatch):
    def fail(kid):
        raise PyJWKClientConnectionError("private internal detail")
    monkeypatch.setattr(authentication, "jwks_client", lambda *args: SimpleNamespace(get_signing_key=fail))
    r = get_me(client, issue(private_key))
    assert r.status_code == 503
    assert r.json() == {"detail": "Identity provider unavailable"}


def test_swagger_oidc_config(client):
    schema = client.get("/openapi.json").json()
    flow = schema["components"]["securitySchemes"]["KeycloakOIDC"]["flows"]["authorizationCode"]
    assert flow["authorizationUrl"] == "http://localhost:8080/realms/devknowledge/protocol/openid-connect/auth"
    assert flow["tokenUrl"] == "http://localhost:8080/realms/devknowledge/protocol/openid-connect/token"
    assert schema["paths"]["/api/v1/me"]["get"]["security"] == [{"KeycloakOIDC": ["openid"]}]
    html = client.get("/docs").text
    assert '"usePkceWithAuthorizationCodeGrant": true' in html
    assert '"clientId": "devknowledge-web"' in html
