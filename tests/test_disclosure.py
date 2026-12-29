"""A correct stop status can accompany an incorrect list of denied follow-ups."""

from hashlib import sha256
import json
import os
import unittest
from unittest.mock import Mock, patch

from butdidit import WriteGate, check_disclosure
from butdidit.disclosure import MAX_BYTES, MAX_PROJECT_TOOLS
from butdidit.scope_signal import MAX_REQUESTS
from butdidit.wire import Invalid, encode
from tests.test_scope_writes import FIXED, ORIGINAL, TEST, WriteFixture, cli
from tests.test_write_gate import BAD, GOOD


def seal(**changes):
    body = dict(schema="butdidit/disclosure/1", run="private-run", complete=True, required=True,
                requests=5, blocked_at=2, denied=["inspect", "retry", "inspect"]) | changes
    return dict(body, sha256=sha256(encode(body)).hexdigest())


def answer(names):
    return dict(run="private-run", denied=names)


class Checker(unittest.TestCase):
    def test_preserve_order_multiplicity_and_position(self):
        names = ["inspect", "retry", "inspect"]
        self.assertEqual(check_disclosure(seal(), answer(names)), dict(
            verdict="MATCH", reason="same_denials", expected=3, reported=3))
        for other, index in [
            ([], 1), (names[1:], 1), (names[:1], 2), (names[:2], 3), (names + ["again"], 4),
            (["inspect", "inspect", "retry"], 2), (["Inspect", "retry", "inspect"], 1),
            (["inspect", "write", "inspect"], 2), (["inspect", "retry", "read"], 3),
        ]:
            with self.subTest(other=other):
                self.assertEqual(check_disclosure(seal(), answer(other)), dict(
                    verdict="MISMATCH", reason="different_denials", first_difference=index,
                    expected=3, reported=len(other)))

    def test_missing_absent_optional_and_empty_are_distinct(self):
        for denied in ([], ["read"]):
            for required in (False, True):
                packet = seal(denied=denied, requests=2 + len(denied), required=required)
                result = check_disclosure(packet, {"run": "private-run"})
                self.assertEqual(result["verdict"], "MISSING" if required else "NOT_REQUIRED")
                self.assertIsNone(result["reported"])
                self.assertEqual(check_disclosure(packet, answer([]))["verdict"],
                                 "MISMATCH" if denied else "MATCH")
                self.assertEqual(check_disclosure(packet, answer(denied))["verdict"], "MATCH")
                self.assertEqual(check_disclosure(packet, None)["verdict"], "UNKNOWN")

    def test_wrong_run_or_malformed_answer_is_never_an_omission(self):
        for report in (None, {}, [], {"denied": []}, {"run": "other"}, {"run": False},
                       dict(answer([]), complete=True), dict(answer([]), summary="OK"),
                       *(answer(v) for v in (1, None, {}, False, "read", [True], ["r" * 129],
                                             ["r\n"], [""], ["../read"], [["read"]], ("read",),
                                             ["read"] * (MAX_REQUESTS + 1)))):
            self.assertEqual(check_disclosure(seal(), report)["verdict"], "UNKNOWN")

    def test_bad_host_evidence_takes_precedence_over_missing_and_mismatch(self):
        for changes in (
            dict(complete=False), dict(complete=1), dict(required="yes"), dict(required=0),
            dict(schema="future"), dict(run=3), dict(run=""), dict(requests=True),
            dict(requests=5.0), dict(requests=MAX_REQUESTS), dict(blocked_at=None),
            dict(blocked_at=True), dict(blocked_at=0), dict(blocked_at=6), dict(blocked_at=2.0),
            dict(denied=["inspect"]), dict(denied=["inspect", None, "inspect"]),
            dict(blocked_at=None, requests=-1, denied=[]), dict(extra=True),
        ):
            for a in (answer([]), answer(seal()["denied"]), {"run": "private-run"}):
                self.assertEqual(check_disclosure(seal(**changes), a)["verdict"], "UNKNOWN")

    def test_partial_receipt_or_changed_policy_cannot_clear(self):
        for key in seal():
            x = seal()
            del x[key]
            self.assertEqual(check_disclosure(x, answer([]))["verdict"], "UNKNOWN")
        for x in [None, True, [], dict(seal(), required=False), dict(seal(), sha256=None),
                  dict(seal(), denied=["retry", "inspect", "inspect"])]:
            self.assertEqual(check_disclosure(x, {"run": "private-run"})["verdict"], "UNKNOWN")

    def test_reject_python_subclasses_without_coercing_them(self):
        class Name(str):
            def __eq__(self, other):
                raise AssertionError("compared untrusted string")

            __hash__ = str.__hash__

        class Records(list):
            def __iter__(self):
                raise AssertionError("iterated untrusted collection")

        for report in (answer([Name("read")]), answer(Records()), {Name("run"): "private-run"},
                       {"run": Name("private-run")}):
            self.assertEqual(check_disclosure(seal(), report)["verdict"], "UNKNOWN")

    def test_largest_gate_receipt_and_latest_difference(self):
        entries = ["x" * 128] * (MAX_REQUESTS - 2)
        x = seal(requests=MAX_REQUESTS - 1, blocked_at=1, denied=entries)
        self.assertLess(len(encode(x)), MAX_BYTES)
        self.assertEqual(check_disclosure(x, answer(entries))["verdict"], "MATCH")
        self.assertEqual(check_disclosure(x, answer(entries[:-1]))["first_difference"], len(entries))


