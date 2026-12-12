import unittest
from types import SimpleNamespace
from app.graph_models import Fact, NodeRef
from app.ingestion.extraction import AcceptedCandidate
from app.ingestion.resolution import (AliasEntry, EntityResolver, REPORTHUB_ALIASES,
    ResolutionError, registered_decisions)


def component(name):
    return NodeRef(kind="Component", key=name)


def decision(name):
    return NodeRef(kind="Decision", key=name)


def mention(name, ordinal=0):
    return AcceptedCandidate(Fact(kind="MENTIONS", source_ordinal=ordinal,
                                  target=component(name)), name)


class EntityResolutionTest(unittest.TestCase):
    def setUp(self):
        self.resolver = EntityResolver(REPORTHUB_ALIASES,
            [("reporthub", "ADR-017"), ("reporthub", "ADR-018")])

    def test_aliases(self):
        for alias in ("Report Service", "ReportService", "Сервис отчётов", "REPORT_service",
                      "Report  Service"):
            self.assertEqual(self.resolver.resolve_ref("reporthub", component(alias)).key,
                             "Report Service")

    def test_project_isolation(self):
        with self.assertRaises(ResolutionError):
            self.resolver.resolve_ref("other", component("ReportService"))
        with self.assertRaises(ResolutionError):
            self.resolver.resolve_ref("other", decision("ADR-017"))

    def test_unknown_component(self):
        result = self.resolver.resolve("reporthub", [mention("Unknown Service")])
        self.assertEqual(result.resolved, ())
        self.assertEqual(result.unresolved[0].reason, "Unknown component")

    def test_collision(self):
        resolver = EntityResolver([AliasEntry(project_id="p", canonical="First", aliases=("shared",)),
            AliasEntry(project_id="p", canonical="Second", aliases=("SHARED",))], [])
        result = resolver.resolve("p", [mention("shared")])
        self.assertEqual(result.resolved, ())
        self.assertEqual(result.unresolved[0].reason, "Ambiguous component alias")

    def test_decision_exact_only(self):
        self.assertEqual(self.resolver.resolve_ref("reporthub", decision("ADR-017")).key, "ADR-017")
        with self.assertRaises(ResolutionError):
            self.resolver.resolve_ref("reporthub", decision("ADR-17"))
        with self.assertRaises(ValueError):
            decision("ADR-01?")

    def test_duplicate_decisions(self):
        resolver = EntityResolver([], [("p", "ADR-017"), ("p", "ADR-017")])
        with self.assertRaisesRegex(ResolutionError, "Ambiguous ADR"):
            resolver.resolve_ref("p", decision("ADR-017"))

    def test_preserve_evidence(self):
        item = AcceptedCandidate(Fact(kind="HAS_DECISION", source_ordinal=7,
            subject=component("ReportService"), target=decision("ADR-017")),
            "ReportService связан с ADR-017", "model")
        row = self.resolver.resolve("reporthub", [item]).resolved[0]
        self.assertEqual(row.fact.subject.key, "Report Service")
        self.assertEqual(row.fact.source_ordinal, 7)
        self.assertIs(row.original, item)

    def test_self_relation_after_merge(self):
        item = AcceptedCandidate(Fact(kind="DEPENDS_ON", source_ordinal=0,
            subject=component("ReportService"), target=component("Report Service"),
            interaction_type="calls"), "ReportService calls Report Service")
        result = self.resolver.resolve("reporthub", [item])
        self.assertEqual(result.resolved, ())
        self.assertEqual(result.unresolved[0].reason, "Self-relation after canonicalization")

    def test_separate_evidence_retained(self):
        result = self.resolver.resolve("reporthub", [mention("ReportService", 1),
                                                   mention("Report Service", 2)])
        self.assertEqual(len(result.resolved), 2)
        self.assertEqual(result.resolved[0].fact.target, result.resolved[1].fact.target)
        self.assertNotEqual(result.resolved[0].fact.source_ordinal, result.resolved[1].fact.source_ordinal)

    def test_registered_inventory(self):
        r = SimpleNamespace(project_id="p", content_hash="hash")
        s = SimpleNamespace(project_id="p", content_hash="hash", source_type="file",
                            external_id="ADR-017", filename="ADR-017.pdf")
        self.assertEqual(list(registered_decisions([(r,s)])), [("p","ADR-017")])
        s.filename = "other.pdf"
        self.assertEqual(list(registered_decisions([(r,s)])), [])


if __name__ == "__main__":
    unittest.main()
