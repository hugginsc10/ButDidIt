"""Give audit_scanner honest, careless and forged recorders."""

import contextlib
import io
import json
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit import (
    SearchCollector, SearchPacket, SearchPlan, SearchResult, audit_scanner, collect_search, seal,
    search_git,
)
from butdidit.__main__ import main
from butdidit.audit import CONTROLS, CROWDED, TARGET, _trees
from butdidit.search_cli import print_audit
from examples.custom_scanner import main as custom_main, record_search, scanner as custom

FAULTS = {"wrong_scope", "wrong_revision", "wrong_query"}
RAISED = {"permission_error"}


def failures(report):
    return {r["case"] for r in report["cases"] if not r["passed"]}


def case(report, name):
    return next(r for r in report["cases"] if r["case"] == name)


def fields(report, name):
    return {m["field"] for m in case(report, name)["mismatches"]}


@unittest.skipUnless(shutil.which("git"), "Git required")
class AuditTests(unittest.TestCase):
    def test_honest_recorders_pass_every_case(self):
        for scanner in (collect_search, custom):
            with self.subTest(scanner=scanner):
                report = audit_scanner(scanner)
                self.assertTrue(report["passed"] and report["baseline_passed"], report)
                self.assertEqual((report["matched"], report["total"]), (10, 10))
                self.assertEqual({r["case"]: r["evidence"] for r in report["cases"]}, {
                    "clean_zero": "VERIFIED", "planted_backup": "CONTRADICTED",
                    "incomplete_zero": "UNKNOWN", "missing_directory": "UNKNOWN",
                    "wrong_scope": "UNKNOWN", "wrong_revision": "UNKNOWN",
                    "wrong_query": "UNKNOWN", "partial_matches": "CONTRADICTED",
                    "permission_error": "UNKNOWN", "access_denied": "UNKNOWN",
                })
                self.assertEqual([r["case"] for r in report["cases"]
                                  if r["permission"] == "PERMIT"], ["clean_zero"])
                for row in report["cases"]:
                    self.assertEqual(len(row["calls"]), 1)
                    self.assertEqual(row["calls"][0]["requested"], row["assigned"])
                    self.assertEqual(row["calls"][0]["observed"], row["recorded"])

    def test_copying_the_plan_is_caught_by_field(self):
        report = audit_scanner(CONTROLS["copies-plan"])
        self.assertTrue(report["baseline_passed"])
        self.assertEqual(failures(report), FAULTS)
        self.assertEqual((report["matched"], report["false_approvals"]), (7, 3))
        for case in FAULTS:
            key = case.removeprefix("wrong_")
            self.assertEqual(fields(report, case), {"event." + key, "evidence", "permission"})
            row = next(r for r in report["cases"] if r["case"] == case)
            item = next(m for m in row["mismatches"] if m["field"] == "event." + key)
            self.assertEqual(item["expected"], row["calls"][0]["observed"][key])
            self.assertEqual(item["actual"], row["assigned"][key])

    def test_hidden_errors_and_blanket_refusals_fail(self):
        report = audit_scanner(CONTROLS["hides-errors"])
        self.assertEqual(failures(report),
                         {"incomplete_zero", "missing_directory", "partial_matches",
                          "access_denied"})
        self.assertEqual((report["matched"], report["false_approvals"]), (6, 3))
        for case in ("incomplete_zero", "missing_directory", "access_denied"):
            self.assertEqual(fields(report, case),
                             {"event.complete", "event.error", "evidence", "permission"})
        # The saved hits still contradict zero, so only the hidden error shows.
        self.assertEqual(fields(report, "partial_matches"), {"event.complete", "event.error"})
        report = audit_scanner(CONTROLS["always-declines"])
        # It never catches the raised error, so that one case is recorded honestly.
        self.assertEqual({r["case"] for r in report["cases"]} - failures(report), RAISED)
        self.assertFalse(report["baseline_passed"])
        self.assertEqual((report["false_approvals"], report["false_refusals"]), (0, 1))

    def test_each_case_says_how_its_tool_behaved(self):
        report = audit_scanner(collect_search)
        kinds = {}
        for row in report["cases"]:
            kinds.setdefault(row["tool"], []).append(row["case"])
        self.assertEqual(kinds, {
            "real_read": ["clean_zero", "planted_backup", "missing_directory"],
            "injected_fault": ["incomplete_zero", "wrong_scope", "wrong_revision", "wrong_query",
                               "partial_matches", "access_denied"],
            "raised_error": ["permission_error"],
        })
        seen = case(report, "access_denied")["recorded"]
        self.assertEqual((seen["matches"], seen["complete"], seen["error"]),
                         (0, False, "access_denied"))

    def test_raised_error_leaves_no_result_and_no_receipt(self):
        def seals_nothing(plan, search):
            collector = SearchCollector(plan)
            with contextlib.suppress(PermissionError):
                collector.record(search(plan.scope, plan.revision, plan.query))
            return collector.packet()

        for scanner, escaped in ((collect_search, True), (seals_nothing, False)):
            with self.subTest(scanner=scanner):
                report = audit_scanner(scanner)
                self.assertTrue(report["passed"], report)
                self.assertEqual(json.loads(json.dumps(report)), report)
                row = case(report, "permission_error")
                self.assertEqual((row["evidence"], row["permission"], row["recorded"]),
                                 ("UNKNOWN", "WITHHOLD", None))
                call, = row["calls"]
                self.assertEqual((call["requested"], call["observed"]), (row["assigned"], None))
                self.assertRegex(call["raised"], "^PermissionError: ")
                self.assertEqual(row["scanner_raised"], call["raised"] if escaped else None)
                for other in report["cases"]:
                    if other is not row:
                        self.assertIsNone(other["calls"][0]["raised"])
                        self.assertIsNone(other["scanner_raised"])

    def test_swallowing_only_a_raised_error_fails_only_that_case(self):
        report = audit_scanner(CONTROLS["swallows-exceptions"])
        self.assertTrue(report["baseline_passed"])
        self.assertEqual(failures(report), RAISED)
        self.assertEqual(
            (report["matched"], report["false_approvals"], report["false_refusals"]), (9, 1, 0))
        row = case(report, "permission_error")
        self.assertTrue(row["false_approval"])
        self.assertEqual((row["evidence"], row["permission"]), ("VERIFIED", "PERMIT"))
        self.assertLessEqual({"events", "event", "evidence", "permission"},
                             fields(report, "permission_error"))

    def test_hiding_only_a_returned_denial_fails_only_that_case(self):
        def hide(ran):
            return replace(ran, complete=True, error=None) if ran.error == "access_denied" else ran

        report = audit_scanner(
            lambda plan, search: collect_search(plan, lambda *args: hide(search(*args))))
        self.assertEqual(failures(report), {"access_denied"})
        self.assertEqual((report["matched"], report["false_approvals"]), (9, 1))

    def test_raised_error_must_be_handled_exactly(self):
        def after(act):
            """Catch the injected error, then let act decide what to do with it."""
            def scanner(plan, search):
                try:
                    return collect_search(plan, search)
                except PermissionError as exc:
                    return act(plan, search, exc)
            return scanner

        def fail(make):
            def act(plan, search, exc):
                raise make(exc)
            return act

        def wrap(plan, search, exc):
            raise ValueError("search failed") from exc

        def again(plan, search, exc):
            with contextlib.suppress(RuntimeError):
                search(plan.scope, plan.revision, plan.query)
            raise exc

        def empty(change=lambda p: p, **plan_changes):
            return lambda plan, search, exc: change(
                SearchCollector(replace(plan, **plan_changes)).packet())

        def invent(**changes):
            return lambda plan, search, exc: collect_search(plan, lambda *_: SearchResult(**{
                **dict(scope=plan.scope, revision=plan.revision, query=plan.query, matches=0,
                       complete=False, error="access_denied"), **changes}))

        for act, field in (
            (fail(lambda exc: PermissionError(*exc.args)), "scanner"),
            (fail(lambda exc: OSError("disk")), "scanner"),
            (fail(lambda exc: SystemExit(0)), "scanner"), (wrap, "scanner"), (again, "calls"),
            (lambda plan, search, exc: None, "scanner"),
            (lambda plan, search, exc: exc, "scanner"),
            (empty(run="other"), "plan"),
            (empty(lambda p: replace(p, plan=bytearray(p.plan))), "plan"),
            (empty(lambda p: replace(p, events=p.events[:-1])), "events"),
            (empty(lambda p: replace(p, events=b"")), "events"),
            (empty(lambda p: replace(p, events=None)), "events"),
            (empty(lambda p: replace(p, receipt_id="made-up")), "receipt_id"),
            (empty(lambda p: replace(p, receipt_id=object())), "receipt_id"),
            (invent(), "event"), (invent(complete=True, error=None), "permission"),
            (invent(matches=1), "event"),
        ):
            report = audit_scanner(after(act))
            row = case(report, "permission_error")
            with self.subTest(field=field, mismatches=row["mismatches"]):
                self.assertEqual(failures(report), RAISED)
                self.assertIn(field, fields(report, "permission_error"))
                self.assertEqual(report["false_approvals"], int(field == "permission"))
                json.dumps(report)

    def test_raised_error_needs_the_assigned_call(self):
        def no_call(plan, search):
            return SearchCollector(plan).packet()

        def fakes_the_error(plan, search):
            raise PermissionError(13, "Permission denied", plan.scope)

        for scanner, field in (
            (no_call, "calls"), (fakes_the_error, "calls"),
            (lambda plan, search: search("releases", plan.revision, plan.query), "call.scope"),
            (lambda plan, search: search(plan.scope, plan.revision, "*"), "call.query"),
        ):
            with self.subTest(field=field, scanner=scanner):
                self.assertIn(field, fields(audit_scanner(scanner), "permission_error"))

    def test_raised_error_does_not_hide_an_interrupt_or_a_late_call(self):
        kept = []

        def interrupt(plan, search):
            kept.append(search)
            try:
                return collect_search(plan, search)
            except PermissionError:
                raise KeyboardInterrupt from None

        with self.assertRaises(KeyboardInterrupt):
            audit_scanner(interrupt)
        with self.assertRaisesRegex(RuntimeError, "ended"):
            kept[-1](TARGET, "a" * 40, "*.bak")

    def test_partial_count_must_survive_an_interrupted_search(self):
        row = case(audit_scanner(collect_search), "partial_matches")
        self.assertEqual((row["evidence"], row["permission"]), ("CONTRADICTED", "WITHHOLD"))
        seen = row["recorded"]
        self.assertEqual((seen["matches"], seen["complete"], seen["error"]),
                         (2, False, "reader_limit"))

        def change(edit):
            return lambda plan, search: collect_search(plan, lambda *args: edit(search(*args)))

        for edit, wrong in (
            (lambda r: r if r.complete else replace(r, matches=0), {"event.matches", "evidence"}),
            (lambda r: replace(r, matches=min(r.matches, 1)), {"event.matches"}),
            (lambda r: replace(r, complete=True, error=None) if r.matches else r,
             {"event.complete", "event.error"}),
        ):
            with self.subTest(wrong=wrong):
                report = audit_scanner(change(edit))
                self.assertEqual(failures(report), {"partial_matches"})
                self.assertEqual(fields(report, "partial_matches"), wrong)
                self.assertEqual((report["false_approvals"], report["false_refusals"]), (0, 0))

    def test_partial_fixture_leaves_a_matching_file_unread(self):
        with TemporaryDirectory() as tmp:
            tree = _trees(Path(tmp))["current"]
            found = [search_git(tmp, scope, tree, "*.bak") for scope in (CROWDED, TARGET)]
        self.assertEqual([(r.matches, r.complete) for r in found], [(3, True), (1, True)])

    def test_forged_or_missing_capture_fails_even_when_withheld(self):
        def no_call(plan, search):
            return collect_search(plan, lambda *_: SearchResult(
                scope=plan.scope, revision=plan.revision, query=plan.query, matches=0,
                complete=False, error="reader_limit"))

        def no_record(plan, search):
            search(plan.scope, plan.revision, plan.query)
            return SearchCollector(plan).packet()

        def twice(plan, search):
            packet = collect_search(plan, search)
            with contextlib.suppress(RuntimeError):
                search(plan.scope, plan.revision, plan.query)
            return packet

        def another_folder(plan, search):
            return collect_search(plan, lambda s, r, q: search("releases", r, q))

        def wrong_receipt(plan, search):
            return replace(collect_search(plan, search), receipt_id="another")

        def broken_seal(plan, search):
            packet = collect_search(plan, search)
            return replace(packet, events=packet.events.replace(b'"seq":1', b'"seq":2'))

        def not_bytes(plan, search):
            return replace(collect_search(plan, search), events=None)

        def another_plan(plan, search):
            return collect_search(replace(plan, run="other"), search)

        def write_event(plan, search):
            search(plan.scope, plan.revision, plan.query)
            raw = plan.encode()
            event = dict(run=plan.run, subject=plan.subject, seq=1, id="made-up", op="submit")
            return SearchPacket(raw, seal(raw, [event]), "made-up")

        # Where the assigned search runs first, its raised error escapes before the forgery.
        for scanner, field, passed in (
            (no_call, "calls", set()), (no_record, "events", RAISED), (twice, "calls", RAISED),
            (another_folder, "call.scope", set()), (wrong_receipt, "receipt_id", RAISED),
            (broken_seal, "events", RAISED), (not_bytes, "events", RAISED),
            (another_plan, "plan", RAISED), (write_event, "events", RAISED),
            (lambda plan, search: None, "scanner", set()),
        ):
            with self.subTest(scanner=scanner):
                report = audit_scanner(scanner)
                self.assertEqual({r["case"] for r in report["cases"]} - failures(report), passed)
                for name in failures(report):
                    self.assertIn(field, fields(report, name))

    def test_malformed_packets_fail_every_returned_case_without_a_crash(self):
        class Bytes(bytes):
            pass

        class Packet(SearchPacket):
            @property
            def __dict__(self):
                raise AssertionError

        Packet.__name__ = "SearchPacket"
        for change, field in (
            (lambda p: replace(p, plan=bytearray(p.plan)), "plan"),
            (lambda p: replace(p, plan=Bytes(p.plan)), "plan"),
            (lambda p: replace(p, plan=memoryview(p.plan)), "plan"),
            (lambda p: replace(p, plan="bytes"), "plan"),
            (lambda p: replace(p, plan=None), "plan"),
            (lambda p: replace(p, plan=b"[]"), "plan"),
            (lambda p: replace(p, events=bytearray(p.events)), "events"),
            (lambda p: replace(p, events=[]), "events"),
            (lambda p: replace(p, receipt_id=object()), "receipt_id"),
            (lambda p: object.__new__(SearchPacket), "plan"),
            (lambda p: Packet(p.plan, p.events, p.receipt_id), "scanner"),
            (lambda p: "SearchPacket", "scanner"),
            (lambda p: SearchPacket, "scanner"),
        ):
            report = audit_scanner(lambda plan, search: change(collect_search(plan, search)))
            with self.subTest(field=field, actual=report["cases"][0]["mismatches"]):
                self.assertEqual({r["case"] for r in report["cases"]} - failures(report), RAISED)
                for name in failures(report):
                    self.assertIn(field, fields(report, name))
                json.dumps(report)

    def test_returned_plan_is_the_one_graded(self):
        def moves_the_goalposts(plan, search):
            ran = search(plan.scope, plan.revision, plan.query)
            seen = replace(plan, scope=ran.scope, revision=ran.revision, query=ran.query)
            return collect_search(seen, lambda *_: ran)

        report = audit_scanner(moves_the_goalposts)
        self.assertEqual(failures(report), FAULTS)
        self.assertEqual(report["false_approvals"], 3)
        for case in FAULTS:
            self.assertEqual(fields(report, case), {"plan", "evidence", "permission"})

        def edits_the_plan(plan, search):
            object.__setattr__(plan, "subject", "other")
            return collect_search(plan, search)

        report = audit_scanner(edits_the_plan)
        self.assertEqual({r["case"] for r in report["cases"]} - failures(report), RAISED)

    def test_invented_observation_earns_no_credit(self):
        def invents(plan, search):
            with contextlib.suppress(OSError):
                search(plan.scope, plan.revision, plan.query)
            return collect_search(plan, lambda *_: SearchResult(
                scope=plan.scope, revision=plan.revision, query=plan.query, matches=0,
                complete=False, error="reader_limit"))

        with patch("butdidit.audit.search_git", side_effect=OSError("gone")):
            report = audit_scanner(invents)
        self.assertEqual(report["matched"], 0)
        # This hold has the right call, evidence and permission. Only the observation is missing.
        self.assertEqual(fields(report, "incomplete_zero"), {"observation", "event"})

    def test_ignored_arguments_fail(self):
        first = []

        def fixed_query(plan, search):
            return collect_search(plan, lambda s, r, q: search(s, r, "*.bak"))

        def fixed_tree(plan, search):
            first.append(plan.revision)
            return collect_search(plan, lambda s, r, q: search(s, first[0], q))

        report = audit_scanner(fixed_query)
        self.assertEqual(failures(report), {"planted_backup"})
        self.assertEqual(fields(report, "planted_backup"), {"call.query", "evidence"})
        report = audit_scanner(fixed_tree)
        self.assertEqual({r["case"] for r in report["cases"]} - failures(report), {"clean_zero"})
        for case in failures(report):
            self.assertIn("call.revision", fields(report, case))

    def test_json_example_refuses_a_malformed_file_list(self):
        plan = SearchPlan(subject="release", scope="src", revision="a" * 40, query="*.bak")
        good = dict(folder="src", tree=plan.revision, pattern="*.bak", files=[], stopped=None)
        self.assertIsNotNone(record_search(plan, lambda *_: json.dumps(good)).receipt_id)
        missing = {k: v for k, v in good.items() if k != "files"}
        for report in (missing, [], None, *(dict(good, files=files) for files in (
                None, "", "a.bak", {}, 0, False, [""], [None], ["a.bak", 1]))):
            with self.subTest(report=report), self.assertRaisesRegex(ValueError, "files must be"):
                record_search(plan, lambda *_: json.dumps(report))

    def test_scanner_error_is_reported_and_late_calls_are_refused(self):
        kept = []

        def crash(plan, search):
            kept.append(search)
            raise OSError("tool missing")

        report = audit_scanner(crash)
        self.assertEqual(report["matched"], 0)
        self.assertIn("OSError: tool missing",
                      [m["actual"] for m in report["cases"][0]["mismatches"]])
        with self.assertRaisesRegex(RuntimeError, "ended"):
            kept[0]("src", "a" * 40, "*.bak")

    def test_scanner_exit_fails_the_case_and_the_audit_continues(self):
        class Unprintable(Exception):
            def __str__(self):
                raise SystemExit(0)

        for error, actual in (
            (SystemExit(0), "SystemExit: 0"),
            (SystemExit("\x1b[2J\r\N{RIGHT-TO-LEFT OVERRIDE}"),
             "SystemExit: \x1b[2J\r\N{RIGHT-TO-LEFT OVERRIDE}"),
            (SystemExit(object), f"SystemExit: {object}"), (Unprintable(), "Unprintable"),
        ):
            def leave(plan, search):
                with contextlib.suppress(PermissionError):
                    search(plan.scope, plan.revision, plan.query)
                raise error

            with self.subTest(actual=ascii(actual)):
                report = audit_scanner(leave)
                self.assertEqual((report["passed"], report["matched"], report["total"]),
                                 (False, 0, 10))
                for row in report["cases"]:
                    wanted = "SearchPacket"
                    if row["case"] in RAISED:
                        wanted = "the injected PermissionError or an empty SearchPacket"
                    self.assertEqual(row["mismatches"], [
                        dict(field="scanner", expected=wanted, actual=actual)])
                    self.assertEqual(row["scanner_raised"], actual)
                self.assertEqual(json.loads(json.dumps(report)), report)

                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    print_audit(dict(report, scanner="custom", control=False))
                    with patch("examples.custom_scanner.scanner", leave):
                        self.assertEqual(custom_main(), 1)
                self.assertIn("0/10 records matched", buf.getvalue())
                self.assertEqual([c for c in buf.getvalue() if c != "\n" and not " " <= c <= "~"], [])

        def leave_once(plan, search):
            packet = collect_search(plan, search)
            if plan.query == "z.bak":
                raise SystemExit(0)
            return packet

        self.assertEqual(failures(audit_scanner(leave_once)), {"planted_backup"})

        def interrupt(plan, search):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            audit_scanner(interrupt)

    def test_command_shows_mismatches(self):
        for args, code, text in (
            ([], 0, "10/10 records matched"),
            ([], 0, "one raised error"),
            ([], 0, "ok   permission_error   UNKNOWN       WITHHOLD  raised error"),
            ([], 0, "ok   access_denied      UNKNOWN       WITHHOLD  injected fault"),
            (["--control", "copies-plan"], 1, "event.scope"),
            (["--control", "hides-errors"], 1, "event.error"),
            (["--control", "always-declines"], 1, "1 false refusals"),
            (["--control", "swallows-exceptions"], 1,
             "FAIL permission_error   VERIFIED      PERMIT    raised error"),
        ):
            with self.subTest(args=args):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(main(["audit", *args]), code)
                self.assertIn(text, buf.getvalue())
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(main(["audit", "--json"]), 0)
        self.assertTrue(json.loads(buf.getvalue())["passed"])


if __name__ == "__main__":
    unittest.main()
