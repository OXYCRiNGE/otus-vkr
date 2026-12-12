import unittest
from uuid import uuid4
from app.graph_models import Fact, NodeRef
from app.ingestion.extraction import AcceptedCandidate
from app.ingestion.resolution import EntityResolver, REPORTHUB_ALIASES
from app.ingestion.visual import VisualInput, VisualObservation, VisualResult
from app.ingestion.judge import FactJudge, JudgeOutput, IDENTITY_SYSTEM
from app.models.transport import ModelUnavailable


TEXT = "ReportService хранит CSV в PostgreSQL"


class Stub:
    def __init__(self, verdict="SUPPORTED"):
        self.verdict = verdict
        self.calls = []

    def structured(self, messages, output_type, max_tokens):
        self.calls.append(messages)
        return output_type(verdict=self.verdict, reason="test reason")


class FactJudgeTest(unittest.TestCase):
    def setUp(self):
        f = Fact(kind="DEPENDS_ON", source_ordinal=1,
            subject=NodeRef(kind="Component", key="ReportService"),
            target=NodeRef(kind="Component", key="PostgreSQL"), interaction_type="writes_to")
        r = EntityResolver(REPORTHUB_ALIASES, [])
        self.candidate = r.resolve("reporthub", [AcceptedCandidate(f, TEXT)]).resolved[0]
        self.llm, self.vlm = Stub(), Stub()
        self.judge = FactJudge(self.llm, self.vlm)
        self.image = VisualInput(block_id=uuid4(), location="image:0", original_ref="fixture",
                                 png=b"fixture", width=1, height=1, image_sha256="hash")
        self.obs = VisualObservation(block_id=self.image.block_id, location=self.image.location,
            original_ref=self.image.original_ref, image_sha256=self.image.image_sha256,
            result=VisualResult(description=TEXT))

    def test_text_supported(self):
        result = self.judge.text(self.candidate, TEXT, 1)
        self.assertEqual(result.result.verdict, "SUPPORTED")
        self.assertIn("ReportService", self.llm.calls[0][1]["content"])
        self.assertEqual(result.candidate.fact.subject.key, "Report Service")

    def test_text_negative_verdicts(self):
        for verdict in ("UNSUPPORTED", "UNCERTAIN"):
            self.llm.verdict = verdict
            self.assertEqual(self.judge.text(self.candidate, TEXT, 1).result.verdict, verdict)

    def test_wrong_ordinal(self):
        self.assertEqual(self.judge.text(self.candidate, TEXT, 2).result.verdict, "UNCERTAIN")
        self.assertEqual(self.llm.calls, [])

    def test_missing_quote(self):
        self.assertEqual(self.judge.text(self.candidate, "Other text", 1).result.verdict, "UNCERTAIN")
        self.assertEqual(self.llm.calls, [])

    def test_unavailable(self):
        class Broken:
            def structured(self, *args, **kwargs):
                raise ModelUnavailable("private upstream content")
        result = FactJudge(Broken(), self.vlm).text(self.candidate, TEXT, 1)
        self.assertEqual(result.result.verdict, "UNCERTAIN")
        self.assertNotIn("private", result.result.reason)

    def test_invalid_response(self):
        class Broken:
            def structured(self, *args, **kwargs):
                return {"verdict": "YES", "reason": "invalid"}
        self.assertEqual(FactJudge(Broken(), self.vlm).text(self.candidate, TEXT, 1).result.verdict,
                         "UNCERTAIN")

    def test_visual_original(self):
        result = self.judge.image(self.candidate, self.image, self.obs, 1)
        self.assertEqual(result.result.verdict, "SUPPORTED")
        self.assertEqual(self.llm.calls, [])
        content = self.vlm.calls[0][1]["content"]
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn(TEXT, content[1]["text"])

    def test_visual_mismatch(self):
        obs = self.obs.model_copy(update={"image_sha256": "different"})
        self.assertEqual(self.judge.image(self.candidate, self.image, obs, 1).result.verdict, "UNCERTAIN")
        self.assertEqual(self.vlm.calls, [])

    def test_visual_uncertain(self):
        obs = self.obs.model_copy(update={"result": VisualResult(description=TEXT, uncertainties=("ADR unclear",))})
        self.assertEqual(self.judge.image(self.candidate, self.image, obs, 1).result.verdict, "UNCERTAIN")
        self.assertEqual(self.vlm.calls, [])

    def test_schema_verdict(self):
        with self.assertRaises(ValueError):
            JudgeOutput(verdict="YES", reason="not allowed")


    def mention(self, name="ReportService", ordinal=1, evidence=None):
        f = Fact(kind="MENTIONS", source_ordinal=ordinal,
                 target=NodeRef(kind="Component", key=name))
        r = EntityResolver(REPORTHUB_ALIASES, [])
        return r.resolve("reporthub", [AcceptedCandidate(f, evidence or name)]).resolved[0]

    def test_identity_from_supported_relation(self):
        rows = self.judge.review_text([self.mention(), self.candidate,
                                      self.mention("PostgreSQL")], TEXT, 1)
        self.assertEqual([r.result.verdict for r in rows], ["SUPPORTED"] * 3)
        self.assertEqual([r.method for r in rows], ["entailed_identity", "model", "entailed_identity"])
        self.assertEqual(len(self.llm.calls), 1)
        self.assertIs(rows[0].supporting_relation, self.candidate)

    def test_no_derivation_from_uncertain_relation(self):
        self.llm.verdict = "UNCERTAIN"
        rows = self.judge.review_text([self.candidate, self.mention()], TEXT, 1)
        self.assertEqual([r.result.verdict for r in rows], ["UNCERTAIN"] * 2)
        self.assertEqual(len(self.llm.calls), 2)
        self.assertEqual(self.llm.calls[1][0]["content"], IDENTITY_SYSTEM)

    def test_no_cross_ordinal_derivation(self):
        rows = self.judge.review_text([self.candidate, self.mention(ordinal=2)], TEXT, 1)
        self.assertEqual(rows[1].result.verdict, "UNCERTAIN")
        self.assertIsNone(rows[1].supporting_relation)

    def test_no_derivation_for_missing_quote(self):
        rows = self.judge.review_text([self.candidate, self.mention(evidence="not present")], TEXT, 1)
        self.assertEqual(rows[1].result.verdict, "UNCERTAIN")

    def test_alias_requires_own_review(self):
        text = TEXT + ". Report Service"
        rows = self.judge.review_text([self.candidate, self.mention("Report Service")], text, 1)
        self.assertEqual(rows[1].method, "model")
        self.assertEqual(len(self.llm.calls), 2)

    def test_image_identity_reuse(self):
        rows = self.judge.review_image([self.mention(), self.candidate],
                                       self.image, self.obs, 1)
        self.assertEqual(rows[0].method, "entailed_identity")
        self.assertEqual(len(self.vlm.calls), 1)

    def test_mismatched_image_no_derived_identity(self):
        obs = self.obs.model_copy(update={"image_sha256": "different"})
        rows = self.judge.review_image([self.candidate, self.mention()], self.image, obs, 1)
        self.assertEqual([r.result.verdict for r in rows], ["UNCERTAIN"] * 2)
        self.assertEqual(len(self.vlm.calls), 0)


    def test_adr_context_review(self):
        f = Fact(kind="EXPLAINS",source_ordinal=1,target=NodeRef(kind="Decision",key="ADR-123"))
        r = EntityResolver([], [("p","ADR-123")])
        quote = "Queue prevents blocking during long running jobs."
        candidate = r.resolve("p",[AcceptedCandidate(f,quote,"adr_document_context")]).resolved[0]
        result = self.judge.adr_text(candidate,quote,1,"ADR-123","ADR-123 - Async reports")
        self.assertEqual(result.result.verdict,"SUPPORTED")
        self.assertIn(quote,self.llm.calls[0][1]["content"])
        result = self.judge.adr_text(candidate,quote,1,"ADR-124","ADR-124 - Other")
        self.assertEqual(result.result.verdict,"UNCERTAIN")
        self.assertEqual(len(self.llm.calls),1)


if __name__ == "__main__":
    unittest.main()
