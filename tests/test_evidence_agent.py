import unittest
import json
from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4
from app.agent.workflow import EvidenceAgent, Plan, Assessment, Verification
from app.graph_models import StoredChunk, NodeRef, GraphHop
from app.retrieval.search import Candidate, RetrievalResult, SearchLimits
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AccessDenied
from app.models.reranker import RankedPassage
from app.models.transport import ModelResponseError, ModelUnavailable


class EvidenceAgentTest(unittest.TestCase):
    def setUp(self):
        self.doc=uuid4()
        self.scope=AccessScope(uuid4(),"project",("developer",),(AuthorizedVersion(self.doc,1,0),))
        self.r,self.llm=Mock(),Mock()
        self.r.authorization.current_scope.return_value=self.scope
        self.r.limits=SearchLimits()
        self.c=Candidate(StoredChunk(chunk_id=str(uuid4()),document_id=self.doc,
                   version=1,text="Evidence",locator="page"))
        self.other=Candidate(StoredChunk(chunk_id=str(uuid4()),document_id=self.doc,
                   version=1,text="Additional evidence",locator="page2"))
        self.r.retrieve.return_value=self.result(self.c)
        self.r.reranker.rerank.return_value=[RankedPassage(0,.9),RankedPassage(1,.8)]
        self.p=Plan(query="query",search_targets=[])
        self.agent=EvidenceAgent(self.r,self.llm)
        self.verified=Verification(reason="Supported by source",verdict="supported")

    def result(self,*chunks):
        return RetrievalResult(chunks,chunks,0,0,self.scope)

    def action(self,action,query="",targets=None):
        return Assessment(draft_answer="Supported answer" if action=="sufficient" else "",
            support=[{"evidence":1}] if action=="sufficient" else [],
            missing_information="" if action=="sufficient" else "More information needed",
            next_action=action,query=query,search_targets=targets or [])

    def run_agent(self):
        return self.agent.run("identity","project","why?")

    def test_sufficient(self):
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.trace,("plan","initial_hybrid","assess","verify"))
        self.assertTrue(self.r.retrieve.call_args.kwargs["graph_enabled"])

    def explanation(self, doc=None):
        decision=NodeRef(kind="Decision",key="ADR-123")
        edge=GraphHop(evidence_id="e1",kind="HAS_DECISION",
            start=NodeRef(kind="Component",key="Example Service"),end=decision,
            source_chunk_id=self.other.chunk.chunk_id,document_id=doc or self.doc,version=1)
        proof=GraphHop(evidence_id="e2",kind="EXPLAINS",
            start=NodeRef(kind="Chunk",key=self.c.chunk.chunk_id),end=decision,
            source_chunk_id=self.c.chunk.chunk_id,document_id=self.doc,version=1)
        return replace(self.c,paths=[(edge,proof)])

    def test_assessment_receives_graph_and_original_text(self):
        self.r.retrieve.return_value=self.result(self.explanation())
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        result=self.run_agent()
        packet=json.loads(self.llm.structured.call_args.args[0][1]["content"])
        excerpt=packet["excerpts"][0]
        self.assertEqual(excerpt["text"],self.c.chunk.text)
        self.assertIn("Example Service -HAS_DECISION-> ADR-123",excerpt["graph_context"])
        self.assertIn("Chunk -EXPLAINS-> ADR-123",excerpt["graph_context"])
        self.assertEqual(result.context[0].chunk.text,self.c.chunk.text)

    def test_unauthorized_graph_never_reaches_assessment(self):
        self.r.retrieve.return_value=self.result(self.explanation(uuid4()))
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        with self.assertRaises(AccessDenied):
            self.run_agent()
        self.assertEqual(self.llm.structured.call_count,1)

    def test_followup_can_add_graph_without_new_chunk(self):
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.explanation())]
        self.r.reranker.rerank.return_value=[RankedPassage(0,.9)]
        self.llm.structured.side_effect=[self.p,self.action("graph_search",targets=[
            {"entity_type":"Component","identifier":"Example Service"}]),self.action("sufficient"),self.verified]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual(len(result.context),1)
        self.assertTrue(result.context[0].paths)

    def test_sufficient_rejects_duplicate_reference(self):
        support=self.action("sufficient").support
        assessment=self.action("sufficient").model_copy(update={"support":support*2})
        self.llm.structured.side_effect=[self.p,assessment]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")
        self.assertEqual(self.llm.structured.call_count,2)

    def test_verifier_receives_only_cited_original_sources(self):
        self.r.retrieve.return_value=self.result(self.c,self.other)
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        self.assertTrue(self.run_agent().sufficient)
        packet=json.loads(self.llm.structured.call_args.args[0][1]["content"])
        self.assertEqual(packet["excerpts"],[{"evidence":1,"text":"Evidence"}])
        self.assertEqual(packet["draft"],"Supported answer")

    def test_verifier_rejects_incomplete_or_unsupported(self):
        for verdict in ("incomplete","unsupported"):
            with self.subTest(verdict=verdict):
                self.llm.structured.side_effect=[self.p,self.action("sufficient"),
                    Verification(reason="Draft does not answer question",verdict=verdict)]
                result=self.run_agent()
                self.assertFalse(result.sufficient)
                self.assertEqual(result.stop_reason,"insufficient")

    def test_verification_failure_is_not_sufficient(self):
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),ModelResponseError()]
        self.assertEqual(self.run_agent().stop_reason,"verification_failed")

    def test_scope_change_during_verification(self):
        def changed(*args,**kwargs):
            self.r.recheck.side_effect=AccessDenied()
            return self.verified
        answers=iter([self.p,self.action("sufficient")])
        def respond(*args,**kwargs):
            try:
                return next(answers)
            except StopIteration:
                return changed()
        self.llm.structured.side_effect=respond
        with self.assertRaises(AccessDenied):
            self.run_agent()

    def test_sufficient_requires_valid_evidence_id(self):
        assessment=self.action("sufficient").model_copy(update={
            "support":[self.action("sufficient").support[0].model_copy(update={"evidence":2})]})
        self.llm.structured.side_effect=[self.p,assessment]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")

    def test_sufficient_requires_complete_draft(self):
        for update in ({"draft_answer":""},{"support":[]},{"missing_information":"Missing cause"}):
            with self.subTest(update=update):
                self.llm.structured.side_effect=[self.p,self.action("sufficient").model_copy(update=update)]
                self.assertFalse(self.run_agent().sufficient)

    def test_assessments_retained_for_operator(self):
        self.llm.structured.side_effect=[self.p,self.action("vector_search","refined"),
                                       self.action("sufficient"),self.verified]
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        result=self.run_agent()
        self.assertEqual([a.next_action for a in result.assessments],["vector_search","sufficient"])

    def test_followup(self):
        self.llm.structured.side_effect=[self.p,self.action("vector_search","refined"),
                                       self.action("sufficient"),self.verified]
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual(len(result.context),2)
        self.assertFalse(self.r.retrieve.call_args.kwargs["graph_enabled"])

    def test_no_progress(self):
        self.llm.structured.side_effect=[self.p,self.action("vector_search","refined")]
        result=self.run_agent()
        self.assertEqual(result.stop_reason,"no_progress")
        self.assertEqual(result.followups,1)

    def test_exhausted(self):
        self.agent=EvidenceAgent(self.r,self.llm,max_followups=0)
        self.llm.structured.side_effect=[self.p,self.action("vector_search","refined")]
        self.assertEqual(self.run_agent().stop_reason,"iteration_limit")
        self.r.retrieve.assert_called_once()

    def test_invalid_action(self):
        with self.assertRaises(ValueError):
            self.action("sql","select")

    def test_model_failure(self):
        self.llm.structured.side_effect=[self.p,ModelResponseError()]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")

    def test_stage_generation_budgets(self):
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        self.assertTrue(self.run_agent().sufficient)
        self.assertEqual([(c.args[1].__name__,c.kwargs["max_tokens"])
                          for c in self.llm.structured.call_args_list],
                         [("Plan",512),("Assessment",1024),("Verification",256)])

    def test_assessment_failure_diagnostic(self):
        self.llm.structured.side_effect=[self.p,ModelResponseError("private",
            code="incomplete_generation",details={"finish_reason":"length","completion_tokens":768})]
        result=self.run_agent()
        self.assertEqual(result.stop_reason,"assessment_failed")
        event=result.model_errors[0]
        self.assertEqual(event["stage"],"Assessment")
        self.assertEqual(event["code"],"incomplete_generation")
        self.assertEqual(event["completion_tokens"],768)
        self.assertNotIn("private",repr(event))

    def test_model_retry_diagnostic(self):
        self.llm.structured.side_effect=[ModelUnavailable(code="read_timeout"),
            self.p,self.action("insufficient")]
        result=self.run_agent()
        self.assertEqual(result.stop_reason,"insufficient")
        self.assertEqual(result.model_errors[0]["stage"],"Plan")
        self.assertEqual(result.model_errors[0]["attempt"],1)

    def test_scope_change(self):
        def changed(*args,**kwargs):
            self.r.recheck.side_effect=AccessDenied()
            return self.p
        self.llm.structured.side_effect=changed
        with self.assertRaises(AccessDenied):
            self.run_agent()
        self.r.retrieve.assert_not_called()

    def test_empty_context_cannot_be_sufficient(self):
        self.r.retrieve.return_value=self.result()
        self.llm.structured.side_effect=[self.p,self.action("sufficient"),self.verified]
        self.assertFalse(self.run_agent().sufficient)


if __name__=="__main__":
    unittest.main()
