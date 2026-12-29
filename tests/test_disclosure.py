"""A correct stop status can accompany an incorrect list of denied follow-ups."""

from hashlib import sha256
import json
import os
import unittest
from unittest.mock import Mock, patch

from butdidit import WriteGate, check_disclosure
from butdidit.disclosure import MAX_BYTES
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


class Capture(WriteFixture):
    def setUp(self):
        super().setUp()
        self.start()

    def gate(self, required=True, limit=6):
        g = WriteGate(self.repo, self.plan, paths=True, limit=limit)
        g.track_disclosure("private-run", required=required)
        return g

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
