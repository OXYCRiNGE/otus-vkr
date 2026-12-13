import unittest
from dataclasses import replace
from unittest.mock import Mock, MagicMock, patch
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.agent.workflow import Assessment, EvidenceResult, Verification, QuestionCoverage
from app.api.query import query_router
from app.config import Settings, get_settings
from app.graph_models import StoredChunk, NodeRef, GraphHop
from app.query_service import QueryService, INSUFFICIENT
from app.repositories.registry import RegistryRepository, RegistryUnavailable
from app.retrieval.search import Candidate, RetrievalError
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authentication import AuthenticationAdapter, AuthenticationError
from app.security.authorization import AccessDenied
from app.security.identity import AuthenticatedIdentity

ISSUER="http://localhost:8080/realms/devknowledge"


class QueryTest(unittest.TestCase):
    def setUp(self):
        self.identity=AuthenticatedIdentity(issuer=ISSUER,subject="developer")
        self.doc,self.other=uuid4(),uuid4()
        self.scope=AccessScope(uuid4(),"reporthub",("developer",),(AuthorizedVersion(self.doc,1,7),))
        self.auth,self.registry,self.agent=Mock(),Mock(),Mock()
        self.auth.current_scope.return_value=self.scope
        self.registry.read_citation_filename.return_value="ADR-017.pdf"
        self.chunk=StoredChunk(chunk_id=str(uuid4()),document_id=self.doc,
            version=1,text="Original evidence",locator="page:1:block:4:part:0")
        self.assessment=Assessment(draft_answer="Verified answer",support=[{"evidence":1}],
            missing_information="",next_action="sufficient",query="",search_targets=[])
        self.result=EvidenceResult(context=(Candidate(self.chunk),),scope=self.scope,
            sufficient=True,stop_reason="sufficient",followups=0,
            trace=("plan","initial_hybrid","assess","select_evidence","verify","coverage"),
            assessments=(self.assessment,),verifications=(Verification(reason="Supported",verdict="supported"),),
            coverage=(QuestionCoverage(verdict="complete"),))
        self.agent.run.return_value=self.result
        self.service=QueryService(self.auth,self.registry,self.agent)
        self.settings=Settings(postgres_password="test-postgres-password",
            neo4j_password="test-neo4j-password",qdrant_api_key="test-qdrant-password")

    def answer(self):
        return self.service.answer(self.identity,"reporthub","why?")

    def test_verified_answer_and_citation(self):
        self.assertEqual(self.answer().model_dump(),{"status":"answered","answer":"Verified answer",
            "sources":[{"filename":"ADR-017.pdf","version":1,"locator":"page:1:block:4:part:0","page":1}]})
        self.registry.read_citation_filename.assert_called_once_with(self.identity,"reporthub",self.doc,1,7)
        self.agent.run.assert_called_once_with(self.identity,"reporthub","why?")

    def test_nonpaginated_locator(self):
        self.agent.run.return_value=replace(self.result,context=(Candidate(
            self.chunk.model_copy(update={"locator":"section:1"})),))
        self.assertIsNone(self.answer().sources[0].page)

    def test_only_selected_sources_resolved(self):
        self.agent.run.return_value=replace(self.result,context=(Candidate(self.chunk),
            Candidate(self.chunk.model_copy(update={"chunk_id":str(uuid4()),"locator":"page:2"}))))
        self.assertEqual(len(self.answer().sources),1)
        self.registry.read_citation_filename.assert_called_once()

    def test_insufficient_never_exposes_draft(self):
        for reason in ("no_progress","insufficient","iteration_limit","no_evidence"):
            self.agent.run.return_value=replace(self.result,sufficient=False,stop_reason=reason)
            self.assertEqual(self.answer().model_dump(),{"status":"insufficient_evidence",
                "answer":INSUFFICIENT,"sources":[]})
        self.registry.read_citation_filename.assert_not_called()

    def test_technical_failure_is_not_insufficient(self):
        self.agent.run.return_value=replace(self.result,sufficient=False,stop_reason="verification_failed")
        with self.assertRaises(RetrievalError): self.answer()

    def test_missing_final_checks_rejected(self):
        for change in ({"coverage":()},{"verifications":()},{"assessments":()},
                       {"trace":("plan",)},{"stop_reason":"no_progress"}):
            self.agent.run.return_value=replace(self.result,**change)
            with self.assertRaises(RetrievalError): self.answer()

    def test_invalid_references_rejected(self):
        for ids in ([],[2],[1,1]):
            self.agent.run.return_value=replace(self.result,assessments=(
                self.assessment.model_copy(update={"support":[
                    self.assessment.support[0].model_copy(update={"evidence":i}) for i in ids]}),))
            with self.assertRaises(RetrievalError): self.answer()
        self.registry.read_citation_filename.assert_not_called()

    def test_scope_denied_before_agent(self):
        self.auth.current_scope.side_effect=AccessDenied()
        with self.assertRaises(AccessDenied): self.answer()
        self.agent.run.assert_not_called()

    def test_agent_scope_mismatch(self):
        self.agent.run.return_value=replace(self.result,scope=replace(self.scope,roles=("employee",)))
        with self.assertRaises(AccessDenied): self.answer()

    def test_unauthorized_chunk_rejected(self):
        self.agent.run.return_value=replace(self.result,context=(Candidate(
            self.chunk.model_copy(update={"document_id":self.other})),))
        with self.assertRaises(AccessDenied): self.answer()
        self.registry.read_citation_filename.assert_not_called()

    def test_unauthorized_graph_path_rejected(self):
        hop=GraphHop(evidence_id="h",kind="EXPLAINS",start=NodeRef(kind="Chunk",key=self.chunk.chunk_id),
            end=NodeRef(kind="Decision",key="ADR-123"),source_chunk_id=self.chunk.chunk_id,
            document_id=self.other,version=1)
        self.agent.run.return_value=replace(self.result,context=(Candidate(self.chunk),
            Candidate(self.chunk.model_copy(update={"chunk_id":str(uuid4())}),paths=[(hop,)])))
        with self.assertRaises(AccessDenied): self.answer()
        self.registry.read_citation_filename.assert_not_called()

    def test_revocation_during_metadata_lookup(self):
        def revoke(*args):
            self.auth.current_scope.return_value=replace(self.scope,documents=())
            return "restricted.pdf"
        self.registry.read_citation_filename.side_effect=revoke
        with self.assertRaises(AccessDenied): self.answer()

    def test_missing_metadata_fails_closed(self):
        self.registry.read_citation_filename.return_value=None
        with self.assertRaises(AccessDenied): self.answer()

    def test_metadata_sql(self):
        connect=MagicMock()
        conn=connect.return_value.__enter__.return_value
        conn.execute.return_value.fetchall.return_value=[("ADR-017.pdf",)]
        self.assertEqual(RegistryRepository(self.settings,connect).read_citation_filename(
            self.identity,"reporthub",self.doc,1,7),"ADR-017.pdf")
        sql,params=conn.execute.call_args.args
        self.assertIn("authorized_document_versions",sql)
        self.assertIn("v.acl_revision=%s",sql)
        self.assertEqual(params,(ISSUER,"developer","reporthub",self.doc,1,7))

    def post(self,body=None,token="valid"):
        app=FastAPI()
        app.include_router(query_router(ISSUER))
        app.dependency_overrides[get_settings]=lambda:self.settings
        headers={"Authorization":"Bearer "+token} if token else {}
        def authenticate(_,token):
            if token!="valid": raise AuthenticationError()
            return self.identity
        with patch.object(AuthenticationAdapter,"authenticate",authenticate),patch(
                "app.api.query.build_query_service",return_value=self.service):
            with TestClient(app) as client:
                return client.post("/api/v1/query",json=body if body is not None else {
                    "project_id":"reporthub","question":"why?"},headers=headers)

    def test_http_answer(self):
        r=self.post()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["status"],"answered")
        self.assertEqual(r.headers["Cache-Control"],"no-store")

    def test_http_auth_required(self):
        for token in ("","invalid"):
            self.assertEqual(self.post(token=token).status_code,401)
        self.agent.run.assert_not_called()

    def test_http_forbidden(self):
        self.auth.current_scope.side_effect=AccessDenied()
        r=self.post()
        self.assertEqual((r.status_code,r.json()),(403,{"detail":"Access denied"}))

    def test_http_invalid_body(self):
        for body in ({"project_id":"reporthub","question":" "},
                     {"project_id":"reporthub","question":"я"*193},
                     {"project_id":"reporthub","question":"why?","role":"admin"}):
            self.assertEqual(self.post(body).status_code,422)
        self.agent.run.assert_not_called()

    def test_http_insufficient(self):
        self.agent.run.return_value=replace(self.result,sufficient=False,stop_reason="no_progress")
        r=self.post()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json(),{"status":"insufficient_evidence","answer":INSUFFICIENT,"sources":[]})

    def test_http_dependency_failure_redacted(self):
        self.registry.read_citation_filename.side_effect=RegistryUnavailable("private SQL details")
        r=self.post()
        self.assertEqual((r.status_code,r.json()),(503,{"detail":"Query service unavailable"}))

    def test_http_agent_failure_redacted(self):
        self.agent.run.return_value=replace(self.result,sufficient=False,stop_reason="assessment_failed")
        r=self.post()
        self.assertEqual((r.status_code,r.json()),(503,{"detail":"Query service unavailable"}))


if __name__=="__main__":
    unittest.main()
