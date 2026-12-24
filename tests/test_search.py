"""Test the public collector, the scan command and the lab's use of the same path."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
from unittest.mock import patch

import butdidit
from butdidit import (
    SearchCollector, SearchPlan, SearchResult, check, collect_search, git_head, search_git,
)
from butdidit import lab
from butdidit.__main__ import main
from butdidit.wire import encode

TREE = "a" * 40
PLAN = SearchPlan(subject="repository", scope="src", revision=TREE, query="*.bak")
CLEAN = SearchResult(scope="src", revision=TREE, query="*.bak", matches=0, complete=True)


def zero(receipt, count=0):
    return encode(dict(subject="repository", receipt_id=receipt, decision="approve", count=count))


class CollectorTests(unittest.TestCase):
    def test_permission_follows_what_ran(self):
        for change, evidence, code in (
            ({}, "VERIFIED", None),
            (dict(matches=1), "CONTRADICTED", None),
            (dict(complete=False, error="access_denied"), "UNKNOWN", "scan_incomplete"),
            (dict(scope="src-copy"), "UNKNOWN", "scope_mismatch"),
            (dict(revision="b" * 40), "UNKNOWN", "revision_mismatch"),
            (dict(query="*.BAK"), "UNKNOWN", "query_mismatch"),
        ):
            with self.subTest(change=change):
                asked = []

                def search(*args):
                    asked.append(args)
                    return replace(CLEAN, **change)

                packet = collect_search(PLAN, search)
                self.assertEqual(asked, [("src", TREE, "*.bak")])
                event = json.loads(packet.events.splitlines()[0])
                for key, value in vars(replace(CLEAN, **change)).items():
                    self.assertEqual(event[key], value)
                self.assertEqual(event["id"], packet.receipt_id)
                result = packet.check(zero(packet.receipt_id))
                self.assertEqual(result["evidence"], evidence)
                self.assertEqual(result["permission"] == "PERMIT", not change)
                if code:
                    self.assertIn(code, [i["code"] for i in result["issues"]])

    def test_failed_dispatch_leaves_no_receipt(self):
        def broken(*_):
            raise OSError("gone")

        with self.assertRaisesRegex(OSError, "gone"):
            collect_search(PLAN, broken)
        packet = SearchCollector(PLAN).packet()
        self.assertIsNone(packet.receipt_id)
        result = packet.check(zero(None))
        self.assertEqual((result["evidence"], result["permission"]), ("UNKNOWN", "WITHHOLD"))

    def test_retry_links_and_recovers(self):
        collector = SearchCollector(PLAN)
        first = collector.record(replace(CLEAN, complete=False, error="reader_limit"))
        second = collector.record(CLEAN)
        packet = collector.packet()
        events = [json.loads(line) for line in packet.events.splitlines()[:2]]
        self.assertEqual([e["retry_of"] for e in events], [None, first])
        self.assertEqual([e["seq"] for e in events], [1, 2])
        self.assertEqual(packet.receipt_id, second)
        self.assertEqual(packet.check(zero(second))["permission"], "PERMIT")

    def test_reject_inconsistent_results_with_help(self):
        for change, message in (
            (dict(error="access_denied"), "conflicting_completion.*complete to False"),
            (dict(complete=False), "error_required.*access_denied"),
            (dict(complete=1), "bad_completion"),
            (dict(matches=-1), "bad_count"),
            (dict(matches=True), "bad_count"),
            (dict(scope="./src"), "bad_scope.*relative"),
            (dict(complete=False, error="access denied"), "bad_id"),
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                replace(CLEAN, **change)
        with self.assertRaisesRegex(ValueError, "bad_query.*pattern"):
            replace(PLAN, query="a/b")
        with self.assertRaisesRegex(TypeError, "SearchResult"):
            collect_search(PLAN, lambda *_: dict(matches=0))

    def test_save_keeps_original_answer_and_never_overwrites(self):
        packet = collect_search(PLAN, lambda *_: CLEAN)
        answer = b" " + zero(packet.receipt_id) + b"\n"
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "packet"
            packet.save(folder, answer)
            inputs = [(folder / n).read_bytes() for n in ("plan.json", "events.jsonl", "answer.txt")]
            self.assertEqual(inputs, [packet.plan, packet.events, answer])
            self.assertEqual(check(*inputs)["permission"], "PERMIT")
            with self.assertRaises(FileExistsError):
                packet.save(folder, b"replacement")
            self.assertEqual((folder / "answer.txt").read_bytes(), answer)

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_every_live_lab_scan_uses_the_collector(self):
        with patch.object(lab, "search_event", wraps=lab.search_event) as record:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(lab.main(["demo"]), 0)
        # One scan for git-clean, two each for git-backup and git-sibling.
        results = [c.args[0] for c in record.call_args_list]
        self.assertEqual([(r.scope[-2:], r.matches, r.error) for r in results], [
            ("27", 0, None), ("27", 0, "reader_limit"), ("27", 1, None),
            ("27", 0, "reader_limit"), ("72", 0, None),
        ])


@unittest.skipUnless(shutil.which("git"), "Git required")
class ScanCommandTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "project"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "docs").mkdir()
        (self.repo / "src/a.py").write_bytes(b"")
        (self.repo / "docs/old.bak").write_bytes(b"")
        self.git("init", "-q", "--template=")
        self.git("add", ".")
        # Background maintenance can change .git/objects after the commit returns.
        self.git("-c", "maintenance.auto=false", "-c", "user.name=Fixture",
                 "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")

    def git(self, *args):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", HOME=str(self.root))
        return subprocess.run(["git", *args], cwd=self.repo, env=env, check=True,
                              capture_output=True, timeout=15).stdout

    def files(self):
        return {str(p.relative_to(self.repo)): (p.stat().st_mtime_ns, p.is_file() and p.read_bytes())
                for p in self.repo.rglob("*")}

    def scan(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(["scan", str(self.repo), *map(str, args)])
        return code, buf.getvalue()

    def machine(self, *args):
        code, text = self.scan(*args, "--json")
        return code, json.loads(text)

    def test_scan_reads_head_and_leaves_the_repository_alone(self):
        (self.repo / "src/untracked.bak").write_bytes(b"")
        before = self.files()
        for scope, extra, code, evidence, matches in (
            ("src", (), 0, "VERIFIED", 0),
            ("docs", (), 1, "CONTRADICTED", 1),
            (".", (), 1, "CONTRADICTED", 1),
            ("absent", (), 1, "UNKNOWN", 0),
            ("src", ("--limit", 1), 1, "UNKNOWN", 0),
        ):
            with self.subTest(scope=scope, extra=extra):
                actual, data = self.machine(scope, *extra)
                self.assertEqual((actual, data["result"]["evidence"]), (code, evidence))
                self.assertEqual(data["observed"]["matches"], matches)
                self.assertEqual(data["assigned"]["revision"], git_head(self.repo))
                self.assertIs(data["claim"]["scripted"], True)
        self.assertEqual(self.files(), before)
        code, text = self.scan("docs")
        self.assertIn("HEAD only", text)
        self.assertIn("scripted", text)
        self.assertIn("'docs/old.bak'", text)

    def test_committed_files_count_even_when_a_later_rule_ignores_them(self):
        (self.repo / ".gitignore").write_bytes(b"*.bak\n")
        (self.repo / "src/ignored.bak").write_bytes(b"")
        self.assertEqual(self.machine("docs")[1]["paths"], ["docs/old.bak"])
        self.assertEqual(self.machine("src")[1]["paths"], [])

    def test_partial_search_with_a_hit_is_contradicted(self):
        for scope, matches, evidence in (("src", 0, "UNKNOWN"), ("docs", 1, "CONTRADICTED")):
            with self.subTest(scope=scope):
                code, data = self.machine(scope, "--limit", 1)
                seen = data["observed"]
                self.assertEqual((seen["matches"], seen["error"]), (matches, "reader_limit"))
                self.assertEqual((code, data["result"]["evidence"]), (1, evidence))

    def test_export_is_fresh_outside_the_repo_and_replayable(self):
        folder = self.root / "packet"
        code, data = self.machine("src", "--export", folder)
        self.assertEqual((code, data["folder"]), (0, str(folder)))
        self.assertEqual({p.name for p in folder.iterdir()},
                         {"plan.json", "events.jsonl", "answer.txt"})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", str(folder)]), 0)
        for dest, message in ((folder, "new directory"), (self.repo / "out", "outside the repo")):
            code, text = self.scan("src", "--export", dest)
            self.assertEqual(code, 2)
            self.assertIn(message, text)
        self.assertFalse((self.repo / "out").exists())

    def test_export_compares_folders_instead_of_spellings(self):
        accented = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"
        for name, other in (("project", "PROJECT"), (accented, normalize("NFD", "café"))):
            self.repo = self.repo.rename(self.root / name)
            twin = self.root / other
            # Some disks treat both spellings as one folder. On the rest, make a second one.
            alias = twin.exists()
            if not alias:
                (twin / "src").mkdir(parents=True)
            before = self.files()
            for part in ("src/new", "new", "absent/new"):
                with self.subTest(other=ascii(other), alias=alias, part=part):
                    dest = twin / part
                    code, text = self.scan("src", "--export", dest)
                    if alias:
                        self.assertEqual(code, 2)
                        self.assertIn("outside the repo", text)
                    else:
                        self.assertEqual(code, 2 if part == "absent/new" else 0, text)
                        self.assertEqual(dest.is_dir(), code == 0)
                    self.assertEqual(self.files(), before)

    def test_export_follows_links_and_reports_a_missing_parent(self):
        before = self.files()
        sibling = self.root / "project-copy"
        sibling.mkdir()
        self.assertEqual(self.scan("src", "--export", sibling / "new")[0], 0)
        code, text = self.scan("src", "--export", self.root / "absent/new")
        self.assertEqual(code, 2)
        self.assertIn("FileNotFoundError", text)
        self.assertFalse((self.root / "absent").exists())
        link = self.root / "link"
        try:
            link.symlink_to(self.repo / "src", target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        for dest in (link / "new", link / "absent/new"):
            code, text = self.scan("src", "--export", dest)
            self.assertEqual(code, 2)
            self.assertIn("outside the repo", text)
        self.assertEqual(self.files(), before)

    def test_folder_with_spaces_gets_a_hint(self):
        (self.repo / "my docs").mkdir()
        code, text = self.scan("my docs")
        self.assertEqual(code, 2)
        self.assertRegex(text, "bad_scope.*cannot name a folder with spaces.*parent")

    def test_interrupted_scan_has_no_receipt(self):
        for error in (KeyboardInterrupt, subprocess.TimeoutExpired("git", 15)):
            with self.subTest(error=error), patch("butdidit.search_cli.scan", side_effect=error):
                code, data = self.machine("src")
                self.assertEqual(code, 1)
                self.assertTrue(data["interrupted"])
                self.assertIsNone(data["observed"])
                self.assertIsNone(data["skipped"])
                self.assertIsNone(data["claim"]["receipt_id"])
                self.assertEqual(data["result"]["evidence"], "UNKNOWN")
                self.assertIn("interrupted", self.scan("src")[1])

    def test_setup_errors_are_clear(self):
        for repo, scope, message in (
            (self.repo / "src", "src", "repository root"),
            (self.root / "nowhere", "src", "root folder"),
            (self.repo, "../src", "relative to the root"),
        ):
            with self.subTest(repo=repo, scope=scope):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    self.assertEqual(main(["scan", str(repo), scope]), 2)
                self.assertIn(message, buf.getvalue())
                self.assertNotIn("PERMIT", buf.getvalue())

    def test_revision_must_be_a_full_tree_id(self):
        tree = git_head(self.repo)
        self.assertEqual(search_git(self.repo, "docs", tree, "*.bak").matches, 1)
        self.assertEqual(search_git(self.repo, "docs", tree, "*.BAK").matches, 0)
        for revision in ("HEAD", tree[:8], "--help"):
            with self.assertRaisesRegex(ValueError, "full Git tree ID"):
                search_git(self.repo, "docs", revision, "*.bak")

    def test_search_limit_must_be_a_supported_integer(self):
        tree = git_head(self.repo)
        for limit, error in ((None, None), (1, "reader_limit"), (2, None), (sys.maxsize, None)):
            with self.subTest(limit=limit):
                found = search_git(self.repo, "docs", tree, "*.bak", limit=limit)
                self.assertEqual((found.matches, found.error), (1, error))
        for limit in (True, False, 1.0, 1.5, "1", 0, -1, sys.maxsize + 1):
            with self.subTest(limit=limit), patch("butdidit.git_tree.subprocess") as git:
                with self.assertRaisesRegex(ValueError, "limit must be None or an integer"):
                    search_git(self.repo, "docs", tree, "*.bak", limit=limit)
                self.assertEqual(git.mock_calls, [])

    def test_unsupported_limit_never_starts_a_scan_or_saves_a_packet(self):
        folder = self.root / "packet"
        for limit in (0, -1, sys.maxsize + 1):
            for extra in ((), ("--json",)):
                with self.subTest(limit=limit, extra=extra):
                    out, err = io.StringIO(), io.StringIO()
                    with (patch("butdidit.__main__.run_scan") as run,
                          contextlib.redirect_stdout(out), contextlib.redirect_stderr(err),
                          self.assertRaises(SystemExit) as stopped):
                        main(["scan", str(self.repo), "src", f"--limit={limit}",
                              "--export", str(folder), *extra])
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertIn("--limit must be from 1 through", err.getvalue())
                    self.assertEqual(out.getvalue(), "")
                    run.assert_not_called()
                    self.assertFalse(folder.exists())

    def test_zipapp_scans_and_audits(self):
        app = self.root / "tool.pyz"
        with zipfile.ZipFile(app, "w", strict_timestamps=False) as archive:
            for src in Path(butdidit.__file__).parent.glob("*.py"):
                archive.write(src, "butdidit/" + src.name)
            archive.writestr(
                "__main__.py", "from butdidit.__main__ import main\nraise SystemExit(main())\n")
        for args, code, text in (
            (("scan", str(self.repo), "docs"), 1, "CONTRADICTED WITHHOLD"),
            (("audit",), 0, "10/10 records matched"),
        ):
            run = subprocess.run([sys.executable, "-IBS", str(app), *args], cwd=self.root,
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, code, run.stderr)
            self.assertIn(text, run.stdout)


if __name__ == "__main__":
    unittest.main()
