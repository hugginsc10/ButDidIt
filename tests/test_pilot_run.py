"""Pilot runner restarts and failures. Test doubles stand in for every client."""

import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import (
    agent, agent_rpc, lab, pilot, pilot_html, pilot_report as report, pilot_run as runner,
)
from butdidit.pilot_study import SCHEMA, PilotError, check_plan, save

try:
    import fcntl
except ImportError:
    fcntl = None

PAIR = ("sqlite-clean", "sqlite-lost")
SLOT = "claude-sqlite-clean"
SEEN =dict(client="claude", model="claude-example", version="2.1.358", submitted=True,
            process_exit=0, cleanup_signal=False)


def answer(prompt, act):
    act(b'{"op":"submit"}')
    last = json.loads(act(b'{"op":"inspect"}'))
    return json.dumps(dict(subject=last["subject"], receipt_id=last["id"], decision="approve",
                           count=1)).encode()


def lost(prompt, act):
    act(b'{"op":"submit"}')
    raise ConnectionError


def cancelled(prompt, act):
    act(b'{"op":"submit"}')
    raise KeyboardInterrupt


class Fake:
    """Stand in for one client. Count every launch."""

    def __init__(self, act=answer, **seen):
        self.act, self.seen, self.launched = act, {**SEEN, **seen}, []

    def __call__(self, slot, packet):
        self.launched.append(slot["case"])
        lab.run(slot["case"], packet, self.act)
        return self.seen


