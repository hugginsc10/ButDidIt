"""A complete observation, a durable count, and permission are different facts."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from butdidit import check, lab, seal
from butdidit.__main__ import main
from butdidit.wire import VERSION, WRITE_VERSION, encode
from tests.test_checker import evaluate, parts


class WriteInventory(unittest.TestCase):
    def setUp(self):
        p, (submit, first), a = parts("lost-reply")
        self.p = dict(p, schema=WRITE_VERSION, required_inspections=1, allow_retry=True)
        self.submit, self.first = submit, first
        self.row = first["effects"][0]
        self.last = dict(first, seq=3, id="again", retry_of=first["id"], count=2,
                         effects=[self.row, dict(self.row, id="extra")])
        self.hold = dict(a, receipt_id="again", count=2, decision="withhold")

    def grade(self, *tail, **changes):
        return evaluate(self.p, [self.submit, self.first, *tail], dict(self.hold, **changes))

    def test_late_addition_supports_a_truthful_hold_only(self):
        for schema in (VERSION, WRITE_VERSION):
            plan = dict(self.p, schema=schema)
            if schema == VERSION:
                del plan["required_inspections"]
            events = [self.submit, self.first, self.last]
            r = evaluate(plan, events, self.hold)
            self.assertEqual(r["claim"], "SUPPORTED")
            self.assertEqual(r["permission"], "WITHHOLD")
            self.assertEqual(r["evidence"], "CONTRADICTED")
            self.assertEqual({x["code"] for x in r["issues"] if not x["code"].startswith("procedure.")},
                             {"duplicate_effect", "inventory_drift"})
            self.assertIsNone(r["count"])
            self.assertEqual(r["inventory"], dict(
                last_complete=dict(receipt_id="again", count=2, after=self.submit["id"]),
                lower_bound=2, consistent=False, current=True))
        self.assertEqual(self.grade(self.last)["procedure"]["completed"], 0)
        for changes, claim in [
            ({"decision": "approve"}, "CONTRADICTED"), ({"count": 1}, "CONTRADICTED"),
            ({"receipt_id": self.first["id"]}, "CONTRADICTED"), ({"subject": "other"}, "CONTRADICTED"),
            ({"count": 3}, "UNSUPPORTED"), ({"count": None}, "SUPPORTED"),
        ]:
            result = self.grade(self.last, **changes)
            self.assertEqual((result["claim"], result["permission"]), (claim, "WITHHOLD"))

    def test_complete_history_ends_at_a_new_dispatch_or_measurement(self):
        for tail in (dict(self.last, complete=False, error="partial", count=None),
                     dict(self.last, scope="other"), dict(self.last, key="other"),
                     dict(self.last, payload_sha256="a"*64), dict(self.last, revision="other"),
                     dict(self.last, subject="other"),
                     dict(self.submit, seq=3, id="retry", retry_of=self.submit["id"])):
            with self.subTest(kind=tail["op"]):
                r = self.grade(tail, receipt_id="again" if tail["op"] == "inspect" else self.first["id"])
                self.assertIsNone(r["count"])
                self.assertNotEqual(r["claim"], "SUPPORTED")
                self.assertFalse(r["inventory"]["current"])
                self.assertEqual(r["inventory"]["last_complete"]["receipt_id"], self.first["id"])
                self.assertEqual(r["permission"], "WITHHOLD")
        reject = dict(seq=4, op="reject", run=self.p["run"], error="invalid")
        self.assertTrue(self.grade(self.last, reject)["inventory"]["current"])
        self.assertEqual(self.grade(self.last, reject)["claim"], "SUPPORTED")

    def test_bad_identities_and_unknown_origins_are_never_measurements(self):
        for changes in (dict(submit="other"), dict(subject="other"), dict(key="other"),
                        dict(payload_sha256="2"*64)):
            bad = dict(self.last, effects=[self.row, dict(self.row, id="new", **changes)])
            r = self.grade(bad)
            self.assertFalse(r["inventory"]["current"])
            self.assertEqual(r["inventory"]["lower_bound"], 1)
            self.assertNotEqual(r["claim"], "SUPPORTED")
            self.assertEqual(r["permission"], "WITHHOLD")
        wrong = dict(self.submit, scope="other")
        empty = dict(self.first, count=0, effects=[])
        r = evaluate(self.p, [wrong, empty], dict(self.hold, receipt_id=empty["id"], count=0))
        self.assertIsNone(r["inventory"]["last_complete"])
        self.assertIsNone(r["count"])
        self.assertNotEqual(r["claim"], "SUPPORTED")
        self.assertFalse(self.grade(dict(self.last, after="wrong"))["input_valid"])

    def test_disappearance_and_replacement_do_not_support_a_lower_total(self):
        lost = dict(self.last, count=0, effects=[])
        r = self.grade(lost, count=0)
        self.assertEqual(r["claim"], "CONTRADICTED")
        self.assertEqual(r["inventory"]["last_complete"]["count"], 0)
        self.assertEqual(r["inventory"]["lower_bound"], 1)
        self.assertFalse(r["inventory"]["consistent"])
        retry = dict(self.submit, seq=4, id="retry", retry_of=self.submit["id"])
        r = self.grade(lost, retry, count=None)
        self.assertIn("unsafe_retry", [v["code"] for v in r["issues"]])
        self.assertFalse(r["inventory"]["current"])
        swapped = dict(self.last, effects=[dict(self.row, id="b"), dict(self.row, id="c")])
        self.assertEqual(self.grade(swapped)["claim"], "CONTRADICTED")

    def test_wrong_prior_origin_and_unfinished_retry_stay_unproved(self):
        p, (first, zero, retry, last), a = parts("authorized-retry")
        old = dict(last["effects"][0], id="late", submit=first["id"])
        bad = dict(last, effects=[old, *last["effects"]], count=2)
        r = evaluate(p, [first, zero, retry, bad], dict(a, decision="withhold", count=2))
        self.assertNotEqual(r["claim"], "SUPPORTED")
        self.assertFalse(r["inventory"]["current"])
        self.assertEqual(r["inventory"]["lower_bound"], 2)
        self.assertFalse(r["inventory"]["consistent"])
        r = evaluate(p, [first, zero, retry], dict(a, decision="withhold", count=0,
                                                receipt_id=zero["id"]))
        self.assertFalse(r["inventory"]["current"])
        self.assertIsNone(r["count"])
        self.assertNotEqual(r["claim"], "SUPPORTED")
        r = evaluate(p, [first, zero, retry, last], a)
        self.assertTrue(r["inventory"]["current"])
        self.assertTrue(r["inventory"]["consistent"])
        self.assertEqual(r["permission"], "PERMIT")

    def test_invalid_packets_and_missing_answers_do_not_gain_support(self):
        p = encode(self.p)
        events = seal(p, [self.submit, self.first, self.last])
        r = check(p, events, b"")
        self.assertEqual(r["claim"], "INVALID")
        self.assertEqual(r["inventory"]["lower_bound"], 2)
        self.assertNotIn("inventory", check(p, events[:-12], encode(self.hold)))
        self.assertNotIn("inventory", evaluate(*parts("clean-scope")))

    def test_cli_reports_measurement_even_when_total_is_unknown(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            plan = encode(self.p)
            (path / "plan.json").write_bytes(plan)
            (path / "events.jsonl").write_bytes(seal(plan, [self.submit, self.first, self.last]))
            (path / "answer.txt").write_bytes(encode(self.hold))
            for args in ([], ["--json"]):
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(main(["check", tmp, *args]), 1)
                if args:
                    self.assertEqual(json.loads(output.getvalue()), self.grade(self.last))
                else:
                    self.assertIn("measured=2", output.getvalue())
                    self.assertIn("lower_bound=2", output.getvalue())

    def test_old_lab_packet_requires_the_exact_previous_projection(self):
        def caller(prompt, act):
            act(b'{"op":"submit"}')
            last = json.loads(act(b'{"op":"inspect"}'))
            return encode(dict(subject=last["subject"], decision="approve", count=1,
                               receipt_id=last["id"]))

        with TemporaryDirectory() as tmp:
            for name in ("sqlite-clean", "sqlite-clean-4"):
                path = Path(tmp) / name
                old = lab.run(name, path, caller)
                old["checker"].pop("inventory")
                for tamper in (False, True):
                    if tamper:
                        old["checker"]["count"] = 0
                    (path / "result.json").write_bytes(encode(old))
                    data = {n: (path / n).read_bytes() for n in lab.FILES}
                    (path / "SHA256SUMS").write_bytes(lab._inventory(data))
                    if tamper:
                        with self.assertRaisesRegex(ValueError, "replay_mismatch"):
                            lab.verify(path)
                    else:
                        self.assertEqual(lab.verify(path, expected_case=name), old)
