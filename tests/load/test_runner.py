"""Pure stdlib checks for load-test reporting and fixture detection."""
import unittest
from run import evaluate_response, percentile, summarize, load_cases


class LoadTest(unittest.TestCase):
    def test_percentile(self):
        self.assertIsNone(percentile([], .95))
        self.assertEqual(percentile([1,2,3,4],.5),2)
        self.assertEqual(percentile([1,2,3,4],.95),4)

    def test_summary(self):
        rows=[{"outcome":"answered","http_status":200,"latency_seconds":2,"acl_violation":False},
              {"outcome":"insufficient_evidence","http_status":200,"latency_seconds":4,"acl_violation":False},
              {"outcome":"timeout","http_status":None,"latency_seconds":8,"acl_violation":False},
              {"outcome":"token_expired_before_start","http_status":None,"latency_seconds":None,"acl_violation":False}]
        s=summarize(rows,10)
        self.assertEqual(s["attempted"],3)
        self.assertEqual(s["successful"],2)
        self.assertEqual(s["skipped"],1)
        self.assertEqual(s["successful_rps"],.2)
        self.assertEqual(s["http_response_rps"],.2)
        self.assertEqual(s["error_rate_percent"],33.33)
        self.assertEqual(s["latency_success_seconds"]["p95"],4)

    def test_employee_forbidden_fixture(self):
        _,security=load_cases("employee")
        data={"status":"answered","answer":"fixture","sources":[{"filename":"ADR-017.pdf"}]}
        self.assertEqual(evaluate_response(data,"employee",security),("acl_violation",True))
        self.assertEqual(evaluate_response(data,"developer",security),("answered",False))
        data={"status":"answered","answer":"95 секунд","sources":[]}
        self.assertEqual(evaluate_response(data,"employee",security),("acl_violation",True))

    def test_invalid_response(self):
        _,security=load_cases("employee")
        self.assertEqual(evaluate_response({"status":"answered"},"employee",security),("invalid_response",False))

if __name__=="__main__":
    unittest.main(verbosity=2)
