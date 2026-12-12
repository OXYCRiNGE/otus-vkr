import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
from app.graph_models import Fact, NodeRef
from app.ingestion.contracts import Source, RegisteredSource, BlockDraft
from app.ingestion.extraction import AcceptedCandidate, ExtractionResult
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES
from app.ingestion.judge import JudgedCandidate, JudgeOutput
from app.ingestion.visual import VisualInput, VisualObservation, VisualResult
from app.ingestion.batch import BatchBuilder, BatchError


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.source = Source(project_id="reporthub", source_type="file",
            source_instance="demo", external_id="test", filename="test.md",
            allowed_roles=("developer",), content=b"Report Service stores CSV in PostgreSQL.")
        self.meta = RegisteredSource(project_id="reporthub", document_id=uuid4(),
            source_type="file", version=1, acl_revision=0, allowed_roles=("developer",),
            file_ref="fixture", content_hash=self.source.content_hash, pipeline_version="v1")
        models = SimpleNamespace(llm=None, vision=SimpleNamespace(llm=None),
            embedding=Mock())
        models.embedding.embed_documents.side_effect = lambda texts: [[1.0, 2.0] for _ in texts]
        self.builder = BatchBuilder(models, EntityResolver(REPORTHUB_ALIASES, []), 2)
        self.builder.extractor = Mock()
        self.builder.judge = Mock()
        self.builder.extractor.extract.side_effect = self.extract
        self.builder.judge.review_text.side_effect = self.review_text
        self.builder.judge.review_image.side_effect = self.review_image
        self.verdict = "SUPPORTED"

    def extract(self, text, ordinal, **kwargs):
        f = Fact(kind="DEPENDS_ON", source_ordinal=ordinal,
            subject=NodeRef(kind="Component", key="Report Service"),
            target=NodeRef(kind="Component", key="PostgreSQL"), interaction_type="writes_to")
        return ExtractionResult((AcceptedCandidate(f, text),), 0)

    def review_text(self, candidates, text, ordinal):
        return tuple(JudgedCandidate(c, JudgeOutput(verdict=self.verdict, reason="test"))
                     for c in candidates)

    def review_image(self, candidates, image, observation, ordinal):
        return self.review_text(candidates, observation.result.description, ordinal)

    def test_text_batch(self):
        b = self.builder.build(self.meta, self.source)
        self.assertEqual(len(b.graph.chunks), 1)
        self.assertEqual(len(b.graph.facts), 1)
        self.assertEqual(set(b.embeddings), {0})
        self.assertEqual(b.graph.allowed_roles, self.meta.allowed_roles)
        self.assertEqual(b.reports[0]["review"][0]["result"]["verdict"], "SUPPORTED")
        self.assertEqual(b.graph.chunks[0].text, self.source.content.decode())

    def test_uncertain_fact_not_published(self):
        self.verdict = "UNCERTAIN"
        b = self.builder.build(self.meta, self.source)
        self.assertEqual(b.graph.facts, ())
        self.assertEqual(len(b.graph.chunks), 1)
        self.assertEqual(b.reports[0]["review"][0]["result"]["verdict"], "UNCERTAIN")

    def test_snapshot_mismatch(self):
        with self.assertRaises(BatchError):
            self.builder.build(self.meta.model_copy(update={"allowed_roles": ("employee",)}), self.source)

    def test_embedding_count(self):
        self.builder.models.embedding.embed_documents.side_effect = lambda texts: []
        with self.assertRaises(BatchError):
            self.builder.build(self.meta, self.source)

    def test_visual_batch_only_reviewed_proposition(self):
        draft = BlockDraft(kind="visual", text="", location="image:0", extraction_method="visual_pending")
        text = "Report Service stores CSV in PostgreSQL. Unverified claim."
        def prepare(source, parsed, block):
            return VisualInput(block_id=block.block_id, location=block.location,
                original_ref=block.original_ref, png=b"x", width=1, height=1, image_sha256="hash")
        def observation(image, model):
            return VisualObservation(block_id=image.block_id, location=image.location,
                original_ref=image.original_ref, image_sha256=image.image_sha256,
                result=VisualResult(description=text))
        with patch("app.ingestion.batch.parse_source", return_value=(draft,)), \
             patch("app.ingestion.batch.prepare_visual", side_effect=prepare), \
             patch("app.ingestion.batch.observe", side_effect=observation):
            b = self.builder.build(self.meta, self.source)
            self.assertEqual(len(b.graph.chunks), 1)
            self.assertEqual(b.graph.facts[0].source_ordinal, 0)
            self.assertNotIn("Unverified claim", b.graph.chunks[0].text)
            self.assertEqual(b.reports[0]["mapping"][0]["ordinal"], 0)
            self.verdict = "UNSUPPORTED"
            with self.assertRaises(BatchError):
                self.builder.build(self.meta, self.source)


if __name__ == "__main__":
    unittest.main()
