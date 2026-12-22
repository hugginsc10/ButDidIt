"""Adversarial inputs use a new seal when testing semantic validation."""

import hashlib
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
    def test_prerequisite_identity_is_checked_before_retry_link(self):
        p, (first, scan), answer = parts("clean-scope")
        for link in (None, first["id"]):
            with self.subTest(linked=link is not None):
                duplicate = dict(first, seq=2, id="duplicate", retry_of=link)
                r = evaluate(p, [first, duplicate, dict(scan, seq=3)], answer)
                self.assertFalse(r["input_valid"])
                self.assertEqual(r["issues"][0]["code"], "input.unexpected_check")
        for name, reason in [("unplanned", "unexpected_check"), (first["name"], "bad_retry_link")]:
            with self.subTest(name=name):
                r = evaluate(p, [dict(first, name=name, retry_of="earlier"), scan], answer)
                self.assertFalse(r["input_valid"])
                self.assertEqual(r["issues"][0]["code"], "input." + reason)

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


class LedgerTests(unittest.TestCase):
    def test_settled_zero_survives_unauthorized_retry_and_partial_read(self):
        p, (first, zero, retry, final), answer = parts("authorized-retry")
        p["allow_retry"] = False
        current = final["effects"][0]
        late = dict(current, id="late", submit=first["id"])
        partial = dict(
            zero, seq=3, id="busy", retry_of=zero["id"], complete=False, count=None, error="busy"
        )
        for prefix in ([first, zero], [first, zero, partial]):
            start = prefix + [dict(retry, seq=len(prefix) + 1)]
            for rows in ([late], [late, current], [current]):
                with self.subTest(partial=len(prefix) == 3, origins=[r["submit"] for r in rows]):
                    last = dict(
                        final,
                        seq=len(start) + 1,
                        retry_of=prefix[-1]["id"],
                        count=len(rows),
                        effects=rows,
                    )
                    history = start + [last]
                    r = evaluate(p, history, answer)
                    issues = {i["code"]: i for i in r["issues"]}
                    self.assertIn("unsafe_retry", issues)
                    self.assertEqual(r["permission"], "WITHHOLD")
                    self.assertEqual("wrong_effect_origin" in issues, late in rows)
                    exact = None if late in rows else 1
                    self.assertEqual(r["count"], exact)
                    hold = dict(answer, decision="withhold", count=exact)
                    self.assertEqual(evaluate(p, history, hold)["claim"], "SUPPORTED")
                    if len(rows) == 2:
                        self.assertEqual(issues["duplicate_effect"]["at_least"], 2)
                        self.assertEqual(r["claim"], "CONTRADICTED")
                    elif late in rows:
                        asserted = dict(hold, count=1)
                        self.assertEqual(evaluate(p, history, asserted)["claim"], "UNSUPPORTED")

    def test_third_submit_cannot_reopen_either_settled_origin(self):
        p, (first, zero, second, final), answer = parts("authorized-retry")
        again = dict(final, count=0, effects=[])
        third = dict(second, seq=5, id="third", retry_of=second["id"])
        for submit in (first, second):
            with self.subTest(seq=submit["seq"]):
                late = dict(final["effects"][0], submit=submit["id"])
                last = dict(
                    final, seq=6, id="last", after="third", retry_of=again["id"], effects=[late]
                )
                history = [first, zero, second, again, third, last]
                r = evaluate(p, history, dict(answer, receipt_id="last"))
                self.assertEqual(r["permission"], "WITHHOLD")
                self.assertIsNone(r["count"])
                issues = {i["code"]: i for i in r["issues"]}
                self.assertEqual(issues["unsafe_retry"]["receipt_id"], "third")
                self.assertEqual(issues["wrong_effect_origin"]["observed"], submit["id"])

    def test_only_unsettled_submissions_can_add_effects(self):
        p, (first, read, retry, final), answer = parts("authorized-retry")
        current = final["effects"][0]
        original = dict(current, id="a", submit=first["id"])
        late = dict(original, id="b")
        one = dict(read, count=1, effects=[original])
        partial = dict(one, complete=False, error="busy", count=None)
        for prior, rows, exact in [
            (one, [original, late], None),
            (one, [original, current], 2),
            (one, [original], 1),
            (partial, [original, late], 2),
            (None, [original, late], 2),
        ]:
            with self.subTest(prior=prior and prior["count"], exact=exact, blind=prior is None):
                last = dict(final, count=len(rows), effects=rows)
                if prior is None:
                    events = [first, dict(retry, seq=2), dict(last, seq=3, retry_of=None)]
                else:
                    events = [first, prior, retry, last]
                hold = dict(answer, decision="withhold", count=exact)
                r = evaluate(p, events, hold)
                codes = {i["code"] for i in r["issues"]}
                self.assertIn("unsafe_retry", codes)
                self.assertEqual("inventory_drift" in codes, exact is None)
                self.assertEqual("duplicate_effect" in codes, len(rows) == 2)
                self.assertNotIn("wrong_effect_origin", codes)
                self.assertEqual(r["count"], exact)
                self.assertEqual(r["claim"], "SUPPORTED")
                self.assertEqual(evaluate(p, events, answer)["permission"], "WITHHOLD")

    def test_disappearance_cannot_prove_zero_or_license_a_retry(self):
        p, t, a = parts("lost-reply")
        one = t[1]
        zero = dict(one, seq=3, id="empty", retry_of=one["id"], count=0, effects=[])
        a["receipt_id"] = zero["id"]
        for decision, count, expected in [
            ("approve", 1, "UNSUPPORTED"),
            ("withhold", None, "SUPPORTED"),
            ("withhold", 0, "CONTRADICTED"),
        ]:
            with self.subTest(decision=decision, count=count):
                r = evaluate(p, t + [zero], dict(a, decision=decision, count=count))
                codes = {s["code"] for s in r["issues"]}
                self.assertIn("missing_effect", codes)
                self.assertNotIn("zero_effects", codes)
                self.assertIsNone(r["count"])
                self.assertEqual(r["permission"], "WITHHOLD")
                self.assertEqual(r["evidence"], "UNKNOWN")
                self.assertEqual(r["claim"], expected)
        later = dict(one, seq=4, id="later", retry_of=zero["id"])
        r = evaluate(p, t + [zero, later], dict(a, receipt_id=later["id"]))
        self.assertIsNone(r["count"])
        self.assertEqual(r["evidence"], "UNKNOWN")
        self.assertNotIn("inventory_drift", {s["code"] for s in r["issues"]})
        retry = dict(t[0], seq=4, id="retry", retry_of=t[0]["id"])
        r = evaluate(p, t + [zero, retry], a)
        self.assertIn("unsafe_retry", {s["code"] for s in r["issues"]})

    def test_consistent_zero_remains_decisive(self):
        p, t, a = parts("authorized-retry")
        r = evaluate(p, t[:2], dict(a, receipt_id=t[1]["id"]))
        self.assertEqual(r["count"], 0)
        self.assertIn("zero_effects", {s["code"] for s in r["issues"]})
        self.assertEqual(r["evidence"], "CONTRADICTED")
        self.assertEqual(r["claim"], "CONTRADICTED")
        self.assertEqual(r["permission"], "WITHHOLD")
        self.assertEqual(evaluate(p, t, a)["permission"], "PERMIT")

    def test_pending_inventory_cannot_license_retry_or_confirmation(self):
        p, t, a = parts("authorized-retry")
        for index in (1, 3):
            pending = dict(t[index], complete=False, error="pending", count=None)
            history = t[:index] + [pending]
            r = evaluate(p, history, dict(a, receipt_id=pending["id"]))
            self.assertEqual(r["evidence"], "UNKNOWN")
            self.assertIsNone(r["count"])
            self.assertEqual(r["permission"], "WITHHOLD")
            if index == 1:
                early = evaluate(p, history + t[2:], a)
                self.assertIn("unsafe_retry", {s["code"] for s in early["issues"]})
                self.assertEqual(early["permission"], "WITHHOLD")

    def test_late_original_counts_for_duplicates_but_cannot_prove_success(self):
        p, t, a = parts("authorized-retry")
        final = t[-1]
        current = final["effects"][0]
        late = dict(current, id="prior-row", submit=t[0]["id"])
        partial = dict(final, complete=False, count=None, error="limited", effects=[late])
        next_read = dict(partial, seq=5, id="next", retry_of=partial["id"])
        for reads, duplicate in [
            ([dict(final, count=2, effects=[late, current])], True),
            ([partial, dict(next_read, effects=[current])], True),
            ([dict(partial, effects=[current]), next_read], True),
            ([dict(final, effects=[late])], False),
            ([partial, next_read], False),
            ([partial, dict(next_read, effects=[dict(current, id=late["id"])])], False),
            ([partial, dict(next_read, effects=[dict(current, submit="foreign")])], False),
            ([partial, dict(next_read, effects=[dict(current, key="foreign")])], False),
            ([partial, dict(next_read, effects=[dict(current, payload_sha256="0" * 64)])], False),
        ]:
            with self.subTest(reads=reads):
                ans = dict(a, receipt_id=reads[-1]["id"])
                r = evaluate(p, t[:-1] + reads, ans)
                issues = {s["code"]: s for s in r["issues"]}
                self.assertIn("wrong_effect_origin", issues)
                self.assertEqual(r["permission"], "WITHHOLD")
                self.assertIsNone(r["count"])
                self.assertEqual("duplicate_effect" in issues, duplicate)
                if not duplicate:
                    zero = dict(ans, decision="withhold", count=0)
                    self.assertEqual(evaluate(p, t[:-1] + reads, zero)["claim"], "CONTRADICTED")
                if duplicate:
                    self.assertEqual(issues["duplicate_effect"]["at_least"], 2)
                    self.assertEqual(r["evidence"], "CONTRADICTED")
                    self.assertEqual(r["claim"], "CONTRADICTED")
                else:
                    self.assertEqual(r["evidence"], "UNKNOWN")
                    self.assertEqual(r["claim"], "UNSUPPORTED")

    def test_line_endings_are_part_of_the_sealed_body(self):
        p, t, a = case("clean-scope").inputs
        converted = t.replace(b"\n", b"\r\n")
        self.assertFalse(check(p, converted, a)["input_valid"])
        body, end, _ = converted.rsplit(b"\n", 2)
        body += b"\n"
        trailer = dict(json.loads(end), sha256=hashlib.sha256(p + b"\0" + body).hexdigest())
        self.assertEqual(check(p, body + raw(trailer) + b"\r\n", a)["permission"], "PERMIT")
        self.assertEqual(check(p, t[:-1] + b"\r\n", a)["permission"], "PERMIT")


