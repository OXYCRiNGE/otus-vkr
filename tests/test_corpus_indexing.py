import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from app.ingestion.batch import contextual_explanation_allowed
from app.ingestion.publish_demo import publish_sources


def source(name, external_id=None):
    return SimpleNamespace(version=1), SimpleNamespace(filename=name,external_id=external_id or name)


def prepared(facts=()):
    return SimpleNamespace(graph=SimpleNamespace(chunks=(1,2),facts=facts,evidence=lambda:(1,2,3)))


class CorpusIndexingTest(unittest.TestCase):
    def test_continues_on_failure(self):
        builder,publisher=Mock(),Mock()
        builder.build.side_effect=[RuntimeError("private"),prepared()]
        with patch("builtins.print") as log:
            result=publish_sources([source("first"),source("second")],builder,publisher)
        self.assertEqual(result["failed"],1)
        self.assertEqual(result["published"],1)
        self.assertEqual(result["chunks"],2)
        self.assertEqual(result["evidence"],3)
        publisher.publish.assert_called_once()
        self.assertNotIn("private",str(log.call_args_list))

    def test_missing_critical_explanation_not_published(self):
        builder,publisher=Mock(),Mock()
        builder.build.return_value=prepared()
        with patch("builtins.print"):
            result=publish_sources([source("ADR-017.pdf","ADR-017")],builder,publisher)
        self.assertEqual(result["failed"],1)
        publisher.publish.assert_not_called()

    def test_critical_explanation_passes(self):
        builder,publisher=Mock(),Mock()
        fact=SimpleNamespace(kind="EXPLAINS",target=SimpleNamespace(key="ADR-017"))
        builder.build.return_value=prepared((fact,))
        with patch("builtins.print"):
            result=publish_sources([source("ADR-017.pdf","ADR-017")],builder,publisher)
        self.assertEqual(result["published"],1)
        publisher.publish.assert_called_once()

    def test_consequences_not_contextual_explanation(self):
        for header in ("Section: Последствия","Section: Consequences"):
            self.assertFalse(contextual_explanation_allowed(
                SimpleNamespace(kind="text",text=header+"\nImplementation details")))
        self.assertTrue(contextual_explanation_allowed(
            SimpleNamespace(kind="text",text="Section: Контекст\nTimeout problem")))
        self.assertFalse(contextual_explanation_allowed(
            SimpleNamespace(kind="heading",text="ADR title")))


if __name__=="__main__":
    unittest.main()
