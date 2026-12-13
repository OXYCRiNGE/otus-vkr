import unittest
from unittest.mock import Mock
from uuid import uuid4
from app.agent.workflow import EvidenceAgent, Plan, Assessment
from app.graph_models import StoredChunk
from app.retrieval.search import Candidate, RetrievalResult, SearchLimits
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AccessDenied
from app.models.reranker import RankedPassage
from app.models.transport import ModelResponseError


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

    def result(self,*chunks):
        return RetrievalResult(chunks,chunks,0,0,self.scope)

    def action(self,action,query="",targets=None):
        return Assessment(next_action=action,query=query,search_targets=targets or [])

    def run_agent(self):
        return self.agent.run("identity","project","why?")

    def test_sufficient(self):
        self.llm.structured.side_effect=[self.p,self.action("sufficient")]
        result=self.run_agent()
        self.assertTrue(result.sufficient)
        self.assertEqual(result.trace,("plan","initial_hybrid","assess"))
        self.assertTrue(self.r.retrieve.call_args.kwargs["graph_enabled"])

    def test_followup(self):
        self.llm.structured.side_effect=[self.p,self.action("vector_search","refined"),
                                       self.action("sufficient")]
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
        self.llm.structured.side_effect=[self.p,self.action("sufficient")]
        self.assertFalse(self.run_agent().sufficient)


if __name__=="__main__":
    unittest.main()
