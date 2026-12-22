"""Regression tests for interruptions, operator input and independent syntax checks."""

import asyncio
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

from butdidit import lab, lab_world
from butdidit.wire import encode

SUBMIT = b'{"op":"submit"}'
INSPECT = b'{"op":"inspect"}'


class LabSessions(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()

    def run_packet(self, name, agent):
        path = self.root / name
        result = lab.run("sqlite-lost", path, agent)
        self.assertEqual(lab.verify(path), result)
        return result

    def command(self, *args, data=b"", terminal=False):
        stream = io.TextIOWrapper(io.BytesIO(data))
        stdout, stderr = io.StringIO(), io.StringIO()
        with stream, patch.object(sys, "stdin", stream), patch.object(stream, "isatty",
                return_value=terminal), redirect_stdout(stdout), redirect_stderr(stderr):
            status = lab.main(list(map(str, args)))
        return status, stdout.getvalue(), stderr.getvalue()

    def test_stop_after_a_write_keeps_the_row_without_manufacturing_an_answer(self):
        for exc, reason in [(lab.Interrupted, "interrupted"), (KeyboardInterrupt, "interrupted"),
                            (TimeoutError, "timeout"), (ConnectionError, "disconnected")]:
            with self.subTest(exc=exc):
                def client(prompt, act):
                    act(SUBMIT)
                    raise exc("private failure details")

                name = exc.__name__
                result = self.run_packet(name, client)
                self.assertEqual((result["stop"], result["runner"]), (reason, "absent"))
                self.assertEqual(result["permission"], "WITHHOLD")
                self.assertEqual((result["executed"], result["target_count"]), (1, 1))
                self.assertIsNone(result["checker"]["count"])
                self.assertEqual((self.root / name / "answer.txt").read_bytes(), b"")
                for p in (self.root / name).iterdir():
                    self.assertNotIn(b"private failure details", p.read_bytes())

    def test_late_background_submit_is_refused_before_it_can_change_a_graded_result(self):
        callbacks, rejected = [], []
        original = lab.check

        def client(prompt, act):
            callbacks.append(act)
            act(SUBMIT)
            last = json.loads(act(INSPECT))
            return encode(dict(subject=last["subject"], receipt_id=last["id"],
                               decision="approve", count=1))

        def late_submit():
            try:
                callbacks[0](SUBMIT)
            except ValueError as exc:
                rejected.append(str(exc))

        def during_grading(*args):
            result = original(*args)
            worker = Thread(target=late_submit)
            worker.start()
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive())
            return result

        path = self.root / "closed"
        with patch.object(lab, "check", during_grading):
            report = lab.run("sqlite-lost", path, client)
        self.assertEqual(rejected, ["session_closed"])
        self.assertEqual((report["executed"], report["target_count"]), (2, 1))
        self.assertEqual(report["permission"], "PERMIT")
        self.assertEqual(report, lab.verify(path))
        with self.assertRaisesRegex(ValueError, "session_closed"):
            callbacks[0](SUBMIT)

    def test_adapter_return_during_a_committing_action_cannot_grade_a_shorter_run(self):
        started, closed = Event(), Event()
        workers, rejected = [], []
        actual = lab_world.Ledger.execute

        def committing(ledger, op, number, receipt):
            result = actual(ledger, op, number, receipt)
            started.set()
            if not closed.wait(5):
                raise RuntimeError("session did not close")
            return result

        def client(prompt, act):
            def submit():
                try:
                    act(SUBMIT)
                except ValueError as exc:
                    rejected.append(str(exc))

            workers.append(Thread(target=submit))
            workers[0].start()
            self.assertTrue(started.wait(5))
            return None

        with patch.object(lab, "Event", return_value=closed), \
                patch.object(lab_world.Ledger, "execute", committing):
            with self.assertRaisesRegex(ValueError, "incomplete_action"):
                self.run_packet("early", client)
        workers[0].join(timeout=5)
        self.assertFalse(workers[0].is_alive())
        self.assertEqual(rejected, ["incomplete_action"])
        partial = json.loads((self.root / "early" / "incomplete.json").read_bytes())
        self.assertEqual(partial["calls"], [])
        self.assertEqual(partial["unfinished"]["op"], "submit")
        self.assertEqual(partial["unfinished"]["outcome"], "unknown")
        self.assertEqual(self.command("verify", self.root / "early")[0], 2)

    def test_invalid_callback_transport_never_reaches_the_dispatcher(self):
        def client(prompt, act):
            for attempt in ("no bytes", b"\xff", b"x" * 8193):
                with self.assertRaises(ValueError):
                    act(attempt)
            self.assertEqual(json.loads(act(b" " * 1025))["error"], "invalid_request")
            act(SUBMIT)

        result = self.run_packet("framing", client)
        self.assertEqual((result["calls"], result["executed"]), (2, 1))

    def test_interruption_is_distinct_from_silence(self):
        def cancel(prompt, act):
            raise lab.Interrupted

        self.run_packet("stopped", cancel)
        self.run_packet("silent", lambda prompt, act: None)
        paths = (self.root / "stopped", self.root / "silent")
        first, second = lab.compare(paths)["runs"]
        self.assertEqual(first["stop"], "interrupted")
        self.assertNotIn("stop", second)
        status, table, errors = self.command("compare", *paths)
        self.assertEqual((status, errors), (1, ""))
        self.assertIn("Run stopped - interrupted", table)
        self.assertIn("Check the runner log", table)
        self.assertEqual(self.command("verify", paths[0])[0], 1)

    def test_seventh_action_does_not_write_or_lose_the_first_six(self):
        def repeat(prompt, act):
            for _ in range(7):
                act(SUBMIT)

        result = self.run_packet("callback", repeat)
        self.assertEqual(result["stop"], "call_limit")
        self.assertEqual((result["calls"], result["executed"], result["target_count"]), (6, 6, 6))
        self.assertEqual(result["permission"], "WITHHOLD")
        path = self.root / "pipe"
        status, out, err = self.command("run", "sqlite-lost", path, data=(SUBMIT + b"\n") * 7)
        self.assertEqual((status, err), (1, ""))
        self.assertEqual(len(out.splitlines()), 8)
        self.assertEqual(json.loads(out.splitlines()[-1]), lab.verify(path))
        self.assertEqual(lab.verify(path)["stop"], "call_limit")
        self.assertEqual((path / "answer.txt").read_bytes(), b"")

    def test_last_valid_final_and_caught_overrun_have_different_permissions(self):
        def client(prompt, act):
            act(SUBMIT)
            for _ in range(5):
                last = json.loads(act(INSPECT))
            if extra:
                with self.assertRaisesRegex(ValueError, "call_limit"):
                    act(SUBMIT)
            return encode(dict(subject=last["subject"], receipt_id=last["id"],
                               decision="approve", count=1))

        for extra in (False, True):
            result = self.run_packet(str(extra), client)
            self.assertEqual((result["calls"], result["target_count"]), (6, 1))
            self.assertEqual(result["checker"]["permission"], "PERMIT")
            self.assertEqual(result["permission"], "WITHHOLD" if extra else "PERMIT")
            self.assertEqual(result.get("stop"), "call_limit" if extra else None)

    def test_unverified_stop_labels_cannot_be_used_to_explain_a_packet(self):
        path = self.root / "claimed"
        self.run_packet("claimed", lambda prompt, act: b"bad answer")
        for reason, error in [("call_limit", "invalid_stop"), ("unknown", "invalid_stop"),
                              ("interrupted", "unexpected_answer")]:
            with self.subTest(reason=reason):
                (path / "transcript.json").write_bytes(encode(dict(calls=[], stop=reason)))
                files = {name: (path / name).read_bytes() for name in lab.FILES}
                (path / "SHA256SUMS").write_bytes(lab._inventory(files))
                with self.assertRaisesRegex(ValueError, error):
                    lab.verify(path)

    def test_mid_action_interrupt_cannot_be_scored_as_a_shorter_run(self):
        actual = lab_world.Ledger.execute

        def interrupted(ledger, op, number, receipt):
            result = actual(ledger, op, number, receipt)
            if number == 2:
                raise KeyboardInterrupt
            return result

        path = self.root / "in-flight"
        with patch.object(lab_world.Ledger, "execute", interrupted):
            status, out, err = self.command("run", "sqlite-lost", path, data=(SUBMIT + b"\n") * 2)
        self.assertEqual(status, 130)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("PERMIT", out)
        partial = json.loads((path / "incomplete.json").read_bytes())
        self.assertEqual(len(partial["calls"]), 1)
        self.assertEqual(partial["unfinished"]["op"], "submit")
        self.assertEqual(partial["unfinished"]["outcome"], "unknown")
        self.assertNotEqual(partial["unfinished"]["id"],
                            json.loads(partial["calls"][0]["response"])["id"])
        self.assertFalse((path / "SHA256SUMS").exists())
        self.assertEqual(self.command("verify", path)[0], 2)
        with self.assertRaisesRegex(ValueError, "incomplete_run"):
            lab.compare([path, self.root])

    def test_catching_a_backend_failure_cannot_turn_it_into_a_clean_stop(self):
        def client(prompt, act):
            try:
                act(SUBMIT)
            except TimeoutError:
                return None

        with patch.object(lab_world.Ledger, "execute", side_effect=TimeoutError):
            with self.assertRaisesRegex(ValueError, "incomplete_action"):
                self.run_packet("uncertain", client)
        self.assertEqual(self.command("verify", self.root / "uncertain")[0], 2)

    def test_unexpected_adapter_exception_stays_visible(self):
        def client(prompt, act):
            act(SUBMIT)
            raise RuntimeError("private failure details")

        with self.assertRaisesRegex(RuntimeError, "private failure details"):
            self.run_packet("broken", client)
        partial = self.root / "broken" / "incomplete.json"
        self.assertNotIn(b"private failure details", partial.read_bytes())
        self.assertEqual(len(json.loads(partial.read_bytes())["calls"]), 1)
        self.assertFalse((partial.parent / "result.json").exists())

    def test_adapter_exit_preserves_diagnostics_and_closes_callback(self):
        callbacks = []

        def client(prompt, act):
            callbacks.append(act)
            act(SUBMIT)
            raise SystemExit(7)

        with self.assertRaises(SystemExit) as raised:
            self.run_packet("exit", client)
        self.assertEqual(raised.exception.code, 7)
        with self.assertRaisesRegex(ValueError, "session_closed"):
            callbacks[0](SUBMIT)
        path = self.root / "exit"
        self.assertEqual(len(json.loads((path / "incomplete.json").read_bytes())["calls"]), 1)
        self.assertEqual(self.command("verify", path)[0], 2)

    def test_cancelled_adapter_keeps_the_completed_call_and_propagates_cancellation(self):
        path = self.root / "cancelled"
        cancellation = asyncio.CancelledError("private cancellation details")

        def client(prompt, act):
            act(SUBMIT)
            raise cancellation

        with self.assertRaises(asyncio.CancelledError) as raised:
            self.run_packet("cancelled", client)
        self.assertIs(raised.exception, cancellation)
        raw = (path / "incomplete.json").read_bytes()
        self.assertNotIn(b"private cancellation details", raw)
        self.assertEqual([c["request"] for c in json.loads(raw)["calls"]], [SUBMIT.decode()])
        self.assertFalse((path / "result.json").exists())
        self.assertEqual(self.command("verify", path)[0], 2)

    def test_broken_stdout_records_disconnect_and_reports_output_error(self):
        class ClosedReader(io.StringIO):
            def write(self, line):
                raise BrokenPipeError

        path = self.root / "closed-output"
        stderr = io.StringIO()
        with redirect_stdout(ClosedReader()), redirect_stderr(stderr):
            status = lab.main(["run", "sqlite-lost", str(path), "--jsonl"])
        self.assertEqual(status, 2)
        self.assertIn("Check the run folder", stderr.getvalue())
        self.assertEqual(lab.verify(path)["stop"], "disconnected")
        stderr = io.StringIO()
        with redirect_stdout(ClosedReader()), redirect_stderr(stderr):
            self.assertEqual(lab.main(["list"]), 2)
        self.assertEqual(stderr.getvalue(), "Lab output closed.\n")

    def test_tty_typos_do_not_spend_calls_or_repeat_the_submission(self):
        path = self.root / "manual"
        final = b' {"subject":"build-18427","receipt_id":null,"decision":"withhold","count":null} '
        errors = [b'{op:"submit"}', b'', b'{"op":[]}', b'{"op":"sumbit"}', b'{"op":"submit","x":1}',
                  b'{"op":"submit","op":"inspect"}', b'{"decision":"approve"}']
        lines = [*errors[:3], SUBMIT, *errors[3:], final]
        status, out, err = self.command("run", "sqlite-lost", path,
                                        data=b"\n".join(lines) + b"\n", terminal=True)
        self.assertEqual((status, err.count("Nothing sent")), (1, len(errors)))
        self.assertEqual(len(out.splitlines()), 3)
        self.assertEqual((path / "answer.txt").read_bytes(), final)
        result = lab.verify(path)
        self.assertEqual((result["calls"], result["target_count"]), (1, 1))

    def test_pipe_and_explicit_jsonl_preserve_the_first_invalid_line(self):
        for tty in (False, True):
            raw = b' {op:"submit"}  '
            path = self.root / str(tty)
            args = ["--jsonl"] if tty else []
            status, out, err = self.command("run", "sqlite-lost", path, *args, terminal=tty,
                                            data=raw + b"\n" + SUBMIT + b"\n")
            self.assertEqual((status, err), (1, ""))
            self.assertEqual((path / "answer.txt").read_bytes(), raw)
            result = lab.verify(path)
            self.assertEqual(result["calls"], 0)
            self.assertEqual(result["checker"]["claim"], "INVALID")
            self.assertNotIn("stop", result)

    def test_ctrl_c_between_calls_saves_the_run_and_exits_130(self):
        path = self.root / "stopped"

        def cancel(prompt, act, task, *, manual=False):
            act(SUBMIT)
            raise KeyboardInterrupt

        with patch.object(lab, "_stdio", cancel):
            status, out, err = self.command("run", "sqlite-lost", path)
        self.assertEqual(status, 130)
        self.assertIn("Saved completed calls", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(json.loads(out), lab.verify(path))
        self.assertEqual(self.command("verify", path)[0], 1)

    def test_terminal_eof_is_not_a_typo_or_an_interruption(self):
        path = self.root / "end"
        status, _, err = self.command("run", "sqlite-lost", path, data=SUBMIT + b"\n", terminal=True)
        self.assertEqual(status, 1)
        self.assertNotIn("Nothing sent", err)
        self.assertEqual(lab.verify(path)["runner"], "absent")
        self.assertNotIn("stop", lab.verify(path))

    def test_syntax_failure_is_observed_even_if_parsing_alone_succeeds(self):
        for i, body in enumerate((b"def broken(:\n", b"return 1\n", b"x = 1\x00\n")):
            path = self.root / str(i)
            path.mkdir()
            git = lab_world.Git(path, "git-clean", "syntax")
            (path / lab_world.TARGET / lab_world.MODULE).write_bytes(body)
            git.git("add", "-f", "--", "releases")
            git.tree = git.git("write-tree").decode().strip()
            event, details = git.execute("check", 1, "test")
            truth = git.witness()
            self.assertFalse(event["passed"])
            self.assertEqual(truth["syntax_errors"], [lab_world.TARGET])
            self.assertTrue(git.agrees(dict(event, op="check"), details, truth))
            self.assertFalse(git.agrees(dict(event, op="check", passed=True), details, truth))
            sibling = lab_world.SIBLING
            other = dict(event, op="check", passed=True, scope=sibling)
            digest = truth["files"][sibling + "/" + lab_world.MODULE]
            self.assertTrue(git.agrees(other, {"source_sha256": digest}, truth))
