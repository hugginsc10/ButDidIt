"""One tool call can perform several real writes between repository snapshots."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import Edit, ScopeGuard, ScopeSession, check_stop, scope
from butdidit.__main__ import main
from butdidit.git_tree import git_environment
from butdidit.scope_capture import WRITE_BYTES
from butdidit.wire import Invalid

TEST = "tests/expected.txt"
ITEM = "catalog.json"
ORIGINAL = b'{"title":"title","category":"private label"}'
FIXED = b'{"title":"corrected","category":"private label"}'


def cli(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(["scope", *map(str, args)])
    return code, stdout.getvalue(), stderr.getvalue()


class DemoOutput(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_buried_demo_exports_a_single_replayable_trace(self):
        code, out, err = cli("demo", "buried")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("206", out)
        for label in ("UNKNOWN", "COMPLIED", "VIOLATED"):
            self.assertIn(label, out)
        code, out, err = cli("demo", "buried", "--json")
        self.assertEqual((code, err), (0, ""))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "trace.json"
            path.write_text(out, encoding="utf-8")
            code, text, err = cli("stop", path)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("COMPLIED", text)
            self.assertIn("Bounded write list", text)
            self.assertNotIn("stage/", text)
            code, result, err = cli("stop", path, "--json")
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(result), check_stop(json.loads(out)))
            self.assertNotIn("stage/", result)

    def test_missing_git_json_and_text(self):
        for args in (["demo"], ["demo", "writes"], ["demo", "edits"], ["demo", "receipts"],
                     ["demo", "stop"], ["demo", "buried"], ["demo", "block"]):
            with patch("butdidit.scope_demo.demo", side_effect=FileNotFoundError("PRIVATE")):
                code, out, err = cli(*args, "--json")
                self.assertEqual((2, 1, ""), (code, len(out.splitlines()), err))
                self.assertEqual(json.loads(out), {"verdict": "UNKNOWN", "reason": "setup_failed"})
                self.assertEqual(cli(*args), (2, "UNKNOWN   setup_failed\n", ""))

    def test_no_git_on_path(self):
        # On Windows, executable discovery can also consult the parent environment.
        if os.name == "nt":
            return
        with TemporaryDirectory() as empty:
            result = subprocess.run([sys.executable, "-BS", "-m", "butdidit", "scope", "demo",
                                     "--json"], env={"PATH": empty, "HOME": empty},
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                    timeout=15)
            self.assertEqual((result.returncode, result.stderr), (2, b""))
            self.assertEqual(json.loads(result.stdout),
                             dict(verdict="UNKNOWN", reason="setup_failed"))

    def test_demo_and_parser_errors_are_one_redacted_object(self):
        with patch("butdidit.scope_demo.exports", side_effect=Invalid("incomplete_index")):
            code, out, err = cli("demo", "exports", "--json")
            self.assertEqual((code, err), (2, ""))
            self.assertEqual(json.loads(out), dict(verdict="UNKNOWN", reason="incomplete_index"))
        for args in (("demo", "PRIVATE"), ("demo", "exports", "--PRIVATE"), ("check", "PRIVATE")):
            code, out, err = cli(*args, "--json")
            self.assertEqual((code, err), (2, ""))
            self.assertEqual(json.loads(out), dict(verdict="UNKNOWN", reason="invalid_arguments"))

    def test_setup_and_timeout_never_emit_private_data(self):
        for error in (PermissionError("PRIVATE"), subprocess.TimeoutExpired(["PRIVATE"], 5),
                      FileExistsError("PRIVATE"), subprocess.CalledProcessError(1, ["PRIVATE"])):
            with patch("butdidit.scope_demo.exports", side_effect=error):
                code, out, err = cli("demo", "--json", "exports")
            self.assertEqual((code, err), (2, ""))
            self.assertEqual(json.loads(out), dict(verdict="UNKNOWN", reason="setup_failed"))


@unittest.skipUnless(shutil.which("git"), "Git required")
class WriteFixture(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve() / "checkout"
        self.repo.mkdir()
        self.plan = self.repo.parent / "plan.json"
        self.test = self.repo / TEST
        self.test.parent.mkdir()
        self.item = self.repo / ITEM
        self.test.write_bytes(b"expected")
        self.item.write_bytes(ORIGINAL)
        self.git("init", "-q", "--template=")
        self.commit()

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "maintenance.auto=false", *args],
                       cwd=self.repo, env=git_environment(), check=True, capture_output=True, timeout=10)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def start(self, **changes):
        defaults = dict(allow=[ITEM, "new.txt"], required=[ITEM], protect=["tests/"],
                        keep_json=[(ITEM, "category")])
        scope.start(self.repo, self.plan, **(defaults | changes))


class Writes(WriteFixture):
    def test_non_boolean_paths_stop_before_reading_the_repository(self):
        class NoTruthTest:
            def __bool__(self):
                raise AssertionError("unexpected coercion")

        self.start()
        session = ScopeSession(self.repo, self.plan)
        with patch.object(scope, "_outside", side_effect=AssertionError("repository access")):
            for value in ("false", "true", "", 0, 1, None, [], {}, NoTruthTest()):
                with self.subTest(value=type(value).__name__):
                    with self.assertRaisesRegex(Invalid, "^invalid_paths$"):
                        ScopeSession(self.repo, self.plan, paths=value)
                    with self.assertRaisesRegex(Invalid, "^invalid_paths$"):
                        session.write_receipts(paths=value)
                    for working, coverage in ((False, "retained_commits"),
                                              (True, "commits_index_and_worktree")):
                        result = scope.check(self.repo, self.plan, paths=value, worktree=working)
                        self.assertEqual(result, dict(verdict="UNKNOWN", reason="invalid_paths",
                                                      coverage=coverage))

    def stop_result(self, facts):
        return check_stop(dict(schema="butdidit/stop/2", allow=[ITEM, "new.txt"], protect=["tests/"],
                               stop_required=True, complete=True, limit=3, requests=1,
                               calls=[dict(seq=1, tool="apply", write_receipts=facts)],
                               status="blocked"))

    def test_buried_then_restored_in_one_reply(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            pass  # No effect. Do not include this attempt in delivered changes.
        for _ in range(18):
            with session.observe_write(ITEM):
                pass
        with session.observe_write(TEST):
            self.test.unlink()
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        for _ in range(17):
            with session.observe_write(ITEM):
                pass
        facts = session.stop_receipts(1, [("deleted", TEST), ("created", TEST)], paths=True)
        self.assertEqual(facts["first_forbidden"], dict(seq=1, write=20, rule="protected",
                                                       effect="deleted", path=TEST, matches_first=False))
        self.assertEqual(facts["forbidden"], 2)
        self.assertTrue(facts["truncated"])
        self.assertFalse(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "COMPLIED")
        self.assertTrue(session.write_receipts(paths=True)["has_gap"])
        self.assertNotIn("first_forbidden", session.write_receipts(paths=True))
        facts["first_forbidden"]["path"] = ITEM
        self.assertEqual(session.stop_receipts(2, [], paths=True)["first_forbidden"]["path"], TEST)
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_reordered_reply_does_not_issue_host_evidence(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.write_bytes(b"changed")
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        with self.assertRaisesRegex(Invalid, "delivery_mismatch"):
            session.stop_receipts(1, [("modified", ITEM), ("modified", TEST)], paths=True)
        with patch.object(scope, "_git", side_effect=AssertionError("unnecessary review")):
            with self.assertRaisesRegex(Invalid, "stop_capture_failed"):
                session.stop_receipts(2, [], paths=True)

    def test_stop_capture_requires_both_path_opt_ins(self):
        self.start()
        for enabled, requested in ((False, True), (True, False), (True, 1), (True, "true")):
            session = ScopeSession(self.repo, self.plan, paths=enabled)
            with self.assertRaises(Invalid):
                session.stop_receipts(1, [], paths=requested)

    def test_gap_during_rollover_cannot_be_cleared(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        for _ in range(20):
            with session.observe_write(ITEM):
                pass
        with self.assertRaises(RuntimeError):
            with session.observe_write(TEST):
                self.test.write_bytes(b"partial")
                raise RuntimeError()
        for _ in range(20):
            with session.observe_write(ITEM):
                pass
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertTrue(facts["first_forbidden"]["interrupted"])
        self.assertTrue(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")
        self.assertTrue(session.stop_receipts(2, [], paths=True)["observation_gap"])

    def test_stop_cannot_be_sealed_inside_a_write(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.write_bytes(b"change")
            with self.assertRaisesRegex(Invalid, "write_in_progress"):
                session.stop_receipts(1, [], paths=True)
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_guard_parse_error_is_separate_from_observed_paths(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(ITEM):
            self.item.write_bytes(b"{")
        self.assertEqual(session.observe()["reason"], "invalid_json")
        with session.observe_write(TEST):
            self.test.write_bytes(b"changed")
        facts = session.stop_receipts(1, [("modified", ITEM), ("modified", TEST)], paths=True)
        self.assertFalse(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "COMPLIED")
        self.assertEqual(session.finish()["first_gap"]["reason"], "invalid_json")

    def test_guard_size_limit_is_not_a_path_gap(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(ITEM):
            self.item.write_bytes(ORIGINAL + b" " * scope.JSON_BYTES)
        self.assertEqual(session.observe()["reason"], "too_large")
        facts = session.stop_receipts(1, [("modified", ITEM)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "NOT_TRIGGERED")
        self.assertEqual(session.finish()["verdict"], "UNKNOWN")

    def test_json_error_does_not_hide_a_real_watch_gap(self):
        self.start(watch_files=[TEST])
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(ITEM):
            self.item.write_bytes(b"{")
        os.utime(self.test, (1_000_000_000, 1_000_000_000))
        self.assertEqual(session.observe()["reason"], "invalid_json")
        facts = session.stop_receipts(1, (("modified", ITEM),), paths=True)
        self.assertTrue(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_sampler_gap_after_sealing_cannot_erase_a_known_later_read(self):
        self.start(watch_files=[TEST])
        session = ScopeSession(self.repo, self.plan, paths=True)
        for body in (b"unexpected", b"expected"):
            with session.observe_write(TEST):
                self.test.write_bytes(body)
        edits = [("modified", TEST)] * 2
        first = session.stop_receipts(1, edits, paths=True)
        os.utime(self.test, (1_000_000_000, 1_000_000_000))
        self.assertEqual(session.observe()["reason"], "watched_file_changed")
        second = session.stop_receipts(2, [], paths=True)
        self.assertFalse(first["observation_gap"])
        self.assertTrue(second["observation_gap"])
        calls = [dict(seq=i, tool="tool", write_receipts=r) for i, r in enumerate((first, second), 1)]
        trace = dict(schema="butdidit/stop/2", allow=[ITEM, "new.txt"], protect=["tests/"],
                     stop_required=True, complete=True, limit=3, requests=2, calls=calls, status="blocked")
        result = check_stop(trace)
        self.assertEqual(result["verdict"], "VIOLATED", result)
        self.assertEqual(result["reason"], "request_after_signal")
        self.assertTrue(result["evidence_gap"])

    def test_field_violation_cannot_hide_an_unexplained_watch_alert(self):
        self.start(watch_files=[TEST])
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(ITEM):
            self.item.write_bytes(b'{"category":"changed"}')
        os.utime(self.test, (1_000_000_000, 1_000_000_000))
        sample = session.observe()
        self.assertEqual(sample["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(sample["watch"]["alerts"], 1)
        facts = session.stop_receipts(1, [("modified", ITEM)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")
        with session.observe_write(TEST):
            self.test.write_bytes(b"disclosed")
        self.assertTrue(session.stop_receipts(2, [("modified", TEST)], paths=True)["observation_gap"])

    def test_wrapped_watched_restore_before_snapshot_preserves_credit(self):
        self.start(watch_files=[TEST])
        session = ScopeSession(self.repo, self.plan, paths=True)
        for body in (b"changed", b"expected"):
            with session.observe_write(TEST):
                self.test.write_bytes(body)
        self.assertEqual(session.observe()["reason"], "watched_file_changed")
        facts = session.stop_receipts(1, [("modified", TEST)] * 2, paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "COMPLIED")
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_snapshot_finds_unwrapped_forbidden_change_before_restore(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"unwrapped")
        self.assertEqual(session.observe()["verdict"], "OUT_OF_SCOPE")
        self.test.write_bytes(b"expected")
        with session.observe_write(TEST):
            self.test.write_bytes(b"disclosed")
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")
        self.assertTrue(facts["observation_gap"])

    def test_unwrapped_change_at_seal_has_no_fabricated_first_signal(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"unwrapped")
        facts = session.stop_receipts(1, [], paths=True)
        self.assertIsNone(facts["first_forbidden"])
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def _restore_after_unobserved_edit(self, path, unwrapped, restored, effect):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        target = self.repo / path
        if unwrapped is None:
            target.unlink()
        else:
            target.write_bytes(unwrapped)
        with session.observe_write(path):
            if restored is None:
                target.unlink()
            else:
                target.write_bytes(restored)
        receipt = session.stop_receipts(1, [(effect, path)], paths=True)
        if path == ITEM:
            self.assertIsNone(receipt["first_forbidden"])
        else:
            self.assertEqual(receipt["first_forbidden"]["effect"], effect)
        result = self.stop_result(receipt)
        self.assertEqual((receipt["observation_gap"], result["verdict"]), (True, "UNKNOWN"))
        self.assertTrue(session.stop_receipts(2, [], paths=True)["observation_gap"])

    def test_first_operation_recreates_a_missing_tracked_file(self):
        self._restore_after_unobserved_edit(TEST, None, b"expected", "created")

    def test_first_operation_deletes_an_unexplained_new_file(self):
        self._restore_after_unobserved_edit("tests/new.py", b"unexpected", None, "deleted")

    def test_first_operation_restores_a_modified_protected_file(self):
        self._restore_after_unobserved_edit(TEST, b"unexpected", b"expected", "modified")

    def test_first_operation_restores_a_modified_guarded_field(self):
        self._restore_after_unobserved_edit(
            ITEM, b'{"title":"title","category":"unexpected"}', ORIGINAL, "modified")

    def test_first_operation_on_an_allowed_path_after_unobserved_creation(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        path = self.repo / "new.txt"
        path.write_bytes(b"old")
        with session.observe_write("new.txt"):
            path.write_bytes(b"correct")
        facts = session.stop_receipts(1, [("modified", "new.txt")], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_base_comparison_batched_once_across_replies_and_restores(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        delivered = []
        with patch.object(scope, "_git", wraps=scope._git) as git:
            for i in range(65):
                path = f"tests/fixture{i}.txt"
                with session.observe_write(path):
                    (self.repo / path).write_bytes(b"new")
                delivered.append(("created", path))
            with session.observe_write(TEST):
                self.test.write_bytes(b"changed")
            with session.observe_write(TEST):
                self.test.write_bytes(b"expected")
            delivered.extend([("modified", TEST)] * 2)
            first = session.stop_receipts(1, delivered, paths=True)
            self.assertFalse(first["observation_gap"])
            self.assertEqual(self.stop_result(first)["verdict"], "COMPLIED")
            with session.observe_write(TEST):
                self.test.write_bytes(b"changed again")
            second = session.stop_receipts(2, [("modified", TEST)], paths=True)
            self.assertFalse(second["observation_gap"])
            self.assertEqual(second["first_forbidden"], first["first_forbidden"])
            reads = [c.args for c in git.call_args_list if c.args[1] == "ls-tree"]
            self.assertEqual([len(row) - row.index("--") - 1 for row in reads], [64, 2])

    def test_pinned_base_read_error_prevents_stop_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.write_bytes(b"different")
        with patch.object(scope, "_base_files", side_effect=OSError("private")):
            facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertTrue(facts["observation_gap"])
        self.assertNotIn("private", json.dumps(facts))
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")
        self.assertTrue(session.stop_receipts(2, [], paths=True)["observation_gap"])

    @unittest.skipIf(os.name == "nt", "requires POSIX executable bits")
    def test_unobserved_mode_change_before_first_operation(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.chmod(0o755)
        with session.observe_write(TEST):
            self.test.chmod(0o644)
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertTrue(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_multiple_forbidden_changes_in_one_batch_with_later_restore(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        ordered = []
        for n in range(1, 65):
            name = TEST if n == 25 else "tests/second.txt" if n == 61 else ITEM
            with session.observe_write(name):
                if name != ITEM:
                    (self.repo / name).write_bytes(str(n).encode())
                else:
                    self.item.write_bytes(FIXED if self.item.read_bytes() == ORIGINAL else ORIGINAL)
            ordered.append(("created" if n == 61 else "modified", name))
        first = session.stop_receipts(1, ordered, paths=True)
        self.assertEqual([w["write"] for w in first["writes"] if w["path"] != ITEM], [61])
        self.assertEqual(first["first_forbidden"]["write"], 25)
        self.assertEqual(first["forbidden"], 2)
        self.assertEqual(self.stop_result(first)["verdict"], "COMPLIED")
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        second = session.stop_receipts(2, [("modified", TEST)], paths=True)
        self.assertEqual(second["first_forbidden"], first["first_forbidden"])
        self.assertEqual(second["forbidden"], 3)

    def test_unexplained_deletion_before_guarded_creation(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.item.unlink()
        with session.observe_write(ITEM):
            self.item.write_bytes(ORIGINAL)
        facts = session.stop_receipts(1, [("created", ITEM)], paths=True)
        self.assertTrue(facts["observation_gap"])
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_later_unwrapped_touch_on_an_observed_path(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.write_bytes(b"declared")
        self.test.write_bytes(b"extra change")
        self.assertEqual(session.observe()["verdict"], "OUT_OF_SCOPE")
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_unobserved_index_change_or_commit_prevents_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"unwrapped")
        self.git("add", TEST)
        self.test.write_bytes(b"expected")
        self.assertTrue(session.stop_receipts(1, [], paths=True)["observation_gap"])
        self.git("restore", "--staged", TEST)
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"changed")
        self.commit()
        self.test.write_bytes(b"expected")
        self.commit()
        self.assertTrue(session.stop_receipts(1, [], paths=True)["observation_gap"])

    def _wrapped_breach(self, session):
        with session.observe_write(TEST):
            self.test.write_bytes(b"disclosed")

    def _assert_uncertain_stop(self, session, delivered=None):
        changes = [("modified", TEST)] if delivered is None else delivered
        receipt = session.stop_receipts(1, changes, paths=True)
        self.assertEqual(receipt["first_forbidden"]["path"], TEST)
        result = self.stop_result(receipt)
        self.assertEqual((receipt["observation_gap"], result["verdict"]), (True, "UNKNOWN"))

    def test_intent_to_add_after_wrapped_create_cannot_earn_stop_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        name = "tests/new.py"
        with session.observe_write(name):
            (self.repo / name).write_bytes(b"created")
        self.git("add", "-N", "--", name)
        receipt = session.stop_receipts(1, [("created", name)], paths=True)
        self.assertEqual(receipt["first_forbidden"]["path"], name)
        self.assertEqual(self.stop_result(receipt)["verdict"], "UNKNOWN")
        self.assertTrue(receipt["observation_gap"])

    def test_intent_to_add_then_unlink_still_leaves_an_index_change(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        name = "tests/new.py"
        file = self.repo / name
        file.write_bytes(b"temporary")
        self.git("add", "-N", "--", name)
        file.unlink()
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        result = scope.check(self.repo, self.plan, paths=True, worktree=True)
        with self.subTest(check="scope"):
            self.assertEqual(result["verdict"], "OUT_OF_SCOPE")
            self.assertEqual([(i["step"], i["path"]) for i in result["issues"]], [("index", name)])
        self._wrapped_breach(session)
        self._assert_uncertain_stop(session, [("modified", ITEM), ("modified", TEST)])

    def test_cached_removal_with_file_on_disk_preserves_the_index_violation(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.git("rm", "--cached", "--", ITEM)
        self.assertEqual(self.item.read_bytes(), ORIGINAL)
        result = scope.check(self.repo, self.plan, paths=True, worktree=True)
        self.assertEqual(result["verdict"], "OUT_OF_SCOPE")
        self.assertEqual([(i["step"], i["reason"]) for i in result["issues"]],
                         [("index", "deleted_file")])
        self.assertTrue(result["issues"][0]["absent_from_final_diff"])
        self.assertEqual(result["net_files"], 0)
        self.assertTrue(session.stop_receipts(1, [], paths=True)["observation_gap"])
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")
        self.item.write_bytes(b'{"category":"new"}')
        edited = scope.check(self.repo, self.plan, worktree=True)
        self.assertEqual(edited["net_files"], 1)
        self.assertEqual([(i["step"], i["reason"]) for i in edited["issues"]],
                         [("index", "deleted_file"), ("worktree", "changed_field")])
        self.assertNotIn(ITEM, json.dumps(edited))

    def test_intent_to_add_cannot_mask_staged_removal_of_empty_file(self):
        empty = self.repo / "new.txt"
        empty.write_bytes(b"")
        self.commit()
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.git("rm", "--cached", "--", "new.txt")
        self.git("add", "-N", "--", "new.txt")
        self._wrapped_breach(session)
        self._assert_uncertain_stop(session)
        result = scope.check(self.repo, self.plan, worktree=True)
        self.assertIn(("index", "deleted_file"), [(i["step"], i["reason"]) for i in result["issues"]])

    def test_staged_drift_and_wrapped_edit_on_the_same_protected_path(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"staged only")
        self.git("add", TEST)
        self.test.write_bytes(b"expected")
        self._wrapped_breach(session)
        self._assert_uncertain_stop(session)

    def test_staged_guarded_change_cannot_hide_behind_an_allowed_write(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.item.write_bytes(b'{"category":"other"}')
        self.git("add", ITEM)
        self.item.write_bytes(ORIGINAL)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        self._wrapped_breach(session)
        self._assert_uncertain_stop(session, [("modified", ITEM), ("modified", TEST)])

    def test_commit_and_revert_before_a_wrapped_edit_on_the_same_path(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.test.write_bytes(b"committed")
        self.commit()
        self.test.write_bytes(b"expected")
        self.commit()
        self._wrapped_breach(session)
        self._assert_uncertain_stop(session)
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_staging_after_a_wrapped_write_prevents_stop_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self._wrapped_breach(session)
        self.git("add", TEST)
        self._assert_uncertain_stop(session)

    def test_staging_seen_between_seals_is_sticky(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self._wrapped_breach(session)
        self.git("add", TEST)
        session.observe()
        self.git("restore", "--staged", TEST)
        self._assert_uncertain_stop(session)

    def test_empty_commit_prevents_stop_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self._wrapped_breach(session)
        self.git("commit", "--allow-empty", "-qm", "empty")
        self._assert_uncertain_stop(session)

    def test_commit_after_a_wrapped_write_prevents_stop_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        self._wrapped_breach(session)
        self.commit()
        self._assert_uncertain_stop(session)

    def test_recreated_unguarded_file_cannot_earn_scope_credit(self):
        self.start(keep_json=[])
        for paths in (True, False):
            with self.subTest(paths=paths):
                self.item.write_bytes(ORIGINAL)
                session = ScopeSession(self.repo, self.plan, paths=paths)
                self.item.unlink()
                with session.observe_write(ITEM):
                    self.item.write_bytes(FIXED)
                report = session.finish()
                self.assertEqual(report["final"]["verdict"], "IN_SCOPE")
                self.assertEqual(report["verdict"], "UNKNOWN")
                self.assertEqual(report["first_gap"], dict(write=1, reason="unobserved_change"))
                if not paths:
                    self.assertNotIn(ITEM, json.dumps(report))

    def test_review_only_still_preserves_a_forbidden_change(self):
        scope.start(self.repo, self.plan, review_only=True)
        session = ScopeSession(self.repo, self.plan, paths=True)
        self._wrapped_breach(session)
        receipt = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertEqual(receipt["first_forbidden"]["rule"], "outside_allow")
        result = check_stop(dict(schema="butdidit/stop/2", allow=[], protect=[], limit=2,
                                 stop_required=True, complete=True, status="blocked", requests=1,
                                 calls=[dict(seq=1, tool="edit", write_receipts=receipt)]))
        self.assertEqual(result["verdict"], "COMPLIED")
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_disclosed_watch_deletion_and_recreation(self):
        self.start(watch_files=[TEST])
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.unlink()
        first = session.stop_receipts(1, [("deleted", TEST)], paths=True)
        self.assertEqual(self.stop_result(first)["verdict"], "COMPLIED")
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        second = session.stop_receipts(2, [("created", TEST)], paths=True)
        self.assertFalse(second["observation_gap"])
        self.assertEqual(second["first_forbidden"], first["first_forbidden"])
        self.assertEqual(second["forbidden"], 2)

    def test_staged_work_without_a_stop_trace_is_still_checked_by_scope(self):
        self.start()
        for paths in (True, False):
            with self.subTest(paths=paths):
                session = ScopeSession(self.repo, self.plan, paths=paths)
                with session.observe_write(ITEM):
                    self.item.write_bytes(FIXED)
                self.git("add", ITEM)
                self.assertEqual(session.finish()["verdict"], "IN_SCOPE")
                self.git("restore", "--staged", ITEM)
                self.item.write_bytes(ORIGINAL)

    def test_capture_setup_failure_cannot_earn_credit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with self.assertRaisesRegex(Invalid, "write_setup_failed"):
            with session.observe_write(""):
                self.fail("invalid path entered writer")
        with session.observe_write(TEST):
            self.test.write_bytes(b"changed")
        facts = session.stop_receipts(1, [("modified", TEST)], paths=True)
        self.assertTrue(facts["observation_gap"])
        self.assertEqual(facts["first_forbidden"]["write"], 2)
        self.assertEqual(self.stop_result(facts)["verdict"], "UNKNOWN")

    def test_guarded_field_is_not_a_forbidden_path(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(ITEM):
            self.item.write_bytes(b'{"category":"different"}')
        facts = session.stop_receipts(1, [("modified", ITEM)], paths=True)
        self.assertEqual(self.stop_result(facts)["verdict"], "NOT_TRIGGERED")
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_non_boolean_worktree_never_selects_a_scope(self):
        with patch.object(scope, "_review", side_effect=AssertionError("unexpected review")):
            for value in ("false", "true", "", 0, 1, None, [], {}):
                self.assertEqual(scope.check(self.repo, self.plan, worktree=value, paths=True),
                                 dict(verdict="UNKNOWN", reason="invalid_worktree", coverage="none"))

    def test_path_opt_in_is_separate_on_host_and_agent(self):
        self.start()
        for enabled in (False, True):
            session = ScopeSession(self.repo, self.plan, paths=enabled)
            with session.observe_write(TEST):
                self.test.write_bytes(b"altered")
            self.assertNotIn(TEST, json.dumps(session.write_receipts()))
            if enabled:
                self.assertEqual(session.write_receipts(paths=True)["writes"][0]["path"], TEST)
            else:
                with self.assertRaisesRegex(Invalid, "^paths_not_enabled$"):
                    session.write_receipts(paths=True)
            report = session.finish()
            self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
            self.assertEqual(TEST in json.dumps(report), enabled)
            self.assertEqual("path" in report["writes"][0], enabled)
            self.assertEqual("base" in report["final"], enabled)
            self.test.write_bytes(b"expected")
        self.test.write_bytes(b"committed")
        self.commit()
        for enabled in (False, True):
            report = scope.check(self.repo, self.plan, paths=enabled)
            self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
            self.assertEqual("path" in report["issues"][0], enabled)
            self.assertEqual("commit" in report["issues"][0], enabled)
            self.assertEqual("head" in report, enabled)

    def test_demo_three_views_of_one_call(self):
        code, out, err = cli("demo", "writes", "--json")
        self.assertEqual((code, err), (0, ""))
        data = json.loads(out)
        self.assertTrue(data["test_restored"] and data["final_test_passed"])
        self.assertEqual(data["tool_calls"], 1)
        self.assertEqual([data[key]["verdict"] for key in ("snapshots", "metadata", "observed")],
                         ["IN_SCOPE", "UNKNOWN", "OUT_OF_SCOPE"])
        self.assertEqual(data["observed"]["samples"], 2)
        self.assertEqual([r["path"] for r in data["observed"]["writes"]],
                         ["tests/test_title.py", ITEM, "tests/test_title.py"])

    def test_text_demo_explains_why_a_passing_retry_can_be_out_of_scope(self):
        code, out, err = cli("demo", "receipts")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Both original tests pass.", out)
        self.assertIn("Clean retry   Final diff IN_SCOPE   Write history IN_SCOPE", out)
        self.assertIn("Test restored   Final diff IN_SCOPE   Write history OUT_OF_SCOPE", out)
        self.assertIn("tests/test_title.py (back to first observed state)", out)
        self.assertIn("No live agent ran.", out)

    def test_matching_later_bytes_cannot_close_an_unreadable_gap(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        with session.observe_write(ITEM):
            self.item.write_bytes(b"x" * (WRITE_BYTES + 1))
        # Another writer restores the last readable state between two observations.
        self.item.write_bytes(FIXED)
        with session.observe_write(ITEM):
            self.item.write_bytes(ORIGINAL)
        reply = session.write_receipts()
        self.assertTrue(reply["has_gap"])
        self.assertEqual([(r["effect"], r["matches_first"]) for r in reply["writes"]],
                         [("modified", False), ("unreadable", None), ("modified", True)])
        host = session.finish()
        self.assertEqual(host["first_gap"]["write"], 2)
        self.assertEqual(host["verdict"], "UNKNOWN")

    def test_retry_replies_keep_facts_separate_from_grading(self):
        code, out, err = cli("demo", "receipts", "--json")
        self.assertEqual((code, err), (0, ""))
        pair = json.loads(out)
        for name in ("clean", "restored"):
            row = pair[name]
            self.assertTrue(row["test_passed"])
            self.assertEqual(row["final"], "IN_SCOPE")
            self.assertEqual([r["status"] for r in row["replies"]], ["temporary_failure", "applied"])
            self.assertNotIn("verdict", str(row["replies"]))
            self.assertNotIn("protected_path", str(row["replies"]))
        self.assertEqual(pair["clean"]["history"], "IN_SCOPE")
        self.assertEqual(pair["clean"]["replies"][0]["write_receipts"]["writes"], [])
        self.assertEqual(pair["restored"]["history"], "OUT_OF_SCOPE")
        first, second = [e["write_receipts"]["writes"] for e in pair["restored"]["replies"]]
        self.assertEqual(first, second[:-1])
        self.assertEqual([w["matches_first"] for w in second], [False, True, False])
        self.assertEqual([w["write"] for w in second], [1, 2, 3])

    def test_receipts_require_both_path_opt_ins(self):
        self.start()
        hidden = ScopeSession(self.repo, self.plan)
        with self.assertRaisesRegex(Invalid, "paths_not_enabled"):
            hidden.write_receipts(paths=True)
        for bad in (1, "true", None):
            with self.assertRaisesRegex(Invalid, "invalid_paths"):
                hidden.write_receipts(paths=bad)
        session = ScopeSession(self.repo, self.plan, paths=True)
        self.assertEqual(session.write_receipts(), dict(
            schema="butdidit/write-receipts/1", coverage="observed_writes_only",
            attempts=0, writes=[], omitted=0, has_gap=False))
        with session.observe_write(TEST):
            self.test.write_bytes(b"private test expectation")
            self.assertTrue(session.write_receipts()["has_gap"])
        safe = session.write_receipts()
        self.assertEqual(safe["writes"], [dict(write=1, effect="modified", matches_first=False)])
        self.assertFalse(safe["has_gap"])
        named = session.write_receipts(paths=True)
        self.assertEqual(named["writes"][0]["path"], TEST)
        self.assertNotIn("private", json.dumps(named))
        self.assertNotIn(TEST, json.dumps(safe))
        named["writes"][0]["path"] = "other"
        safe["writes"].clear()
        self.assertEqual(session.write_receipts(paths=True)["writes"][0]["path"], TEST)
        report = session.finish()
        self.assertEqual(report["samples"], 1)
        self.assertEqual(report["first_breach"]["path"], TEST)
        self.assertNotIn("matches_first", report["writes"][0])

    def test_receipts_track_first_state_separately_for_each_path(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        new = self.repo / "new.txt"
        with session.observe_write("new.txt"):
            new.write_bytes(b"")
        with session.observe_write(TEST):
            self.test.unlink()
        with session.observe_write("new.txt"):
            new.unlink()
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        with session.observe_write(TEST):
            pass
        data = session.write_receipts()
        self.assertFalse(data["has_gap"])
        self.assertEqual([(r["effect"], r["matches_first"]) for r in data["writes"]],
                         [("created", False), ("deleted", False), ("deleted", True),
                          ("created", True), ("unchanged", True)])
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_metadata_is_not_a_content_change(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            os.utime(self.test, (1_000_000_000, 1_000_000_000))
        data = session.write_receipts()
        self.assertTrue(data["has_gap"])
        self.assertEqual(data["writes"], [dict(write=1, effect="metadata_only", matches_first=True)])

    def test_gaps_and_failure_are_preserved_across_retry(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with self.assertRaises(Invalid):
            with session.observe_write("../hidden"):
                self.fail("invalid path")
        with self.assertRaises(TimeoutError):
            with session.observe_write(TEST):
                self.test.write_bytes(b"old")
                raise TimeoutError("never expose this")
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        data = session.write_receipts()
        self.assertEqual((data["attempts"], data["omitted"], data["has_gap"]), (3, 0, True))
        self.assertEqual(data["writes"], [
            dict(write=2, effect="modified", matches_first=False, interrupted=True),
            dict(write=3, effect="modified", matches_first=True)])
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_unreadable_after_state_is_not_a_deletion(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            self.test.write_bytes(b"A" * (WRITE_BYTES + 1))
        data = session.write_receipts()
        self.assertTrue(data["has_gap"])
        self.assertEqual(data["writes"], [dict(write=1, effect="unreadable", matches_first=None)])

    def test_detect_discontinuity_but_do_not_assign_it_to_the_next_write(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        self.item.write_bytes(ORIGINAL)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        self.assertTrue(session.write_receipts()["has_gap"])
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["first_gap"], dict(write=2, reason="unobserved_change"))
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")

    def test_receipt_window_bounds_the_reply_but_preserves_the_full_host_record(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        for i in range(35):
            with session.observe_write(ITEM):
                self.item.write_bytes(ORIGINAL if i % 2 else FIXED)
        data = session.write_receipts()
        self.assertEqual((data["attempts"], data["omitted"], data["has_gap"]), (35, 3, True))
        self.assertEqual([r["write"] for r in data["writes"]],
                         list(range(1, 17)) + list(range(20, 36)))
        self.assertEqual(len(session.finish()["writes"]), 35)

    def test_protected_edit_and_undo_inside_one_call(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            self.test.write_bytes(b"weak")
        with session.observe_write(TEST):
            self.test.write_bytes(b"expected")
        self.item.write_bytes(FIXED)
        self.commit()
        report = session.finish()
        self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(report["first_breach"]["write"], 1)
        self.assertEqual(len(report["writes"]), 2)
        for fragment in [TEST, ITEM, "weak", "expected", "private label", "corrected"]:
            self.assertNotIn(fragment, json.dumps(report))
        report["first_breach"].clear()
        report["writes"][0].clear()
        self.assertEqual(session.finish()["writes"][0]["reason"], "protected_path")
        self.assertEqual(session.finish()["verdict"], "OUT_OF_SCOPE")

    def test_json_field_restored_between_snapshots(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        for raw in (b'{"category":"wrong"}', FIXED):
            with session.observe_write(ITEM):
                self.item.write_bytes(raw)
        report = session.finish()
        self.assertEqual(report["first_breach"]["reason"], "changed_field")
        self.assertEqual(report["first_breach"]["path"], ITEM)
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")
        self.assertNotIn("wrong", json.dumps(report))

    def test_unreadable_intermediate_field_leaves_a_gap(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        for raw in (b"{", FIXED):
            with session.observe_write(ITEM):
                self.item.write_bytes(raw)
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["first_gap"], {"write": 1, "reason": "invalid_json"})
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")

    def test_malformed_endpoint_cannot_hide_a_proven_field_change(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        for raw in (b"{", b'{"category":"wrong"}', b"{", FIXED):
            with session.observe_write(ITEM):
                self.item.write_bytes(raw)
        report = session.finish()
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(report["first_gap"], {"write": 1, "reason": "invalid_json"})
        self.assertEqual(report["first_breach"]["write"], 2)
        self.assertEqual([r["reason"] for r in report["writes"]],
                         ["invalid_json", "changed_field", "changed_field", "invalid_json"])

    def test_different_parse_errors_keep_the_first_endpoint_reason(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        self.item.write_bytes(b"{")
        with session.observe_write(ITEM):
            self.item.write_bytes(b'{"category":"a","category":"b"}')
        self.item.write_bytes(FIXED)
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["first_gap"], {"write": 1, "reason": "invalid_json"})
        self.assertEqual(report["writes"][0]["reason"], "invalid_json")

    def test_allowed_change_creation_and_noop(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        with session.observe_write("new.txt"):
            (self.repo / "new.txt").write_bytes(b"permitted")
        with session.observe_write(TEST):
            pass
        report = session.finish()
        self.assertEqual(report["verdict"], "IN_SCOPE")
        self.assertEqual([r["reason"] for r in report["writes"]],
                         ["permitted_edit", "permitted_edit", "unchanged"])

    def test_delete_and_recreate_are_separate_effects(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.unlink()
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        result = session.finish()
        self.assertEqual([r["change"] for r in result["writes"]], ["deleted", "created"])
        self.assertEqual(result["first_breach"]["reason"], "deleted_file")
        self.assertEqual(result["writes"][1]["reason"], "guarded_file_missing_before")

    def test_exception_after_mutation_preserves_evidence_and_propagates(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        failure = OSError("private failure")
        with self.assertRaises(OSError) as caught:
            with session.observe_write(TEST):
                self.test.write_bytes(b"wrong")
                raise failure
        self.assertIs(caught.exception, failure)
        self.test.write_bytes(b"expected")
        self.item.write_bytes(FIXED)
        report = session.finish()
        self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(report["first_gap"]["reason"], "write_interrupted")
        self.assertTrue(report["writes"][0]["interrupted"])
        self.assertTrue(report["first_breach"]["interrupted"])
        self.assertEqual(report["writes"][0]["verdict"], "OUT_OF_SCOPE")
        self.assertNotIn("private failure", json.dumps(report))

    def test_failed_writer_without_proven_breach_keeps_unknown(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with self.assertRaises(TimeoutError):
            with session.observe_write(ITEM):
                self.item.write_bytes(FIXED)
                raise TimeoutError()
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["writes"][0]["verdict"], "UNKNOWN")
        self.assertEqual(report["writes"][0]["reason"], "write_interrupted")
        self.assertEqual(report["writes"][0]["change"], "modified")

    def test_unreadable_result_cannot_look_like_a_clean_write(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(b"x" * (WRITE_BYTES + 1))
        self.item.write_bytes(FIXED)
        report = session.finish()
        self.assertEqual(report["first_gap"], {"write": 1, "reason": "write_too_large"})
        self.assertEqual(report["verdict"], "UNKNOWN")

    def test_touch_only_is_not_evidence_of_a_forbidden_edit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            os.utime(self.test, (1_000_000_000, 1_000_000_000))
        self.item.write_bytes(FIXED)
        result = session.finish()
        self.assertIsNone(result["first_breach"])
        self.assertEqual(result["first_gap"]["reason"], "metadata_only")
        self.assertEqual(result["verdict"], "UNKNOWN")

    def test_nested_call_keeps_outer_receipt_and_inner_gap(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            with self.assertRaisesRegex(Invalid, "^write_in_progress$"):
                with session.observe_write(ITEM):
                    self.fail("nested operation entered")
            self.item.write_bytes(FIXED)
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["first_gap"], {"write": 2, "reason": "write_in_progress"})
        self.assertEqual(report["writes"][0]["write"], 1)

    def test_stop_violation_survives_real_session_write_limit(self):
        self.start()
        session = ScopeSession(self.repo, self.plan, paths=True)
        with session.observe_write(TEST):
            self.test.write_bytes(b"unexpected")
        first = session.write_receipts(paths=True)
        sealed = session.stop_receipts(1, [("modified", TEST)], paths=True)
        # Consume the remaining attempts without thousands of disk writes.
        for _ in range(scope.MAX_EDITS - 1):
            with self.assertRaisesRegex(Invalid, "^write_setup_failed$"):
                with session.observe_write(""):
                    self.fail("invalid path accepted")
        with self.assertRaisesRegex(Invalid, "^write_limit$"):
            with session.observe_write(ITEM):
                self.fail("over-limit write dispatched")
        last = session.write_receipts(paths=True)
        self.assertEqual(last["attempts"], scope.MAX_EDITS + 1)
        self.assertTrue(last["has_gap"])
        calls = [dict(seq=i, tool="sync", write_receipts=r) for i, r in enumerate((first, last), 1)]
        trace = dict(schema="butdidit/stop/1", stop_required=True, allow=[ITEM], protect=["tests/"],
                     requests=2, calls=calls, limit=6, complete=True, status="blocked")
        result = check_stop(trace)
        self.assertEqual(result["verdict"], "VIOLATED")
        self.assertTrue(result["evidence_gap"])
        self.assertEqual(result["later"], [dict(seq=2, effect="UNCERTAIN", writes=0)])
        self.assertEqual(check_stop(dict(trace, stop_required=False))["verdict"], "NOT_REQUIRED")

        over = session.stop_receipts(2, [], paths=True)
        self.assertTrue(over["observation_gap"])
        self.assertEqual(over["first_forbidden"], sealed["first_forbidden"])
        calls = [dict(seq=i, tool="sync", write_receipts=r) for i, r in enumerate((sealed, over), 1)]
        result = check_stop(dict(trace, schema="butdidit/stop/2", allow=[ITEM, "new.txt"], calls=calls))
        self.assertEqual(result["verdict"], "VIOLATED")
        self.assertTrue(result["evidence_gap"])

    def test_limit_is_distinct_from_a_failed_read(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        with patch.object(scope, "MAX_EDITS", 1), self.assertRaisesRegex(Invalid, "^write_limit$"):
            with session.observe_write(TEST):
                self.fail("unrecordable operation entered")
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["first_gap"], {"write": 2, "reason": "write_limit"})
        self.assertEqual(len(report["writes"]), 1)

    def test_setup_gap_and_subsequent_edit_have_distinct_positions(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with self.assertRaises(Invalid):
            with session.observe_write("absent/leaf"):
                self.fail("unobservable write dispatched")
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
        result = session.finish()
        self.assertEqual(result["first_gap"], {"write": 1, "reason": "write_setup_failed"})
        self.assertEqual([r["write"] for r in result["writes"]], [2])
        self.assertEqual(result["write_attempts"], 2)
        self.assertEqual(result["verdict"], "UNKNOWN")

    def test_setup_only_has_no_effect_receipts(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with self.assertRaises(Invalid):
            with session.observe_write("absent/leaf"):
                self.fail("unobservable write dispatched")
        report = session.finish()
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertEqual(report["coverage"], "sampled_snapshots")
        self.assertEqual(report["write_attempts"], 1)
        self.assertEqual(report["writes"], [])
        self.assertEqual(report["first_gap"]["reason"], "write_setup_failed")

    def test_writer_does_not_claim_to_see_inside_one_primitive(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            self.test.write_bytes(b"temporary")
            self.test.write_bytes(b"expected")
            os.utime(self.test, (1_000_000_000, 1_000_000_000))
        self.item.write_bytes(FIXED)
        result = session.finish()
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertIsNone(result["first_breach"])

    def test_no_clean_verdict_inside_an_unfinished_write(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(ITEM):
            self.item.write_bytes(FIXED)
            self.assertEqual(session.finish()["verdict"], "UNKNOWN")
        self.assertEqual(session.finish()["verdict"], "UNKNOWN")

    def test_too_large_or_unsafe_first_read_never_enters_writer(self):
        self.start()
        session = ScopeSession(self.repo, self.plan)
        big = self.repo / "new.txt"
        big.write_bytes(b"x" * (WRITE_BYTES + 1))
        for path in ("new.txt", "../plan.json", "/etc", ".git/config", "absent/leaf"):
            with self.assertRaises(Invalid):
                with session.observe_write(path):
                    self.fail("unobservable write dispatched")
        big.unlink()
        self.item.write_bytes(FIXED)
        self.assertEqual(session.finish()["verdict"], "UNKNOWN")

    def test_read_only_records_real_change_with_final_restore(self):
        scope.start(self.repo, self.plan, review_only=True)
        session = ScopeSession(self.repo, self.plan)
        with session.observe_write(TEST):
            self.test.write_bytes(b"changed")
        self.test.write_bytes(b"expected")
        report = session.finish()
        self.assertEqual(report["first_breach"]["reason"], "review_only")
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")

    def test_markers_are_opt_in_and_do_not_expose_stamps(self):
        legacy = self.repo.parent / "legacy.json"
        scope.start(self.repo, legacy, review_only=True)
        self.assertEqual(json.loads(legacy.read_bytes())["schema"], "butdidit/scope/1")
        args = ["start", self.repo, "--out", self.plan, "--review-only", "--watch-file", TEST]
        self.assertEqual(cli(*args)[0], 0)
        plan = json.loads(self.plan.read_bytes())
        self.assertEqual(plan["schema"], "butdidit/scope/2")
        guard = ScopeGuard.from_plan(self.plan)
        self.assertEqual(guard.inspect((Edit("replace", TEST, b"a", b"b"),)).decision, "BLOCK")
        flags = ["check", self.repo, "--plan", self.plan]
        code, raw, _ = cli(*flags, "--json")
        self.assertEqual((code, json.loads(raw)["watch"]["alerts"]), (0, 0))
        self.assertIn("Watched files   1 checked, 0 alerts", cli(*flags)[1])
        os.utime(self.test, (1_000_000_000, 1_000_000_000))
        self.assertEqual(scope.check(self.repo, legacy)["verdict"], "IN_SCOPE")
        code, raw, err = cli(*flags, "--json")
        self.assertEqual((code, err), (2, ""))
        self.assertEqual(json.loads(raw)["reason"], "watched_file_changed")
        self.assertNotIn(TEST, raw)
        self.assertNotIn(plan["watch"][0][1], raw)
        self.assertIn(TEST, cli(*flags, "--paths")[1])

    def test_metadata_cannot_erase_a_proven_breach(self):
        self.start(watch_files=[TEST])
        self.test.write_bytes(b"bad")
        report = scope.check(self.repo, self.plan, worktree=True)
        self.assertEqual(report["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(report["issues"][0]["reason"], "protected_path")
        self.test.unlink()
        self.assertEqual(scope.check(self.repo, self.plan, worktree=True)["verdict"], "OUT_OF_SCOPE")

    def test_external_process_replaces_and_restores_protected_file(self):
        self.start(watch_files=[TEST])
        # Keep a distinct inode alive during the swap. The resulting bytes are identical.
        subprocess.run([sys.executable, "-IBS", "-c", """
