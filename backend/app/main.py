import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api.auth import auth_router
from app.api.access import access_router
from app.api.query import query_router
from app.config import get_settings
from app.health import check_dependencies
from app.telemetry import QueryTelemetryMiddleware, start, stop


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Validate configuration at startup. Do not start with placeholder secrets.
    settings = get_settings()
    if settings.oidc_issuer != public_issuer:
        raise RuntimeError("OIDC issuer changed; restart application with consistent configuration")
    start()
    try:
        yield
    finally:
        stop()


# Swagger uses browser-visible addresses; token validation uses the internal JWKS URL.
public_issuer = os.getenv("OIDC_ISSUER", "http://localhost:8080/realms/devknowledge")
app = FastAPI(title="DevKnowledge AI", version="0.3.0", lifespan=lifespan,
              swagger_ui_init_oauth={"clientId": "devknowledge-web",
                                     "usePkceWithAuthorizationCodeGrant": True},
              swagger_ui_parameters={"persistAuthorization": False})
app.add_middleware(QueryTelemetryMiddleware)
app.include_router(auth_router(public_issuer))
app.include_router(access_router(public_issuer))
app.include_router(query_router(public_issuer))


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready", tags=["health"])
def readiness() -> JSONResponse:
    checks = check_dependencies(get_settings())
    ready = all(checks.values())
    # Public probe deliberately omits dependency details.
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready"},
    )
