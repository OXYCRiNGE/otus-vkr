import unittest
from uuid import uuid4
from app.graph_models import NodeRef, GraphHop, StoredChunk
from app.retrieval.search import Candidate
from app.retrieval.rerank_context_probe import contextual_passage


class ContextProbeTest(unittest.TestCase):
    def setUp(self):
        doc,cid,other=uuid4(),uuid4(),uuid4()
        self.c=Candidate(StoredChunk(chunk_id=str(cid),document_id=doc,
            version=1,text="Original source text",locator="fixture"))
        component=NodeRef(kind="Component",key="Service")
        decision=NodeRef(kind="Decision",key="ADR-123")
        self.a=GraphHop(evidence_id="a",kind="HAS_DECISION",start=component,end=decision,
                        source_chunk_id=str(other),document_id=doc,version=1)
        self.b=GraphHop(evidence_id="b",kind="EXPLAINS",start=NodeRef(kind="Chunk",key=str(cid)),
                        end=decision,source_chunk_id=str(cid),document_id=doc,version=1)

    def test_no_graph(self):
        self.assertEqual(contextual_passage(self.c),self.c.chunk.text)

    def test_keeps_direction_and_source(self):
        self.c.paths=[(self.a,self.b)]
        text=contextual_passage(self.c)
        self.assertIn("Service -HAS_DECISION-> ADR-123",text)
        self.assertIn("Chunk -EXPLAINS-> ADR-123",text)
        self.assertTrue(text.endswith(self.c.chunk.text))

    def test_wrong_source_ignored(self):
        self.c.paths=[(self.a,)]
        self.assertEqual(contextual_passage(self.c),self.c.chunk.text)

    def test_budget_no_truncation(self):
        self.c.paths=[(self.a,self.b)]
        self.assertEqual(contextual_passage(self.c,max_graph_bytes=5),self.c.chunk.text)


if __name__=="__main__":
    unittest.main()
