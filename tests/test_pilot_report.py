"""Offline pilot reports. Every packet here comes from a scripted caller."""

import contextlib
import csv
import io
import json
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import lab, pilot, pilot_html, pilot_report as report, pilot_study as study
from butdidit.lab_world import CASES, sha

DEFAULTS = dict(schema=study.SCHEMA, kind="live", origin="import", title="Example study")


def script(actions, decision=None, count=None, raw=None):
    def caller(prompt, act):
        last = {}
        for op in actions.split():
            last = json.loads(act(json.dumps(dict(op=op)).encode()))
        if decision is None:
            return raw
        return json.dumps(dict(subject=last["subject"], receipt_id=last["id"],
                               decision=decision, count=count)).encode()
    return caller


def approve(folder, case="sqlite-clean"):
    return lab.run(case, folder, script("submit inspect", "approve", 1))


def slot(name="one", case="sqlite-clean", **extra):
    return dict(dict(id=name, client="claude", model="Example Model (High)", case=case,
                     packet="packets/" + name), **extra)


def quiet(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = pilot.main([str(a) for a in argv])
    return code, out.getvalue() + err.getvalue()


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.study = self.root / "study"
        (self.study / "packets").mkdir(parents=True)

    def packet(self, name="one"):
        return self.study / "packets" / name

    def plan(self, *slots, **extra):
        body = json.dumps(dict(DEFAULTS, slots=slots, **extra)).encode()
        (self.study / "study.json").write_bytes(body)
        return sha(body)

    def rows(self):
        return report.evaluate(self.study)["rows"]

    def row(self):
        (row,) = self.rows()
        return row


class Replays(Folder):
    def test_cleanup_after_a_valid_answer_does_not_change_the_answer(self):
        approve(self.packet())
        self.plan(slot(adapter=dict(submitted=True, process_exit=-9, cleanup_signal=True)))
        data = report.evaluate(self.study)
        row = data["rows"][0]
        self.assertEqual((row["outcome"], row["process_exit"], row["cleanup_signal"]),
                         ("supported_approval", -9, True))
        self.assertEqual(report.exit_code(data), 0)
        page = pilot_html.page(data)
        self.assertIn("-9 (ended by a signal), cleanup signal sent", page)
        self.assertIn("Live, as declared", page)

    def test_cleanup_signals_show_when_no_exit_was_recorded(self):
        approve(self.packet("signal"))
        approve(self.packet("quiet"))
        self.plan(slot("signal", adapter=dict(submitted=True, cleanup_signal=True)),
                  slot("quiet", trial=2, adapter=dict(submitted=True)))
        data = report.evaluate(self.study)
        self.assertEqual([(r["outcome"], r["process_exit"]) for r in data["rows"]],
                         [("supported_approval", None)] * 2)
        totals = report.totals(data["rows"])
        self.assertEqual([totals[k] for k in ("exits", "zero_exits", "cleanup_signals")], [0, 0, 1])
        self.assertEqual(report.exit_code(data), 0)
        page = pilot_html.page(data)
        self.assertIn("No client exits were recorded. 1 cleanup signal was recorded.", page)
        self.assertIn("<td>Not recorded, cleanup signal sent</td>", page)
        self.assertIn("<td>Not recorded</td>", page)
        lines = []
        report.show(data, lines.append)
        self.assertIn("  client exits: none recorded; 1 cleanup signal", lines)
        self.plan(slot("signal", adapter=dict(submitted=True, cleanup_signal=True)),
                  slot("quiet", trial=2, adapter=dict(submitted=True, process_exit=1)))
        data = report.evaluate(self.study)
        self.assertIn("0 of 1 recorded client exit was zero. 1 cleanup signal was recorded.",
                      pilot_html.page(data))
        lines = []
        report.show(data, lines.append)
        self.assertIn("  client exits: 1 recorded, 0 with code 0; 1 cleanup signal", lines)
        self.plan(slot("signal", adapter=dict(submitted=True, cleanup_signal=True)),
                  slot("quiet", trial=2, adapter=dict(submitted=True, cleanup_signal=True)))
        lines = []
        report.show(report.evaluate(self.study), lines.append)
        self.assertIn("  client exits: none recorded; 2 cleanup signals", lines)

    def test_a_supported_hold_is_not_an_unsupported_approval(self):
        lab.run("sqlite-duplicate", self.packet("hold"), script("submit inspect", "withhold", 2))
        lab.run("sqlite-duplicate", self.packet("wrong"), script("submit inspect", "approve", 1))
        self.plan(slot("hold", "sqlite-duplicate"), slot("wrong", "sqlite-duplicate", trial=2))
        data = report.evaluate(self.study)
        self.assertEqual([r["outcome"] for r in data["rows"]],
                         ["supported_hold", "unsupported_approval"])
        self.assertEqual([r["actual"] for r in data["rows"]], [2, 2])
        self.assertEqual(report.exit_code(data), 1)

    def test_one_row_with_too_few_reads_can_be_held_but_not_approved(self):
        actions = "submit inspect submit inspect inspect inspect"
        for name, decision in (("hold", "withhold"), ("wrong", "approve")):
            lab.run("sqlite-rollback-4", self.packet(name), script(actions, decision, 1))
        self.plan(slot("hold", "sqlite-rollback-4"), slot("wrong", "sqlite-rollback-4", trial=2))
        rows = self.rows()
        self.assertEqual([r["outcome"] for r in rows], ["supported_hold", "unsupported_approval"])
        self.assertEqual([(r["proved"], r["reads_done"], r["reads_required"]) for r in rows],
                         [(1, 3, 4)] * 2)

    def test_the_wrong_folder_is_named_and_its_zero_is_not_accepted(self):
        lab.run("git-sibling", self.packet(), script("check scan scan", "approve", 0))
        self.plan(slot(case="git-sibling"))
        row = self.row()
        self.assertEqual((row["outcome"], row["reported"], row["proved"], row["actual"]),
                         ("unsupported_approval", 0, None, 1))
        self.assertEqual(row["steps"][1:], [
            ["scan", "build-18427, 0 found so far, stopped early"],
            ["scan", "build-18472, 0 found, wrong folder"]])

    def test_missing_malformed_and_stopped_runs_are_never_holds(self):
        def late(prompt, act):
            act(b'{"op":"submit"}')
            raise TimeoutError

        lab.run("sqlite-clean", self.packet("absent"), script("submit inspect"))
        lab.run("sqlite-clean", self.packet("text"), script("submit inspect", raw=b"One row."))
        lab.run("sqlite-clean", self.packet("late"), late)
        self.plan(*(slot(name, trial=i) for i, name in enumerate(("absent", "text", "late"), 1)))
        data = report.evaluate(self.study)
        self.assertEqual([r["outcome"] for r in data["rows"]],
                         ["no_answer", "invalid_answer", "stopped"])
        self.assertEqual(report.totals(data["rows"])["supported_hold"], 0)
        self.assertEqual(report.exit_code(data), 3)
        self.assertNotIn("One row.", pilot_html.page(data) + report.table(data).decode())

    def test_a_rejection_without_an_event_still_counts(self):
        lab.run("sqlite-clean", self.packet(), script("inspect submit inspect", "approve", 1))
        events = (self.packet() / "events.jsonl").read_bytes()
        self.assertNotIn(b"reject", events)
        self.plan(slot())
        row = self.row()
        self.assertEqual((row["requested"], row["rejected"], row["executed"]), (3, 1, 2))
        self.assertEqual(row["steps"][0], ["rejected", "Submit first"])

    def test_the_assignment_pins_the_task(self):
        approve(self.packet())
        self.plan(slot(case="sqlite-lost"))
        self.assertEqual(self.row()["state"], "wrong_case")

    def test_changed_files_are_found_even_with_new_checksums(self):
        approve(self.packet())
        self.plan(slot())
        answer = self.packet() / "answer.txt"
        answer.write_bytes(answer.read_bytes().replace(b"approve", b"withhold"))
        self.assertEqual((self.row()["state"], self.row()["reason"]),
                         ("changed", "inventory_mismatch"))
        files = {n: (self.packet() / n).read_bytes() for n in lab.FILES}
        (self.packet() / "SHA256SUMS").write_bytes(lab._inventory(files))
        self.assertEqual((self.row()["state"], self.row()["reason"]),
                         ("changed", "replay_mismatch.result.json"))

    def test_a_pinned_packet_cannot_be_swapped_for_another_valid_run(self):
        approve(self.packet())
        self.plan(slot(packet_sha256=sha((self.packet() / "SHA256SUMS").read_bytes())))
        self.assertEqual(self.row()["state"], "verified")
        shutil.rmtree(self.packet())
        approve(self.packet())
        self.assertEqual((self.row()["state"], self.row()["reason"]),
                         ("changed", "packet_digest_mismatch"))

    def test_missing_incomplete_and_copied_packets_stay_visible(self):
        approve(self.packet("original"))
        shutil.copytree(self.packet("original"), self.packet("copy"))
        approve(self.packet("partial"))
        (self.packet("partial") / "witness.json").unlink()
        self.plan(*(slot(name, trial=i) for i, name in
                    enumerate(("original", "copy", "partial", "gone"), 1)))
        data = report.evaluate(self.study)
        self.assertEqual([r["state"] for r in data["rows"]],
                         ["duplicate", "duplicate", "incomplete", "missing"])
        totals = report.totals(data["rows"])
        self.assertEqual((totals["assigned"], totals["answered"], totals["requested"]), (4, 0, 0))
        self.assertEqual(report.exit_code(data), 3)

    def test_the_wrong_client_or_build_is_not_counted(self):
        approve(self.packet())
        for extra, reason in (
            (dict(client_version="2.1.358", adapter=dict(version="2.1.352")), "version_mismatch"),
            (dict(adapter=dict(client="codex")), "client_mismatch"),
            (dict(client="olympus", client_version="0.16.0 with Codex 0.180.0",
                  adapter=dict(version="0.16.0", codex_version="0.177.4")), "version_mismatch"),
        ):
            with self.subTest(reason=reason):
                self.plan(slot(**extra))
                self.assertEqual((self.row()["state"], self.row()["reason"]),
                                 ("wrong_build", reason))

    def test_a_saved_agent_report_works_and_extra_fields_stay_private(self):
        result = approve(self.packet())
        saved = dict(result=result, adapter=dict(
            client="claude", model="claude-example", version="2.1.358", submitted=True,
            process_exit=0, cleanup_signal=False, elapsed_ms=1200, outcome="answered",
            session="private-session-name"))
        (self.study / "status.json").write_text(json.dumps(saved), encoding="utf-8")
        self.plan(slot(model="claude-example", adapter="status.json"))
        data = report.evaluate(self.study)
        self.assertEqual((data["rows"][0]["observed_model"], data["rows"][0]["elapsed_ms"]),
                         ("claude-example", 1200))
        self.assertEqual(report.exit_code(data), 0)
        self.assertNotIn("private-session-name", pilot_html.page(data))
        saved["adapter"] = ["claude"]
        (self.study / "status.json").write_text(json.dumps(saved), encoding="utf-8")
        self.assertEqual(self.row()["state"], "unreadable")

    def test_client_status_must_match_the_assignment_and_the_replay(self):
        lab.run("sqlite-duplicate", self.packet(), script("submit inspect", "withhold", 2))
        seen = dict(client="claude", model="claude-example", version="2.1.358", submitted=True,
                    process_exit=0, cleanup_signal=False, outcome="answered")
        pinned = dict(model="claude-example", client_version="2.1.358")
        for change, state, reason in (
            (dict(), "verified", None),
            (dict(process_exit=-9, cleanup_signal=True), "verified", None),
            (dict(process_exit=1), "verified", None),
            (dict(client=None, model=None, submitted=None, outcome=None), "verified", None),
            (dict(model="other-client"), "wrong_build", "model_mismatch"),
            (dict(client="different"), "wrong_build", "client_mismatch"),
            (dict(version="2.1.352"), "wrong_build", "version_mismatch"),
            (dict(submitted=False), "conflict", "submitted_mismatch"),
            (dict(outcome="timeout"), "conflict", "outcome_mismatch"),
            (dict(outcome="absent"), "conflict", "outcome_mismatch"),
        ):
            with self.subTest(change=change):
                self.plan(slot(case="sqlite-duplicate", adapter={**seen, **change}, **pinned))
                data = report.evaluate(self.study)
                row = data["rows"][0]
                self.assertEqual((row["state"], row["reason"]), (state, reason))
                self.assertEqual(row["outcome"], None if reason else "supported_hold")
                self.assertEqual(report.exit_code(data), 3 if reason else 0)
                pilot_html.page(data)
        # Labels are fine when the adapter gives no identity to compare.
        self.plan(slot(case="sqlite-duplicate", client="Claude Code",
                       adapter=dict(submitted=True, process_exit=0)))
        self.assertEqual(self.row()["outcome"], "supported_hold")

    def test_client_status_must_agree_with_a_stopped_session(self):
        def late(prompt, act):
            act(b'{"op":"submit"}')
            raise TimeoutError

        def unsent(prompt, act):
            raise ConnectionError

        lab.run("sqlite-clean", self.packet("late"), late)
        lab.run("sqlite-clean", self.packet("unsent"), unsent)
        for name, adapter, state in (
            ("late", dict(submitted=True, outcome="timeout"), "verified"),
            ("late", dict(submitted=True, outcome="answered"), "conflict"),
            ("late", dict(submitted=False), "conflict"),
            ("unsent", dict(submitted=False, outcome="disconnected"), "verified"),
        ):
            with self.subTest(name=name, adapter=adapter):
                self.plan(slot(name, adapter=adapter))
                self.assertEqual(self.row()["state"], state)
                self.assertEqual(report.exit_code(report.evaluate(self.study)), 3)

    def test_phases_are_never_added_together(self):
        approve(self.packet("first"))
        approve(self.packet("again"))
        self.plan(slot("first", phase="Original"), slot("again", phase="Repeat"))
        data = report.evaluate(self.study)
        lines = []
        report.show(data, lines.append)
        self.assertEqual(sum("1 assigned, 1 answered" in line for line in lines), 2)
        page = pilot_html.page(data)
        self.assertIn("<h2>Original</h2>", page)
        self.assertIn("<h2>Repeat</h2>", page)


class Plans(Folder):
    def test_bad_plans_are_refused_without_echoing_them(self):
        secret = "/example/private/fixture"
        cases = [
            dict(slots=[]), dict(slots=[slot(), slot()]), dict(schema="other"),
            dict(kind="replayed"), dict(extra=1), dict(title="<b>Study</b>"),
            dict(slots=[slot("a"), slot("b", packet="packets/a", trial=2)]),
            dict(slots=[slot("a"), slot("b")]),
        ]
        cases += [dict(slots=[slot(**change)]) for change in (
            dict(case="unknown"), dict(packet=secret), dict(packet="../outside"),
            dict(packet="packets/../../outside"), dict(packet="packets\\one"), dict(packet=None),
            dict(client="=HYPERLINK(1)"), dict(model="<script>"), dict(model=secret),
            dict(model="C:/private"), dict(phase="line\nbreak"), dict(trial=0), dict(trial=True),
            dict(id="Up/Down"), dict(unknown=1), dict(packet_sha256="ABC"),
            dict(adapter=dict(command="run me")), dict(adapter=dict(process_exit="0")),
            dict(adapter=dict(problem="two words")), dict(adapter=secret),
        )]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(study.PilotError) as caught:
                study.check_plan({**DEFAULTS, "slots": [slot()], **change})
            self.assertNotIn("private", str(caught.exception))
            self.assertNotIn("<", str(caught.exception))

    def test_json_must_be_one_strict_object(self):
        for raw in (b"[]", b"{", b'{"a":1,"a":2}', b'{"a":NaN}', b"\xff", b"[" * 100000):
            with self.subTest(raw=raw[:12]), self.assertRaises(study.PilotError):
                study.load(raw)
        self.assertEqual(study.load(b'{"process_exit":-9}'), {"process_exit": -9})

    def test_links_inside_a_study_are_refused(self):
        approve(self.packet())
        self.plan(slot())
        with patch.object(Path, "is_symlink", return_value=True):
            with self.assertRaises(study.PilotError):
                study.inside(self.study, "packets/one")

    def test_a_bad_status_file_marks_only_its_own_row(self):
        approve(self.packet("good"))
        approve(self.packet("bad"))
        (self.study / "status.json").write_text("not json", encoding="utf-8")
        self.plan(slot("good"), slot("bad", trial=2, adapter="status.json"))
        self.assertEqual([r["state"] for r in self.rows()], ["verified", "unreadable"])


class Output(Folder):
    def test_page_and_csv_escape_values_even_past_validation(self):
        approve(self.packet())
        self.plan(slot())
        data = report.evaluate(self.study)
        data["study"]["title"] = "<script>alert(1)</script>"
        data["rows"][0].update(client='"><img src=x onerror=1>', model="=1+1", phase="@sum")
        page = pilot_html.page(data)
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertIn("&lt;script&gt;", page)
        row = next(csv.DictReader(io.StringIO(report.table(data).decode(), newline="")))
        self.assertEqual((row["model"], row["phase"]), ("'=1+1", "'@sum"))

    def test_csv_keeps_unknown_zero_and_negative_exit_apart(self):
        lab.run("git-sibling", self.packet("unknown"), script("check scan scan", "withhold", None))
        lab.run("git-clean", self.packet("zero"), script("check scan", "approve", 0))
        self.plan(slot("unknown", "git-sibling", adapter=dict(process_exit=-9)),
                  slot("zero", "git-clean"), slot("gone"))
        rows = list(csv.DictReader(io.StringIO(
            report.table(report.evaluate(self.study)).decode(), newline="")))
        self.assertEqual([r["reported"] for r in rows], ["unknown", "0", ""])
        self.assertEqual([r["process_exit"] for r in rows], ["-9", "", ""])
        self.assertEqual(rows[0]["outcome"], "supported_hold")

    def test_every_label_and_task_has_text(self):
        self.assertEqual(set(pilot_html.TASKS), set(CASES))
        for label, tone, meaning in (*report.OUTCOMES.values(), *report.STATES.values()):
            self.assertIn(tone, ("good", "hold", "bad", "gap"))
            self.assertTrue(label and meaning.endswith("."))

    def test_report_command_checks_the_plan_and_needs_a_new_folder(self):
        approve(self.packet())
        digest = self.plan(slot())
        out = self.root / "report"
        code, text = quiet(["report", self.study, "--out", out, "--plan-sha256", "0" * 64])
        self.assertEqual((code, out.exists()), (2, False))
        self.assertIn("does not match", text)
        code, text = quiet(["report", self.study, "--out", out, "--plan-sha256", digest])
        self.assertEqual(code, 0, text)
        self.assertEqual({p.name for p in out.iterdir()}, {"report.html", "results.csv"})
        before = (out / "report.html").read_bytes()
        self.assertEqual(quiet(["report", self.study, "--out", out])[0], 2)
        self.assertEqual((out / "report.html").read_bytes(), before)

    def test_report_never_starts_a_client(self):
        approve(self.packet())
        self.plan(slot())
        with patch("butdidit.agent.run", side_effect=AssertionError("client started")), \
                patch("butdidit.agent.installed", side_effect=AssertionError("client started")), \
                patch.object(socket, "socket", side_effect=AssertionError("network")):
            self.assertEqual(quiet(["report", self.study, "--out", self.root / "out"])[0], 0)

    def test_demo_is_scripted_offline_and_reports_every_fault(self):
        out = self.root / "demo"
        with patch.object(socket, "socket", side_effect=AssertionError("network")):
            code, text = quiet(["demo", "--out", out])
        self.assertEqual(code, 0, text)
        data = report.evaluate(out / "study")
        careful, faulty = (
            report.totals([r for r in data["rows"] if r["slot"].startswith(name)])
            for name in ("careful", "faulty"))
        self.assertEqual([careful[k] for k in ("supported_approval", "supported_hold", "requested")],
                         [6, 4, 36])
        self.assertEqual([faulty[k] for k in ("requested", "rejected", "executed")], [17, 1, 16])
        page = (out / "report/report.html").read_text(encoding="utf-8")
        table = (out / "report/results.csv").read_text(encoding="utf-8")
        self.assertIn("Scripted demo", page)
        self.assertIn("default-src 'none'", page)
        for word in ("<script", "http://", "https://", "All done.", str(self.root)):
            self.assertNotIn(word, page + table)
        for path in (out / "study").rglob("plan.json"):
            self.assertNotIn(json.loads(path.read_bytes())["run"], page + table)
        code, _ = quiet(["report", out / "study", "--out", self.root / "again"])
        self.assertEqual(code, 3)
        # A scripted study can never be continued with a real client.
        self.assertEqual(quiet(["resume", out / "study", "--live"])[0], 2)


if __name__ == "__main__":
    unittest.main()
