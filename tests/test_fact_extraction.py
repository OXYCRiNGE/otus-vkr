import unittest
from app.ingestion.extraction import (Candidate, DependencyCandidate, DependencyOutput,
    MentionCandidate, MentionOutput, DecisionCandidate, DecisionOutput,
    FactExtractor, validate_candidate, storage_candidates, AcceptedCandidate)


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

    def test_reverse_direction(self):
        c = candidate(subject="RabbitMQ", target="Report Service")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_coordinated_actions(self):
        text = "Worker публикует событие в Queue и записывает результат в DB"
        for target, interaction in (("Queue", "publishes_to"), ("DB", "writes_to")):
            c = candidate(subject="Worker", target=target, interaction_type=interaction, evidence=text)
            self.assertEqual(validate_candidate(c, text, 0).fact.target.key, target)

    def test_cross_clause_rejected(self):
        c = candidate(subject="API Gateway", evidence="API Gateway вызывает Report Service; Report Service публикует задания в RabbitMQ")
        with self.assertRaises(ValueError):
            validate_candidate(c, c.evidence, 0)

    def test_deduplicate_and_reject(self):
        c = candidate()
        row = DependencyCandidate(subject=c.subject, target=c.target,
            interaction_type=c.interaction_type, evidence=c.evidence)
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                if output_type is DependencyOutput:
                    return DependencyOutput(relations=(row, row, row.model_copy(update={"subject":"API Gateway"})))
                if output_type is MentionOutput:
                    return MentionOutput(components=())
                raise AssertionError("Unexpected ADR pass")
        result = FactExtractor(Stub()).extract(c.evidence, 0)
        self.assertEqual(len(result.accepted), 1)
        self.assertEqual(result.rejected, 1)
        self.assertEqual(result.diagnostics[0].candidate.subject, "API Gateway")
        self.assertEqual(result.diagnostics[0].reason, "Subject not present in evidence")

    def test_task_specific_passes(self):
        text = "Worker вызывает Gateway; Worker связан с ADR-123"
        calls = []
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                calls.append(output_type)
                if output_type is DependencyOutput:
                    return DependencyOutput(relations=(DependencyCandidate(subject="Worker",
                        target="Gateway", interaction_type="calls", evidence="Worker вызывает Gateway"),))
                if output_type is MentionOutput:
                    return MentionOutput(components=(MentionCandidate(name="Worker", evidence="Worker"),))
                return DecisionOutput(decisions=(DecisionCandidate(kind="HAS_DECISION",
                    subject="Worker", target="ADR-123", evidence="Worker связан с ADR-123"),))
        result = FactExtractor(Stub()).extract(text, 2)
        self.assertEqual(calls, [DependencyOutput, MentionOutput, DecisionOutput])
        self.assertEqual({x.fact.kind for x in result.accepted}, {"DEPENDS_ON","MENTIONS","HAS_DECISION"})
        self.assertEqual(result.rejected, 0)


    def test_storage_direct_recovery(self):
        text = "Worker хранит результаты в Storage."
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                if output_type is DependencyOutput:
                    return DependencyOutput(relations=())
                return MentionOutput(components=(
                    MentionCandidate(name="Worker", evidence="Worker"),
                    MentionCandidate(name="Storage", evidence="Storage")))
        result = FactExtractor(Stub()).extract(text, 7)
        writes = [x for x in result.accepted if x.fact.interaction_type == "writes_to"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0].fact.subject.key, "Worker")
        self.assertEqual(writes[0].fact.target.key, "Storage")
        self.assertEqual(writes[0].fact.source_ordinal, 7)
        self.assertEqual(writes[0].origin, "storage_rule")
        self.assertIn(writes[0].evidence, text)

    def test_storage_coordinated_recovery(self):
        text = "Worker публикует событие в Queue и записывает результат в Storage."
        first = DependencyCandidate(subject="Worker", target="Queue",
            interaction_type="publishes_to", evidence="Worker публикует событие в Queue")
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                if output_type is DependencyOutput:
                    return DependencyOutput(relations=(first,))
                return MentionOutput(components=(MentionCandidate(name="Storage", evidence="Storage"),))
        result = FactExtractor(Stub()).extract(text, 0)
        writes = [x for x in result.accepted if x.fact.interaction_type == "writes_to"]
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0].fact.target.key, "Storage")
        self.assertEqual(writes[0].evidence, text[:-1])

    def test_storage_rule_negative_cases(self):
        mentions = tuple(validate_candidate(candidate(kind="MENTIONS", subject=None,
            target=name, interaction_type=None, evidence=name), name, 0)
            for name in ("Worker", "Storage"))
        for text in (
            "Worker не хранит данные в Storage.",
            "Если Worker хранит данные в Storage.",
            "Worker может хранить данные в Storage.",
            "Worker хранит данные. Storage доступен.",
            "Worker хранит данные в Other; Storage доступен.",
            "Worker читает данные из Storage.",
        ):
            self.assertEqual(list(storage_candidates(text, mentions)), [], text)

    def test_storage_no_duplicate(self):
        text = "Worker stores data in Storage"
        first = DependencyCandidate(subject="Worker", target="Storage",
            interaction_type="writes_to", evidence=text)
        class Stub:
            def structured(self, messages, output_type, max_tokens):
                if output_type is DependencyOutput:
                    return DependencyOutput(relations=(first,))
                return MentionOutput(components=())
        result = FactExtractor(Stub()).extract(text, 0)
        self.assertEqual(len(result.accepted), 1)
        self.assertEqual(result.accepted[0].origin, "model")


if __name__ == "__main__":
    unittest.main()
