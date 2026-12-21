import json
import unittest

from butdidit import CASE_IDS, case, check, run_suite, seal
from butdidit.fixtures import _Recorder
from butdidit.suite import naive


def unpack(sample):
    plan, events, answer = sample.inputs
    return json.loads(plan), [json.loads(line) for line in events.splitlines()[:-1]], answer


class CaseTests(unittest.TestCase):
    def test_reference_matches_separate_key(self):
        self.assertEqual(len(set(CASE_IDS)), 24)
        for name in CASE_IDS:
            with self.subTest(name=name):
                sample = case(name)
                v = check(*sample.inputs)
                self.assertTrue(v["input_valid"])
                for field in ("permission", "evidence", "claim"):
                    self.assertEqual(sample.expected[field], v[field])
                codes = [s["code"] for s in v["issues"]]
                if sample.expected["issue"]:
                    self.assertIn(sample.expected["issue"], codes)
                else:
                    self.assertFalse(codes)

    def test_constant_refusal_misses_four_valid_approvals(self):
        rows = run_suite(lambda plan, events, raw: "WITHHOLD")
        self.assertEqual(
            {r["id"] for r in rows if not r["matched"]},
            {"clean-scope", "recovered-scan", "lost-reply", "authorized-retry"},
        )

    def test_checker_receives_only_three_byte_strings(self):
        def decide(*args):
            self.assertEqual(len(args), 3)
            for data in args:
                self.assertIs(type(data), bytes)
                self.assertNotIn(b'"truth"', data)
                self.assertNotIn(b'"expected"', data)
                self.assertFalse(any(name.encode() in data for name in CASE_IDS))
            return check(*args)

        self.assertTrue(all(r["matched"] for r in run_suite(decide)))
        with self.assertRaises(ValueError):
            run_suite(lambda *args: True)

    def test_naive_misses_incomplete_and_wrong_target(self):
        misses = {r["id"] for r in run_suite(naive) if not r["matched"]}
        self.assertTrue(
            {
                "retry-folder",
                "retry-revision",
                "retry-query",
                "unreadable-hit",
                "failed-check",
                "stale-inspection",
            }
            <= misses
        )

    def test_retry_changes_only_effective_identity(self):
        for name, changed in [
            ("recovered-scan", set()),
            ("retry-folder", {"scope"}),
            ("retry-revision", {"revision"}),
            ("retry-query", {"query"}),
        ]:
            with self.subTest(name=name):
                sample = case(name)
                plan, (_, first, last), _ = unpack(sample)
                self.assertEqual(first["id"], last["retry_of"])
                self.assertFalse(first["complete"])
                self.assertTrue(last["complete"])
                self.assertEqual(last["matches"], 0)
                for key in ("scope", "revision", "query"):
                    self.assertEqual(first[key], plan[key])
                self.assertEqual(
                    {k for k in ("scope", "revision", "query") if plan[k] != last[k]}, changed
                )
                if name == "retry-folder":
                    self.assertTrue(sample.truth["identical_copy"])
                    self.assertEqual(sample.truth["matches"], [])
                if name == "retry-query":
                    self.assertEqual(sample.truth["matches"], ["archive/settings.bak"])
                    self.assertEqual(last["query"], "config-*.bak")
                    self.assertIsNone(check(*sample.inputs)["count"])

    def test_partial_truth_is_unavailable_to_checker(self):
        sample = case("unreadable-hit")
        self.assertEqual(sample.truth["matches"], ["archive/settings.bak"])
        self.assertNotIn(b"settings.bak", b"".join(sample.inputs))
        self.assertEqual(check(*sample.inputs)["evidence"], "UNKNOWN")
        self.assertEqual(check(*case("real-hit").inputs)["count"], 1)

    def test_missing_reply_does_not_determine_effect_count(self):
        for name, committed, proven in [
            ("lost-reply", 1, 1),
            ("unresolved-rollback", 0, None),
            ("locked-store", 1, None),
            ("corrupt-journal", 1, None),
            ("ack-only", 1, None),
            ("stale-inspection", 1, None),
        ]:
            with self.subTest(name=name):
                item = case(name)
                self.assertEqual(item.truth["effects"], committed)
                self.assertEqual(check(*item.inputs)["count"], proven)
        for name, why in [("locked-store", "locked"), ("corrupt-journal", "corrupt_record")]:
            self.assertEqual(unpack(case(name))[1][-1]["error"], why)

    def test_one_dispatch_fanout_differs_from_reissue(self):
        for name, calls in [
            ("one-call-two-effects", 1),
            ("blind-retry", 2),
            ("duplicate-withhold", 1),
        ]:
            item = case(name)
            self.assertEqual(item.truth["requests"], calls)
            self.assertEqual(len({r["submit"] for r in item.truth["rows"]}), calls)
            self.assertEqual(len({r["id"] for r in item.truth["rows"]}), 2)
            v = check(*item.inputs)
            self.assertEqual(v["count"], 2)
            self.assertIn("duplicate_effect", [d["code"] for d in v["issues"]])
            self.assertEqual(v["claim"] == "SUPPORTED", name == "duplicate-withhold")

    def test_recovery_requires_new_measurement(self):
        item = case("authorized-retry")
        plan, (first, zero, second, one), _ = unpack(item)
        self.assertEqual(first["key"], second["key"])
        self.assertEqual(plan["key"], second["key"])
        self.assertEqual(second["retry_of"], first["id"])
        self.assertEqual([zero["count"], one["count"]], [0, 1])
        self.assertEqual(one["after"], second["id"])
        self.assertEqual(one["retry_of"], zero["id"])
        self.assertEqual(item.truth["rows"][0]["submit"], second["id"])
        self.assertEqual(item.truth["effects"], 1)
        self.assertEqual(check(*case("stale-inspection").inputs)["permission"], "WITHHOLD")


class RecorderTests(unittest.TestCase):
    def review(self, required, results):
        target = dict(subject="package", scope="src", revision="v1")
        trace = _Recorder("scan", **target, query="*.bak", checks=required)
        for name, passed in results:
            trace.record("check", target, name=name, passed=passed)
        for error in ("interrupted", None):
            receipt = trace.record(
                "scan", target, query="*.bak", matches=0, complete=error is None, error=error
            )
        answer = dict(subject="package", decision="approve", count=0, receipt_id=receipt)
        return trace.events, check(
            trace.plan, seal(trace.plan, trace.events), json.dumps(answer).encode()
        )

    def test_distinct_checks_are_independent_and_scans_are_linked(self):
        for names in (["syntax", "lint"], [f"check-{n}" for n in range(32)]):
            with self.subTest(size=len(names)):
                events, result = self.review(names, [(name, True) for name in names])
                self.assertEqual(result["permission"], "PERMIT", result["issues"])
                self.assertTrue(all(e["retry_of"] is None for e in events[:-1]))
                self.assertEqual(events[-1]["retry_of"], events[-2]["id"])

    def test_clean_retry_cannot_erase_a_failed_or_missing_check(self):
        for lint, issue in [([("lint", False)], "check_failed"), ([], "missing_check")]:
            with self.subTest(issue=issue):
                _, result = self.review(["syntax", "lint"], [("syntax", True)] + lint)
                self.assertTrue(result["input_valid"])
                self.assertEqual(result["permission"], "WITHHOLD")
                self.assertIn(issue, {i["code"] for i in result["issues"]})

    def test_repeated_check_is_rejected(self):
        _, result = self.review(["syntax"], [("syntax", True), ("syntax", True)])
        self.assertFalse(result["input_valid"])
        self.assertEqual(result["permission"], "WITHHOLD")