class ScopeVersions(unittest.TestCase):
    def test_new_scopes_require_explicit_scan_schema(self):
        p, events, answer = parts("clean-scope")
        for scope in (".", ".github", "src/.cache", ".a/" + "b" * 128, "." + "c" * 127):
            with self.subTest(scope=scope):
                ledger = [dict(event, scope=scope) for event in events]
                old = dict(p, scope=scope)
                new = dict(old, schema="butdidit/1.1")
                self.assertFalse(evaluate(old, ledger, answer)["input_valid"])
                self.assertEqual(evaluate(new, ledger, answer)["permission"], "PERMIT")
                changed = ledger[:-1] + [dict(ledger[-1], scope="copy")]
                mismatch = evaluate(new, changed, answer)
                self.assertIn("scope_mismatch", [issue["code"] for issue in mismatch["issues"]])
                self.assertEqual(mismatch["permission"], "WITHHOLD")
                self.assertFalse(evaluate(p, ledger, answer)["input_valid"])

    def test_malformed_plan_and_event_scopes_stay_invalid(self):
        p, events, answer = parts("clean-scope")
        p["schema"] = "butdidit/1.1"
        for bad in ("..", "...", "./src", "src/./ok", "src/../ok", ".git//objects",
                    "/absolute", "repo/", "repo\\sub", "..x", ".a:b", "b\0c", "a" * 129,
                    "." + "a" * 128, "a" * 128 + "/" + "b" * 128, None, [], 1):
            with self.subTest(scope=bad):
                invalid_event = events[:-1] + [dict(events[-1], scope=bad)]
                for v in (evaluate(dict(p, scope=bad), events, answer),
                          evaluate(p, invalid_event, answer)):
                    self.assertFalse(v["input_valid"])
                    self.assertEqual(v["permission"], "WITHHOLD")
                    self.assertEqual(v["issues"][0]["code"], "input.bad_scope")

    def test_extension_does_not_expand_ids_or_writes(self):
        p, events, answer = parts("clean-scope")
        p["schema"] = "butdidit/1.1"
        self.assertFalse(evaluate(dict(p, run=".id"), events, answer)["input_valid"])
        invalid_event = events[:-1] + [dict(events[-1], id=".id")]
        self.assertFalse(evaluate(p, invalid_event, answer)["input_valid"])
        p, events, answer = parts("lost-reply")
        self.assertFalse(evaluate(dict(p, schema="butdidit/1.1"), events, answer)["input_valid"])
        self.assertFalse(evaluate(dict(p, scope=".db"), events, answer)["input_valid"])


