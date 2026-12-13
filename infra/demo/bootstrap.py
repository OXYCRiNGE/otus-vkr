"""One-shot, local synthetic demo only. No HTTP endpoint."""
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psycopg
from psycopg import sql
from neo4j import GraphDatabase

from app.config import get_settings
from app.health import check_dependencies
from app.ingestion.manifest import load_demo
from app.repositories.vector import VectorRepository

MIGRATIONS = Path("/demo-migrations")
NEO4J_SCHEMA = Path("/demo-neo4j")
CORPUS = Path("/app/demo-data")
EXPECTED = 15


def cli(module, *args):
    subprocess.run([sys.executable, "-m", module, *args], check=True)


def wait_for_infra(settings):
    deadline = time.monotonic() + 300
    while True:
        checks = check_dependencies(settings)
        if all(checks.values()):
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("Infrastructure not ready: " + str(checks))
        print("Waiting:", checks, flush=True)
        time.sleep(5)


def connect(settings):
    return psycopg.connect(
        host=settings.postgres_host, port=settings.postgres_port,
        dbname=settings.postgres_db, user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        connect_timeout=5, autocommit=True,
    )


def sql_body(path):
    # Existing checked-in scripts own their transactions when used with psql.
    # Here the caller owns the transaction, including the progress marker.
    return "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                     if line.strip() not in ("BEGIN;", "COMMIT;", "\\set ON_ERROR_STOP on"))


def marked(conn, stage):
    return conn.execute("SELECT 1 FROM demo_bootstrap WHERE stage=%s", (stage,)).fetchone() is not None


def mark(conn, stage):
    conn.execute("INSERT INTO demo_bootstrap(stage) VALUES (%s) ON CONFLICT DO NOTHING", (stage,))


def migrate(conn):
    with conn.transaction():
        exists = conn.execute("SELECT to_regclass('public.schema_migrations')").fetchone()[0]
        if exists is None:
            conn.execute(sql_body(MIGRATIONS / "0001_registry.sql"), prepare=False)
        elif conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall() != [(1,)]:
            raise RuntimeError("Unexpected demo schema version")
        conn.execute("""CREATE TABLE IF NOT EXISTS demo_bootstrap (
            stage text PRIMARY KEY, completed_at timestamptz NOT NULL DEFAULT now())""")


def demo_subjects():
    # Read actual Keycloak subjects, not usernames or fabricated JWTs.
    password = Path("/secrets/kcadmin/value").read_text(encoding="ascii")
    with httpx.Client(base_url="http://keycloak:8080", timeout=10, trust_env=False) as client:
        response = client.post("/realms/master/protocol/openid-connect/token", data={
            "grant_type": "password", "client_id": "admin-cli",
            "username": "admin", "password": password,
        })
        response.raise_for_status()
        headers = {"Authorization": "Bearer " + response.json()["access_token"]}
        subjects = {}
        for role in ("developer", "employee"):
            response = client.get("/admin/realms/devknowledge/users",
                                  params={"username": role, "exact": "true"}, headers=headers)
            response.raise_for_status()
            matches = [u for u in response.json() if u.get("username") == role and u.get("enabled")]
            if len(matches) != 1 or not matches[0].get("id"):
                raise RuntimeError("Expected one enabled demo user: " + role)
            subjects[role] = matches[0]["id"]
        if subjects["developer"] == subjects["employee"]:
            raise RuntimeError("Duplicate demo subjects")
        return subjects


def seed(conn):
    if marked(conn, "seed"):
        return
    subjects = demo_subjects()
    with conn.transaction():
        # Refuse unexpected populated DB rather than silently granting roles.
        if conn.execute("SELECT EXISTS (SELECT 1 FROM users UNION ALL SELECT 1 FROM projects)").fetchone()[0]:
            raise RuntimeError("Unmarked populated demo registry; refusing to seed")
        body = sql_body(MIGRATIONS / "seed-demo.sql")
        for role, value in subjects.items():
            body = body.replace(":'" + role + "_sub'", sql.Literal(value).as_string(conn))
        conn.execute(body, prepare=False)
        mark(conn, "seed")


def init_stores(settings):
    with GraphDatabase.driver(settings.neo4j_uri, auth=(
        settings.neo4j_user, settings.neo4j_password.get_secret_value()
    )) as driver:
        script = (NEO4J_SCHEMA / "0001_schema.cypher").read_text(encoding="utf-8")
        script = re.sub(r"(?m)^\s*//.*$", "", script)
        with driver.session(database="neo4j") as session:
            for statement in script.split(";"):
                if statement.strip():
                    session.run(statement).consume()
    VectorRepository(settings).initialize()


def registered_count(conn):
    return conn.execute("SELECT count(*) FROM documents WHERE project_id='reporthub'").fetchone()[0]


def publish_first(conn, filename):
    row = conn.execute("""SELECT active_version, pending_version FROM documents
                           WHERE project_id='reporthub' AND filename=%s""", (filename,)).fetchall()
    if len(row) != 1:
        raise RuntimeError("Missing or duplicate mandatory demo source: " + filename)
    active, pending = row[0]
    if active is None and pending is not None:
        cli("app.ingestion.publish_demo", "--source", filename, "--apply")
    elif active is None or pending is not None:
        raise RuntimeError("Unexpected demo source lifecycle: " + filename)


def main():
    settings = get_settings()
    wait_for_infra(settings)
    with connect(settings) as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(931019)").fetchone()[0]:
            raise RuntimeError("Another demo bootstrap is running")
        migrate(conn)
        if marked(conn, "complete"):
            print("Demo already initialized; preserving users, ACL and data", flush=True)
            return
        seed(conn)
        init_stores(settings)
        if not marked(conn, "registered"):
            if len(load_demo(CORPUS)) != EXPECTED:
                raise RuntimeError("Unexpected synthetic corpus size")
            cli("app.ingestion.demo", "--root", str(CORPUS))
            cli("app.ingestion.demo", "--root", str(CORPUS), "--register")
            if registered_count(conn) != EXPECTED:
                raise RuntimeError("Unexpected registered corpus size")
            mark(conn, "registered")
        publish_first(conn, "architecture.png")
        publish_first(conn, "ADR-017.pdf")
        cli("app.ingestion.verify_demo", "--require-adr")
        cli("app.ingestion.publish_demo", "--all", "--apply")
        cli("app.ingestion.corpus_status")
        if registered_count(conn) != EXPECTED:
            raise RuntimeError("Incomplete demo corpus")
        cli("app.ingestion.verify_demo", "--require-adr")
        mark(conn, "complete")
        print("Demo bootstrap PASSED", flush=True)


if __name__ == "__main__":
    main()
