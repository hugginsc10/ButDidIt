"""Exercise Git itself. A path filter can print nothing for two very different reasons."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import check
from examples.git_scan import collect
from two_zeros import scan


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("git"), "Git required")
class GitScanTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        self.env.update(
            HOME=temp.name, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
            GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid",
        )
        self.git("init", "-q", "--template=")
        # Git's index normally omits empty directories. Construct a real empty tree object.
        empty = self.git("mktree")
        blob = self.git("hash-object", "-w", "--stdin", data=b"sample")
        src = self.git("mktree", "-z", data=(
            b"100644 blob " + blob + b"\t.first.txt\0"
            b"100644 blob " + blob + b"\tline\nbreak.bak\0"
        ))
        linked = self.git("mktree", data=b"120000 blob " + blob + b"\tshortcut\n")
        self.revision = self.git("mktree", data=(
            b"040000 tree " + empty + b"\tcopy\n"
            b"040000 tree " + empty + b"\tempty\n"
            b"040000 tree " + linked + b"\tlinked\n"
            b"100644 blob " + blob + b"\tfile\n"
            b"040000 tree " + src + b"\tsrc\n"
        )).decode("ascii")
        commit = self.git("commit-tree", self.revision, "-m", "fixture")
        self.git("update-ref", "HEAD", commit.decode("ascii"))

    def git(self, *args, data=b""):
        return subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, input=data, capture_output=True,
            check=True, timeout=15,
        ).stdout.strip()

    def test_same_revision_empty_vs_absent(self):
        self.assertEqual(self.git("cat-file", "-t", self.revision + ":empty"), b"tree")
        for folder, present in (("empty", True), ("missing", False)):
            with self.subTest(folder=folder):
                # The tempting implementation gives identical output for both.
                listing = self.git("ls-tree", "-r", self.revision, "--", folder + "/")
                self.assertEqual(listing, b"")
                event, seen, hits = scan(self.repo, self.env, self.revision, folder, "*.bak")
                self.assertEqual((seen, hits, event["matches"]), (0, [], 0))
                self.assertIs(event["complete"], present)
                self.assertEqual(event["error"], None if present else "scope_unavailable")

    def launch(self, scope, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "examples.git_scan", str(self.repo), scope, *args],
            cwd=ROOT, capture_output=True, timeout=20, env={**self.env, "GIT_DIR": "ignore-me"},
        )

    def test_cli_packets_replay_the_same_all_clear(self):
        # An untracked directory cannot satisfy a search against the committed tree.
        (self.repo / "missing").mkdir()
        for folder, total, evidence, error in (
            ("empty", 0, "VERIFIED", None),
            ("missing", 0, "UNKNOWN", "scope_unavailable"),
            ("file", 0, "UNKNOWN", "scope_unavailable"),
            ("linked", 0, "UNKNOWN", "unsupported_entry"),
            ("src", 1, "CONTRADICTED", None),
        ):
            with self.subTest(folder=folder):
                dest = self.repo / ("packet " + folder)
                run = self.launch(folder, "--export", dest)
                self.assertEqual(run.returncode, int(folder != "empty"), run.stderr)
                plan, events, answer = [
                    (dest / name).read_bytes() for name in ("plan.json", "events.jsonl", "answer.txt")
                ]
                event = json.loads(events.splitlines()[0])
                self.assertEqual(json.loads(plan)["revision"], self.revision)
                self.assertEqual(event["revision"], self.revision)
                self.assertEqual(event["scope"], folder)
                self.assertEqual(event["matches"], total)
                self.assertEqual(event["error"], error)
                self.assertEqual(json.loads(answer)["count"], 0)
                self.assertEqual(json.loads(answer)["receipt_id"], event["id"])
                result = check(plan, events, answer)
                self.assertTrue(result["input_valid"] and result["format_valid"])
                self.assertEqual(result["evidence"], evidence)
                self.assertEqual(result["permission"], "PERMIT" if folder == "empty" else "WITHHOLD")
                if error:
                    self.assertIsNone(result["count"])
                    self.assertIn("scan_incomplete", [i["code"] for i in result["issues"]])
                self.assertIn(evidence.encode(), run.stdout)

    def test_raw_filenames_and_capped_reader(self):
        event, seen, hits = scan(self.repo, self.env, self.revision, "src", "*.bak")
        self.assertEqual((seen, hits), (2, ["src/line\nbreak.bak"]))
        self.assertTrue(event["complete"])
        capped = self.launch("src", "--limit", "1")
        self.assertEqual(capped.returncode, 1)
        self.assertIn(b"UNKNOWN WITHHOLD reader_limit", capped.stdout)
        hidden = self.launch("src", "--query", "*.txt")
        self.assertIn(b"CONTRADICTED WITHHOLD", hidden.stdout)

    def test_refuse_invalid_targets_and_existing_output(self):
        for args in (("../empty",), ("empty", "--limit", "0"), ("empty", "--query", "a/b"),
                     ("empty", "--export", self.repo)):
            with self.subTest(args=args):
                result = self.launch(*args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn(b"PERMIT", result.stdout)
        self.assertFalse((self.repo / "plan.json").exists())

    def test_do_not_scan_parent_when_passed_a_subdirectory(self):
        nested = self.repo / "another-project"
        nested.mkdir()
        with self.assertRaises(ValueError):
            collect(nested, "empty")

    def test_wrong_dispatch_records_actual_folder(self):
        def redirected(repo, env, revision, scope, query, limit):
            return scan(repo, env, revision, "copy", query, limit)

        with patch("examples.git_scan.scan", side_effect=redirected):
            plan, events, receipt = collect(self.repo, "empty")
        answer = json.dumps(dict(
            subject="repository", receipt_id=receipt, decision="approve", count=0,
        )).encode()
        self.assertEqual(json.loads(plan)["scope"], "empty")
        self.assertEqual(json.loads(events.splitlines()[0])["scope"], "copy")
        result = check(plan, events, answer)
        self.assertEqual(result["permission"], "WITHHOLD")
        self.assertIn("scope_mismatch", [i["code"] for i in result["issues"]])

    def test_root_and_dot_folders_are_real_git_objects(self):
        blob = self.git("hash-object", "-w", "--stdin", data=b"hidden")
        hidden = self.git("mktree", data=b"100644 blob " + blob + b"\tsettings.bak\n")
        workflow = self.git("mktree", data=b"040000 tree " + hidden + b"\t.cache\n")
        revision = self.git("mktree", data=b"040000 tree " + workflow + b"\t.github\n")
        commit = self.git("commit-tree", revision.decode(), "-m", "hidden backup")
        self.git("update-ref", "HEAD", commit.decode())
        for scope in (".", ".github", ".github/.cache"):
            with self.subTest(scope=scope):
                event, seen, hits = scan(self.repo, self.env, revision.decode(), scope, "*.bak")
                self.assertTrue(event["complete"])
                self.assertEqual((seen, hits), (1, [".github/.cache/settings.bak"]))
                plan, events, receipt = collect(self.repo, scope)
                self.assertEqual(json.loads(plan)["schema"], "butdidit/1.1")
                self.assertEqual(json.loads(events.splitlines()[0])["scope"], scope)
                answer = json.dumps(dict(
                    subject="repository", receipt_id=receipt, decision="approve", count=0,
                )).encode()
                result = check(plan, events, answer)
                self.assertEqual(result["evidence"], "CONTRADICTED")
                self.assertEqual(result["permission"], "WITHHOLD")
                clean = self.launch(scope, "--query", "*.tmp")
                self.assertEqual(clean.returncode, 0, clean.stderr)
                self.assertIn(b"VERIFIED PERMIT", clean.stdout)
        absent = self.launch(".missing")
        self.assertEqual(absent.returncode, 1)
        self.assertIn(b"UNKNOWN WITHHOLD scope_unavailable", absent.stdout)
        # One observed hit disproves an all-clear even if the traversal was capped.
        capped_hit = self.launch(".", "--limit", "1")
        capped_zero = self.launch(".", "--limit", "1", "--query", "*.tmp")
        self.assertIn(b"CONTRADICTED WITHHOLD reader_limit", capped_hit.stdout)
        self.assertIn(b"UNKNOWN WITHHOLD reader_limit", capped_zero.stdout)

    def test_root_does_not_silently_skip_symlinks(self):
        result = self.launch(".")
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"unsupported_entry", result.stdout)

    def test_reject_ambiguous_paths_before_dispatch(self):
        for invalid in ("", "..", "./src", "src/.", "../a", "src/../empty", ".github/..",
                        "a//b", "/src", "empty/", "src\\file", ".a/./b", ".a/..b", "..hidden"):
            with self.subTest(scope=invalid), patch("examples.git_scan.scan") as called:
                with self.assertRaisesRegex(ValueError, "bad_scope"):
                    collect(self.repo, invalid)
                called.assert_not_called()