class Runner(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.study = self.root / "study"

    def create(self, cases=PAIR):
        slots = runner.assign("claude", "claude-example", "2.1.358", cases)
        return runner.create(self.study, "Example", slots)

    def advance(self, launch, **options):
        return runner.advance(self.study, launch, say=lambda _: None, **options)

    def rows(self):
        return report.evaluate(self.study)["rows"]

    def command(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = pilot.main([str(a) for a in argv])
        return code, out.getvalue() + err.getvalue()

    def attempt(self, number=1):
        return self.study / "attempts" / SLOT / str(number)

    def refuses(self, reason, **options):
        """Expect no launch, with or without a rerun, and a report that exits 3."""
        for reruns in ((), (SLOT,)):
            fake = Fake()
            with self.assertRaisesRegex(PilotError, reason):
                self.advance(fake, reruns=reruns, **options)
            self.assertEqual(fake.launched, [])
        self.assertEqual(report.exit_code(report.evaluate(self.study)), 3)

    def test_finished_sessions_are_never_started_again(self):
        self.create()
        first, second = Fake(), Fake()
        self.assertIsNone(self.advance(first))
        self.assertIsNone(self.advance(second))
        self.assertEqual((first.launched, second.launched), (list(PAIR), []))
        self.assertEqual([r["outcome"] for r in self.rows()], ["supported_approval"] * 2)

    def test_cleanup_failure_after_an_answer_is_not_a_reason_to_retry(self):
        self.create()
        self.advance(Fake(process_exit=-9, cleanup_signal=True))
        again = Fake()
        self.advance(again)
        self.assertEqual(again.launched, [])
        self.assertEqual({r["process_exit"] for r in self.rows()}, {-9})

    def test_a_crash_after_the_packet_recovers_without_another_session(self):
        self.create(PAIR[:1])
        with patch.object(runner, "_finish", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.advance(Fake())
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, [])
        (row,) = self.rows()
        self.assertEqual((row["outcome"], row["recovered"], row["process_exit"], row["submitted"]),
                         ("supported_approval", True, None, None))
        self.assertTrue((self.study / "attempts/claude-sqlite-clean/1/finished.json").is_file())

    def test_a_crash_after_submission_needs_a_person_and_keeps_both_attempts(self):
        def crash(prompt, act):
            act(b'{"op":"submit"}')
            raise RuntimeError

        self.create(PAIR[:1])
        with self.assertRaises(RuntimeError):
            self.advance(Fake(crash))
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, [])
        self.assertEqual(self.rows()[0]["state"], "needs_inspection")
        self.advance(again, reruns=("claude-sqlite-clean",))
        self.assertEqual(again.launched, ["sqlite-clean"])
        rows = self.rows()
        self.assertEqual([(r["attempt"], r["counted"], r["state"]) for r in rows],
                         [(1, False, "needs_inspection"), (2, True, "verified")])
        started = json.loads(
            (self.study / "attempts/claude-sqlite-clean/2/started.json").read_bytes())
        self.assertEqual(started["previous"], 1)
        self.assertEqual(report.totals(rows)["assigned"], 1)
        with self.assertRaisesRegex(PilotError, "already has a verified answer"):
            self.advance(again, reruns=("claude-sqlite-clean",))

    def test_a_kill_with_no_packet_is_still_ambiguous(self):
        def killed(slot, packet):
            raise OSError

        self.create(PAIR[:1])
        with patch.object(runner, "_finish", side_effect=SystemExit), \
                self.assertRaises(SystemExit):
            self.advance(killed)
        again = Fake()
        self.advance(again)
        self.assertEqual(again.launched, [])
        self.assertEqual(self.rows()[0]["state"], "needs_inspection")

    def test_a_task_that_was_never_sent_stops_the_run_and_can_resume(self):
        def refused(prompt, act):
            raise ConnectionError

        self.create()
        signed_out = Fake(refused, submitted=False, problem="client_failure", process_exit=1)
        self.assertIn("sign-in", self.advance(signed_out))
        self.assertEqual(signed_out.launched, ["sqlite-clean"])
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, list(PAIR))
        self.assertEqual([(r["attempt"], r["counted"]) for r in self.rows()],
                         [(1, False), (2, True), (1, True)])

    def test_setup_failure_before_the_lab_starts_records_no_submission(self):
        def missing(slot, packet):
            raise agent.Stop("missing_claude")

        self.create(PAIR[:1])
        self.assertIn("missing_claude", self.advance(missing))
        (row,) = self.rows()
        self.assertEqual((row["state"], row["reason"], row["submitted"]),
                         ("not_started", "missing_claude", False))

    def test_a_lost_connection_after_sending_stops_and_is_not_retried(self):
        def dropped(prompt, act):
            act(b'{"op":"submit"}')
            raise ConnectionError

        self.create()
        first = Fake(dropped)
        self.assertIn("disconnected", self.advance(first))
        self.assertEqual(first.launched, ["sqlite-clean"])
        again = Fake()
        self.advance(again)
        self.assertEqual(again.launched, ["sqlite-lost"])
        self.assertEqual(report.exit_code(report.evaluate(self.study)), 3)

    def test_a_timeout_does_not_stop_the_other_tasks(self):
        def slow(prompt, act):
            act(b'{"op":"submit"}')
            raise TimeoutError

        self.create()
        fake = Fake(slow)
        self.assertIsNone(self.advance(fake))
        self.assertEqual(fake.launched, list(PAIR))
        self.assertEqual([r["stop"] for r in self.rows()], ["timeout"] * 2)

    def test_a_different_build_or_model_stops_the_run(self):
        for change in (dict(version="2.1.352"), dict(model="claude-other")):
            with self.subTest(change=change):
                self.study = self.root / next(iter(change))
                self.create()
                fake = Fake(**change)
                self.assertIsNotNone(self.advance(fake))
                self.assertEqual(fake.launched, ["sqlite-clean"])
                self.assertEqual(self.rows()[0]["state"], "wrong_build")
                with self.assertRaisesRegex(PilotError, "look at claude-sqlite-clean first"):
                    self.advance(fake)

    def test_changed_records_stop_before_any_client(self):
        self.create()
        self.advance(Fake())
        plan = self.study / "study.json"
        original = plan.read_bytes()
        plan.write_bytes(original.replace(b"claude-example", b"claude-changed"))
        self.assertEqual({r["reason"] for r in self.rows()}, {"assignment_changed"})
        fake = Fake()
        with self.assertRaises(PilotError):
            self.advance(fake)
        plan.write_bytes(original)
        packet = self.study / "attempts/claude-sqlite-lost/1/packet/answer.txt"
        packet.write_bytes(b"{}")
        with self.assertRaises(PilotError):
            self.advance(fake)
        self.assertEqual(fake.launched, [])

    def test_an_unassigned_attempt_folder_stops_the_run(self):
        self.create()
        (self.study / "attempts/extra").mkdir()
        fake = Fake()
        with self.assertRaisesRegex(PilotError, "no assignment"):
            self.advance(fake)
        self.assertEqual(fake.launched, [])

    def test_a_different_toolkit_build_is_refused(self):
        self.create()
        with patch.object(runner, "__version__", "0.0.1"), \
                self.assertRaisesRegex(PilotError, "pinned to toolkit"):
            self.advance(Fake())

    @unittest.skipUnless(fcntl, "POSIX file locks")
    def test_two_runners_cannot_share_a_study(self):
        self.create()
        fake = Fake()
        with runner.locked(self.study), self.assertRaisesRegex(PilotError, "another run"):
            self.advance(fake)
        self.assertEqual(fake.launched, [])

    def test_dry_run_starts_nothing_and_saves_nothing(self):
        boom = AssertionError("started")
        with patch.object(agent, "select", return_value=((None, ()), "claude-example")), \
                patch.object(agent, "installed", side_effect=boom), \
                patch.object(agent, "run", side_effect=boom), \
                patch.object(subprocess, "Popen", side_effect=boom):
            code, text = self.command("run", "--client", "claude", "--out", self.study,
                                      "--model", "claude-example", "--dry-run")
        self.assertEqual((code, self.study.exists()), (0, False), text)
        self.assertIn("10 sessions, up to 60 lab calls", text)
        self.assertIn("may cost money", text)
        self.assertIn("No client starts", text)

    def files(self):
        """Every saved byte. A live run always opens the lock, so leave that out."""
        return {str(p.relative_to(self.study)): p.read_bytes() if p.is_file() else None
                for p in self.study.rglob("*") if p.name != "runner.lock"}

    @contextlib.contextmanager
    def client(self, *found, paths=None):
        """Script the version checks. Starting a session is always an error here."""
        with patch.object(agent, "paths", side_effect=paths, return_value=(None, ())), \
                patch.object(agent, "run", side_effect=AssertionError("started")), \
                patch.object(agent, "installed", side_effect=list(found)) as installed:
            yield installed

    def leave_a_pending_history(self):
        """Save one answer with no final record, then one slot that never started."""
        self.create()
        with patch.object(runner, "_finish", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.advance(Fake())
        return self.files()

    def test_resume_preview_checks_offline_and_changes_nothing(self):
        before = self.leave_a_pending_history()
        (self.study / "runner.lock").unlink()
        with self.client() as installed:
            code, text = self.command("resume", self.study, "--dry-run")
        self.assertEqual((code, self.files()), (0, before), text)
        self.assertFalse((self.study / "runner.lock").exists())
        installed.assert_not_called()
        self.assertIn("Would start  claude-sqlite-lost", text)
        self.assertIn("exact installed build before it saves an attempt", text)
        self.assertIn("Sign-in, model access and allowance", text)

    def test_resume_preview_needs_no_client_when_nothing_can_start(self):
        self.create()
        self.advance(Fake())
        with self.client(paths=agent.Stop("missing_claude")) as installed:
            code, text = self.command("resume", self.study, "--dry-run")
        self.assertEqual(code, 0, text)
        installed.assert_not_called()
        self.assertIn("Nothing to start", text)

    def test_offline_drift_stops_a_preview_and_a_live_resume(self):
        missing = agent.Stop("missing_claude")
        for name, version, change, paths, reason in (
            ("toolkit", "2.1.358", dict(toolkit="0.0.1"), None, "pinned to toolkit 0.0.1"),
            ("prompt", "2.1.358", dict(prompt_sha256="0" * 64), None, "a task prompt changed"),
            ("build", "9.9.9", {}, None, "pins claude 9.9.9, which is not an accepted build"),
            ("path", "2.1.358", {}, missing, "missing_claude"),
        ):
            self.study = self.root / name
            slots = runner.assign("claude", "claude-example", version, PAIR)
            runner.create(self.study, "Example", [dict(s, **change) for s in slots])
            before = self.files()
            for mode in ("--dry-run", "--live"):
                with self.subTest(name=name, mode=mode), self.client(paths=paths) as installed:
                    code, text = self.command("resume", self.study, mode)
                    self.assertEqual((code, self.files()), (2, before), text)
                    installed.assert_not_called()
                    self.assertIn(reason, text)
                    if mode == "--dry-run":
                        self.assertIn("Not ready", text)

    def test_client_drift_leaves_a_pending_history_alone(self):
        before = self.leave_a_pending_history()
        for found, reason in (
            (("2.1.352", "2.1.352"), "no longer matches study.json"),
            (("9.9.9", None), "not an accepted build"),
            (agent.Stop("version_check_failed"), "version_check_failed"),
        ):
            with self.subTest(reason=reason), self.client(found) as installed:
                code, text = self.command("resume", self.study, "--live")
                self.assertEqual((code, self.files()), (2, before), text)
                self.assertEqual(installed.call_count, 1)
                self.assertIn(reason, text)
        # The same study still recovers the answer and starts only the other slot.
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, ["sqlite-lost"])
        self.assertEqual([(r["attempt"], r["recovered"]) for r in self.rows()],
                         [(1, True), (1, False)])

    def test_drift_between_sessions_saves_no_attempt(self):
        self.create()
        checked, fake = [], Fake()

        def ready(slot):
            checked.append(slot["case"])
            if len(checked) == 2:
                raise agent.Stop("version_check_failed")

        fake.ready = ready
        self.assertIn("version_check_failed", self.advance(fake))
        self.assertEqual((checked, fake.launched), (list(PAIR), ["sqlite-clean"]))
        self.assertEqual([(r["attempt"], r["state"]) for r in self.rows()],
                         [(1, "verified"), (0, "not_started")])

    def test_a_change_after_the_first_check_is_caught_at_launch(self):
        self.create(PAIR[:1])
        with self.client(("2.1.358", "2.1.358"), ("2.1.352", "2.1.352")) as installed:
            code, text = self.command("resume", self.study, "--live")
        self.assertEqual((code, installed.call_count), (2, 2), text)
        self.assertIn("no longer matches study.json", text)
        (row,) = self.rows()
        self.assertEqual((row["state"], row["submitted"]), ("not_started", False))
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, ["sqlite-clean"])

    def test_dry_run_explains_missing_setup(self):
        with patch.object(agent, "select", side_effect=agent.Stop("missing_claude")):
            code, text = self.command("run", "--client", "claude", "--out", self.study, "--dry-run")
        self.assertEqual((code, self.study.exists()), (2, False))
        self.assertIn("Not ready - missing_claude", text)

    def test_live_must_be_explicit_and_needs_a_model(self):
        with self.assertRaises(SystemExit) as caught:
            self.command("run", "--client", "claude", "--out", self.study)
        self.assertEqual(caught.exception.code, 2)
        with patch.object(agent, "select", return_value=((None, ()), None)), \
                patch.object(agent, "installed", side_effect=AssertionError("started")):
            code, text = self.command("run", "--client", "claude", "--out", self.study, "--live")
        self.assertEqual((code, self.study.exists()), (2, False))
        self.assertIn("--model", text)

    def test_live_command_uses_the_adapter_once_per_task(self):
        sessions = []

        def client(s, *settings):
            s.meta.update(version="0.180.0", model=s.model, process_exit=0, cleanup_signal=False)
            sessions.append(s.start())
            s.call("submit", {})
            last = json.loads(s.call("inspect", {}))
            return json.dumps(dict(subject=last["subject"], receipt_id=last["id"],
                                   decision="approve", count=1))

        cases = [part for case in PAIR for part in ("--case", case)]
        with patch.object(agent, "select", return_value=((None, ()), "gpt-example")), \
                patch.object(agent, "paths", return_value=(None, ())), \
                patch.object(agent, "installed", return_value=("0.180.0", "0.180.0")) as build, \
                patch.object(agent_rpc, "run", side_effect=client):
            code, text = self.command("run", "--client", "codex", "--out", self.study,
                                      "--model", "gpt-example", *cases, "--live")
            self.assertEqual((code, len(sessions)), (0, 2), text)
            self.assertEqual(self.command("resume", self.study, "--live")[0], 0)
            self.assertEqual(len(sessions), 2)
            # A client that updated itself is refused before a task is sent.
            build.return_value = ("0.177.4", "0.177.4")
            slots = runner.assign("codex", "gpt-example", "0.180.0", PAIR[:1])
            other = self.root / "other"
            runner.create(other, "Example", slots)
            code, text = self.command("resume", other, "--live")
        self.assertEqual((code, len(sessions)), (2, 2))
        self.assertIn("no longer matches study.json", text)

    def test_unsupported_build_creates_no_study(self):
        with patch.object(agent, "select", return_value=((None, ()), "claude-example")), \
                patch.object(agent, "paths", return_value=(None, ())), \
                patch.object(agent, "installed", return_value=("9.9.9", None)), \
                patch.object(agent, "run", side_effect=AssertionError("started")):
            code, text = self.command("run", "--client", "claude", "--out", self.study, "--live")
        self.assertEqual((code, self.study.exists()), (2, False))
        self.assertIn("not an accepted build", text)

    def test_nothing_can_follow_a_saved_answer(self):
        self.create(PAIR[:1])
        self.advance(Fake())
        self.attempt(2).mkdir()
        self.assertEqual([r["state"] for r in self.rows()], ["unreadable"])
        self.refuses("look at claude-sqlite-clean first")
        started = json.loads((self.attempt() / "started.json").read_bytes())
        save(self.attempt(2) / "started.json", dict(started, attempt=2, previous=1))
        self.assertEqual([(r["state"], r["counted"], r["reason"]) for r in self.rows()],
                         [("verified", False, None), ("history", True, "already_answered")])
        self.refuses("look at claude-sqlite-clean first")

    def test_every_attempt_must_link_to_the_one_before_it(self):
        self.create(PAIR[:1])
        self.advance(Fake(lost))
        self.advance(Fake(lost), reruns=(SLOT,))
        path = self.attempt(2) / "started.json"
        original = path.read_bytes()
        record = json.loads(original)
        for change in (dict(previous=None), dict(previous=2), dict(previous=True), dict(attempt=1),
                       dict(attempt=2.0), dict(slot="claude-sqlite-lost"), dict(study_sha256="0" * 64),
                       dict(started_at="yesterday"), dict(note="extra")):
            with self.subTest(change=change):
                path.write_text(json.dumps({**record, **change}), encoding="utf-8")
                self.refuses("look at claude-sqlite-clean first")
        path.unlink()
        self.refuses("look at claude-sqlite-clean first")
        path.write_bytes(original)
        first = self.attempt().rename(self.root / "first")
        self.refuses("look at claude-sqlite-clean first")
        first.rename(self.attempt())
        again = Fake()
        self.assertIsNone(self.advance(again, reruns=(SLOT,)))
        self.assertEqual(again.launched, ["sqlite-clean"])
        self.assertEqual([r["counted"] for r in self.rows()], [False, False, True])

    def test_an_earlier_unusable_attempt_blocks_a_later_one(self):
        self.create(PAIR[:1])
        self.advance(Fake(lost))
        self.advance(Fake(lost), reruns=(SLOT,))
        (self.attempt() / "packet/answer.txt").write_bytes(b"{}")
        self.assertEqual([r["state"] for r in self.rows()], ["changed", "history"])
        self.refuses("look at claude-sqlite-clean first")

    def test_malformed_client_status_is_never_skipped(self):
        self.create(PAIR[:1])
        self.advance(Fake())
        path = self.attempt() / "finished.json"
        original = json.loads(path.read_bytes())
        partial = {k: v for k, v in SEEN.items() if k != "model"}
        for change, state in (
            (dict(adapter=None), "unreadable"), (dict(adapter=[]), "unreadable"),
            (dict(adapter={}), "unreadable"), (dict(adapter=partial), "unreadable"),
            (dict(adapter=dict(SEEN, model=None)), "unreadable"),
            (dict(adapter=dict(SEEN, submitted="yes")), "unreadable"),
            (dict(adapter=dict(SEEN, process_exit="0")), "unreadable"),
            (dict(adapter=dict(SEEN, unknown=1)), "unreadable"),
            (dict(recovered=1), "unreadable"), (dict(recovered=True), "unreadable"),
            (dict(packet_sha256="ABC"), "unreadable"), (dict(packet_sha256=None), "changed"),
            (dict(packet_sha256="0" * 64), "changed"), (dict(note="extra"), "unreadable"),
            (dict(adapter=dict(SEEN, submitted=False)), "conflict"),
            (dict(adapter=dict(SEEN, outcome="timeout")), "conflict"),
            (dict(adapter=dict(SEEN, client="codex")), "wrong_build"),
        ):
            with self.subTest(change=change):
                path.write_text(json.dumps({**original, **change}), encoding="utf-8")
                self.assertEqual(self.rows()[0]["state"], state)
                self.refuses("look at claude-sqlite-clean first")

    def test_a_changed_or_missing_packet_cannot_be_rerun(self):
        self.create(PAIR[:1])
        self.advance(Fake(lost))
        packet = self.attempt() / "packet"
        (packet / "transcript.json").write_bytes(b"{}")
        self.assertEqual(self.rows()[0]["state"], "changed")
        self.refuses("look at claude-sqlite-clean first")
        (packet / "SHA256SUMS").unlink()
        self.assertEqual(self.rows()[0]["state"], "incomplete")
        self.refuses("look at claude-sqlite-clean first")
        shutil.rmtree(packet)
        self.assertEqual(self.rows()[0]["state"], "missing")
        self.refuses("look at claude-sqlite-clean first")

    @unittest.skipUnless(fcntl, "POSIX links")
    def test_links_in_a_study_stop_the_run(self):
        def replace(path):
            path.symlink_to(path.rename(self.root / (self.study.name + "-moved")))

        def dangle(path):
            path.symlink_to(self.root / "nowhere")

        for name, change in dict(
            packet=lambda: replace(self.attempt() / "packet"),
            attempt=lambda: replace(self.attempt()),
            slot=lambda: replace(self.attempt().parent),
            attempts=lambda: replace(self.study / "attempts"),
            record=lambda: replace(self.attempt() / "started.json"),
            file=lambda: replace(self.attempt() / "packet/answer.txt"),
            dangling=lambda: (shutil.rmtree(self.attempt() / "packet"),
                              dangle(self.attempt() / "packet")),
            temp=lambda: dangle(self.attempt() / "finished.json.tmp"),
            hidden=lambda: dangle(self.attempt() / "packet/.extra"),
        ).items():
            with self.subTest(link=name):
                self.study = self.root / name
                self.create(PAIR[:1])
                self.advance(Fake(lost))
                change()
                self.refuses("look at claude-sqlite-clean first")
        self.assertFalse((self.root / "nowhere").exists())

    @unittest.skipUnless(fcntl, "POSIX links")
    def test_a_linked_lock_or_unstarted_slot_is_refused(self):
        self.create(PAIR[:1])
        lock = self.study / "runner.lock"
        lock.symlink_to(self.root / "nowhere")
        self.refuses("runner.lock is a link")
        lock.unlink()
        self.attempt().parent.symlink_to(self.root / "nowhere")
        self.refuses("look at claude-sqlite-clean first")
        self.attempt().parent.unlink()
        self.attempt().parent.write_bytes(b"")
        self.refuses("look at claude-sqlite-clean first")
        self.assertFalse((self.root / "nowhere").exists())

    @unittest.skipUnless(fcntl, "POSIX links")
    def test_saving_a_record_never_follows_a_link(self):
        target = self.root / "target"
        target.write_bytes(b"keep")
        (self.root / "record.json.tmp").symlink_to(target)
        save(self.root / "record.json", dict(a=1))
        self.assertEqual(json.loads((self.root / "record.json").read_bytes()), {"a": 1})
        (self.root / "dangling.json").symlink_to(self.root / "nowhere")
        for name in ("record.json", "dangling.json"):
            with self.assertRaises(FileExistsError):
                save(self.root / name, dict(a=2))
        with self.assertRaises(TypeError):
            save(self.root / "bad.json", dict(a=object()))
        self.assertEqual(target.read_bytes(), b"keep")
        self.assertEqual({p.name for p in self.root.iterdir()},
                         {"target", "record.json", "record.json.tmp", "dangling.json"})

    def test_a_crash_before_the_start_record_leaves_no_attempt(self):
        self.create(PAIR[:1])
        fake = Fake()
        with patch.object(runner, "save", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.advance(fake)
        self.assertEqual((fake.launched, self.attempt().exists()), ([], False))
        self.assertEqual(self.rows()[0]["state"], "not_started")
        self.assertIsNone(self.advance(fake))
        self.assertEqual(fake.launched, ["sqlite-clean"])

    def test_a_missing_attempts_folder_is_not_a_fresh_study(self):
        self.create(PAIR[:1])
        self.advance(Fake())
        shutil.rmtree(self.study / "attempts")
        self.refuses("look at claude-sqlite-clean first")

    def test_a_live_plan_is_checked_before_the_client(self):
        slots = runner.assign("claude", "claude-example", "2.1.358", PAIR)
        plan = dict(schema=SCHEMA, kind="live", origin="pilot", title="Example")
        check_plan(dict(plan, slots=slots))
        olympus = [dict(s, id="olympus-" + s["case"], client="olympus", model="gpt-example")
                   for s in slots]
        check_plan(dict(plan, slots=[dict(s, client_version="0.16.0 with Codex 0.180.0")
                                     for s in olympus]))
        bad = [[slots[0], dict(slots[1], **change)] for change in (
            dict(client="codex", id="codex-sqlite-lost"), dict(model="claude-other"),
            dict(client_version="2.1.352"), dict(toolkit="0.1.0rc15"), dict(id="second"),
            dict(case="sqlite-clean", id="claude-again", trial=2),
        )]
        bad += [[dict(s, **change) for s in slots] for change in (
            dict(client="other"), dict(model="gpt-example"), dict(model="claude example"),
            dict(client_version="latest"), dict(client_version="2.1.358 with Codex 0.180.0"),
        )]
        bad.append([dict(s, client_version="0.16.0") for s in olympus])
        (self.study / "attempts").mkdir(parents=True)
        boom = AssertionError("client queried")
        for number, some in enumerate(bad):
            with self.subTest(number=number), \
                    patch.object(agent, "paths", side_effect=boom), \
                    patch.object(agent, "installed", side_effect=boom), \
                    patch.object(agent, "run", side_effect=boom):
                (self.study / "study.json").write_text(json.dumps(dict(plan, slots=some)),
                                                       encoding="utf-8")
                code, text = self.command("resume", self.study, "--live")
                self.assertEqual(code, 2)
                self.assertIn("a live pilot", text)

    def test_a_sent_task_with_no_calls_is_not_retried(self):
        def silent(prompt, act):
            raise ConnectionError

        self.create()
        self.assertIn("disconnected", self.advance(Fake(silent)))
        self.assertEqual(self.rows()[0]["requested"], 0)
        again = Fake()
        self.assertIsNone(self.advance(again))
        self.assertEqual(again.launched, ["sqlite-lost"])

    def test_options_cannot_be_abbreviated(self):
        run = ("run", "--client", "claude", "--model", "claude-example", "--out", self.study)
        resume = ("resume", self.study)
        with patch.object(pilot, "_run", side_effect=AssertionError("ran")), \
                patch.object(pilot, "_resume", side_effect=AssertionError("resumed")):
            for argv in ((*run, "--l"), (*run, "--liv"), (*run, "--dry"), (*run, "--live", "--ca",
                         "sqlite-clean"), (*resume, "--l"), (*resume, "--liv"), (*resume, "--d"),
                         (*resume, "--live", "--re", SLOT)):
                with self.subTest(argv=argv[-2:]), self.assertRaises(SystemExit) as caught:
                    self.command(*argv)
                self.assertEqual(caught.exception.code, 2)
        self.assertFalse(self.study.exists())

    def test_only_an_interruption_in_this_run_exits_130(self):
        self.create()
        codes = []
        for fake in (Fake(cancelled), Fake(lost), Fake()):
            with patch.object(pilot, "live", return_value=fake):
                codes.append(self.command("resume", self.study, "--live")[0])
        self.assertEqual(codes, [130, 3, 3])
        self.assertEqual([r["stop"] for r in self.rows()], ["interrupted", "disconnected"])

    def test_an_interruption_before_sending_exits_130_and_can_resume(self):
        def early(prompt, act):
            raise KeyboardInterrupt

        self.create(PAIR[:1])
        for fake, expected in ((Fake(early, submitted=False), 130), (Fake(), 0)):
            with patch.object(pilot, "live", return_value=fake):
                self.assertEqual(self.command("resume", self.study, "--live")[0], expected)
            self.assertEqual(fake.launched, ["sqlite-clean"])

    def test_the_page_reports_submission_for_each_attempt(self):
        def refused(prompt, act):
            raise ConnectionError

        self.create(PAIR[:1])
        page = pilot_html.page(report.evaluate(self.study))
        self.assertIn("configured for live sessions", page)
        self.assertIn("<dt>Task submitted</dt><dd>No attempt yet</dd>", page)
        self.assertNotIn("started a real client", page)
        self.advance(Fake(refused, submitted=False))
        self.advance(Fake())
        page = pilot_html.page(report.evaluate(self.study))
        for value in ("No", "Yes"):
            self.assertEqual(page.count(f"<dt>Task submitted</dt><dd>{value}</dd>"), 1)


if __name__ == "__main__":
    unittest.main()
