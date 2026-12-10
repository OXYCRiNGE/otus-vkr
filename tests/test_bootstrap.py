from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app import main, health


@pytest.fixture
def config(monkeypatch):
    for key in ("POSTGRES_PASSWORD", "NEO4J_PASSWORD", "QDRANT_API_KEY"):
        monkeypatch.setenv(key, "unit-test-secret-123")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


def test_liveness(config):
    with TestClient(main.app) as client:
        response = client.get("/health/live")
        assert response.status_code == 200
        assert response.json() == {"status": "alive"}


def test_readiness_success(config, monkeypatch):
    monkeypatch.setattr(main, "check_dependencies", lambda _: {"postgres": True, "neo4j": True, "qdrant": True, "keycloak": True})
    with TestClient(main.app) as client:
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}


def test_readiness_failure(config, monkeypatch):
    monkeypatch.setattr(main, "check_dependencies", lambda _: {"postgres": True, "neo4j": False, "qdrant": True, "keycloak": True})
    with TestClient(main.app) as client:
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready"}


def test_placeholder_rejected(config):
    with pytest.raises(ValidationError):
        Settings(postgres_password="CHANGE_ME_POSTGRES")


def test_check_failure_closed(config, monkeypatch):
    def fail(_):
        raise RuntimeError("sensitive internal detail")
    monkeypatch.setattr(health, "postgres_ready", fail)
    monkeypatch.setattr(health, "neo4j_ready", lambda _: True)
    monkeypatch.setattr(health, "qdrant_ready", lambda _: True)
    monkeypatch.setattr(health, "keycloak_ready", lambda _: True)
    assert health.check_dependencies(config) == {"postgres": False, "neo4j": True, "qdrant": True, "keycloak": True}


def test_keycloak_issuer_mismatch(config, monkeypatch):
    import httpx
    monkeypatch.setattr(health.httpx, "get", lambda *args, **kwargs: httpx.Response(200, json={"issuer": "http://keycloak:8080/realms/devknowledge"}))
    assert health.keycloak_ready(config) is False
