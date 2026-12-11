"""Run with python -m unittest discover -s tests -p test_graph_models.py."""
import unittest
from uuid import uuid4
from pydantic import ValidationError
from app.graph_models import NodeRef, Fact, ChunkInput, VersionGraph


class GraphModelsTest(unittest.TestCase):
    def setUp(self):
        self.doc = uuid4()
        self.component = NodeRef(kind="Component", key="report-service")
        self.decision = NodeRef(kind="Decision", key="ADR-017")
        self.fact = Fact(kind="HAS_DECISION", source_ordinal=0,
                         subject=self.component, target=self.decision)

    def batch(self, **kwargs):
        data = dict(project_id="reporthub", document_id=self.doc, version=1,
                    acl_revision=0, allowed_roles=("developer",),
                    chunks=(ChunkInput(ordinal=0,text="fixture",locator="p1"),),
                    facts=(self.fact,))
        return VersionGraph(**(data | kwargs))

    def test_deterministic_ids_and_identity_evidence(self):
        a, b = self.batch(), self.batch()
        self.assertEqual(a.evidence(), b.evidence())
        self.assertEqual({x.kind for x in a.evidence()},
                         {"HAS_CHUNK","MENTIONS","REFERENCES","HAS_DECISION"})
        self.assertNotEqual(a.chunk_ref(0), self.batch(version=2).chunk_ref(0))

    def test_cross_project_ids(self):
        self.assertNotEqual(self.batch().chunk_ref(0),
                            self.batch(project_id="another").chunk_ref(0))

    def test_duplicate_facts_dedup(self):
        self.assertEqual(self.batch().evidence(), self.batch(facts=(self.fact,self.fact)).evidence())

    def test_missing_source(self):
        with self.assertRaises(ValidationError):
            self.batch(facts=(Fact(kind="EXPLAINS",source_ordinal=9,target=self.decision),))

    def test_invalid_endpoint(self):
        with self.assertRaises(ValidationError):
            Fact(kind="MENTIONS",source_ordinal=0,target=self.decision)

    def test_ambiguous_decision(self):
        with self.assertRaises(ValidationError):
            NodeRef(kind="Decision",key="ADR-01?")

    def test_missing_interaction(self):
        with self.assertRaises(ValidationError):
            Fact(kind="DEPENDS_ON",source_ordinal=0,subject=self.component,
                 target=NodeRef(kind="Component",key="rabbitmq"))

    def test_empty_acl(self):
        with self.assertRaises(ValidationError):
            self.batch(allowed_roles=())

    def test_duplicate_chunk_ordinal(self):
        with self.assertRaises(ValidationError):
            self.batch(chunks=self.batch().chunks * 2)


if __name__ == "__main__":
    unittest.main()
