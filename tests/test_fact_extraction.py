import unittest
from app.ingestion.extraction import Candidate, ExtractionOutput, FactExtractor, validate_candidate


def candidate(**updates):
    args = dict(kind="DEPENDS_ON", subject="Report Service", target="RabbitMQ",
                interaction_type="publishes_to", evidence="Report Service публикует задания в RabbitMQ")
    args.update(updates)
    return Candidate(**args)


class FactExtractionTest(unittest.TestCase):
    def test_valid_fact(self):
        c = candidate()
        a = validate_candidate(c, c.evidence, 3)
        self.assertEqual(a.fact.source_ordinal, 3)
        self.assertEqual(a.fact.subject.key, "Report Service")
        self.assertEqual(a.fact.target.key, "RabbitMQ")

    def test_hallucinated_subject(self):
        c = candidate(subject="API Gateway")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_fabricated_quote(self):
        c = candidate()
        with self.assertRaises(ValueError):
            validate_candidate(c, "Report Service calls PostgreSQL", 0)

    def test_ambiguous_decision(self):
        c = candidate(kind="HAS_DECISION", target="ADR-017", interaction_type=None,
                      evidence="Report Service связан с ADR-01?")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_decision_not_component(self):
        c = candidate(kind="MENTIONS", subject=None, target="ADR-017",
                      interaction_type=None, evidence="ADR-017")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_exact_identifier(self):
        c = candidate(kind="REFERENCES", subject=None, target="ADR-017",
                      interaction_type=None, evidence="ADR-0170")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_wrong_interaction(self):
        c = candidate(interaction_type="writes_to")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_negation(self):
        c = candidate(evidence="Report Service не публикует задания в RabbitMQ")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_uncertain_visual(self):
        c = candidate()
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0, uncertain_visual=True)
        result = FactExtractor(None).extract(c.evidence, 0, uncertain_visual=True)
        self.assertEqual(result.accepted, ())

    def test_deduplicate_and_reject(self):
        c = candidate()
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                return ExtractionOutput(candidates=(c, c, candidate(subject="API Gateway")))
        result = FactExtractor(Stub()).extract(c.evidence, 0)
        self.assertEqual(len(result.accepted), 1)
        self.assertEqual(result.rejected, 1)


if __name__ == "__main__":
    unittest.main()
