from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.config import Settings


def postgres_ready(settings: Settings) -> bool:
    import psycopg

    with psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        connect_timeout=settings.dependency_timeout,
        options=f"-c statement_timeout={settings.dependency_timeout * 1000}",
    ) as conn:
        return conn.execute("SELECT 1").fetchone() == (1,)


def neo4j_ready(settings: Settings) -> bool:
    from neo4j import GraphDatabase

    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=settings.dependency_timeout,
        connection_acquisition_timeout=settings.dependency_timeout,
        max_transaction_retry_time=0,
    ) as driver:
        driver.verify_connectivity()
        return True


def qdrant_ready(settings: Settings) -> bool:
    response = httpx.get(
        settings.qdrant_url.rstrip("/") + "/collections",
        headers={"api-key": settings.qdrant_api_key.get_secret_value()},
        timeout=settings.dependency_timeout,
    )
    return response.is_success


def keycloak_ready(settings: Settings) -> bool:
    response = httpx.get(
        settings.oidc_internal_url.rstrip("/") + "/.well-known/openid-configuration",
        timeout=settings.dependency_timeout,
    )
    return response.is_success and response.json().get("issuer") == settings.oidc_issuer


def _safe_check(check: Callable[[Settings], bool], settings: Settings) -> bool:
    try:
        return bool(check(settings))
    except Exception:
        # Never return exception text (it can contain credentials or addresses).
        return False


def check_dependencies(settings: Settings) -> dict[str, bool]:
    checks = {"postgres": postgres_ready, "neo4j": neo4j_ready, "qdrant": qdrant_ready, "keycloak": keycloak_ready}
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        futures = {name: pool.submit(_safe_check, fn, settings) for name, fn in checks.items()}
        return {name: future.result() for name, future in futures.items()}
