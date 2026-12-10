from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.health import check_dependencies


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Validate configuration at startup. Do not start with placeholder secrets.
    get_settings()
    yield


app = FastAPI(title="DevKnowledge AI", version="0.1.0", lifespan=lifespan)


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
