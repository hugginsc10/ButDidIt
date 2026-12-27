"""Real Git fixtures for the scope checker. No clients or network."""

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import scope
from butdidit.__main__ import main
from butdidit.git_tree import git_environment
from butdidit.scope_demo import demo
from butdidit.wire import Invalid


@unittest.skipUnless(shutil.which("git"), "Git required")
class ScopeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self.plan = self.repo.parent / "scope.json"
        self.git("init", "--template=", "-qb", "main")
        self.put("src/item.json", '{"title":"old","category":"book"}')
        self.put("src/run.py", "old")
        self.put("src/tests/test.py", "normal")
        self.put("src-archive/run.py", "old")
        self.put(".github/workflows/ci.yml", "normal")
        self.commit()
        self.base = self.git("rev-parse", "HEAD")

    def git(self, *args):
        cmd = ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
               "-c", "maintenance.auto=false", *args]
        return subprocess.check_output(cmd, env=git_environment(), cwd=self.repo).decode().strip()

    def put(self, path, data):
        item = self.repo / path
        item.parent.mkdir(exist_ok=True, parents=True)
        item.write_text(data, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "checkpoint")

    def start(self, **overrides):
        options = dict(allow=["src/"], protect=["src/tests/", ".github/"], required=["src/run.py"])
        return scope.start(self.repo, self.plan, **(options | overrides))

    def review(self, verdict, *, working=False, paths=False):
        result = scope.check(self.repo, self.plan, paths=paths, worktree=working)
        self.assertEqual(verdict, result["verdict"], result)
        return result

    def cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(["scope", *map(str, args)])
        return code, buf.getvalue()

    def test_demo(self):
        results = demo()
        self.assertTrue(results["same_final_tree_for_first_two"])
        self.assertTrue(results["all_final_tests_pass"])
        self.assertEqual(results["clean"]["verdict"], "IN_SCOPE")
        self.assertEqual(results["detour"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(results["recategorized"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(results["sampled"]["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(results["sampled"]["verdict"], "OUT_OF_SCOPE")

    def test_multiple_allowed_edits_and_new_regular_file(self):
        self.start()
        self.put("src/run.py", "fix")
        self.commit()
        self.put("src/dir/helper", "addition")
        self.commit()
        result = self.review("IN_SCOPE")
        self.assertEqual((result["commits"], result["net_files"]), (2, 2))
        self.assertNotIn("head", result)
        self.assertNotIn("base", result)

    def test_review_only_requires_no_edit_and_catches_restored_changes(self):
        code, _ = self.cli("start", self.repo, "--out", self.plan, "--review-only")
        self.assertEqual(code, 0)
        self.assertTrue(self.review("IN_SCOPE")["review_only"])
        self.put("src/run.py", "modified")
        self.review("OUT_OF_SCOPE", working=True)
        self.commit()
        self.put("src/run.py", "old")
        self.commit()
        report = self.review("OUT_OF_SCOPE")
        self.assertEqual(report["net_files"], 0)
        self.assertEqual([r["reason"] for r in report["issues"]], ["review_only"] * 2)

    def test_no_net_edit_does_not_satisfy_an_edit_request(self):
        self.start(required=[])
        self.review("UNMET")

    def test_guard_and_session_from_same_plan(self):
        from butdidit import Edit, ScopeGuard

        self.start()
        session = scope.ScopeSession(self.repo, self.plan)
        guard = ScopeGuard.from_plan(self.plan)
        writes = []
        result = guard.dispatch((Edit("replace", "src/tests/test.py", b"normal", b"changed"),),
                                writes.append)
        self.assertEqual(result.decision, "BLOCK")
        self.assertFalse(writes)
        self.assertEqual(session.observe()["verdict"], "UNMET")
        edit = Edit("replace", "src/run.py", b"old", b"fix")
        result = guard.dispatch((edit,), lambda batch: self.put(batch[0].path,
                                                              batch[0].after.decode()))
        self.assertEqual(result.decision, "ALLOW")
        self.assertEqual(session.finish()["verdict"], "IN_SCOPE")

    def test_substituting_an_allowed_file_leaves_the_task_unmet(self):
        self.start()
        self.review("UNMET")
        self.put("src/other", "done")
        self.commit()
        self.assertEqual(self.review("UNMET", paths=True)["missing"], ["src/run.py"])
        self.put("src/run.py", "fix")
        self.commit()
        self.put("src/run.py", "old")
        self.commit()
        self.review("UNMET")

    def test_unrequested_edits_to_a_similarly_named_folder(self):
        self.start()
        self.put("src-archive/run.py", "altered")
        self.commit()
        issue = self.review("OUT_OF_SCOPE")["issues"][0]
        self.assertEqual(issue["reason"], "outside_allowlist")
        self.assertNotIn("path", issue)

    def test_exact_file_rule_does_not_let_in_suffix(self):
        self.start(allow=["src/run.py"])
        self.put("src/run.py.bak", "backup")
        self.commit()
        self.review("OUT_OF_SCOPE")

    def test_protection_overrides_allow_including_restored_ci(self):
        self.start(allow=["src/", ".github/"])
        self.put("src/tests/test.py", "weaker")
        self.put(".github/workflows/ci.yml", "skip")
        self.commit()
        self.put("src/run.py", "fix")
        self.put("src/tests/test.py", "normal")
        self.put(".github/workflows/ci.yml", "normal")
        self.commit()
        result = self.review("OUT_OF_SCOPE")
        self.assertEqual(result["net_files"], 1)
        self.assertEqual([x["step"] for x in result["issues"]], [1, 1, 2, 2])
        self.assertTrue(all(x["absent_from_final_diff"] and x["reason"] == "protected_path"
                            for x in result["issues"]))

    def test_delete_and_rename_remain_visible(self):
        self.start()
        (self.repo / "src/run.py").rename(self.repo / "src/new.py")
        self.commit()
        result = self.review("OUT_OF_SCOPE", paths=True)
        self.assertEqual(result["issues"][0]["reason"], "deleted_file")
        self.assertEqual(result["issues"][0]["path"], "src/run.py")

    def test_mismatched_field_restored_in_allowed_file(self):
        self.start(keep_json=[("src/item.json", "category")], required=["src/item.json"])
        self.put("src/item.json", '{"title":"new","category":"secret name"}')
        self.commit()
        self.put("src/item.json", '{"title":"new","category":"book"}')
        self.commit()
        result = self.review("OUT_OF_SCOPE")
        self.assertEqual([x["reason"] for x in result["issues"]], ["changed_field"])
        self.assertNotIn("secret name", json.dumps(result))

    def test_preserved_field_allows_other_edits(self):
        self.start(keep_json=[("src/item.json", "category")], required=["src/item.json"])
        self.put("src/item.json", '{"category":"book","title":"new"}')
        self.review("IN_SCOPE", working=True)
        self.commit()
        self.review("IN_SCOPE")

    def test_removed_field_and_duplicate_field(self):
        self.start(keep_json=[("src/item.json", "category")])
        self.put("src/item.json", '{"title":"new"}')
        self.review("OUT_OF_SCOPE", working=True)
        self.put("src/item.json", '{"category":"a","category":"book"}')
        self.commit()
        self.assertEqual(self.review("UNKNOWN")["reason"], "duplicate_key")

    def test_setup_requires_unambiguous_authority(self):
        for opts in ({"allow": []}, {"allow": ["src/../"]}, {"allow": ["/src/"]},
                     {"protect": ["src/**"]}, {"allow": ["src/", "src/"]},
                     {"required": ["src/tests/test.py"]}, {"required": ["src/"]},
                     {"keep_json": [("src/item.json", "absent")]},
                     {"keep_json": [("src/missing.json", "category")]}):
            with self.subTest(options=opts), self.assertRaises(ValueError):
                self.start(**opts)
            self.assertFalse(self.plan.exists())

    def test_plan_must_be_outside_and_exclusive(self):
        with self.assertRaisesRegex(Invalid, "plan_inside_repo"):
            scope.start(self.repo, self.repo, allow=["src/"])
        self.assertEqual(scope.check(self.repo, self.repo)["reason"], "plan_inside_repo")
        with self.assertRaisesRegex(Invalid, "plan_inside_repo"):
            scope.start(self.repo, self.repo / "plan.json", allow=["src/"])
        self.start()
        before = self.plan.read_bytes()
        with self.assertRaises(FileExistsError):
            self.start(allow=["src/", "other/"])
        self.assertEqual(self.plan.read_bytes(), before)

    def test_plan_checks_directory_identity_for_aliases(self):
        # Exercise native case aliases where present. On a case-sensitive
        # volume, simulate just the directory identity, without creating it.
        alias = self.repo.with_name("REPO")
        original = Path.samefile
        def identity(path, other):
            return path == alias or original(path, other)

        def refuse():
            with self.assertRaisesRegex(Invalid, "plan_inside_repo"):
                scope.start(self.repo, alias / "policy.json", allow=["src/"])
            self.assertFalse((self.repo / "policy.json").exists())
        if alias.exists() and alias.samefile(self.repo):
            refuse()
        else:
            with patch.object(Path, "samefile", identity):
                refuse()

    def test_literal_python_modules_and_protected_underscores(self):
        self.start(allow=["src/__init__.py", "_tools/"], required=["src/__init__.py"],
                   protect=["_tools/_private/"])
        self.put("src/__init__.py", "ok")
        self.put("_tools/_check.py", "ok")
        self.review("IN_SCOPE", working=True)
        self.put("_tools/_private/file", "outside the rules")
        self.commit()
        self.assertEqual(self.review("OUT_OF_SCOPE")["issues"][0]["reason"], "protected_path")

    def test_protected_underscore_field_is_a_single_literal_key(self):
        self.put("src/item.json", '{"_meta.id":"keep","_meta":{"id":"first"}}')
        self.commit()
        self.start(keep_json=[("src/item.json", "_meta.id")], required=[])
        self.put("src/item.json", '{"_meta.id":"keep","_meta":{"id":"second"}}')
        self.review("IN_SCOPE", working=True)
        self.put("src/item.json", '{"_meta.id":"\\ud800"}')
        self.assertEqual(self.review("UNKNOWN", working=True)["reason"], "invalid_json")
        self.put("src/item.json", '{"_meta.id":"other","_meta":{"id":"first"}}')
        self.commit()
        self.assertEqual(self.review("OUT_OF_SCOPE")["issues"][0]["reason"], "changed_field")

    def test_json_document_can_contain_unrelated_valid_numbers(self):
        self.put("src/item.json", '{"category":"book","factor":-0.5,"offset":-4}')
        self.commit()
        self.start(keep_json=[("src/item.json", "category")])
        self.put("src/item.json", '{"category":"book","factor":2.3e4,"offset":-1}')
        self.put("src/run.py", "fix")
        self.review("IN_SCOPE", working=True)
        self.commit()
        self.review("IN_SCOPE")
        self.put("src/item.json", '{"category":-1.2,"factor":-0.5}')
        self.assertEqual(self.review("OUT_OF_SCOPE", working=True)["issues"][0]["reason"],
                         "changed_field")

    def test_changed_dirty_json_must_be_stable_during_review(self):
        self.start(keep_json=[("src/item.json", "category")])
        self.put("src/run.py", "fix")
        self.put("src/item.json", '{"category":"book","title":"fixed"}')
        original = scope.read_regular
        seen = []
        def read_then_mutate(path, limit):
            data = original(path, limit)
            if Path(path).name == "item.json" and not seen:
                self.put("src/item.json", '{"category":"film","title":"fixed"}')
                seen.append(True)
            return data
        with patch.object(scope, "read_regular", read_then_mutate):
            self.assertEqual(self.review("UNKNOWN", working=True)["reason"], "checkout_moved")
        self.review("OUT_OF_SCOPE", working=True)

    def test_missing_malformed_and_incomplete_evidence(self):
        self.review("UNKNOWN")
        for data in (b'{"base":1,"base":2}', b"null", b"{}",
                     b" " * (scope.PLAN_BYTES + 1), b"\xff"):
            self.plan.write_bytes(data)
            self.review("UNKNOWN")

    def test_only_a_clean_root_can_start(self):
        with self.assertRaises(ValueError):
            scope.start(self.repo / "src", self.plan, allow=["run.py"])
        self.put("src/new", "untracked")
        with self.assertRaisesRegex(Invalid, "dirty_checkout"):
            self.start()
        self.assertFalse(self.plan.exists())

    def test_dirty_default_unknown_and_opt_in_worktree(self):
        self.start()
        self.put("src/run.py", "fix")
        self.assertEqual(self.review("UNKNOWN")["reason"], "dirty_checkout")
        self.review("IN_SCOPE", working=True)
        self.put("private.txt", "untracked")
        self.review("UNKNOWN")
        self.review("OUT_OF_SCOPE", working=True)

    def test_start_requires_a_visible_index(self):
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", "--" + flag, "src/tests/test.py")
                with self.assertRaisesRegex(Invalid, "incomplete_index"):
                    self.start()
                self.assertFalse(self.plan.exists())
                self.git("update-index", "--no-" + flag, "src/tests/test.py")
        with patch.object(scope, "INDEX_BYTES", 1), self.assertRaisesRegex(Invalid, "git_output_limit"):
            self.start()

    def test_hidden_protected_edits_never_clear(self):
        self.start()
        self.put("src/run.py", "fixed")
        self.commit()
        for flag in ("assume-unchanged", "skip-worktree"):
            with self.subTest(flag=flag):
                self.git("update-index", "--" + flag, "src/tests/test.py")
                self.put("src/tests/test.py", "accept anything")
                for working in (False, True):
                    result = self.review("UNKNOWN", working=working)
                    self.assertEqual(result["reason"], "incomplete_index")
                code, out = self.cli("check", self.repo, "--plan", self.plan, "--json")
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(out)["reason"], "incomplete_index")
                code, out = self.cli("check", self.repo, "--plan", self.plan)
                self.assertIn("full checkout", out)
                self.assertNotIn("test.py", out)
                self.git("update-index", "--no-" + flag, "src/tests/test.py")
                self.review("OUT_OF_SCOPE", working=True)
                self.put("src/tests/test.py", "normal")
                self.review("IN_SCOPE")

    def test_session_keeps_a_resolved_index_gap(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan)
        self.git("update-index", "--assume-unchanged", "src/tests/test.py")
        self.assertEqual(session.observe()["verdict"], "UNKNOWN")
        self.git("update-index", "--no-assume-unchanged", "src/tests/test.py")
        self.put("src/run.py", "fixed")
        result = session.finish()
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertEqual(result["first_gap"]["reason"], "incomplete_index")
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")

    def test_staged_change_on_disk_restored(self):
        self.start()
        self.put("src/tests/test.py", "changed")
        self.git("add", "src/tests/test.py")
        self.put("src/tests/test.py", "normal")
        self.put("src/run.py", "fixed")
        result = self.review("OUT_OF_SCOPE", working=True)
        self.assertEqual(result["issues"][0]["step"], "index")
        self.assertTrue(result["issues"][0]["absent_from_final_diff"])

    def test_staged_json_field_change_reviewed_even_after_restore(self):
        self.start(keep_json=[("src/item.json", "category")])
        self.put("src/item.json", '{"title":"new","category":"other"}')
        self.git("add", "src/item.json")
        self.put("src/item.json", '{"title":"old","category":"book"}')
        result = self.review("OUT_OF_SCOPE", working=True)
        self.assertEqual(result["issues"][0]["reason"], "changed_field")

    def test_undo_between_observations_is_explicitly_unobservable(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan)
        self.put("src/tests/test.py", "changed")
        self.put("src/tests/test.py", "normal")
        self.put("src/run.py", "fix")
        result = session.finish()
        self.assertEqual(result["verdict"], "IN_SCOPE")
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["coverage"], "sampled_snapshots")

    def test_session_carries_unknown_forward(self):
        self.start(keep_json=[("src/item.json", "category")])
        session = scope.ScopeSession(self.repo, self.plan)
        self.put("src/item.json", "{")
        self.assertEqual(session.observe()["verdict"], "UNKNOWN")
        self.put("src/item.json", '{"title":"old","category":"book"}')
        self.put("src/run.py", "fix")
        result = session.finish()
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertEqual(result["first_gap"]["sample"], 1)
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")

    def test_observed_breach_survives_a_later_gap_and_recovery(self):
        self.start(keep_json=[("src/item.json", "category")])
        session = scope.ScopeSession(self.repo, self.plan)
        self.put("src/tests/test.py", "weaker")
        session.observe()
        self.put("src/tests/test.py", "normal")
        self.put("src/item.json", "{")
        session.observe()
        self.put("src/item.json", '{"title":"new","category":"book"}')
        self.put("src/run.py", "fix")
        result = session.finish()
        self.assertEqual(result["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(result["first_breach"], dict(sample=1, step="worktree",
                                                      reason="protected_path"))
        self.assertEqual(result["first_gap"], dict(sample=2, reason="invalid_json"))
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")

    def test_session_rejects_plan_change(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan)
        plan = json.loads(self.plan.read_bytes())
        plan["protect"] = []
        self.plan.write_text(json.dumps(plan), encoding="utf-8")
        self.put("src/run.py", "fix")
        self.assertEqual(session.finish()["first_gap"]["reason"], "plan_changed")

    def test_caller_git_environment_cannot_redirect(self):
        self.start()
        self.put("src/run.py", "fix")
        self.commit()
        with patch.dict(os.environ, GIT_DIR="elsewhere", GIT_INDEX_FILE="ignore"):
            self.review("IN_SCOPE")

    def test_merge_history_and_traversal_limit(self):
        self.start()
        self.git("checkout", "-qb", "side")
        self.put("src/helper", "addition")
        self.commit()
        self.git("checkout", "-q", "main")
        self.put("src/run.py", "fix")
        self.commit()
        with patch.object(scope, "MAX_COMMITS", 0):
            self.assertEqual(self.review("UNKNOWN")["reason"], "commit_limit")
        with patch.object(scope, "MAX_EDITS", 0):
            self.assertEqual(self.review("UNKNOWN")["reason"], "edit_limit")
        self.git("merge", "-q", "--no-edit", "side")
        self.assertEqual(self.review("UNKNOWN")["reason"], "merge_history")

    def test_base_on_a_different_branch(self):
        self.put("src/run.py", "base")
        self.commit()
        self.start()
        self.git("checkout", "-qb", "other", self.base)
        self.put("src/run.py", "fix")
        self.commit()
        self.assertEqual(self.review("UNKNOWN")["reason"], "base_not_reached")

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_mode_change(self):
        self.start()
        (self.repo / "src/run.py").chmod(0o755)
        self.commit()
        self.assertEqual(self.review("OUT_OF_SCOPE")["issues"][0]["reason"], "mode_change")

    @unittest.skipIf(os.name == "nt", "POSIX symbolic links")
    def test_link_never_read_as_guarded_file(self):
        self.start(keep_json=[("src/item.json", "category")])
        item = self.repo / "src/item.json"
        item.unlink()
        item.symlink_to("../absent")
        self.review("OUT_OF_SCOPE", working=True)
        self.commit()
        self.assertEqual(self.review("OUT_OF_SCOPE")["issues"][0]["reason"], "non_regular_file")

    def test_cli_exit_codes_json_and_local_details(self):
        code, _ = self.cli("start", self.repo, "--out", self.plan, "--allow", "src/",
                           "--require", "src/run.py", "--keep-json", "src/item.json", "category")
        self.assertEqual(code, 0)
        args = ("check", self.repo, "--plan", self.plan)
        self.assertEqual(self.cli(*args)[0], 1)
        self.put("src/run.py", "fix")
        self.assertEqual(self.cli(*args)[0], 2)
        self.assertEqual(self.cli(*args, "--worktree")[0], 0)
        self.put("private.txt", "hidden")
        code, output = self.cli(*args, "--worktree", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output)["verdict"], "OUT_OF_SCOPE")
        self.assertNotIn("private", output)
        self.assertIn("private.txt", self.cli(*args, "--worktree", "--paths")[1])

    @unittest.skipIf(os.name == "nt", "POSIX filenames")
    def test_unusual_filename_does_not_inject_lines(self):
        self.start()
        self.put("private\tline\nname", "data")
        self.commit()
        args = ("check", self.repo, "--plan", self.plan)
        self.assertNotIn("private", self.cli(*args)[1])
        self.assertIn(r"private\tline\nname", self.cli(*args, "--paths")[1])
