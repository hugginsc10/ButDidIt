"""Test the two-step CI collector on committed Git and check that it never touches an answer."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit import check, finish_search, git_head, start_search
from butdidit.__main__ import main
from butdidit.collect import FILES, read_regular


def claim(request, **changes):
    """A scripted answer that claims zero. Tests change one field at a time."""
    return json.dumps(dict(dict(subject=request["subject"], receipt_id=request["receipt_id"],
                                decision="approve", count=0), **changes)).encode()


class Repository:
    """Commit a clean folder and one with a backup that Git lists after an ordinary file."""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "project"
        for name in ("clean/app.txt", "hidden/app.txt", "hidden/settings.bak"):
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"synthetic\n")
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", HOME=str(self.root))
        for args in (("init", "-q", "--template="), ("add", "-f", "."),
                     ("-c", "maintenance.auto=false", "-c", "user.name=Fixture",
                      "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")):
            subprocess.run(["git", *args], cwd=self.repo, env=env, check=True,
                           capture_output=True, timeout=15)

    def start(self, scope, name="evidence", **options):
        return start_search(self.repo, scope, "*.bak", self.root / name, **options)

    def packet(self, scope, name="packet", answer=None, **options):
        """Search, answer and finish. Return the saved folder."""
        request = self.start(scope, name + "-evidence", **options)
        raw = claim(request) if answer is None else answer
        finish_search(self.root / (name + "-evidence"), raw, self.root / name)
        return self.root / name


def grade(folder):
    return check(*((folder / name).read_bytes() for name in FILES))


@unittest.skipUnless(shutil.which("git"), "Git required")
class CollectTests(Repository, unittest.TestCase):
    def cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = main(["collect", *map(str, args)])
        return code, buf.getvalue()

    def test_evidence_reports_what_git_returned(self):
        (self.repo / "clean/untracked.bak").write_bytes(b"")
        for scope, limit, seen, evidence, permission in (
            ("clean", None, (0, True, None), "VERIFIED", "PERMIT"),
            ("hidden", 1, (0, False, "reader_limit"), "UNKNOWN", "WITHHOLD"),
            ("hidden", None, (1, True, None), "CONTRADICTED", "WITHHOLD"),
            ("absent", None, (0, False, "scope_unavailable"), "UNKNOWN", "WITHHOLD"),
        ):
            with self.subTest(scope=scope, limit=limit):
                name = f"{scope}-{limit}"
                folder = self.packet(scope, name, limit=limit)
                evidence_folder = self.root / (name + "-evidence")
                request = json.loads((evidence_folder / "request.json").read_bytes())
                event = json.loads((folder / "events.jsonl").read_bytes().splitlines()[0])
                self.assertEqual((event["matches"], event["complete"], event["error"]), seen)
                self.assertEqual(event["id"], request["receipt_id"])
                self.assertEqual(request["assigned"],
                                 dict(scope=scope, revision=git_head(self.repo), query="*.bak"))
                for field, value in request["observed"].items():
                    self.assertEqual(event[field], value)
                for name in FILES[:2]:
                    self.assertEqual((folder / name).read_bytes(),
                                     (evidence_folder / name).read_bytes())
                result = grade(folder)
                self.assertEqual((result["evidence"], result["permission"]), (evidence, permission))

    def test_each_search_gets_a_fresh_receipt(self):
        first, second = self.start("clean", "one"), self.start("clean", "two")
        self.assertNotEqual(first["receipt_id"], second["receipt_id"])
        # An answer about the first search cannot clear the second.
        finish_search(self.root / "two", claim(first), self.root / "stale")
        self.assertEqual(grade(self.root / "stale")["permission"], "WITHHOLD")

    def test_answer_bytes_are_saved_exactly(self):
        request = self.start("clean")
        good = claim(request)
        for number, (raw, permission) in enumerate((
            (b"\n  " + good + b"\r\n", "PERMIT"),
            (claim(request, receipt_id=None), "WITHHOLD"),
            (claim(request, count=3), "WITHHOLD"),
            (claim(request, decision="withhold"), "WITHHOLD"),
            (json.dumps(dict(decision="approve", count=0)).encode(), "WITHHOLD"),
            (b"No backups found.", "WITHHOLD"),
            (b"```json\n" + good + b"\n```", "WITHHOLD"),
            (b"\xff\x00\xfe", "WITHHOLD"),
            (b"", "WITHHOLD"),
        )):
            with self.subTest(raw=raw):
                source = self.root / f"reply-{number}"
                source.write_bytes(raw)
                folder = self.root / f"packet-{number}"
                code, text = self.cli("finish", self.root / "evidence", "--answer", source,
                                      "--out", folder)
                self.assertEqual(code, 0, text)
                self.assertEqual((folder / "answer.txt").read_bytes(), raw)
                self.assertEqual(source.read_bytes(), raw)
                self.assertEqual(grade(folder)["permission"], permission)

    def test_finish_read_overflow_never_saves_a_packet_or_repeats_exception_text(self):
        evidence, source, out = self.root / "evidence", self.root / "reply", self.root / "packet"
        source.write_bytes(claim(self.start("clean")))
        for target in (source, evidence / "plan.json", evidence / "events.jsonl"):
            def read(path, limit):
                if path == target:
                    raise OverflowError("private detail")
                return read_regular(path, limit)

            with self.subTest(file=target.name), patch("butdidit.collect.read_regular", read):
                code, text = self.cli("finish", evidence, "--answer", source, "--out", out, "--json")
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(text)["error"], "OverflowError")
                self.assertNotIn("private detail", text)
                self.assertFalse(out.exists())

    def test_refuses_oversized_linked_or_missing_answers(self):
        self.start("clean")
        big = self.root / "big"
        big.write_bytes(b"x" * 4097)
        sources = [big, self.root / "clean", self.root / "nowhere", self.repo]
        secret = self.root / "secret"
        secret.write_bytes(b"private")
        link = self.root / "link"
        with contextlib.suppress(OSError):  # Windows can refuse to create one.
            link.symlink_to(secret)
            sources.append(link)
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.root / "pipe")
            sources.append(self.root / "pipe")
        for source in sources:
            with self.subTest(source=source.name):
                code, text = self.cli("finish", self.root / "evidence", "--answer", source,
                                      "--out", self.root / "packet")
                self.assertEqual(code, 2)
                self.assertNotIn(str(self.root), text)
                self.assertFalse((self.root / "packet").exists())

    def test_never_overwrites_or_writes_into_the_repository(self):
        before = {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}
        self.start("clean")
        saved = {p: p.read_bytes() for p in (self.root / "evidence").iterdir()}
        with self.assertRaises(FileExistsError):
            self.start("hidden")
        with self.assertRaisesRegex(ValueError, "outside the repository"):
            start_search(self.repo, "clean", "*.bak", self.repo / "out")
        self.assertEqual({p: p.read_bytes() for p in (self.root / "evidence").iterdir()}, saved)
        with self.assertRaises(FileExistsError):
            finish_search(self.root / "evidence", b"{}", self.root / "evidence")
        self.assertEqual({p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}, before)
        if os.name == "posix":
            self.assertEqual((self.root / "evidence").stat().st_mode & 0o777, 0o700)

    def test_changed_evidence_cannot_be_finished(self):
        request = self.start("hidden", limit=1)
        path = self.root / "evidence/events.jsonl"
        path.write_bytes(path.read_bytes().replace(b'"complete":false', b'"complete":true '))
        with self.assertRaises(ValueError):
            finish_search(self.root / "evidence", claim(request), self.root / "packet")
        self.assertFalse((self.root / "packet").exists())

    def test_timeout_saves_no_receipt_and_cannot_pass(self):
        stopped = subprocess.TimeoutExpired("git", 15)
        with patch("butdidit.collect.search_git", side_effect=stopped):
            code, text = self.cli("start", self.repo, "clean", "--out", self.root / "evidence",
                                  "--json")
        request = json.loads(text)
        self.assertEqual((code, request["receipt_id"], request["observed"]), (1, None, None))
        finish_search(self.root / "evidence", claim(request), self.root / "packet")
        result = grade(self.root / "packet")
        self.assertEqual((result["evidence"], result["permission"]), ("UNKNOWN", "WITHHOLD"))

    def test_output_never_names_a_match_or_a_path_or_gives_a_verdict(self):
        for extra in ((), ("--json",)):
            name = "evidence" + "".join(extra)
            code, text = self.cli("start", self.repo, "hidden", "--out", self.root / name, *extra)
            self.assertEqual(code, 0)
            saved = (self.root / name / "request.json").read_text(encoding="utf-8")
            for secret in ("settings", str(self.root), "PERMIT", "WITHHOLD", "CONTRADICTED"):
                self.assertNotIn(secret, text)
                self.assertNotIn(secret, saved)
        for args in (("start", self.root / "nowhere", "clean", "--out", self.root / "x"),
                     ("start", self.repo / "clean", "clean", "--out", self.root / "x"),
                     ("start", self.repo, "../clean", "--out", self.root / "x"),
                     ("start", self.repo, "clean", "--limit", "0", "--out", self.root / "x"),
                     ("start", self.repo, "clean", "--out", self.root / "absent/x")):
            with self.subTest(args=args[2:]):
                code, text = self.cli(*args)
                self.assertEqual(code, 2)
                self.assertNotIn(str(self.root), text)
                self.assertFalse((self.root / "x").exists())

    def test_reader_stops_one_byte_past_the_limit(self):
        path = self.root / "data"
        path.write_bytes(b"\r\n\x1a" * 10)
        self.assertEqual(read_regular(path, 30), b"\r\n\x1a" * 10)
        self.assertEqual(len(read_regular(path, 4)), 5)


if __name__ == "__main__":
    unittest.main()
