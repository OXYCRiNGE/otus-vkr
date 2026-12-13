import unittest
from uuid import uuid4
from unittest.mock import Mock
from app.graph_models import NodeRef, GraphHop, StoredChunk
from app.security.access_scope import AccessScope, AuthorizedVersion
from app.security.authorization import AccessDenied
from app.repositories.vector import VectorHit
from app.models.reranker import RankedPassage
from app.retrieval.search import RetrievalService, SearchTarget, SearchLimits
from app.retrieval.contextual_ranking import INSTRUCTION


class HybridTest(unittest.TestCase):
    def setUp(self):
        self.doc,self.other,self.cid,self.reason = [uuid4() for _ in range(4)]
        self.component=NodeRef(kind="Component",key="Report Service")
        self.decision=NodeRef(kind="Decision",key="ADR-017")
        self.chunk=StoredChunk(chunk_id=str(self.cid),document_id=self.doc,version=1,text="Architecture",locator="image")
        self.rationale=StoredChunk(chunk_id=str(self.reason),document_id=self.other,version=1,text="Timeout",locator="page")
        self.scope=AccessScope(uuid4(),"reporthub",("developer",),
            (AuthorizedVersion(self.doc,1,0),AuthorizedVersion(self.other,1,0)))
        self.auth,self.graph,self.vector,self.emb,self.rank=Mock(),Mock(),Mock(),Mock(),Mock()
        self.auth.current_scope.return_value=self.scope
        self.graph.lookup_entity.side_effect=lambda i,p,r:r
        self.graph.get_chunk.side_effect=lambda i,p,c:{str(self.cid):self.chunk,str(self.reason):self.rationale}.get(c)
        self.vector.search.return_value=[VectorHit(chunk_id=self.cid,document_id=self.doc,version=1,score=.9)]
        self.emb.embed_query.return_value=[1,0]
        self.rank.rerank.side_effect=lambda q,docs,k,**kwargs:[RankedPassage(i,1/(i+1)) for i in range(k)]
        self.edge=GraphHop(evidence_id="e1",kind="HAS_DECISION",start=self.component,end=self.decision,
                           source_chunk_id=str(self.cid),document_id=self.doc,version=1)
        self.explanation=GraphHop(evidence_id="e2",kind="EXPLAINS",start=NodeRef(kind="Chunk",key=str(self.reason)),
                            end=self.decision,source_chunk_id=str(self.reason),document_id=self.other,version=1)
        self.graph.neighbors.side_effect=lambda i,p,r,**kw:{
            self.component:[self.edge],self.decision:[self.edge,self.explanation],
            self.explanation.start:[self.explanation]}.get(r,[])
        self.service=RetrievalService(self.auth,self.graph,self.vector,self.emb,self.rank)
        self.target=SearchTarget(entity_type="Component",identifier="ReportService")

    def run_search(self,**kwargs):
        return self.service.retrieve("identity","reporthub","why?",targets=(self.target,),**kwargs)

    def test_bfs_and_dedup(self):
        result=self.run_search()
        self.assertEqual(len(result.candidates),2)
        self.assertEqual(result.edges,2)
        first,second=result.candidates
        self.assertEqual(first.retrieval_methods,{"vector","graph"})
        self.assertEqual(second.graph_distance,2)
        self.assertEqual(second.paths[0],(self.edge,self.explanation))
        self.assertEqual(second.paths[0][-1].start.key,str(self.reason))
        self.assertEqual(len(result.context),2)

    def test_vector_only(self):
        result=self.run_search(graph_enabled=False)
        self.assertEqual(len(result.candidates),1)
        self.graph.neighbors.assert_not_called()

    def test_graph_context_used_only_for_ranking(self):
        result=self.run_search()
        args,kwargs=self.rank.rerank.call_args
        self.assertEqual(kwargs["instruction"],INSTRUCTION)
        self.assertIn("Report Service -HAS_DECISION-> ADR-017",args[1][1])
        self.assertIn("Chunk -EXPLAINS-> ADR-017",args[1][1])
        self.assertEqual(result.context[1].chunk.text,"Timeout")
        self.assertEqual(args[2],2)

    def test_vector_only_uses_same_instruction_without_graph(self):
        self.run_search(graph_enabled=False)
        args,kwargs=self.rank.rerank.call_args
        self.assertEqual(args[1],["Architecture"])
        self.assertEqual(kwargs["instruction"],INSTRUCTION)

    def test_legacy_diagnostic_unchanged(self):
        self.run_search(contextual_ranking=False)
        args,kwargs=self.rank.rerank.call_args
        self.assertEqual(args[1],["Architecture","Timeout"])
        self.assertEqual(kwargs,{})

    def test_scope_change_during_ranking_discards_context(self):
        def changed(*args,**kwargs):
            self.auth.current_scope.return_value=AccessScope(self.scope.user_id,"reporthub",
                ("developer",),(AuthorizedVersion(self.doc,1,0),))
            return [RankedPassage(0,.9),RankedPassage(1,.8)]
        self.rank.rerank.side_effect=changed
        with self.assertRaises(AccessDenied):
            self.run_search()

    def test_private_edge_fail_closed(self):
        self.auth.current_scope.return_value=AccessScope(self.scope.user_id,"reporthub",("employee",),
                                                         (AuthorizedVersion(self.doc,1,0),))
        with self.assertRaises(AccessDenied):
            self.run_search()
        self.rank.rerank.assert_not_called()

    def test_scope_change_before_rerank(self):
        def changed(*args,**kwargs):
            self.auth.current_scope.return_value=AccessScope(self.scope.user_id,"reporthub",("developer",),())
            return self.rationale
        old=self.graph.get_chunk.side_effect
        self.graph.get_chunk.side_effect=lambda i,p,c:changed() if c==str(self.reason) else old(i,p,c)
        with self.assertRaises(AccessDenied):
            self.run_search()
        self.rank.rerank.assert_not_called()

    def test_depth_limit(self):
        self.service.limits=SearchLimits(graph_max_depth=1)
        result=self.run_search()
        self.assertEqual(result.edges,1)
        self.assertEqual(len(result.candidates),1)

    def test_invalid_relation_filter(self):
        with self.assertRaises(ValueError):
            self.run_search(relation_types=["DELETE"])
        self.emb.embed_query.assert_not_called()

    def test_document_scope(self):
        hidden=SearchTarget(entity_type="Document",identifier=str(uuid4()))
        self.assertIsNone(self.service.lookup("identity","reporthub",hidden))
        self.graph.lookup_entity.assert_not_called()
        visible=SearchTarget(entity_type="Document",identifier=str(self.doc))
        self.assertEqual(self.service.lookup("identity","reporthub",visible).version,1)

    def test_unknown_alias(self):
        self.assertIsNone(self.service.lookup("identity","reporthub",
                            SearchTarget(entity_type="Component",identifier="unknown")))
        self.graph.lookup_entity.assert_not_called()


if __name__=="__main__":
    unittest.main()