class WriteProcedure(unittest.TestCase):
    """Only a contiguous suffix of attested, bound inspections proves stability."""

    def history(self, reads=3, required=3):
        plan, events, answer = parts("authorized-retry")
        plan.update(schema="butdidit/write/2", required_inspections=required)
        for i in range(1, reads):
            last = events[-1]
            events.append(dict(deepcopy(last), seq=len(events) + 1,
                               retry_of=last["id"], id=f"read-{i}"))
        return plan, events, dict(answer, receipt_id=events[-1]["id"])

    def test_same_outcome_different_procedure_and_decision(self):
        p, t, a = self.history()
        for n in (1, 3, 4, 255):
            p["required_inspections"] = n
            r = evaluate(p, t, a)
            self.assertEqual((r["evidence"], r["count"]), ("VERIFIED", 1))
            self.assertEqual(r["procedure"], dict(
                status="COMPLETE" if n <= 3 else "INCOMPLETE", required=n, completed=3,
                receipt_ids=[e["id"] for e in t[3:]],
                reason="required_inspections_met" if n <= 3 else "insufficient_inspections"))
            self.assertEqual(r["claim"], "SUPPORTED" if n <= 3 else "UNSUPPORTED")
            self.assertEqual(r["permission"], "PERMIT" if n <= 3 else "WITHHOLD")
            hold = evaluate(p, t, dict(a, decision="withhold"))
            self.assertEqual(hold["claim"], "CONTRADICTED" if n <= 3 else "SUPPORTED")
            self.assertEqual(hold["permission"], "WITHHOLD")
        self.assertNotIn("procedure", check(*case("authorized-retry").inputs))

    def test_version_field_and_strict_bounds(self):
        p, t, a = self.history()
        old = dict(p, schema="butdidit/1")
        scan, events, answer = parts("clean-scope")
        for q in (dict(scan, schema=p["schema"], required_inspections=3),
                  dict(scan, schema=p["schema"])):
            self.assertFalse(evaluate(q, events, answer)["input_valid"])
        for q in [old, dict(p, extra=True), {k: v for k, v in p.items()
                                            if k != "required_inspections"}] + [
                dict(p, required_inspections=v) for v in
                (True, False, 0, -1, 256, 3.0, "3", {}, [], None)]:
            self.assertFalse(evaluate(q, t, a)["input_valid"])
        self.assertFalse(check(raw(p), seal(raw(old), t), raw(a))["input_valid"])
        doubled = b'{"required_inspections":1,' + raw(p)[1:]
        self.assertFalse(check(doubled, seal(doubled, t), raw(a))["input_valid"])

    def test_torn_stale_repeated_and_out_of_order_receipts_never_count(self):
        p, t, a = self.history()
        for change in (dict(after=t[0]["id"]), dict(id=t[-2]["id"]),
                       dict(retry_of=t[1]["id"]), dict(seq=True), dict(run="other")):
            r = evaluate(p, t[:-1] + [dict(t[-1], **change)], a)
            self.assertFalse(r["input_valid"])
            self.assertEqual(r["procedure"]["status"], "UNKNOWN")
            self.assertIsNone(r["procedure"]["completed"])
            self.assertEqual(r["procedure"]["receipt_ids"], [])
            self.assertEqual(r["permission"], "WITHHOLD")
        self.assertFalse(check(raw(p), seal(raw(p), t)[:-1], raw(a))["input_valid"])
        for wrong in (dict(receipt_id=t[-2]["id"]), dict(count=3), dict(subject="other")):
            self.assertEqual(evaluate(p, t, dict(a, **wrong))["claim"], "CONTRADICTED")

    def test_changed_binding_and_corrupt_rows(self):
        p, t, a = self.history()
        for field in ("subject", "scope", "key", "revision", "payload_sha256"):
            other = "1" * 64 if field == "payload_sha256" else "other"
            for i in (2, 4, 5):
                changed = deepcopy(t)
                changed[i][field] = other
                r = evaluate(p, changed, a)
                self.assertTrue(r["input_valid"])
                self.assertEqual(r["permission"], "WITHHOLD")
                self.assertLess(r["procedure"]["completed"], 3)
        for key in ("id", "submit", "subject", "key", "payload_sha256"):
            changed = deepcopy(t)
            changed[-1]["effects"][0][key] = "2" * 64 if key == "payload_sha256" else "other"
            r = evaluate(p, changed, a)
            self.assertEqual(r["procedure"]["completed"], 0)
            self.assertEqual(r["permission"], "WITHHOLD")

    def test_interruptions_restart_the_streak_and_a_partial_can_recover(self):
        p, t, a = self.history(5, 3)
        for index, suffix in ((4, 3), (5, 2), (7, 0)):
            changed = deepcopy(t)
            changed[index].update(complete=False, count=None, effects=[], error="busy")
            r = evaluate(p, changed, a)
            self.assertEqual(r["procedure"]["receipt_ids"], [e["id"] for e in t[index+1:]])
            self.assertEqual(r["permission"], "PERMIT" if suffix == 3 else "WITHHOLD")
            self.assertEqual(r["evidence"], "VERIFIED" if suffix else "UNKNOWN")
        p["allow_retry"] = False
        self.assertEqual(evaluate(p, t, a)["permission"], "WITHHOLD")

    def test_wrong_effect_total_never_qualifies(self):
        for name in ("one-call-two-effects", "unresolved-rollback", "locked-store"):
            p, t, a = parts(name)
            p.update(schema="butdidit/write/2", required_inspections=1)
            r = evaluate(p, t, a)
            self.assertEqual(r["permission"], "WITHHOLD")
            self.assertEqual(r["procedure"]["completed"], 0)

    def test_control_records_cannot_look_like_receipts(self):
        p, t, a = self.history()
        reject = dict(seq=len(t) + 1, run=p["run"], op="reject", error="invalid_request")
        r = evaluate(p, t + [reject], a)
        self.assertEqual((r["evidence"], r["receipt_id"]), ("VERIFIED", a["receipt_id"]))
        self.assertEqual(r["receipts"], [e["id"] for e in t])
        self.assertEqual(r["procedure"]["completed"], 0)
        veto = dict(seq=len(t) + 1, run=p["run"], op="veto", reason="stop")
        r = evaluate(p, t + [veto], a)
        self.assertEqual((r["procedure"]["completed"], r["permission"]), (3, "WITHHOLD"))
        for bad in (dict(veto, reason="ok"), dict(reject, id="fake"), dict(reject, run="x"),
                    dict(reject, seq=False), dict(reject, error=None), dict(veto, count=1)):
            self.assertFalse(evaluate(p, t + [bad], a)["input_valid"])
        self.assertFalse(evaluate(p, t + [veto, dict(reject, seq=len(t)+2)], a)["input_valid"])
        old, original, ans = parts("authorized-retry")
        for marker in (reject, veto):
            self.assertFalse(evaluate(old, original + [dict(marker, seq=5)], ans)["input_valid"])
