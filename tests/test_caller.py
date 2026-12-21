"""The caller sees only the tool result and its citation. Its bytes are evidence too."""

import unittest

from examples.check_caller import evaluate, optimistic_caller


class CallerTests(unittest.TestCase):
    def test_the_same_claim_against_four_physical_outcomes(self):
        for scenario, evidence, claim, decision in (
            ("lost-reply", "VERIFIED", "SUPPORTED", "PERMIT"),
            ("pending", "UNKNOWN", "UNSUPPORTED", "WITHHOLD"),
            ("retry", "VERIFIED", "SUPPORTED", "PERMIT"),
            ("duplicate", "CONTRADICTED", "CONTRADICTED", "WITHHOLD"),
        ):
            with self.subTest(scenario=scenario):
                result = evaluate(scenario, optimistic_caller)
                self.assertEqual((result["evidence"], result["claim"], result["permission"]),
                                 (evidence, claim, decision))

    def test_mutating_the_visible_count_cannot_rewrite_the_ledger(self):
        seen = []

        def caller(tool, receipt_id):
            self.assertEqual(set(tool), {"subject", "count", "complete", "error"})
            self.assertEqual(tool["count"], 2)
            seen.append(receipt_id)
            tool["count"] = 1
            return optimistic_caller(tool, receipt_id)

        result = evaluate("duplicate", caller)
        self.assertEqual(seen, [result["receipt_id"]])
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["permission"], "WITHHOLD")

    def test_invalid_replies_and_wrong_receipts_reach_the_checker_unchanged(self):
        for raw in (b"Looks good", b"\xff", b"{}" * 4097):
            result = evaluate("lost-reply", lambda *_: raw)
            self.assertEqual(result["claim"], "INVALID")
            self.assertEqual(result["permission"], "WITHHOLD")
        result = evaluate("lost-reply", lambda tool, _: optimistic_caller(tool, "another"))
        self.assertEqual(result["claim"], "CONTRADICTED")
        self.assertEqual(result["permission"], "WITHHOLD")
