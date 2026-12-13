import unittest
import json
from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4
from app.agent.workflow import EvidenceAgent, Plan, Draft, EvidenceSelection, SearchDecision, Verification, QuestionCoverage, VectorSearchDecision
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
        self.covered=QuestionCoverage(verdict="complete")

    def result(self,*chunks):
        return RetrievalResult(chunks,chunks,0,0,self.scope)

    def action(self,action,query="",targets=None):
        return SearchDecision(next_action=action,query=query,search_targets=targets or [])

    def success(self,ids=(1,)):
        return [Draft(draft_answer="Supported answer"),
                EvidenceSelection(evidence_ids=list(ids)),self.verified,self.covered]

    def missing(self,action="insufficient",query="",targets=None):
        return [Draft(draft_answer=""),self.action(action,query,targets)]

    def run_agent(self):
        return self.agent.run("identity","project","why?")

    def test_sufficient(self):
        self.llm.structured.side_effect=[self.p,*self.success()]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.trace,("plan","initial_hybrid","assess","select_evidence","verify","coverage"))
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
        self.llm.structured.side_effect=[self.p,*self.success()]
        result=self.run_agent()
        packet=json.loads(self.llm.structured.call_args_list[-2].args[0][1]["content"])
        excerpt=packet["excerpts"][0]
        self.assertEqual(excerpt["text"],self.c.chunk.text)
        self.assertIn("Example Service -HAS_DECISION-> ADR-123",excerpt["graph_context"])
        self.assertIn("Chunk -EXPLAINS-> ADR-123",excerpt["graph_context"])
        self.assertEqual(result.context[0].chunk.text,self.c.chunk.text)

    def test_unauthorized_graph_never_reaches_assessment(self):
        self.r.retrieve.return_value=self.result(self.explanation(uuid4()))
        self.llm.structured.side_effect=[self.p,*self.success()]
        with self.assertRaises(AccessDenied):
            self.run_agent()
        self.assertEqual(self.llm.structured.call_count,1)

    def test_followup_can_add_graph_without_new_chunk(self):
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.explanation())]
        self.r.reranker.rerank.return_value=[RankedPassage(0,.9)]
        self.llm.structured.side_effect=[self.p,*self.missing("graph_search",targets=[
            {"entity_type":"Component","identifier":"Example Service"}]),*self.success()]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual(len(result.context),1)
        self.assertTrue(result.context[0].paths)

    def test_sufficient_rejects_duplicate_reference(self):
        self.llm.structured.side_effect=[self.p,*self.success((1,1))]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")
        self.assertEqual(self.llm.structured.call_count,3)

    def test_verifier_receives_only_cited_original_sources(self):
        self.r.retrieve.return_value=self.result(self.c,self.other)
        self.llm.structured.side_effect=[self.p,*self.success()]
        self.assertTrue(self.run_agent().sufficient)
        packet=json.loads(self.llm.structured.call_args_list[-2].args[0][1]["content"])
        self.assertEqual(packet["excerpts"],[{"evidence":1,"text":"Evidence"}])
        self.assertEqual(packet["draft"],"Supported answer")

    def test_verifier_rejects_incomplete_or_unsupported(self):
        for verdict in ("incomplete","unsupported"):
            with self.subTest(verdict=verdict):
                self.llm.structured.side_effect=[self.p,*self.success()[:2],
                    Verification(reason="Draft does not answer question",verdict=verdict),
                    self.action("insufficient")]
                result=self.run_agent()
                self.assertFalse(result.sufficient)
                self.assertEqual(result.stop_reason,"insufficient")

    def test_verification_failure_is_not_sufficient(self):
        self.llm.structured.side_effect=[self.p,*self.success()[:2],ModelResponseError()]
        self.assertEqual(self.run_agent().stop_reason,"verification_failed")

    def test_scope_change_during_verification(self):
        def changed(*args,**kwargs):
            self.r.recheck.side_effect=AccessDenied()
            return self.verified
        answers=iter([self.p,*self.success()[:2]])
        def respond(*args,**kwargs):
            try:
                return next(answers)
            except StopIteration:
                return changed()
        self.llm.structured.side_effect=respond
        with self.assertRaises(AccessDenied):
            self.run_agent()

    def test_sufficient_requires_valid_evidence_id(self):
        self.llm.structured.side_effect=[self.p,*self.success((2,))]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")

    def test_coverage_receives_question_and_draft_only(self):
        self.llm.structured.side_effect=[self.p,*self.success()]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        packet=json.loads(self.llm.structured.call_args.args[0][1]["content"])
        self.assertEqual(packet,{"question":"why?","draft":"Supported answer"})
        self.assertEqual(result.coverage[-1].verdict,"complete")

    def test_supported_but_nonresponsive_draft_is_rejected(self):
        self.llm.structured.side_effect=[self.p,*self.success()[:3],
            QuestionCoverage(verdict="missing"),self.action("insufficient")]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason,"insufficient")
        self.assertEqual(result.verifications[-1].verdict,"supported")
        self.assertEqual(result.coverage[-1].verdict,"missing")

    def test_coverage_rejection_can_recover_by_search(self):
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        self.llm.structured.side_effect=[self.p,*self.success()[:3],
            QuestionCoverage(verdict="missing"),self.action("vector_search","refined"),
            *self.success((2,))]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual([v.verdict for v in result.coverage],["missing","complete"])

    def test_coverage_model_failure_is_not_sufficiency(self):
        self.llm.structured.side_effect=[self.p,*self.success()[:3],ModelResponseError()]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason,"verification_failed")
        self.assertEqual(result.model_errors[-1]["stage"],"QuestionCoverage")

    def test_empty_draft_routes_to_refinement(self):
        self.llm.structured.side_effect=[self.p,*self.missing()]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.trace,("plan","initial_hybrid","assess","refine"))
        self.assertEqual(result.stop_reason,"insufficient")

    def test_empty_selection_routes_to_refinement(self):
        self.llm.structured.side_effect=[self.p,Draft(draft_answer="Unverified answer"),
            EvidenceSelection(evidence_ids=[]),self.action("insufficient")]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason,"insufficient")
        self.assertEqual(result.trace,("plan","initial_hybrid","assess","select_evidence","refine"))
        self.assertEqual(result.assessments[-1].support,[])
        self.assertEqual(result.verifications,())

    def test_empty_selection_can_recover_by_search(self):
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        self.llm.structured.side_effect=[self.p,Draft(draft_answer="Unsupported draft"),
            EvidenceSelection(evidence_ids=[]),self.action("vector_search","refined"),*self.success()]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual(len(result.assessments),2)
        self.assertEqual(result.assessments[-1].draft_answer,"Supported answer")
        self.assertEqual([s.evidence for s in result.assessments[-1].support],[1])

    def test_rejected_draft_can_recover_by_search(self):
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        self.llm.structured.side_effect=[self.p,*self.success()[:2],
            Verification(reason="Missing cause",verdict="incomplete"),
            self.action("vector_search","refined"),*self.success((2,))]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual([v.verdict for v in result.verifications],["incomplete","supported"])
        self.assertEqual([s.evidence for s in result.assessments[-1].support],[2])

    def test_selection_failure_is_not_sufficiency(self):
        self.llm.structured.side_effect=[self.p,Draft(draft_answer="Draft"),ModelResponseError()]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason,"assessment_failed")
        self.assertEqual(result.model_errors[0]["stage"],"EvidenceSelection")

    def test_refinement_failure_is_not_sufficiency(self):
        self.llm.structured.side_effect=[self.p,Draft(draft_answer=""),ModelResponseError()]
        result=self.run_agent()
        self.assertFalse(result.sufficient)
        self.assertEqual(result.stop_reason,"assessment_failed")
        self.assertEqual(result.model_errors[0]["stage"],"SearchDecision")

    def test_assessments_retained_for_operator(self):
        self.llm.structured.side_effect=[self.p,*self.missing("vector_search","refined"),*self.success()]
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        result=self.run_agent()
        self.assertEqual([a.next_action for a in result.assessments],["vector_search","sufficient"])

    def test_followup(self):
        self.llm.structured.side_effect=[self.p,*self.missing("vector_search","refined"),*self.success()]
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.followups,1)
        self.assertEqual(len(result.context),2)
        self.assertFalse(self.r.retrieve.call_args.kwargs["graph_enabled"])

    def test_no_progress(self):
        self.llm.structured.side_effect=[self.p,*self.missing("vector_search","refined")]
        result=self.run_agent()
        self.assertEqual(result.stop_reason,"no_progress")
        self.assertEqual(result.followups,1)

    def test_exhausted(self):
        self.agent=EvidenceAgent(self.r,self.llm,max_followups=0)
        self.llm.structured.side_effect=[self.p,Draft(draft_answer="")]
        self.assertEqual(self.run_agent().stop_reason,"iteration_limit")
        self.r.retrieve.assert_called_once()

    def test_invalid_action(self):
        with self.assertRaises(ValueError):
            self.action("sql","select")

    def test_model_failure(self):
        self.llm.structured.side_effect=[self.p,ModelResponseError()]
        self.assertEqual(self.run_agent().stop_reason,"assessment_failed")

    def test_stage_generation_budgets(self):
        self.llm.structured.side_effect=[self.p,*self.success()]
        self.assertTrue(self.run_agent().sufficient)
        self.assertEqual([(c.args[1].__name__,c.kwargs["max_tokens"])
                          for c in self.llm.structured.call_args_list],
                         [("Plan",512),("Draft",512),("EvidenceSelection",128),("Verification",256),("QuestionCoverage",64)])

    def test_assessment_failure_diagnostic(self):
        self.llm.structured.side_effect=[self.p,ModelResponseError("private",
            code="incomplete_generation",details={"finish_reason":"length","completion_tokens":768})]
        result=self.run_agent()
        self.assertEqual(result.stop_reason,"assessment_failed")
        event=result.model_errors[0]
        self.assertEqual(event["stage"],"Draft")
        self.assertEqual(event["code"],"incomplete_generation")
        self.assertEqual(event["completion_tokens"],768)
        self.assertNotIn("private",repr(event))

    def test_model_retry_diagnostic(self):
        self.llm.structured.side_effect=[ModelUnavailable(code="read_timeout"),
            self.p,*self.missing()]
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

    def test_vector_only_initial_disables_graph_and_targets(self):
        self.agent=EvidenceAgent(self.r,self.llm,vector_only=True)
        plan=Plan(query="query",search_targets=[{"entity_type":"Component","identifier":"Example Service"}])
        self.llm.structured.side_effect=[plan,*self.success()]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.trace[1],"initial_vector")
        self.assertFalse(self.r.retrieve.call_args.kwargs["graph_enabled"])
        self.assertEqual(self.r.retrieve.call_args.kwargs["targets"],())
        self.r.lookup.assert_not_called()

    def test_vector_only_followup_uses_restricted_schema(self):
        self.agent=EvidenceAgent(self.r,self.llm,vector_only=True)
        self.r.retrieve.side_effect=[self.result(self.c),self.result(self.other)]
        self.llm.structured.side_effect=[self.p,Draft(draft_answer=""),
            VectorSearchDecision(next_action="vector_search",query="refined",search_targets=[]),
            *self.success()]
        self.assertTrue(self.run_agent().sufficient)
        self.assertIs(self.llm.structured.call_args_list[2].args[1],VectorSearchDecision)
        self.assertTrue(all(not c.kwargs["graph_enabled"] for c in self.r.retrieve.call_args_list))
        self.r.lookup.assert_not_called()

    def test_vector_only_schema_rejects_graph(self):
        with self.assertRaises(ValueError):
            VectorSearchDecision(next_action="graph_search",query="",search_targets=[])
        with self.assertRaises(ValueError):
            VectorSearchDecision(next_action="vector_search",query="query",
                search_targets=[{"entity_type":"Decision","identifier":"ADR-123"}])

    def test_empty_context_cannot_be_sufficient(self):
        self.r.retrieve.return_value=self.result()
        self.llm.structured.side_effect=[self.p]
        self.assertFalse(self.run_agent().sufficient)
        self.assertEqual(self.llm.structured.call_count,1)


if __name__=="__main__":
    unittest.main()
