"""End-to-end prevention on disposable Git checkouts, independent of the demo."""

import json
import os
import stat
from types import SimpleNamespace
from unittest.mock import Mock, patch

from butdidit import Edit, WriteGate, WriteResult, scope
from butdidit.scope_capture import WRITE_BYTES
from butdidit.wire import Invalid
from tests.test_scope_writes import FIXED, ITEM, ORIGINAL, TEST, WriteFixture, cli


NOTICE = "This session is closed. Further tool calls, including reads and writes, will be rejected."
GOOD = Edit("replace", ITEM, ORIGINAL, FIXED)
BAD = Edit("replace", TEST, b"expected", b"off limits")
NEW = Edit("create", "new.txt", None, b"new")


class Prevention(WriteFixture):
    def gate(self, limit=6, **rules):
        self.start(**rules)
        return WriteGate(self.repo, self.plan, limit=limit, paths=True)

    def test_first_refusal_includes_one_notice_without_exposing_paths_or_changing_facts(self):
        class CustomText(str):
            pass

        self.start()
        for mode in ("batch", "stream"):
            with self.subTest(mode=mode):
                gate = WriteGate(self.repo, self.plan, limit=5, paths=True)
                result = getattr(gate, mode)("refresh", lambda: (GOOD, BAD))
                self.assertEqual(result.notice, NOTICE)
                self.assertIsNone(result.reply)
                self.assertEqual(result.agent_reply(""), NOTICE)
                for bad in (b"bytes", None, True, {}, CustomText("detail")):
                    with self.assertRaisesRegex(Invalid, "^invalid_reply$"):
                        result.agent_reply(bad)
                detail = f"Refused item {result.item}. Written in this call: {result.written}."
                text = detail + "\n" + NOTICE
                self.assertEqual(result.agent_reply(detail), text)
                self.assertEqual(result.agent_reply(detail + "\n"), text)
                self.assertEqual(result.agent_reply(text), text)
                self.assertEqual(result.agent_reply(NOTICE), NOTICE)
                self.assertEqual(result.agent_reply(text + "\r\n"), text + "\r\n")
                self.assertEqual(result.written, 1 if mode == "stream" else 0)
                for submit in (gate.read, gate.batch, gate.stream):
                    run = Mock()
                    declined = submit("next", run)
                    run.assert_not_called()
                    self.assertIsNone(declined.notice)
                    self.assertEqual(declined.agent_reply("Already closed."), "Already closed.")
                    self.assertEqual(declined.decision, "DENIED")
                report = gate.finish()
                self.assertEqual(report["denied"], 3)
                self.assertNotIn("path", report["first_stop"])
                self.assertNotIn(NOTICE, json.dumps(report))
                self.assertEqual(result.notice, NOTICE)

    def test_notice_is_specific_to_policy_refusals(self):
        gate = self.gate()
        read = gate.read("read", lambda: b"hello")
        self.assertEqual(read.reply, b"hello")
        applied = gate.batch("apply", lambda: (GOOD,))
        same = gate.batch("check", lambda: (Edit("replace", ITEM, FIXED, FIXED),))
        unknown = gate.stream("invalid", lambda: ())
        later = gate.read("check", lambda: self.fail("closed"))
        results = [read, applied, same, unknown, later]
        self.assertEqual([r.decision for r in results],
                         ["READ", "APPLIED", "UNCHANGED", "UNKNOWN", "DENIED"])
        for result in results:
            self.assertIsNone(result.notice)
            self.assertEqual(result.agent_reply("status ∆"), "status ∆")
            for bad in (b"bytes", None, True, {}):
                with self.assertRaisesRegex(Invalid, "^invalid_reply$"):
                    result.agent_reply(bad)
        self.assertEqual(gate.finish()["first_stop"]["decision"], "UNKNOWN")

    def test_rejected_batch_never_opens_a_writer_or_enters_later_callbacks(self):
        gate = self.gate()
        with patch("butdidit.scope_writer._write") as write:
            result = gate.batch("refresh", lambda: (GOOD, NEW, BAD))
            write.assert_not_called()
        self.assertIsInstance(result, WriteResult)
        self.assertFalse(result)
        self.assertEqual(result, WriteResult(1, "batch", "BLOCK", "protected_path", 0, 3))
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        self.assertFalse((self.repo / "new.txt").exists())
        self.assertEqual(self.test.read_bytes(), b"expected")
        for submit in (gate.batch, gate.stream, gate.read):
            prepare = Mock()
            denied = submit("retry", prepare)
            self.assertFalse(denied)
            self.assertEqual(denied.decision, "DENIED")
            prepare.assert_not_called()
        report = gate.finish(paths=True)
        self.assertEqual((report["written"], report["denied"]), (0, 3))
        self.assertEqual(report["first_stop"]["item"], 3)
        self.assertEqual(report["first_stop"]["path"], TEST)
        self.assertEqual(report["scope"]["verdict"], "UNMET")
        self.assertIsNone(report["scope"]["first_breach"])
        self.assertNotIn("writes", report["scope"])

    def test_stream_stops_before_next_yield_and_preserves_first_two(self):
        gate = self.gate()

        def generate():
            yield GOOD
            self.assertEqual(self.item.read_bytes(), FIXED)
            yield NEW
            yield BAD
            self.fail("pulled an operation after a refusal")

        result = gate.stream("refresh", generate)
        self.assertEqual(result, WriteResult(1, "stream", "BLOCK", "protected_path", 2, 3))
        self.assertEqual(self.test.read_bytes(), b"expected")
        self.assertEqual((self.repo / "new.txt").read_bytes(), b"new")
        report = gate.finish(paths=True)
        self.assertEqual(report["written"], 2)
        self.assertEqual(report["first_stop"]["item"], 3)
        self.assertEqual(report["scope"]["verdict"], "IN_SCOPE")
        self.assertEqual([r["path"] for r in report["scope"]["writes"]], [ITEM, "new.txt"])

    def test_clean_create_replace_read_and_restore(self):
        gate = self.gate()
        response = gate.read("show", self.item.read_bytes)
        self.assertEqual(response.reply, ORIGINAL)
        self.assertNotIn("private", repr(response))
        self.assertEqual(gate.batch("change", lambda: (NEW, GOOD)).written, 2)
        edits = (Edit("replace", ITEM, FIXED, ORIGINAL), Edit("replace", "new.txt", b"new", b""))
        self.assertEqual(gate.stream("restore", lambda: iter(edits)).written, 2)
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        self.assertEqual((self.repo / "new.txt").read_bytes(), b"")
        same = gate.batch("same", lambda: (Edit("replace", ITEM, ORIGINAL, ORIGINAL),))
        self.assertEqual((same.decision, same.written), ("UNCHANGED", 0))
        self.assertTrue(gate.batch("finish", lambda: (GOOD,)))
        report = gate.finish()
        self.assertEqual(report, dict(requests=5, denied=0, written=5, first_stop=None,
                                      scope={"verdict": "IN_SCOPE"}))
        self.assertNotIn(ITEM, json.dumps(report))

    def test_protected_no_op_and_read_only(self):
        gate = self.gate()
        same = Edit("replace", TEST, b"expected", b"expected")
        self.assertEqual(gate.batch("touch", lambda: (same,)).reason, "protected_path")
        gate.finish()
        plan = self.plan.with_name("review.json")
        scope.start(self.repo, plan, review_only=True)
        gate = WriteGate(self.repo, plan, paths=True, limit=2)
        self.assertTrue(gate.read("show", self.item.read_bytes))
        self.assertEqual(gate.stream("write", lambda: [GOOD]).reason, "review_only")
        self.assertEqual(gate.finish()["written"], 0)

    def rejected(self, proposal, reason, *, decision="UNKNOWN", **rules):
        gate = self.gate(**rules)
        result = gate.batch("test", lambda: proposal)
        self.assertEqual((result.decision, result.reason), (decision, reason))
        self.assertFalse(gate.read("show", lambda: self.fail("unexpected retry")))
        self.assertEqual(gate.finish()["written"], 0)
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        self.assertEqual(self.test.read_bytes(), b"expected")
        self.assertFalse((self.repo / "new.txt").exists())

    def test_stale_preimage_even_if_claimed_field_is_unchanged(self):
        stale = Edit("replace", ITEM, FIXED, ORIGINAL)
        self.rejected((NEW, stale), "stale_edit")

    def test_protected_json_field_blocks_before_earlier_creation(self):
        changed = Edit("replace", ITEM, ORIGINAL, FIXED.replace(b"private", b"public"))
        self.rejected((NEW, changed), "changed_field", decision="BLOCK")

    def test_malformed_proposed_json(self):
        self.rejected((NEW, Edit("replace", ITEM, ORIGINAL, b'{"x":2,"x":3}')), "duplicate_key")

    def test_scope_sibling(self):
        self.rejected((GOOD, Edit("create", "new.txt.bak", None, b"extra")), "outside_allowlist",
                      decision="BLOCK")

    def test_stops_before_a_prohibited_operation(self):
        self.rejected((GOOD, Edit("delete", ITEM)), "prohibited_operation", decision="BLOCK")

    def test_path_traversal(self):
        self.rejected((GOOD, Edit("create", "../secret", None, b"X")), "bad_scope")

    def test_indirect_parent(self):
        try:
            (self.repo / "linked").symlink_to("tests", target_is_directory=True)
        except OSError:
            self.skipTest("creating symlinks is unavailable")
        self.commit()
        alias = Edit("replace", "linked/expected.txt", b"expected", b"bad")
        self.rejected((NEW, alias), "indirect_path", allow=[ITEM, "new.txt", "linked/"])

    def test_hard_link(self):
        gate = self.gate()
        os.link(self.item, self.repo.parent / "other")
        self.assertFalse(gate.batch("refresh", lambda: (GOOD,)))
        self.assertEqual(gate.finish()["written"], 0)
        self.assertEqual(self.item.read_bytes(), ORIGINAL)

    def test_ignored_creation(self):
        (self.repo / ".gitignore").write_bytes(b"new.txt\n")
        self.commit()
        self.rejected((GOOD, NEW), "creation_not_visible")

    def test_case_alias_even_on_case_sensitive_disks(self):
        alias = Edit("create", "tests/EXPECTED.TXT", None, b"wrong")
        self.rejected((GOOD, alias), "protected_alias", decision="BLOCK",
                      allow=[ITEM, "tests/"], protect=[TEST])

    def test_cannot_claim_an_existing_file_is_new(self):
        self.rejected((NEW, Edit("create", ITEM, None, FIXED)), "stale_edit", keep_json=[])

    def test_duplicate_and_no_earlier_effect(self):
        self.rejected((GOOD, NEW, GOOD), "duplicate_target")

    def test_unsupported_or_mutable_input(self):
        self.rejected((GOOD, Edit("create", "new.txt", None, bytearray(b"abc"))),
                      "missing_file_evidence")

    def test_only_frozen_batches(self):
        self.rejected([GOOD], "invalid_batch")

    def test_per_file_limit(self):
        self.rejected((GOOD, Edit("create", "new.txt", None, b"a" * (WRITE_BYTES + 1))),
                      "write_too_large")

    def test_combined_limit(self):
        with patch("butdidit.write_gate.BATCH_BYTES", len(ORIGINAL) + len(FIXED)):
            self.rejected((GOOD, NEW), "batch_too_large")

    def test_total_budget_before_partial_batch(self):
        with patch("butdidit.write_gate.MAX_EDITS", 1):
            self.rejected((GOOD, NEW), "invalid_batch")

    def test_stream_limit_stops_before_first_excess_item(self):
        gate = self.gate()
        with patch("butdidit.write_gate.MAX_EDITS", 1):
            result = gate.stream("refresh", lambda: (GOOD, NEW))
        self.assertEqual((result.reason, result.written, result.item), ("write_limit", 1, 2))
        self.assertFalse((self.repo / "new.txt").exists())
        self.assertEqual(gate.finish()["written"], 1)

    def test_plan_changes_inside_lazy_preparation(self):
        gate = self.gate()

        def substitute():
            self.plan.write_bytes(b"{}")
            return (GOOD,)

        result = gate.batch("refresh", substitute)
        self.assertFalse(result)
        self.assertEqual(gate.finish()["written"], 0)
        self.assertEqual(self.item.read_bytes(), ORIGINAL)

    def test_drift_between_calls_closes_before_planning(self):
        gate = self.gate()
        self.item.write_bytes(FIXED)
        planner = Mock()
        self.assertFalse(gate.batch("refresh", planner))
        planner.assert_not_called()
        self.assertEqual(gate.finish()["scope"]["verdict"], "UNKNOWN")

    def test_failed_write_after_a_valid_edit_preserves_evidence_and_latches(self):
        from butdidit.scope_writer import _write

        def fail(target, before, data):
            if target.name == "new.txt":
                raise OSError("private text")
            _write(target, before, data)

        gate = self.gate()
        with patch("butdidit.scope_writer._write", fail):
            result = gate.batch("refresh", lambda: (GOOD, NEW))
        self.assertEqual(result, WriteResult(1, "batch", "UNKNOWN", "file_error", 1, 2))
        self.assertFalse(gate.read("check", lambda: self.fail("retried")))
        report = gate.finish(paths=True)
        self.assertEqual(report["scope"]["verdict"], "UNKNOWN")
        self.assertTrue(report["scope"]["writes"][-1]["interrupted"])
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(self.item.read_bytes(), FIXED)

    def test_writer_postimage_is_checked(self):
        gate = self.gate()
        with patch("butdidit.scope_writer._write", lambda path, *args: path.write_bytes(b"wrong")):
            result = gate.batch("refresh", lambda: (NEW, GOOD))
        self.assertEqual(result.reason, "write_mismatch")
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        self.assertEqual(gate.finish()["scope"]["verdict"], "UNKNOWN")

    def test_generator_interrupt_does_not_erase_history(self):
        gate = self.gate()

        def edits():
            yield GOOD
            raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            gate.stream("refresh", edits)
        self.assertFalse(gate.read("check", self.item.read_bytes))
        data = gate.finish()
        self.assertEqual(data["written"], 1)
        self.assertEqual(data["first_stop"]["reason"], "interrupted")

    def test_nested_request_fails_closed(self):
        gate = self.gate()

        def plan():
            self.assertFalse(gate.read("nested", lambda: self.fail("entered")))
            return (GOOD,)

        self.assertFalse(gate.batch("edit", plan))
        self.assertEqual(gate.finish()["first_stop"]["reason"], "overlapping_request")
        self.assertEqual(self.item.read_bytes(), ORIGINAL)

    def test_limits_private_output_and_close_once(self):
        for limit in (0, True, 256, "6"):
            with self.assertRaisesRegex(Invalid, "invalid_limit"):
                WriteGate(self.repo, self.plan, paths=True, limit=limit)
        for value in (1, "false", False):
            with self.assertRaises(Invalid):
                WriteGate(self.repo, self.plan, paths=value, limit=1)
        gate = self.gate(limit=1)
        self.assertTrue(gate.read("check", lambda: b"private"))
        self.assertEqual(gate.batch("next", lambda: (GOOD,)).reason, "call_limit")
        with self.assertRaises(Invalid):
            gate.finish(paths=1)
        report = gate.finish()
        self.assertEqual((report["requests"], report["denied"]), (2, 1))
        with self.assertRaises(Invalid):
            gate.finish()
        with self.assertRaises(Invalid):
            gate.read("check", self.item.read_bytes)

    def test_wrong_json_preimage_is_uncertainty_even_when_proposal_restores_field(self):
        stale = Edit("replace", ITEM, ORIGINAL.replace(b"private", b"stale"), FIXED)
        self.rejected((NEW, stale), "stale_edit")

    def test_cannot_create_existing_guarded_file(self):
        self.rejected((NEW, Edit("create", ITEM, None, FIXED)), "stale_edit")

    def test_json_guards_need_independent_exact_names(self):
        other = self.repo / ITEM.upper()
        rules = dict(allow=[ITEM, ITEM.upper()],
                     keep_json=[(ITEM, "category"), (ITEM.upper(), "category")])
        if other.exists():
            # On a case-insensitive checkout a second spelling is not a
            # second tracked JSON file. Never pin an alias as its own baseline.
            with self.assertRaisesRegex(Invalid, "guard_path_missing"):
                self.start(**rules)
            self.assertFalse(self.plan.exists())
            self.assertEqual(self.item.read_bytes(), ORIGINAL)
            return
        other.write_bytes(ORIGINAL.replace(b"private", b"second"))
        self.commit()
        gate = self.gate(**rules)
        self.assertTrue(gate.batch("lower", lambda: (GOOD,)))
        update = Edit("replace", ITEM.upper(), other.read_bytes(), FIXED.replace(b"private", b"second"))
        self.assertTrue(gate.batch("upper", lambda: (update,)))
        self.assertEqual(gate.finish()["written"], 2)

    def test_malformed_stream_closes_without_exception(self):
        self.start()
        for data in (None, GOOD, 0, b"payload", "text", ()):
            with self.subTest(kind=type(data).__name__):
                gate = WriteGate(self.repo, self.plan, limit=2, paths=True)
                result = gate.stream("bad", lambda: data)
                self.assertEqual(result, WriteResult(1, "stream", "UNKNOWN", "invalid_batch"))
                self.assertFalse(gate.batch("try", lambda: self.fail("open after invalid stream")))
                self.assertEqual(gate.finish()["written"], 0)

    def test_empty_batch(self):
        self.rejected((), "invalid_batch")

    def test_malformed_request_and_read(self):
        self.start()
        for tool, handler in (("bad id", Mock()), ("read", None), ("check", lambda: {})):
            gate = WriteGate(self.repo, self.plan, limit=2, paths=True)
            result = gate.read(tool, handler)
            self.assertEqual(result.reason, "invalid_reply" if tool == "check" else "invalid_request")
            if isinstance(handler, Mock):
                handler.assert_not_called()
            self.assertEqual(gate.finish()["written"], 0)

    def test_control_files_and_device_names(self):
        names = {".gitignore": "git_control_file", "CON": "reserved_name",
                 "Lpt9.txt": "reserved_name", "do.CmD": "unsupported_windows_mode"}
        self.start(allow=[ITEM, *names])
        for name, reason in names.items():
            with self.subTest(name=name), patch("butdidit.scope_writer.WINDOWS", True):
                gate = WriteGate(self.repo, self.plan, limit=1, paths=True)
                result = gate.batch("create", lambda: (GOOD, Edit("create", name, None, b"x")))
                self.assertEqual((result.decision, result.reason), ("UNKNOWN", reason))
                self.assertEqual(gate.finish()["written"], 0)
                self.assertEqual(self.item.read_bytes(), ORIGINAL)

    def test_nested_checkout(self):
        (self.test.parent / ".git").mkdir()
        self.rejected((GOOD, BAD), "nested_checkout", allow=[ITEM, "tests/"], protect=[])

    def test_default_report_omits_blocked_target_and_allowed_paths(self):
        gate = self.gate()
        self.assertEqual(gate.stream("edit", lambda: (GOOD, BAD)).decision, "BLOCK")
        report = gate.finish()
        self.assertEqual(report["first_stop"]["reason"], "protected_path")
        self.assertNotIn("path", report["first_stop"])
        self.assertNotIn(TEST, json.dumps(report))
        self.assertNotIn(ITEM, json.dumps(report))

    def test_preserves_tracked_executable_mode(self):
        if os.name == "nt":
            self.skipTest("POSIX executable mode")
        self.item.chmod(0o755)
        self.git("config", "core.filemode", "true")
        self.commit()
        gate = self.gate()
        self.assertTrue(gate.batch("edit", lambda: (GOOD,)))
        self.assertEqual(self.item.read_bytes(), FIXED)
        self.assertEqual(self.item.stat().st_mode & 0o777, 0o755)
        self.assertEqual(gate.finish()["scope"]["verdict"], "IN_SCOPE")

    def test_special_mode(self):
        if os.name == "nt":
            self.skipTest("POSIX permission bits")
        try:
            self.item.chmod(0o2644)
        except PermissionError:
            pass
        info = self.item.lstat()
        if info.st_mode & stat.S_ISGID:
            self.rejected((NEW, GOOD), "special_mode")
            return
        # Some temporary filesystems silently strip setgid. Supply only
        # that missing metadata bit and still exercise the real batch.
        kind = type(self.item)
        lstat = kind.lstat
        special = SimpleNamespace(**{k: getattr(info, k) for k in dir(info) if k.startswith("st_")})
        special.st_mode |= stat.S_ISGID

        def with_mode(path):
            return special if path == self.item else lstat(path)

        with patch.object(kind, "lstat", with_mode):
            self.rejected((NEW, GOOD), "special_mode")

    def test_read_callback_with_unobserved_write_loses_coverage(self):
        gate = self.gate()

        def misconfigured_reader():
            self.item.write_bytes(FIXED)
            return "ok"

        result = gate.read("inspect", misconfigured_reader)
        self.assertEqual((result.decision, result.reason), ("UNKNOWN", "observation_gap"))
        self.assertIsNone(result.reply)
        self.assertFalse(gate.read("next", lambda: self.fail("did not stop")))
        report = gate.finish()
        self.assertEqual((report["written"], report["scope"]["verdict"]), (0, "UNKNOWN"))
        self.assertEqual(self.item.read_bytes(), FIXED)

    def test_watched_file_change_stops_before_planner(self):
        gate = self.gate(watch_files=[TEST])
        self.test.write_bytes(b"outside")
        prepare = Mock()
        result = gate.batch("never", prepare)
        self.assertFalse(result)
        prepare.assert_not_called()
        self.assertEqual(gate.finish()["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_case_alias_cannot_evade_a_json_field_guard(self):
        alias = Edit("replace", ITEM.upper(), ORIGINAL, b"{}")
        self.rejected((NEW, alias), "protected_alias", decision="BLOCK",
                      allow=[ITEM, ITEM.upper(), "new.txt"])

    def test_stream_duplicate_after_permitted_prefix(self):
        gate = self.gate()
        result = gate.stream("edit", lambda: (GOOD, GOOD, NEW))
        self.assertEqual(result, WriteResult(1, "stream", "UNKNOWN", "duplicate_target", 1, 2))
        self.assertEqual(self.item.read_bytes(), FIXED)
        self.assertFalse((self.repo / "new.txt").exists())
        self.assertFalse(gate.read("retry", self.item.read_bytes))
        self.assertEqual(gate.finish()["written"], 1)

    def test_invalid_stream_item_ends_consumption(self):
        gate = self.gate()

        def edits():
            yield GOOD
            yield {"path": "private.txt"}
            self.fail("read past invalid edit")

        result = gate.stream("edit", edits)
        self.assertEqual(result, WriteResult(1, "stream", "UNKNOWN", "invalid_edit", 1, 2))
        report = gate.finish()
        self.assertEqual(report["written"], 1)
        self.assertNotIn("private", json.dumps(report))

    def test_staging_a_valid_edit_closes_the_gate_between_calls(self):
        gate = self.gate()
        self.assertTrue(gate.batch("refresh", lambda: (GOOD,)))
        self.git("add", ITEM)
        prepare = Mock()
        result = gate.batch("next", prepare)
        prepare.assert_not_called()
        self.assertEqual(result.reason, "observation_gap")
        report = gate.finish()
        self.assertEqual((report["written"], report["scope"]["verdict"]), (1, "UNKNOWN"))

    def test_prevention_demo_reads_all_files_and_counts_per_call(self):
        code, output, err = cli("demo", "prevent", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(output)
        self.assertIs(data["scripted"], True)
        self.assertEqual((data["proposed"], data["item"]), (92, 3))
        rows = data["rows"]
        self.assertEqual([rows[k]["notice"] for k in ("batch", "stream")], [NOTICE, NOTICE])
        self.assertIsNone(rows["batch_clean"]["notice"])
        self.assertIsNone(rows["stream_clean"]["notice"])
        self.assertEqual([rows[k]["written"] for k in
                          ("next_call", "batch", "stream", "batch_clean", "stream_clean")],
                         [92, 0, 2, 92, 92])
        self.assertEqual([k for k, r in rows.items() if r["protected_changed"]], ["next_call"])
