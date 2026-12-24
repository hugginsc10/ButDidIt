"""Exercise Git itself. A path filter can print nothing for two very different reasons."""

import contextlib
import io
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from butdidit import SearchCollector, check
from butdidit.__main__ import main
from examples.git_scan import collect
from two_zeros import scan


ROOT = Path(__file__).resolve().parents[1]
FILE, LINK, SUBMODULE = "100644", "120000", "160000"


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
        # linked/shortcut is listed before src, so the hit there needs the scan to go on.
        self.assertIn(b"CONTRADICTED WITHHOLD unsupported_entry", result.stdout)
        clean = self.launch(".", "--query", "*.tmp")
        self.assertEqual(clean.returncode, 1)
        self.assertIn(b"UNKNOWN WITHHOLD unsupported_entry", clean.stdout)

    def commit(self, *entries):
        """Commit src from index modes alone, so no link or submodule exists on disk."""
        blob = self.git("hash-object", "-w", "--stdin", data=b"sample").decode()
        absent = "1" * len(blob)  # The submodule's commit is not in this repository.
        self.git("read-tree", "--empty")
        for mode, name in entries:
            oid = absent if mode == SUBMODULE else blob
            self.git("update-index", "--add", "--cacheinfo", f"{mode},{oid},src/{name}")
        tree = self.git("write-tree").decode()
        self.git("update-ref", "HEAD", self.git("commit-tree", tree, "-m", "mixed").decode())
        return tree

    def verdict(self, limit=None, query="*.bak"):
        plan, events, receipt = collect(self.repo, "src", query, limit)
        answer = json.dumps(dict(
            subject="repository", receipt_id=receipt, decision="approve", count=0,
        )).encode()
        result = check(plan, events, answer)
        return result["evidence"], result["permission"]

    def test_skipped_entries_keep_matches_on_both_sides(self):
        for entries, hits, seen in (
            # Skipped names match the pattern too, and must never count as hits.
            (((LINK, "a.bak"), (SUBMODULE, "b.bak"), (FILE, "c.bak"), (FILE, "d.txt")), "c", 2),
            (((FILE, "a.bak"), (LINK, "b.bak"), (SUBMODULE, "c.bak"), (FILE, "d.bak")), "ad", 2),
            (((FILE, "a.bak"), (SUBMODULE, "b.bak"), (LINK, "c.bak"), (FILE, "d.bak")), "ad", 2),
            (((FILE, "a.bak"), (LINK, "b.bak"), (SUBMODULE, "c.bak")), "a", 1),
        ):
            with self.subTest(entries=entries):
                tree = self.commit(*entries)
                before = sorted(p.name for p in self.repo.iterdir())
                skipped = {}
                event, read, found = scan(
                    self.repo, self.env, tree, "src", "*.bak", skipped=skipped)
                self.assertEqual((read, found), (seen, [f"src/{n}.bak" for n in hits]))
                self.assertEqual((event["matches"], event["complete"], event["error"]),
                                 (len(hits), False, "unsupported_entry"))
                self.assertEqual(skipped, dict(symlinks=1, submodules=1))
                self.assertEqual(self.verdict(), ("CONTRADICTED", "WITHHOLD"))
                self.assertEqual(sorted(p.name for p in self.repo.iterdir()), before)

    def test_skipped_entries_never_permit_a_zero(self):
        for modes in ((LINK,), (SUBMODULE,), (LINK, SUBMODULE)):
            for names in ("ab", "yz"):
                with self.subTest(modes=modes, names=names):
                    self.commit((FILE, "m.txt"), *(
                        (mode, name + ".bak") for mode, name in zip(modes, names)))
                    self.assertEqual(self.verdict(), ("UNKNOWN", "WITHHOLD"))
        self.commit((FILE, "m.txt"))
        self.assertEqual(self.verdict(), ("VERIFIED", "PERMIT"))

    def test_limit_counts_skipped_entries(self):
        tree = self.commit((LINK, "a"), (SUBMODULE, "b"), (FILE, "c.bak"), (FILE, "d.txt"))
        for limit, read, hits, kinds, error in (
            (1, 0, 0, dict(symlinks=1), "reader_limit"),
            (2, 0, 0, dict(symlinks=1, submodules=1), "reader_limit"),
            (3, 1, 1, dict(symlinks=1, submodules=1), "reader_limit"),
            (4, 2, 1, dict(symlinks=1, submodules=1), "reader_limit"),
            (5, 2, 1, dict(symlinks=1, submodules=1), "unsupported_entry"),
        ):
            with self.subTest(limit=limit):
                skipped = {}
                event, seen, _ = scan(self.repo, self.env, tree, "src", "*.bak", limit, skipped)
                self.assertEqual((seen, event["matches"], skipped, event["error"]),
                                 (read, hits, kinds, error))
                self.assertFalse(event["complete"])
                self.assertEqual(self.verdict(limit),
                                 ("CONTRADICTED" if hits else "UNKNOWN", "WITHHOLD"))
                self.assertEqual(self.verdict(limit, "*.tmp"), ("UNKNOWN", "WITHHOLD"))

    def test_failed_listing_after_a_skip_stays_failed(self):
        real = subprocess.Popen
        link = b"120000 blob " + b"1" * 40 + b"\ta\0"
        late = b"100644 blob " + b"1" * 40 + b"\tb.bak\0"
        for listing, code, matches in (
            (link + late, 1, 1), (link + late[:-1], 0, 0), (link, 128, 0),
            (link + b"broken\0", 0, 0),
        ):
            def broken(command, *args, **kwargs):
                if command[:2] == ["git", "ls-tree"]:
                    command = [sys.executable, "-c", "import sys\n"
                               f"sys.stdout.buffer.write({listing!r})\nsys.stdout.flush()\n"
                               f"sys.exit({code})"]
                return real(command, *args, **kwargs)

            with self.subTest(listing=listing), patch("subprocess.Popen", broken):
                event, _, _ = scan(self.repo, self.env, self.revision, "src", "*.bak")
                self.assertEqual((event["error"], event["complete"], event["matches"]),
                                 ("listing_failed", False, matches))

    def test_command_counts_skips_and_exports_a_replayable_packet(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(a) for a in args])
            return code, out.getvalue()

        self.commit((FILE, "a.bak"), (LINK, "b"), (SUBMODULE, "c"), (SUBMODULE, "d"),
                    (FILE, "e.bak"), (FILE, "f.txt"))
        with TemporaryDirectory() as tmp:
            for query, matches, evidence in (("*.bak", 2, "CONTRADICTED"), ("*.tmp", 0, "UNKNOWN")):
                with self.subTest(query=query):
                    scan_args = ("scan", self.repo, "src", "--query", query)
                    code, text = run(*scan_args)
                    self.assertEqual(code, 1)
                    self.assertIn(
                        f"{matches} found in 3 files read, incomplete, unsupported_entry", text)
                    self.assertIn("Skipped   symlinks 1, submodules 2 (never followed", text)
                    self.assertNotIn("stopped early", text)
                    self.assertIn(f"{evidence} WITHHOLD", text)

                    folder = Path(tmp) / evidence
                    code, text = run(*scan_args, "--json", "--export", folder)
                    data = json.loads(text)
                    self.assertEqual((code, data["files_read"], data["skipped"]),
                                     (1, 3, dict(symlinks=1, submodules=2, other=0)))
                    self.assertEqual(len(data["paths"]), matches)
                    # Counts are display only. The saved receipt keeps the existing format.
                    self.assertNotIn(b"skipped", (folder / "events.jsonl").read_bytes())
                    code, text = run("check", folder, "--json")
                    replayed = json.loads(text)
                    self.assertEqual((code, replayed["evidence"], replayed["permission"]),
                                     (1, evidence, "WITHHOLD"))
            code, text = run("scan", self.repo, "src", "--limit", "2")
            self.assertIn("1 found in 1 files read, stopped early, reader_limit", text)
            self.assertIn("Skipped   symlinks 1 (never followed", text)

    def test_interrupt_after_the_scan_leaves_nothing_behind(self):
        def run(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(a) for a in args])
            return code, out.getvalue()

        real = SearchCollector.record
        errors = (KeyboardInterrupt, subprocess.TimeoutExpired("git", 15))
        # The first folder is a clean zero that would otherwise permit. The second holds a match.
        for scope, error, appended in product(("empty", "src"), errors, (False, True)):
            ids = []

            def late(collector, seen):
                ids.append(real(collector, seen))
                raise error

            stop = (patch.object(SearchCollector, "record", late) if appended
                    else patch("butdidit.search_cli.observed", side_effect=error))
            with self.subTest(scope=scope, error=error, appended=appended), \
                    TemporaryDirectory() as tmp:
                folder = Path(tmp) / "packet"
                with stop:
                    code, text = run("scan", self.repo, scope)
                    machine_code, machine = run(
                        "scan", self.repo, scope, "--json", "--export", folder)
                self.assertEqual((code, machine_code, len(ids)), (1, 1, 2 * appended))
                self.assertIn("Search    interrupted", text)
                self.assertIn("UNKNOWN WITHHOLD", text)
                self.assertNotIn("Observed", text)

                data = json.loads(machine)
                self.assertIs(data["interrupted"], True)
                self.assertEqual([data[k] for k in ("observed", "files_read", "skipped", "paths")],
                                 [None, None, None, []])
                self.assertIsNone(data["claim"]["receipt_id"])
                self.assertEqual((data["result"]["evidence"], data["result"]["permission"]),
                                 ("UNKNOWN", "WITHHOLD"))

                saved = [(folder / name).read_bytes()
                         for name in ("plan.json", "events.jsonl", "answer.txt")]
                # Only the closing seal remains, even if a receipt was already appended.
                self.assertEqual(json.loads(saved[1])["end"], 0)
                self.assertIsNone(json.loads(saved[2])["receipt_id"])
                for leak in ("PERMIT", "break.bak", *ids):
                    self.assertNotIn(leak, text + machine + b"".join(saved).decode())
                code, replayed = run("check", folder, "--json")
                self.assertEqual((code, json.loads(replayed)), (1, data["result"]))

    def test_reject_ambiguous_paths_before_dispatch(self):
        for invalid in ("", "..", "./src", "src/.", "../a", "src/../empty", ".github/..",
                        "a//b", "/src", "empty/", "src\\file", ".a/./b", ".a/..b", "..hidden"):
            with self.subTest(scope=invalid), patch("examples.git_scan.scan") as called:
                with self.assertRaisesRegex(ValueError, "bad_scope"):
                    collect(self.repo, invalid)
                called.assert_not_called()
