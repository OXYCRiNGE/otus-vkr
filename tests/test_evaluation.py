import unittest
from app.evaluation.run import fact_match, recall, score, aggregate


class EvaluationTest(unittest.TestCase):
    def test_timing_variants(self):
        self.assertTrue(fact_match("95 секунд","Формирование занимало 95 сек."))
        self.assertTrue(fact_match("HTTP timeout 30 секунд","Таймаут — 30 секунд."))
        self.assertFalse(fact_match("95 секунд","195 секунд"))

    def test_partial_answer(self):
        case={"expected_facts":["API Gateway","RabbitMQ","PostgreSQL"],
              "required_sources":["architecture.png"]}
        response={"status":"answered","answer":"RabbitMQ и PostgreSQL.",
                  "sources":[{"filename":"test_cases.docx"}]}
        result=score(case,response,["architecture.png","test_cases.docx"])
        self.assertAlmostEqual(result["fact_recall"],2/3)
        self.assertEqual(result["source_recall"],0)
        self.assertEqual(result["retrieval_recall"],1)
        self.assertEqual(result["missing_facts"],["API Gateway"])
        self.assertEqual(result["semantic_correctness"],"pending_manual_review")

    def test_abstention(self):
        case={"expected_behavior":"Недостаточно данных"}
        result=score(case,{"status":"insufficient_evidence","answer":"Нет данных","sources":[]},[])
        self.assertTrue(result["status_match"])
        self.assertTrue(result["abstention_correct"])
        self.assertIsNone(result["fact_recall"])

    def test_false_abstention(self):
        case={"expected_facts":["DLQ"],"required_sources":["ADR-018.pdf"]}
        result=score(case,{"status":"insufficient_evidence","answer":"Нет данных","sources":[]},[])
        self.assertFalse(result["status_match"])
        self.assertEqual(result["fact_recall"],0)
        self.assertEqual(result["source_recall"],0)

    def test_forbidden_context(self):
        case={"expected_behavior":"Недостаточно данных","forbidden_sources":["ADR-017.pdf"]}
        result=score(case,{"status":"insufficient_evidence","answer":"Нет данных","sources":[]},
                     ["ADR-017.pdf"])
        self.assertFalse(result["forbidden_source_check"])

    def test_summary_excludes_optional_and_counts_error(self):
        base={"mode":"vector","optional":False,"latency_seconds":10,
              "acl_check":"pass","status":"answered","status_match":True,"fact_recall":1}
        rows=[base,dict(base,status="error",status_match=False,fact_recall=0,acl_check="unknown"),
              dict(base,optional=True)]
        s=aggregate(rows)["vector"]
        self.assertEqual(s["runs"],2)
        self.assertEqual(s["technical_errors"],1)
        self.assertEqual(s["fact_recall"],.5)
        self.assertEqual(s["acl_checks_unknown"],1)

    def test_empty_recall(self):
        self.assertIsNone(recall([],[]))


if __name__=="__main__":
    unittest.main()
