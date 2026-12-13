"""Public answer boundary. Never serialize internal agent state or rejected drafts."""
from app.telemetry import observed
import re
from typing import Annotated, Literal
from pydantic import Field, StringConstraints
from app.agent.workflow import EvidenceAgent
from app.graph_models import Contract
from app.models import ModelClients
from app.repositories.graph import GraphRepository
from app.repositories.registry import RegistryRepository
from app.repositories.vector import VectorRepository
from app.retrieval.search import RetrievalError, RetrievalService
from app.security.authorization import AccessDenied, AuthorizationService

INSUFFICIENT = "Недостаточно подтверждённой информации для ответа на вопрос."


class Citation(Contract):
    filename: Annotated[str,StringConstraints(min_length=1)]
    version: int = Field(gt=0)
    locator: Annotated[str,StringConstraints(min_length=1,max_length=256)]
    page: int | None = Field(default=None,gt=0)


class QueryResponse(Contract):
    status: Literal["answered","insufficient_evidence"]
    answer: str
    sources: list[Citation] = Field(max_length=5)


class QueryService:
    def __init__(self, authorization, registry, agent):
        self.authorization=authorization
        self.registry=registry
        self.agent=agent

    def answer(self, identity, project, question):
        scope=self.authorization.current_scope(identity,project)

        @observed("access", "final_recheck")
        def recheck():
            if self.authorization.current_scope(identity,project)!=scope:
                raise AccessDenied()

        result=self.agent.run(identity,project,question)
        if result.scope!=scope:
            raise AccessDenied()
        recheck()
        if len(result.context)>5:
            raise RetrievalError("Invalid final context")
        for c in result.context:
            if not scope.permits(c.chunk.document_id,c.chunk.version):
                raise AccessDenied()
            if any(not scope.permits(h.document_id,h.version) for p in c.paths for h in p):
                raise AccessDenied()
        if not result.sufficient:
            if result.stop_reason not in ("no_evidence","insufficient","no_progress","iteration_limit"):
                raise RetrievalError("Agent did not complete")
            response=QueryResponse(status="insufficient_evidence",answer=INSUFFICIENT,sources=[])
            recheck()
            return response

        if (result.stop_reason!="sufficient" or not result.assessments
                or not result.verifications or result.verifications[-1].verdict!="supported"
                or not result.coverage or result.coverage[-1].verdict!="complete"
                or result.trace[-3:]!=("select_evidence","verify","coverage")):
            raise RetrievalError("Missing final validation")
        final=result.assessments[-1]
        ids=[s.evidence for s in final.support]
        if (final.next_action!="sufficient" or not final.draft_answer.strip()
                or final.missing_information.strip() or not ids
                or len(set(ids))!=len(ids)
                or any(type(i) is not int or not 1<=i<=len(result.context) for i in ids)):
            raise RetrievalError("Invalid final references")
        sources=[]
        seen=set()
        filenames={}
        for i in ids:
            chunk=result.context[i-1].chunk
            key=(chunk.document_id,chunk.version)
            if key not in filenames:
                versions=[v for v in scope.documents if (v.document_id,v.version)==key]
                if len(versions)!=1:
                    raise AccessDenied()
                recheck()
                filename=self.registry.read_citation_filename(identity,project,
                    chunk.document_id,chunk.version,versions[0].acl_revision)
                if filename is None:
                    raise AccessDenied()
                recheck()
                filenames[key]=filename
            locator=chunk.locator
            if not locator.strip() or len(locator)>256:
                raise RetrievalError("Invalid source locator")
            match=re.match(r"^page:([1-9][0-9]{0,8})(?::|$)",locator)
            citation_key=(*key,locator)
            if citation_key not in seen:
                sources.append(Citation(filename=filenames[key],version=chunk.version,
                    locator=locator,page=int(match.group(1)) if match else None))
                seen.add(citation_key)
        response=QueryResponse(status="answered",answer=final.draft_answer,sources=sources)
        recheck()
        return response


def build_query_service(settings):
    registry=RegistryRepository(settings)
    authorization=AuthorizationService(registry)
    models=ModelClients.from_settings(settings)
    retrieval=RetrievalService(authorization,GraphRepository(settings,authorization),
        VectorRepository(settings,authorization),models.embedding,models.reranker,registry=registry)
    return QueryService(authorization,registry,EvidenceAgent(retrieval,models.llm))
