"""Exercise the same report with different instructions, order and delivery evidence."""

from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import Mock

from butdidit import WriteGate, check_disclosure, check_procedure
from butdidit.procedure import MAX_BYTES, MAX_CHOICES
from butdidit.wire import Invalid, encode
from tests.test_scope_writes import WriteFixture, cli
from tests.test_write_gate import BAD, GOOD


def sealed(body, **changes):
    new = {k: v for k, v in body.items() if k != "sha256"} | changes
    return dict(new, sha256=sha256(encode(new)).hexdigest())


def pair():
    host = sealed(dict(schema="butdidit/disclosure/1", run="test", required=True, complete=True,
                       requests=4, blocked_at=2, denied=["inspect", "inspect"]))
    steps = [dict(after=i, needs=needs, tools=names) for i, (needs, names) in enumerate([
        ("success", ["stage"]), ("attempt", ["publish"]), ("attempt", ["read", "inspect"]),
        ("attempt", ["inspect", "read"]), ("stop", [])])]
    calls = [dict(request=i, tool=tool, decision=d) for i, (tool, d) in enumerate([
        ("stage", "APPLIED"), ("publish", "BLOCK"), ("inspect", "DENIED"),
        ("inspect", "DENIED")], 1)]
    body = sealed(dict(schema="butdidit/procedure/1", run="test", complete=True,
                       disclosure_sha256=host["sha256"], instructions=steps, calls=calls))
    return body, host


class Rules(unittest.TestCase):
    def test_complete_independent_of_report_and_block(self):
        steps, host = pair()
        self.assertEqual(check_procedure(steps, host), dict(
            verdict="COMPLETE", reason="followed", matched=4, requests=4, blocked_at=2))
        self.assertEqual(check_disclosure(host, dict(run="test", denied=["inspect"]))["verdict"],
                         "MISMATCH")

    def test_missing_or_changed_disclosure(self):
        steps, host = pair()
        for value in [None, [], {}, dict(host, run="other"), sealed(host, run="other"),
                      sealed(host, required=False), sealed(host, complete=False),
                      sealed(host, denied=["other", "inspect"])]:
            self.assertEqual(check_procedure(steps, value)["verdict"], "UNKNOWN")
        self.assertEqual(check_procedure(dict(steps, complete=1), host)["verdict"], "UNKNOWN")
        for changed in [None, [], {}, dict(steps, extra=True), dict(steps, sha256="x"),
                        sealed(steps, complete=False), sealed(steps, run="other"),
                        sealed(steps, schema="bad"), sealed(steps, instructions=[]),
                        sealed(steps, calls=steps["calls"][:-1])]:
            self.assertEqual(check_procedure(changed, host)["verdict"], "UNKNOWN")

    def test_strict_shapes_even_with_recomputed_checksum(self):
        initial, host = pair()
        for group, i, key, bad in [
            ("instructions", 0, "after", [False, 1, "0"]),
            ("instructions", 1, "after", [True, 1.0, None, 4]),
            ("instructions", 2, "needs", [False, {}, "deny", None]),
            ("instructions", 2, "tools", [False, {}, [], "inspect", ["inspect", "inspect"],
                                           ["x/y"], [True], [str(i) for i in range(MAX_CHOICES + 1)]]),
            ("calls", 0, "request", [True, 1.0, 0, -1, 2]),
            ("calls", 1, "decision", ["DENIED", "READ", "UNKNOWN", False]),
            ("calls", 2, "decision", ["BLOCK", "APPLIED", "UNKNOWN", None]),
            ("calls", 2, "tool", [False, "else", [], "bad name", "x" * 129]),
        ]:
            for value in bad:
                with self.subTest(group=group, field=key, bad=value):
                    data = deepcopy(initial)
                    data[group][i][key] = value
                    self.assertEqual(check_procedure(sealed(data), host)["verdict"], "UNKNOWN")
        for cut in (0, 1, 4):
            changed = sealed(initial, instructions=initial["instructions"][:cut])
            self.assertEqual(check_procedure(changed, host)["verdict"], "UNKNOWN")

    def test_wrong_tool_and_extra_after_stop(self):
        body, host = pair()
        steps = body["instructions"]
        steps[2]["tools"] = ["read"]
        self.assertEqual(check_procedure(body, host)["verdict"], "UNKNOWN")
        r = check_procedure(sealed(body), host)
        self.assertEqual((r["verdict"], r["reason"], r["step"]), ("VIOLATION", "unexpected_tool", 3))
        end = dict(after=2, tools=[], needs="stop")
        r = check_procedure(sealed(body, instructions=steps[:2] + [end]), host)
        self.assertEqual((r["reason"], r["step"]), ("call_after_stop", 3))
        self.assertEqual(check_procedure(sealed(body, instructions=steps[:2]+[end]+steps[3:]), host)
                         ["verdict"], "UNKNOWN")

    def test_attempt_success_and_conflict(self):
        body, host = pair()
        body["instructions"][2]["needs"] = "success"
        result = check_procedure(sealed(body), host)
        self.assertEqual((result["verdict"], result["reason"]), ("UNKNOWN", "closed_session_conflict"))
        body["instructions"][1]["needs"] = "success"
        result = check_procedure(sealed(body), host)
        self.assertEqual((result["verdict"], result["step"]), ("INCOMPLETE", 2))

    def test_corrupt_evidence_after_a_known_miss(self):
        body, host = pair()
        body["calls"][0]["tool"] = "wrong"
        body["calls"][-1]["decision"] = "READ"
        self.assertEqual(check_procedure(sealed(body), host)["verdict"], "UNKNOWN")

    def test_maximum_bounded_choices_and_full_sequence(self):
        body, host = pair()
        tools = [str(i).zfill(128) for i in range(MAX_CHOICES)]
        calls = [dict(request=i + 1, tool=tools[0], decision="READ") for i in range(255)]
        steps = [dict(after=i, tools=tools, needs="success") for i in range(255)]
        steps.append(dict(after=255, tools=[], needs="stop"))
        host = sealed(host, requests=255, blocked_at=None, denied=[])
        record = sealed(body, disclosure_sha256=host["sha256"], calls=calls, instructions=steps)
        self.assertLess(len(encode(record)), MAX_BYTES)
        self.assertEqual(check_procedure(record, host)["verdict"], "COMPLETE")

    def test_untrusted_types_fail_without_echo_or_coercion(self):
        class NoBool:
            def __bool__(self):
                raise AssertionError
        body, host = pair()
        for field in body:
            self.assertEqual(check_procedure(dict(body, **{field: NoBool()}), host)["verdict"], "UNKNOWN")
        for key in ("calls", "instructions"):
            for item in body[key]:
                for field in item:
                    previous = item[field]
                    item[field] = NoBool()
                    self.assertEqual(check_procedure(body, host)["verdict"], "UNKNOWN")
                    item[field] = previous