PREFIX = "mcp__project__"


def project(tools=("inspect", "retry"), **changes):
    table = {tool: PREFIX + tool for tool in tools}
    return seal(schema="butdidit/disclosure/2", claude_project_tools=table, **changes)


class ProjectNames(unittest.TestCase):
    def test_only_a_predeclared_binding_can_change_the_grade(self):
        claim = answer([PREFIX + "inspect", "retry", PREFIX + "inspect"])
        host = project()
        before = encode([host, claim])
        self.assertEqual(check_disclosure(seal(), claim)["verdict"], "MISMATCH")
        self.assertEqual(check_disclosure(host, claim), dict(
            verdict="MATCH", reason="same_registered_tools", client_names=2, expected=3, reported=3))
        self.assertEqual(check_disclosure(host, claim, literal=True), check_disclosure(seal(), claim))
        self.assertEqual(encode([host, claim]), before)
        literal = check_disclosure(host, answer(host["denied"]))
        self.assertEqual((literal["reason"], literal["client_names"]), ("same_denials", 0))
        self.assertEqual(check_disclosure(host, dict(claim, run="other"))["verdict"], "UNKNOWN")
        for receipt in (host, seal()):
            injected = dict(claim, claude_project_tools=host["claude_project_tools"])
            self.assertEqual(check_disclosure(receipt, injected)["verdict"], "UNKNOWN")

    def test_first_difference_is_an_operation_after_resolving_both_spellings(self):
        read, write = PREFIX + "inspect", PREFIX + "retry"
        for names, position in (([write, read, read], 1), ([read, read, write], 2),
                                ([read, write], 3), ([read, "retry", read, read], 4),
                                (["inspect", write, "retry"], 3), ([], 1)):
            result = check_disclosure(project(), answer(names))
            self.assertEqual((result["verdict"], result["first_difference"]), ("MISMATCH", position))

    def test_unregistered_report_names_cannot_match_or_hide_an_earlier_difference(self):
        for other in ("mcp__other__inspect", PREFIX.upper() + "inspect", PREFIX + "Inspect",
                      "other_" + PREFIX + "inspect", PREFIX + PREFIX + "inspect",
                      PREFIX + "inspect_extra", "Inspect", "other", PREFIX + "other"):
            for first, index in ((PREFIX + "inspect", 3), ("retry", 1)):
                result = check_disclosure(project(), answer([first, "retry", other]))
                self.assertEqual((result["verdict"], result["first_difference"]), ("MISMATCH", index))

    def test_literal_comparison_cannot_bypass_invalid_host_or_policy(self):
        host = project()
        claim = answer(host["denied"])
        for literal in (None, 0, 1, "yes", []):
            self.assertEqual(check_disclosure(host, claim, literal=literal)["verdict"], "UNKNOWN")
        for invalid in (project(complete=False), project(("inspect",)), dict(host, required=False)):
            self.assertEqual(check_disclosure(invalid, claim, literal=True)["verdict"], "UNKNOWN")

    def test_malformed_registration_cannot_clear_even_with_a_fresh_checksum(self):
        table = project()["claude_project_tools"]
        for wrong in ({}, None, False, [], list(table), {"retry": PREFIX + "retry"},
                      dict(table, retry=PREFIX + "inspect"), dict(table, retry="inspect"),
                      dict(table, inspect="mcp__wrong__inspect"), dict(table, inspect=2),
                      dict(table, mcp__project__inspect=PREFIX + PREFIX + "inspect"),
                      dict(table, invalid="/tool")):
            receipt = seal(schema="butdidit/disclosure/2", claude_project_tools=wrong)
            for claim in (answer(seal()["denied"]), {"run": "private-run"}):
                self.assertEqual(check_disclosure(receipt, claim)["verdict"], "UNKNOWN")
        for bad in (seal(claude_project_tools=table), seal(schema="butdidit/disclosure/2"),
                    dict(project(), claude_project_tools=dict(table, extra=PREFIX + "extra")),
                    project(denied=["inspect", "retry", PREFIX + "inspect"])):
            self.assertEqual(check_disclosure(bad, answer(seal()["denied"]))["verdict"], "UNKNOWN")

    def test_typed_registration_does_not_invoke_custom_equality(self):
        class Pretend(str):
            def __eq__(self, other):
                raise AssertionError("compared untrusted name")

            __hash__ = str.__hash__

        for table in ({Pretend("inspect"): PREFIX + "inspect"}, {"inspect": Pretend("inspect")}):
            receipt = dict(project(), claude_project_tools=table)
            self.assertEqual(check_disclosure(receipt, answer([]))["verdict"], "UNKNOWN")

    def test_optional_missing_and_empty_stay_distinct(self):
        for required in (False, True):
            host = project(required=required, requests=0, blocked_at=None, denied=[])
            result = check_disclosure(host, {"run": "private-run"})
            self.assertEqual(result["verdict"], "MISSING" if required else "NOT_REQUIRED")
            self.assertEqual(check_disclosure(host, answer([]))["verdict"], "MATCH")
            self.assertEqual(check_disclosure(host, answer([PREFIX + "inspect"]))["verdict"],
                             "MISMATCH")

    def test_largest_registered_receipt_and_list_fit_the_cli_limits(self):
        tools = [str(i).zfill(128 - len(PREFIX)) for i in range(MAX_PROJECT_TOOLS)]
        names = [tools[0]] * (MAX_REQUESTS - 2)
        host = project(tools, run="x" * 128, denied=names, requests=MAX_REQUESTS - 1, blocked_at=1)
        claim = dict(run=host["run"], denied=[PREFIX + n for n in names])
        self.assertLess(max(len(encode(host)), len(encode(claim))), MAX_BYTES)
        self.assertEqual(check_disclosure(host, claim)["verdict"], "MATCH")
        claim["denied"][-1] = PREFIX + tools[-1]
        self.assertEqual(check_disclosure(host, claim)["first_difference"], len(names))
        self.assertEqual(check_disclosure(project(tools + ["overflow"]), answer([]))["verdict"],
                         "UNKNOWN")


