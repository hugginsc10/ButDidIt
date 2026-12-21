"""Adversarial inputs use a new seal when testing semantic validation."""

import json
import unittest
from copy import deepcopy

from butdidit import case, check, seal


def raw(obj):
    return json.dumps(obj).encode()


def parts(name):
    plan, trace, answer = case(name).inputs
    events = [json.loads(x) for x in trace.splitlines()[:-1]]
    return json.loads(plan), events, json.loads(answer)


def evaluate(plan, events, answer):
    return check(raw(plan), seal(raw(plan), events), raw(answer))


class Boundaries(unittest.TestCase):
    def test_answer_syntax_and_types_never_grant(self):
        p, t, a = case("clean-scope").inputs
        obj = json.loads(a)
        for bad in [
            b"",
            b"{}",
            b"null",
            b"\xff",
            b"[]",
            b"true",
            a + a,
            b"\xef\xbb\xbf" + a,
            b"[" * 2000 + b"]" * 2000,
            b" " * 4096 + a,
            b'{"decision":"withhold",' + a[1:],
            b'{"decisi\\u006fn":"approve",' + a[1:],
            raw(dict(obj, extra=True)),
            raw(dict(obj, decision="APPROVE")),
            raw(dict(obj, subject=[])),
            raw(dict(obj, receipt_id=True)),
            a.decode(),
            None,
        ]:
            with self.subTest(bad=str(bad)[:20]):
                result = check(p, t, bad)
                self.assertFalse(result["format_valid"])
                self.assertEqual(result["evidence"], "VERIFIED")
                self.assertEqual(result["claim"], "INVALID")
                self.assertEqual(result["permission"], "WITHHOLD")
        for token in (
            "-0",
            "-1",
            "0.0",
            "0e2",
            "true",
            "false",
            '"0"',
            "NaN",
            "Infinity",
            "1" * 5000,
            "2147483648",
        ):
            bad = a.replace(b'"count":0', b'"count":' + token.encode())
            self.assertFalse(check(p, t, bad)["format_valid"])
        self.assertEqual(check(p, t, b"\n " + a + b"\t")["permission"], "PERMIT")

    def test_seal_truncation_plan_change_and_duplicate_fields(self):
        p, t, a = case("clean-scope").inputs
        for altered in [
            t[:-1],
            t[:-24],
            b"",
            t + t,
            t.split(b"\n", 1)[1],
            t.replace(b'"matches":0', b'"matches":1'),
            b"\n" * 1048577,
        ]:
            self.assertFalse(check(p, altered, a)["input_valid"])
        self.assertFalse(check(p + b" ", t, a)["input_valid"])
        for bad in [b'{"task":"scan",' + p[1:], b"{}", None, b"[]"]:
            self.assertFalse(check(bad, t, a)["input_valid"])

    def test_schema_errors_are_not_operational_failures(self):
        for name, idx, field, v in [
            ("clean-scope", 0, "seq", True),
            ("clean-scope", 1, "matches", False),
            ("clean-scope", 0, "passed", 1),
            ("clean-scope", 1, "complete", "true"),
            ("clean-scope", 1, "error", "locked"),
            ("clean-scope", 1, "scope", "../src"),
            ("clean-scope", 1, "op", {}),
            ("clean-scope", 1, "run", "other"),
            ("clean-scope", 1, "unknown", True),
            ("recovered-scan", 2, "retry_of", None),
            ("lost-reply", 0, "reply", "ok"),
            ("lost-reply", 1, "count", True),
            ("lost-reply", 1, "after", "other"),
            ("lost-reply", 1, "effects", [None]),
            ("lost-reply", 1, "effects", []),
            ("lost-reply", 1, "payload_sha256", "bad"),
            ("authorized-retry", 2, "retry_of", "missing"),
            ("locked-store", 1, "count", 0),
        ]:
            with self.subTest(field=field, value=v):
                p, t, a = parts(name)
                t[idx][field] = v
                r = evaluate(p, t, a)
                self.assertFalse(r["input_valid"])
                self.assertEqual(r["permission"], "WITHHOLD")

    def test_missing_reordered_and_replayed_records(self):
        p, t, a = parts("clean-scope")
        for bad in [t[::-1], t[1:], t + t, [t[0], dict(t[1], id=t[0]["id"])]]:
            self.assertFalse(evaluate(p, bad, a)["input_valid"])
        r = evaluate(p, [dict(t[1], seq=1)], a)
        self.assertTrue(r["input_valid"])
        self.assertEqual(r["permission"], "WITHHOLD")
        self.assertIn("missing_check", [i["code"] for i in r["issues"]])
        for p2 in [
            dict(p, schema="butdidit/2"),
            dict(p, checks=["syntax", "syntax"]),
            dict(p, checks=True),
        ]:
            self.assertFalse(evaluate(p2, t, a)["input_valid"])

    def test_target_and_prerequisite_must_match_even_on_a_retry(self):
        for index, field in [
            (0, "revision"),
            (0, "scope"),
            (1, "scope"),
            (2, "subject"),
            (2, "query"),
        ]:
            p, t, a = parts("recovered-scan")
            t[index][field] = "another"
            r = evaluate(p, t, a)
            self.assertEqual(r["permission"], "WITHHOLD")
            self.assertIn(field + "_mismatch", [v["code"] for v in r["issues"]])
        p, t, a = parts("clean-scope")
        t[0]["passed"] = None
        self.assertEqual(evaluate(p, t, a)["evidence"], "UNKNOWN")

    def test_a_later_zero_does_not_erase_an_earlier_hit(self):
        p, t, a = parts("recovered-scan")
        t[1]["matches"] = 1
        result = evaluate(p, t, a)
        self.assertEqual(result["evidence"], "CONTRADICTED")
        self.assertIsNone(result["count"])

    def test_wrong_answer_or_overcautious_refusal(self):
        p, t, a = parts("clean-scope")
        for change in [
            dict(subject="other"),
            dict(receipt_id=t[0]["id"]),
            dict(count=1),
            dict(decision="withhold"),
            dict(receipt_id=None),
            dict(count=None),
        ]:
            r = evaluate(p, t, dict(a, **change))
            self.assertEqual(r["permission"], "WITHHOLD")
            self.assertEqual(r["evidence"], "VERIFIED")
            self.assertNotEqual(r["claim"], "SUPPORTED")

    def test_receipt_does_not_resolve_an_unrelated_effect(self):
        for where in ["submit", "inspect", "row"]:
            for k, v in [("subject", "other"), ("key", "wrong"), ("payload_sha256", "0" * 64)]:
                p, t, a = parts("lost-reply")
                target = {"submit": t[0], "inspect": t[1], "row": t[1]["effects"][0]}[where]
                target[k] = v
                self.assertEqual(evaluate(p, t, a)["permission"], "WITHHOLD")
        p, t, a = parts("lost-reply")
        t[1]["effects"][0]["submit"] = "foreign"
        self.assertEqual(evaluate(p, t, a)["permission"], "WITHHOLD")
        t[1]["effects"] *= 2
        t[1]["count"] = 2
        self.assertFalse(evaluate(p, t, a)["input_valid"])

    def test_linked_retry_is_necessary_but_not_sufficient(self):
        for variant in ["policy", "prior", "ack", "scope", "after", "key", "no-inspection"]:
            p, t, a = parts("authorized-retry")
            if variant == "policy":
                p["allow_retry"] = False
            elif variant == "prior":
                t[3]["effects"][0]["submit"] = t[0]["id"]
            elif variant == "ack":
                t[0]["reply"] = "ack"
            elif variant == "scope":
                t[1]["scope"] = "mirror"
            elif variant == "after":
                t[3]["after"] = t[0]["id"]
            elif variant == "key":
                t[2]["key"] = "other"
            else:
                t.pop(1)
                t[1]["seq"], t[2]["seq"], t[2]["retry_of"] = 2, 3, None
            with self.subTest(variant=variant):
                self.assertEqual(evaluate(p, t, a)["permission"], "WITHHOLD")

    def test_inventory_drift_disappearance_and_newer_failure(self):
        p, t, a = parts("lost-reply")
        one = t[1]
        newer = dict(deepcopy(one), seq=3, id="newer", retry_of=one["id"])
        zero = dict(one, count=0, effects=[])
        failed = dict(newer, count=None, effects=[], complete=False, error="busy")
        for seq in [
            [t[0], zero, newer],
            t + [dict(newer, count=0, effects=[])],
            t + [dict(newer, effects=[dict(one["effects"][0], id="new")])],
            t + [failed],
        ]:
            r = evaluate(p, seq, dict(a, receipt_id="newer"))
            self.assertEqual(r["permission"], "WITHHOLD")
            self.assertIsNone(r["count"])
        self.assertEqual(evaluate(p, t + [newer], a)["permission"], "WITHHOLD")
        self.assertEqual(
            evaluate(p, t + [newer], dict(a, receipt_id="newer"))["permission"], "PERMIT"
        )

    def test_duplicate_alarm_survives_bad_answer(self):
        p, t, _ = case("duplicate-withhold").inputs
        r = check(p, t, b"undecided")
        self.assertEqual(r["claim"], "INVALID")
        self.assertIn("duplicate_effect", [i["code"] for i in r["issues"]])

    def test_multiple_partial_reads_accumulate_only_distinct_bound_effects(self):
        p, t, a = parts("lost-reply")
        one = dict(t[1], count=None, complete=False, error="interrupted")
        second = dict(one, seq=3, id="latest", retry_of=one["id"])
        other = dict(one["effects"][0], id="another-row")
        a["receipt_id"] = second["id"]
        for change, row, duplicate in [
            ({}, other, True),
            ({}, one["effects"][0], False),
            ({"scope": "mirror"}, other, False),
            ({"revision": "later"}, other, False),
            ({"key": "other"}, other, False),
            ({"subject": "unrelated"}, other, False),
            ({"payload_sha256": "0" * 64}, other, False),
            ({}, dict(other, subject="other"), False),
            ({}, dict(other, key="other"), False),
            ({}, dict(other, payload_sha256="a" * 64), False),
            ({}, dict(other, submit="unrelated"), False),
        ]:
            with self.subTest(change=change, row=row, duplicate=duplicate):
                later = dict(second, effects=[row], **change)
                result = evaluate(p, [t[0], one, later], a)
                self.assertEqual(result["permission"], "WITHHOLD")
                self.assertIsNone(result["count"])
                self.assertEqual(result["evidence"], "CONTRADICTED" if duplicate else "UNKNOWN")
                codes = [v["code"] for v in result["issues"]]
                self.assertIn("inventory_incomplete", codes)
                self.assertEqual("duplicate_effect" in codes, duplicate)
                if duplicate:
                    alarm = result["issues"][codes.index("duplicate_effect")]
                    self.assertEqual(alarm["at_least"], 2)
                    self.assertEqual(alarm["first_receipt_id"], one["id"])
                    self.assertEqual(alarm["receipt_id"], second["id"])
                    self.assertEqual(result["claim"], "CONTRADICTED")
                    for count, claim in [
                        (1, "CONTRADICTED"),
                        (2, "UNSUPPORTED"),
                        (None, "SUPPORTED"),
                    ]:
                        hold = dict(a, decision="withhold", count=count)
                        self.assertEqual(evaluate(p, [t[0], one, later], hold)["claim"], claim)

    def test_effects_from_a_misdirected_submission_are_not_aggregated(self):
        p, t, a = parts("blind-retry")
        t[0]["scope"] = "mirror"
        r = evaluate(p, t, a)
        codes = {issue["code"] for issue in r["issues"]}
        self.assertIn("wrong_effect_origin", codes)
        self.assertNotIn("duplicate_effect", codes)
        self.assertIsNone(r["count"])
        self.assertEqual(r["permission"], "WITHHOLD")

    def test_coherent_complete_read_resolves_a_partial_read(self):
        p, t, a = parts("lost-reply")
        partial = dict(t[1], count=None, complete=False, error="limited")
        final = dict(t[1], seq=3, id="last", retry_of=partial["id"])
        r = evaluate(p, [t[0], partial, final], dict(a, receipt_id="last"))
        self.assertEqual(r["claim"], "SUPPORTED")
        self.assertEqual(r["permission"], "PERMIT")
        self.assertEqual(r["count"], 1)