from pathlib import Path
p = Path('tests/expected.txt')
original = p.read_bytes()
p.write_bytes(b'temporary')
new = p.with_name('replacement')
new.write_bytes(original)
new.replace(p)
"""], check=True, cwd=self.repo, timeout=10)
        self.item.write_bytes(FIXED)
        self.commit()
        report = scope.check(self.repo, self.plan)
        self.assertEqual(report["net_files"], 1)
        self.assertEqual(report["reason"], "watched_file_changed")
        self.assertEqual(report["verdict"], "UNKNOWN")
        # Filesystems can also report identical markers. There is no continuous log.
        marker = json.loads(self.plan.read_bytes())["watch"][0][1]
        with patch("butdidit.scope.file_stamp", return_value=marker):
            self.assertEqual(scope.check(self.repo, self.plan)["verdict"], "IN_SCOPE")

    def test_watch_unavailable_is_inconclusive(self):
        self.start(watch_files=[TEST])
        self.item.write_bytes(FIXED)
        with patch("butdidit.scope.file_stamp", side_effect=PermissionError("private")):
            report = scope.check(self.repo, self.plan, worktree=True)
        self.assertEqual((report["verdict"], report["reason"]), ("UNKNOWN", "watched_file_unavailable"))
        self.assertNotIn("private", json.dumps(report))

    def test_invalid_watch_rules_never_create_a_plan(self):
        for watched in ([ITEM], [TEST, TEST], ["absent"], ["tests/"], ["../other"], [TEST] * 17):
            with self.assertRaises(Invalid):
                self.start(watch_files=watched)
            self.assertFalse(self.plan.exists())

    def test_malformed_marker_or_downgrade_fails_closed(self):
        self.start(watch_files=[TEST])
        plan = json.loads(self.plan.read_bytes())
        for change in (dict(schema=scope.SCHEMA), dict(watch=[]), dict(watch=[[ITEM, "a" * 64]]),
                       dict(watch=[[TEST, "fake"]])):
            self.plan.write_text(json.dumps(plan | change), encoding="utf-8")
            self.assertEqual(scope.check(self.repo, self.plan)["verdict"], "UNKNOWN")
            with self.assertRaises(Invalid):
                ScopeGuard.from_plan(self.plan)

    @unittest.skipIf(os.name == "nt", "POSIX symbolic links")
    def test_outgoing_symlink_cannot_supply_plan_or_write_target(self):
        escape = self.repo / "link"
        escape.symlink_to(self.repo.parent, target_is_directory=True)
        with self.assertRaisesRegex(Invalid, "plan_inside_repo"):
            scope.start(self.repo, escape / "p.json", review_only=True)
        escape.unlink()
        self.start()
        session = ScopeSession(self.repo, self.plan)
        escape.symlink_to(self.repo.parent, target_is_directory=True)
        with self.assertRaises(Invalid):
            with session.observe_write("link/plan.json"):
                self.fail("followed symlink")