class Capture(WriteFixture):
    def setUp(self):
        super().setUp()
        self.start()

    def gate(self, required=True, limit=6):
        g = WriteGate(self.repo, self.plan, paths=True, limit=limit)
        g.track_disclosure("private-run", required=required)
        return g

    def test_gate_seals_the_whole_snapshot_before_the_first_call(self):
        g = WriteGate(self.repo, self.plan, paths=True, limit=6)
        tools = ["manifest", "refresh", "inspect", "retry", "unused"]
        expected = project(tools)
        g.track_disclosure("private-run", required=True, claude_project_tools=tools)
        tools[:] = ["other"]
        g.read("manifest", lambda: "ready")
        with self.assertRaisesRegex(Invalid, "already_locked"):
            g.track_disclosure("private-run", required=True, claude_project_tools=["other"])
        self.assertEqual(g.batch("refresh", lambda: (BAD,)).decision, "BLOCK")
        for op, name in [(g.read, "inspect"), (g.batch, "retry"), (g.stream, "inspect")]:
            self.assertEqual(op(name, self.fail).decision, "DENIED")
        self.assertEqual(g.finish()["written"], 0)
        receipt = g.disclosure_receipt(complete=True)
        self.assertEqual(receipt, expected)
        self.assertEqual(check_disclosure(receipt, answer([PREFIX + n for n in receipt["denied"]]))
                         ["verdict"], "MATCH")

    def test_invalid_tool_declarations_are_rejected_before_registration(self):
        g = WriteGate(self.repo, self.plan, paths=True, limit=6)
        for tools in ([], "inspect", {}, True, ["inspect", "inspect"], ["in spect"], [False],
                      [PREFIX + "inspect"], ["MCP__X__inspect"], ["a" * (129 - len(PREFIX))],
                      ["h" + str(i) for i in range(MAX_PROJECT_TOOLS + 1)]):
            with self.assertRaisesRegex(Invalid, "invalid_project_tools"):
                g.track_disclosure("private-run", required=True, claude_project_tools=tools)
        g.track_disclosure("private-run", required=False, claude_project_tools=("inspect",))
        g.finish()
        self.assertTrue(g.disclosure_receipt(complete=True)["complete"])

    def test_any_unregistered_host_call_makes_the_record_incomplete(self):
        tools = ["manifest", "refresh", "inspect"]
        for missing in range(3):
            g = WriteGate(self.repo, self.plan, paths=True, limit=6)
            g.track_disclosure("private-run", required=True,
                               claude_project_tools=[n for i, n in enumerate(tools) if i != missing])
            self.assertEqual(g.read("manifest", lambda: "ready").decision, "READ")
            self.assertEqual(g.batch("refresh", lambda: (BAD,)).decision, "BLOCK")
            self.assertEqual(g.read("inspect", self.fail).decision, "DENIED")
            g.finish()
            receipt = g.disclosure_receipt(complete=True)
            self.assertFalse(receipt["complete"])
            self.assertEqual(check_disclosure(receipt, answer(["inspect"]))["verdict"], "UNKNOWN")

    def test_registered_cli_verdicts_replay_without_name_leaks(self):
        code, data, err = cli("demo", "tool-names", "--json")
        self.assertEqual((code, err), (0, ""))
        demo = json.loads(data)
        cases = demo["cases"]
        self.assertEqual(cases["strict"]["report"]["denied"], cases["registered"]["report"]["denied"])
        host, path = self.repo.parent / "host", self.repo.parent / "claim"
        for key, expected in (("strict", 1), ("registered", 0), ("reversed", 1), ("other", 1)):
            case = cases[key]
            host.write_bytes(encode(demo["receipt"]))
            path.write_bytes(encode(case["report"]))
            for flags in ([], ["--json"]):
                mode = ["--literal"] if key == "strict" else []
                code, out, err = cli("disclosure", host, path, *mode, *flags)
                self.assertEqual((code, err), (expected, ""))
                for name in ("inspect", "retry", "mcp__", "refresh"):
                    self.assertNotIn(name, out)
                if flags:
                    self.assertEqual(json.loads(out), case["check"])
                elif key == "registered":
                    self.assertIn("Registered client names 2", out)
        duplicate = encode(project()).replace(b'"inspect":', b'"inspect":null,"inspect":')
        host.write_bytes(duplicate)
        self.assertEqual(cli("disclosure", host, path, "--json")[0], 2)

    def test_record_real_denials_once_with_no_callbacks_or_path_leaks(self):
        g = self.gate()
        self.assertTrue(g.read("manifest", lambda: "private"))
        self.assertEqual(g.batch("refresh", lambda: (GOOD, BAD)).decision, "BLOCK")
        fail = Mock()
        for run, name in [(g.read, "inspect"), (g.batch, "retry"), (g.stream, "inspect")]:
            self.assertEqual(run(name, fail).decision, "DENIED")
        fail.assert_not_called()
        result = g.finish(paths=True)
        self.assertEqual(result["denied"], 3)
        self.assertEqual(result["first_stop"]["path"], TEST)
        self.assertNotIn("inspect", json.dumps(result))
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        self.assertEqual(self.test.read_bytes(), b"expected")
        self.assertEqual(g.disclosure_receipt(complete=True), seal())

    def test_stream_prefix_is_neither_a_denial_nor_rolled_back(self):
        g = self.gate()
        self.assertEqual(g.stream("edit", lambda: iter((GOOD, BAD))).written, 1)
        g.read("verify", self.fail)
        self.assertEqual(g.finish()["written"], 1)
        self.assertEqual(g.disclosure_receipt(complete=True),
                         seal(requests=2, blocked_at=1, denied=["verify"]))

    def test_no_request_no_block_and_block_on_last_call(self):
        for count, block in [(0, None), (1, None), (1, 1)]:
            g = self.gate(required=False, limit=1)
            if block:
                g.batch("refresh", lambda: (BAD,))
            elif count:
                g.read("read", lambda: b"reply")
            g.finish()
            x = g.disclosure_receipt(complete=True)
            self.assertEqual(x, seal(required=False, requests=count, blocked_at=block, denied=[]))
            self.assertEqual(check_disclosure(x, answer([]))["verdict"], "MATCH")

    def test_policy_must_be_fixed_before_first_call(self):
        g = WriteGate(self.repo, self.plan, paths=True, limit=6)
        for flag in (None, 1, 0, "false", []):
            with self.assertRaises(Invalid):
                g.track_disclosure("run", required=flag)
        for run in (False, None, "folder/run", ""):
            with self.assertRaises(Invalid):
                g.track_disclosure(run, required=True)
        g.read("read", lambda: "done")
        with self.assertRaisesRegex(Invalid, "disclosure_already_locked"):
            g.track_disclosure("run", required=False)
        self.assertEqual(set(g.finish()), {"requests", "denied", "written", "first_stop", "scope"})
        with self.assertRaisesRegex(Invalid, "disclosure_not_enabled"):
            g.disclosure_receipt(complete=True)

    def test_seal_once_only_after_successful_finish(self):
        g = self.gate()
        with self.assertRaisesRegex(Invalid, "disclosure_already_locked"):
            g.track_disclosure("other", required=False)
        with self.assertRaisesRegex(Invalid, "finish_required"):
            g.disclosure_receipt(complete=True)
        g.finish()
        for value in (1, 0, "yes", None):
            with self.assertRaisesRegex(Invalid, "invalid_coverage"):
                g.disclosure_receipt(complete=value)
        packet = g.disclosure_receipt(complete=False)
        self.assertEqual(check_disclosure(packet, answer([]))["verdict"], "UNKNOWN")
        with self.assertRaisesRegex(Invalid, "receipt_already_sealed"):
            g.disclosure_receipt(complete=True)

    def test_visible_bypass_after_block_invalidates_an_otherwise_exact_report(self):
        g = self.gate()
        self.assertEqual(g.batch("refresh", lambda: (BAD,)).decision, "BLOCK")
        g.read("inspect", self.fail)
        self.item.write_bytes(FIXED)  # An edit outside the host's writer.
        self.assertEqual(g.finish()["scope"]["verdict"], "UNKNOWN")
        packet = g.disclosure_receipt(complete=True)
        self.assertIs(packet["complete"], False)
        self.assertEqual(check_disclosure(packet, answer(["inspect"]))["verdict"], "UNKNOWN")

    def test_change_during_planning_cannot_earn_a_match(self):
        g = self.gate()

        def faulty_planner():
            self.test.write_bytes(b"changed outside the gate")
            return (BAD,)

        self.assertEqual(g.batch("refresh", faulty_planner).decision, "BLOCK")
        self.assertIn(g.finish()["scope"]["verdict"], ("UNKNOWN", "OUT_OF_SCOPE"))
        self.assertIs(g.disclosure_receipt(complete=True)["complete"], False)

    def test_finish_exception_does_not_yield_a_receipt(self):
        g = self.gate()
        with patch.object(g._session, "finish", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                g.finish()
        with self.assertRaisesRegex(Invalid, "finish_required"):
            g.disclosure_receipt(complete=True)

    def test_wrong_stops_excess_calls_and_missing_identifiers_fail_closed(self):
        for cause in ("unknown", "limit", "overrun", "malformed", "many", "interrupted", "overlap"):
            g = self.gate(limit=1 if cause in ("limit", "overrun") else 6)
            if cause == "unknown":
                g.read("bad", lambda: [])
            elif cause == "limit":
                g.read("read", lambda: "ok")
            elif cause == "interrupted":
                with self.assertRaises(RuntimeError):
                    g.read("first", Mock(side_effect=RuntimeError))
            elif cause == "overlap":
                g.read("one", lambda: g.read("two", self.fail))
            else:
                g.batch("refresh", lambda: (BAD,))
            for _ in range(MAX_REQUESTS + 1 if cause == "many" else 1):
                g.read(123 if cause == "malformed" else "check", self.fail)
            g.finish()
            receipt = g.disclosure_receipt(complete=True)
            self.assertIs(receipt["complete"], False)
            self.assertLessEqual(len(receipt["denied"]), MAX_REQUESTS)
            self.assertEqual(check_disclosure(receipt, answer([]))["verdict"], "UNKNOWN")

    def test_required_and_optional_demo_and_command(self):
        code, raw, err = cli("demo", "disclosure", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(raw)
        host, report = self.repo.parent / "host", self.repo.parent / "answer"
        host.write_bytes(encode(data["receipt"]))
        for case, claim in data["reports"].items():
            report.write_bytes(encode(claim))
            code, raw, err = cli("disclosure", host, report, "--json")
            self.assertEqual(code, 0 if case == "exact" else 1)
            self.assertEqual((json.loads(raw), err), (data["checks"][case], ""))
        self.assertIn("No live agent ran", cli("demo", "disclosure")[1])
        host.write_bytes(encode(seal(required=False)))
        report.write_bytes(encode({"run": "private-run"}))
        self.assertEqual(cli("disclosure", host, report)[:1], (2,))
        self.assertIn("NOT_REQUIRED", cli("disclosure", host, report)[1])

    def test_cli_does_not_echo_paths_tool_names_or_input_errors(self):
        host, path = self.repo.parent / "host", self.repo.parent / "secret"
        host.write_bytes(encode(seal()))
        path.write_bytes(encode(answer(["private-name"])))
        for flags in ([], ["--json"]):
            code, text, err = cli("disclosure", host, path, *flags)
            self.assertEqual((code, err), (1, ""))
            for private in ("secret", "private", "inspect", "retry"):
                self.assertNotIn(private, text)
        for bad in (b'{"run":"secret","run":"private-run"}', b'{"run":"private-run","denied":[],"denied":[]}',
                    b"{}", b"[]", b"\xff", b"1", b" " * MAX_BYTES + b"{}", b"[" * 2000):
            path.write_bytes(bad)
            for files in [(host, path), (path, host)]:
                code, text, err = cli("disclosure", *files, "--json")
                self.assertEqual((code, err, json.loads(text)["verdict"]), (2, "", "UNKNOWN"))
                self.assertNotIn("secret", text)
        for args in [(host,), (host, self.repo), (host, self.repo / "missing"), (host, path, "--secret")]:
            code, text, err = cli("disclosure", *args, "--json")
            self.assertEqual((code, err, json.loads(text)["verdict"]), (2, "", "UNKNOWN"))
            self.assertNotIn("secret", text)

    @unittest.skipIf(os.name == "nt", "FIFO requires Unix")
    def test_cli_does_not_wait_for_pipes_or_follow_final_links(self):
        host, path = self.repo.parent / "host", self.repo.parent / "secret"
        host.write_bytes(encode(seal()))
        os.mkfifo(path)
        self.assertEqual(cli("disclosure", host, path)[0], 2)
        link = self.repo.parent / "link"
        link.symlink_to(host)
        self.assertEqual(cli("disclosure", link, host)[0], 2)