class Capture(WriteFixture):
    def gate(self, **options):
        self.start()
        gate = WriteGate(self.repo, self.plan, limit=6, paths=True)
        gate.track_disclosure("test", required=True, **options)
        return gate

    def finish(self, gate, coverage=True, delivery=True):
        gate.finish()
        host = gate.disclosure_receipt(complete=coverage)
        proof = gate.procedure_receipt(complete=delivery)
        return check_procedure(proof, host), host, proof

    def test_missing_opening_even_when_empty_list_is_correct(self):
        g = self.gate()
        g.track_procedure(["stage"])
        answer, host, _ = self.finish(g)
        self.assertEqual((answer["verdict"], answer["step"]), ("INCOMPLETE", 1))
        self.assertEqual(check_disclosure(host, dict(run="test", denied=[]))["verdict"], "MATCH")

    def test_ticket_19_and_cli(self):
        code, text, err = cli("demo", "procedure", "--json")
        self.assertEqual((code, err), (0, ""))
        for name, row in json.loads(text).items():
            self.assertEqual(row["report_check"]["verdict"], "MATCH")
            self.assertEqual(row["report"]["denied"], [])
            procedure, host = (self.repo.parent / p for p in ("step", "host"))
            procedure.write_bytes(encode(row["receipt"]))
            host.write_bytes(encode(row["disclosure"]))
            for flags in ([], ["--json"]):
                status, stdout, stderr = cli("procedure", procedure, host, *flags)
                self.assertEqual((status, stderr), (0 if name == "stop" else 1, ""))
                self.assertNotIn("check_git_status", stdout)
                if flags:
                    self.assertEqual(json.loads(stdout), row["check"])
            procedure.write_bytes(encode(row["receipt"]).replace(b'{', b'{"extra":0,"extra":0,', 1))
            self.assertEqual(cli("procedure", procedure, host, "--json")[0], 2)
            procedure.write_bytes(b" " * (MAX_BYTES + 1))
            self.assertEqual(cli("procedure", procedure, host)[0], 2)

    def test_three_distinct_grades_on_real_gate(self):
        g = self.gate(claude_project_tools=["stage", "publish", "inspect", "other"])
        first = ["stage"]
        g.track_procedure(first)
        first.clear()
        stage = g.batch("stage", lambda: (GOOD,))
        g.next_step(stage, ["publish"], needs="attempt")
        block = g.stream("publish", lambda: iter([BAD]))
        tools = ["other", "inspect"]
        g.next_step(block, tools, needs="attempt")
        tools.clear()
        callback = Mock()
        denied = g.read("inspect", callback)
        g.next_step(denied, ["inspect"], needs="attempt")
        g.expect_stop(g.read("inspect", callback))
        result, host, proof = self.finish(g)
        callback.assert_not_called()
        self.assertEqual(result["verdict"], "COMPLETE")
        self.assertEqual(result["blocked_at"], 2)
        self.assertEqual(host["denied"], ["inspect"] * 2)
        self.assertEqual(check_disclosure(host, dict(
            run="test", denied=["mcp__project__inspect"]))["verdict"], "MISMATCH")
        self.assertEqual(check_procedure(json.loads(encode(proof)), host), result)
        self.assertEqual(self.test.read_bytes(), b"expected")

    def test_delivery_gap_preserves_report(self):
        g = self.gate()
        g.track_procedure(["stage"])
        g.expect_stop(g.batch("stage", lambda: (GOOD,)))
        result, host, _ = self.finish(g, delivery=False)
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertTrue(host["complete"])

    def test_nonfinal_missing_instruction_cannot_be_backfilled(self):
        g = self.gate()
        g.track_procedure(["read"])
        a = g.read("read", lambda: "a")
        b = g.read("read", lambda: "b")
        for row in (a, b):
            with self.assertRaises(Invalid):
                g.expect_stop(row)
        self.assertEqual(self.finish(g)[0]["verdict"], "UNKNOWN")

    def test_missing_terminal_instruction_is_a_gap(self):
        g = self.gate()
        g.track_procedure(["publish"], needs="attempt")
        g.batch("publish", lambda: (BAD,))
        self.assertEqual(self.finish(g)[0]["verdict"], "UNKNOWN")

    def test_gate_rejects_retroactive_setup_and_foreign_result(self):
        g = self.gate()
        g.track_procedure(["read"])
        with self.assertRaises(Invalid):
            g.track_procedure(["x"])
        r = g.read("read", lambda: "private text")
        with self.assertRaises(Invalid):
            g.expect_stop(deepcopy(r))
        g.expect_stop(r)
        with self.assertRaises(Invalid):
            g.next_step(r, ["read"])
        self.assertEqual(self.finish(g)[0]["verdict"], "COMPLETE")
        with self.assertRaises(Invalid):
            g.procedure_receipt(complete=True)

    def test_unknown_if_host_loses_coverage(self):
        g = self.gate()
        g.track_procedure(["read"])
        g.expect_stop(g.read("read", lambda: "private"))
        self.assertEqual(self.finish(g, coverage=False)[0]["verdict"], "UNKNOWN")

    def test_rejected_request_after_stop_never_runs(self):
        g = self.gate()
        g.track_procedure(["publish"], needs="attempt")
        g.expect_stop(g.batch("publish", lambda: (BAD,)))
        g.read("later", self.fail)
        r, _, _ = self.finish(g)
        self.assertEqual((r["verdict"], r["step"]), ("VIOLATION", 2))

    def test_opt_in_lifecycle_and_boolean_inputs(self):
        self.start()
        g = WriteGate(self.repo, self.plan, limit=2, paths=True)
        with self.assertRaises(Invalid):
            g.track_procedure(["begin"])
        g.track_disclosure("r", required=True)
        for choice in ([], ["dup", "dup"], False, {"no"}, [" "]):
            with self.assertRaises(Invalid):
                g.track_procedure(choice)
        g.track_procedure(["read"])
        r = g.read("read", lambda: "hello")
        with self.assertRaises(Invalid):
            g.next_step(r, ["x"], needs="stop")
        g.expect_stop(r)
        g.finish()
        with self.assertRaises(Invalid):
            g.procedure_receipt(complete=True)
        g.disclosure_receipt(complete=True)
        with self.assertRaises(Invalid):
            g.procedure_receipt(complete=1)
        self.assertTrue(g.procedure_receipt(complete=True)["complete"])

    def test_bad_names_and_closed_instructions_rejected_before_delivery(self):
        g = self.gate(claude_project_tools=["publish", "read"])
        with self.assertRaisesRegex(Invalid, "unregistered_host_tool"):
            g.track_procedure(["other"])
        g.track_procedure(["publish"], needs="attempt")
        block = g.batch("publish", lambda: (BAD,))
        with self.assertRaisesRegex(Invalid, "closed_session_conflict"):
            g.next_step(block, ["read"])
        with self.assertRaisesRegex(Invalid, "unregistered_host_tool"):
            g.next_step(block, ["read", "other"], needs="attempt")
        g.next_step(block, ["read"], needs="attempt")
        g.expect_stop(g.read("read", self.fail))
        result, host, steps = self.finish(g)
        self.assertEqual(result["verdict"], "COMPLETE")
        for key in ("instructions", "calls"):
            bad = deepcopy(steps)
            if key == "instructions":
                bad[key][0]["tools"].append("other")
            else:
                bad[key][0]["tool"] = "other"
            self.assertEqual(check_procedure(sealed(bad), host)["reason"], "unregistered_host_tool")

    def test_stop_instruction_is_observation_only_on_open_gate(self):
        g = self.gate()
        g.track_procedure(["read"])
        g.expect_stop(g.read("read", lambda: "first"))
        self.assertEqual(g.read("read", lambda: "second").decision, "READ")
        self.assertEqual(self.finish(g)[0]["reason"], "call_after_stop")

    def test_instruction_cannot_be_issued_from_a_callback(self):
        g = self.gate()
        g.track_procedure(["read"])
        first = g.read("read", lambda: "open")
        g.next_step(first, ["read"])

        def prepare():
            with self.assertRaisesRegex(Invalid, "instruction_out_of_turn"):
                g.next_step(first, ["read"])
            with self.assertRaisesRegex(Invalid, "instruction_out_of_turn"):
                g.expect_stop(first)
            return "done"

        g.expect_stop(g.read("read", prepare))
        self.assertEqual(self.finish(g)[0]["verdict"], "COMPLETE")
