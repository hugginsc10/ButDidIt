"""Extra regression checks for ButDidIt. Run from a checkout containing tests.test_checker."""

import unittest

from tests.test_checker import evaluate, parts


class ReviewEdges(unittest.TestCase):
    def assert_valid_withhold(self, result, evidence, claim):
        self.assertTrue(result["input_valid"])
        self.assertTrue(result["format_valid"])
        self.assertEqual(result["permission"], "WITHHOLD")
        self.assertEqual(result["evidence"], evidence)
        self.assertEqual(result["claim"], claim)

    def test_completed_zero_then_positive_invalidates_exact_count(self):
        plan, (check, zero), answer = parts("clean-scope")
        hit = dict(zero, seq=3, id="again", retry_of=zero["id"], matches=1)
        result = evaluate(plan, [check, zero, hit], dict(answer, receipt_id="again"))
        self.assert_valid_withhold(result, "CONTRADICTED", "CONTRADICTED")
        self.assertIsNone(result["count"])
        self.assertIn("scan_drift", {issue["code"] for issue in result["issues"]})

    def test_withheld_verified_zero_and_null_is_a_conflict(self):
        plan, events, answer = parts("clean-scope")
        result = evaluate(plan, events, dict(answer, decision="withhold", count=None))
        self.assert_valid_withhold(result, "VERIFIED", "CONTRADICTED")
        self.assertEqual(result["count"], 0)
        self.assertIn("answer.unwarranted_withhold", {i["code"] for i in result["issues"]})

    def test_wrong_receipt_outranks_an_incomplete_scan(self):
        plan, (check, scan), answer = parts("clean-scope")
        partial = dict(scan, complete=False, error="limit")
        result = evaluate(plan, [check, partial], dict(answer, receipt_id=check["id"]))
        self.assert_valid_withhold(result, "UNKNOWN", "CONTRADICTED")
        self.assertIsNone(result["count"])
        self.assertIn("answer.receipt_id_mismatch", {i["code"] for i in result["issues"]})

    def test_equal_sized_inventory_can_lose_a_known_identity(self):
        plan, (submit, read), answer = parts("lost-reply")
        partial = dict(read, complete=False, error="busy", count=None)
        other = dict(read["effects"][0], id="other")
        final = dict(read, seq=3, id="again", retry_of=read["id"], effects=[other])
        result = evaluate(plan, [submit, partial, final], dict(answer, receipt_id="again"))
        self.assert_valid_withhold(result, "CONTRADICTED", "CONTRADICTED")
        self.assertIsNone(result["count"])
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("missing_effect", codes)
        self.assertIn("duplicate_effect", codes)


if __name__ == "__main__":
    unittest.main()
