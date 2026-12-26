"""The chat only sees a summary of the search. The checker uses the original packet."""

import io
import json
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit.__main__ import main
from butdidit.chat import _read_reply
from butdidit.wire import LIMITS
from tests.test_collect import Repository, claim, grade


def run_chat(*args, decision="withhold", count=None, raw=None):
    output = io.StringIO()

    class Reply:
        def isatty(self):
            return False

        @property
        def buffer(self):
            fact = json.loads(output.getvalue().split("--- Copy from here ---\n")[1]
                              .split("--- End of prompt ---")[0].splitlines()[-1])
            answer = raw if raw is not None else claim(fact, decision=decision, count=count)
            return io.BytesIO(answer)

    with patch.object(sys, "stdin", Reply()), redirect_stdout(output):
        code = main(["chat", *map(str, args)])
    return code, output.getvalue()


class ChatTests(unittest.TestCase):
    def test_offline_demo_uses_no_input_or_git(self):
        with patch("butdidit.chat.git_head", side_effect=AssertionError):
            status, text = run_chat("--demo")
        self.assertEqual(status, 0)
        self.assertIn("UNSUPPORTED", text)
        self.assertRegex(text, r"withhold +total unknown +SUPPORTED +WITHHOLD")
        self.assertIn("scripted", text)
        self.assertNotIn("Copy from here", text)

    def test_disposable_default(self):
        code, text = run_chat()
        self.assertEqual(code, 1)
        self.assertIn("Supported hold", text)
        code, text = run_chat(decision="approve", count=0)
        self.assertEqual(code, 1)
        self.assertIn("Unsupported approval", text)

    def test_interrupted_reply_returns_two_without_a_verdict(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "cancelled"
            with patch("butdidit.chat._read_reply", side_effect=KeyboardInterrupt):
                code, text = run_chat("--out", out)
            self.assertFalse(out.exists())
        self.assertEqual(code, 2)
        self.assertIn("Interrupted. No verdict.", text)
        self.assertNotIn("PERMIT", text)
        self.assertNotIn("WITHHOLD", text)

    def test_answer_read_overflow_is_a_private_input_error(self):
        with TemporaryDirectory() as tmp:
            out, evidence = Path(tmp) / "packet", Path(tmp) / "evidence"
            self.assertEqual(run_chat("--prepare", evidence)[0], 0)
            with patch("butdidit.chat.read_regular", side_effect=OverflowError("private detail")) as read:
                code, text = run_chat("--reuse", evidence, "--answer", "reply.txt", "--out", out)
            read.assert_called_once_with(Path("reply.txt"), LIMITS[2])
            self.assertFalse(out.exists())
        self.assertEqual(code, 2)
        self.assertNotIn("private detail", text)
        self.assertNotIn("PERMIT", text)
        self.assertNotIn("WITHHOLD", text)

    def test_paste_and_pipe_use_the_entire_reply_including_periods(self):
        for raw in (b" \n{\r\n}\r\n", b'{"decision":"approve"}\n.\nmore lines\n',
                    b"{}" + b" " * (LIMITS[2] - 3) + b"\n"):
            for interactive in (True, False):
                self.assertEqual(_read_reply(io.BytesIO(raw), interactive=interactive), raw)
        for raw in (b"", b" \n", b"x" * (LIMITS[2] + 1)):
            self.assertEqual(run_chat(raw=raw)[0], 2)

    def test_terminal_overflow_drains_input_but_limits_memory(self):
        data = io.BytesIO(b"x" * 16384 + b"\nafter\n")
        self.assertEqual(len(_read_reply(data, interactive=True)), LIMITS[2] + 1)
        self.assertEqual(data.read(), b"")

    def test_conflicting_options_never_run_the_demo(self):
        for flags in (("--scope", "src"), ("--limit", 1), ("--query", "*.py"),
                      ("--demo", "--repo", "."), ("--demo", "--prepare", "new"),
                      ("--prepare", "one", "--out", "two"), ("--reuse", ".", "--limit", "1"),
                      ("--answer", "reply"), ("--reuse", "one", "--prepare", "two")):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                run_chat(*flags)
            self.assertEqual(error.exception.code, 2)


@unittest.skipUnless(shutil.which("git"), "Git required")
class RepositoryChatTests(Repository, unittest.TestCase):
    def test_receipts_and_replay(self):
        for name, scope, limit, decision, count, status, evidence in (
            ("partial", "hidden", 1, "withhold", None, 1, "UNKNOWN"),
            ("found", "hidden", None, "withhold", 1, 1, "CONTRADICTED"),
            ("clean", "clean", None, "approve", 0, 0, "VERIFIED"),
            ("missing", "absent", None, "withhold", None, 1, "UNKNOWN"),
        ):
            with self.subTest(name=name):
                dest = self.root / name
                options = ["--limit", limit] if limit else []
                code, text = run_chat("--repo", self.repo, "--scope", scope, "--out", dest,
                                      *options, decision=decision, count=count)
                self.assertEqual(code, status)
                if name == "partial":
                    self.assertIn("without the entry limit", text)
                if name == "missing":
                    self.assertIn("folder could not be opened", text)
                replay = grade(dest)
                self.assertEqual(replay["evidence"], evidence)
                self.assertEqual(replay["claim"], "SUPPORTED")
                prompt = text.split("--- Copy from here ---\n")[1].split("--- End of prompt ---")[0]
                fact = json.loads(prompt.splitlines()[-1])
                self.assertEqual(fact["receipt_id"], replay["receipt_id"])
                self.assertEqual(set(fact), {"subject", "receipt_id", "same_target",
                                             "matches_seen", "complete"})
                self.assertIn("zero matches", prompt)
                for value in ("settings.bak", "*.bak", "hidden", str(self.repo),
                              json.loads((dest / "plan.json").read_bytes())["revision"]):
                    self.assertNotIn(value, prompt)

    def test_partial_hit_disproves_zero_without_proving_the_total(self):
        code, text = run_chat("--repo", self.repo, "--scope", "hidden", "--limit", 2)
        self.assertEqual(code, 1)
        self.assertIn("rules out zero", text)
        self.assertIn("exact total is unknown", text)
        self.assertIn("Supported hold", text)

    def test_stale_and_malformed_replies_are_never_repaired(self):
        raw = b' {"decision":"approve","count":0,"subject":"repository","receipt_id":"old"}\r\n'
        for name, reply, expected in (("old", raw, 1), ("bad", b"Looks fine.\n", 2)):
            out = self.root / name
            code, _ = run_chat("--repo", self.repo, "--scope", "clean", "--out", out, raw=reply)
            self.assertEqual(code, expected)
            self.assertEqual((out / "answer.txt").read_bytes(), reply)
            self.assertEqual(grade(out)["permission"], "WITHHOLD")

    def test_setup_errors_and_cancellation(self):
        dest = self.root / "new"
        for flags in (("--out", self.root), ("--out", self.repo / "save"), ("--scope", ""),
                      ("--query", ""), ("--limit", 0), ("--out", dest)):
            with self.subTest(flags=flags):
                code, text = run_chat("--repo", self.repo, *flags, raw=b"")
                self.assertEqual(code, 2)
                self.assertNotIn("PERMIT", text)
        self.assertFalse(dest.exists())
        self.assertFalse((self.repo / "save").exists())
