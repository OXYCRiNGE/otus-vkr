"""Authenticated, read-only query API."""
from app.telemetry import query_outcome
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import StringConstraints, field_validator
from app.config import Settings, get_settings
from app.graph_models import Contract
from app.models.transport import ModelError
from app.query_service import QueryResponse, build_query_service
from app.repositories.graph import GraphUnavailable
from app.repositories.registry import RegistryUnavailable
from app.repositories.vector import VectorUnavailable
from app.retrieval.search import RetrievalError
from app.security.authorization import AccessDenied
from app.security.dependencies import identity_dependency
from app.security.identity import AuthenticatedIdentity


class QueryRequest(Contract):
    project_id: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=128)]
    question: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=384)]

    @field_validator("question")
    @classmethod
    def byte_budget(cls,value):
        if len(value.encode("utf-8"))>384:
            raise ValueError("Question exceeds 384 UTF-8 bytes")
        return value


def query_router(issuer: str) -> APIRouter:
    router=APIRouter(prefix="/api/v1",tags=["query"])
    current_identity=identity_dependency(issuer)

    @router.post("/query",response_model=QueryResponse,
        responses={401:{"description":"Authentication required"},
                   403:{"description":"Access denied"},
                   503:{"description":"Query service unavailable"}})
    def query(body: QueryRequest, response: Response,
              identity: Annotated[AuthenticatedIdentity,Depends(current_identity)],
              settings: Annotated[Settings,Depends(get_settings)]) -> QueryResponse:
        response.headers["Cache-Control"]="no-store"
        try:
            result=build_query_service(settings).answer(identity,body.project_id,body.question)
            query_outcome(result.status)
            return result
        except AccessDenied:
            raise HTTPException(403,"Access denied",headers={"Cache-Control":"no-store"}) from None
        except (RegistryUnavailable,GraphUnavailable,VectorUnavailable,ModelError,RetrievalError):
            raise HTTPException(503,"Query service unavailable",
                headers={"Cache-Control":"no-store"}) from None

    return router
