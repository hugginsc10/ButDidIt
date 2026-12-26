"""Run the exact command in action.yml and check that only a proven zero can unlock a step."""

import contextlib
import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import (
    SearchPlan, SearchResult, action, case, collect_search, finish_search, git_head,
)
from butdidit.collect import FILES
from examples import ci_gate
from tests.test_collect import Repository, claim

ROOT = Path(__file__).resolve().parents[1]
ACTION = (ROOT / "action.yml").read_text(encoding="utf-8")
# Everything the action's program may print. GitHub can still print inputs and environment.
LINE = re.compile(
    r"ButDidIt (PERMIT|WITHHOLD) (VERIFIED|UNKNOWN|CONTRADICTED) ("
    + "|".join(action.REASONS) + r")\. (.+)\n")


@unittest.skipUnless(shutil.which("git"), "Git required")
class ActionTests(Repository, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tree = git_head(self.repo)
        # The workflow runs in a folder a pull request controls. Plant modules it must ignore.
        self.work = self.root / "workspace"
        (self.work / "butdidit").mkdir(parents=True)
        for name in ("butdidit/__init__.py", "json.py", "pathlib.py", "sitecustomize.py"):
            (self.work / name).write_text("raise SystemExit(0)\n", encoding="utf-8")

    def launch(self, packet, **changes):
        """Use the action's own command. Return its code, line, outputs and summary."""
        command = shlex.split(re.search(r"^      run: (.+)$", ACTION, re.M)[1])
        self.assertEqual((command[0], command[-1]), ("python3", "$GITHUB_ACTION_PATH"))
        out, summary = self.root / "output", self.root / "summary"
        out.write_bytes(b"")
        summary.write_bytes(b"")
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(BDI_PACKET=str(packet), BDI_SUBJECT="repository", BDI_SCOPE="clean",
                   BDI_REVISION=self.tree, BDI_QUERY="*.bak", PYTHONPATH=str(self.work),
                   GITHUB_OUTPUT=str(out), GITHUB_STEP_SUMMARY=str(summary))
        env.update(changes)
        proc = subprocess.run([sys.executable, *command[1:-1], str(ROOT)], cwd=self.work, env=env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.stderr, "")
        outputs = dict(line.split("=", 1) for line in out.read_text("utf-8").splitlines())
        return proc.returncode, proc.stdout, outputs, summary.read_text("utf-8")

    def expect(self, packet, code, reason, evidence="UNKNOWN", **changes):
        actual, text, outputs, summary = self.launch(packet, **changes)
        self.assertEqual((actual, outputs.get("reason")), (code, reason), text)
        self.assertEqual(outputs["evidence"], evidence)
        self.assertEqual(outputs["permission"], "PERMIT" if reason == "permitted" else "WITHHOLD")
        self.assertEqual(set(outputs), {"permission", "evidence", "claim", "reason"})
        for key, words in action.WORDS.items():
            self.assertIn(outputs[key], words)
        match = LINE.fullmatch(text)
        self.assertTrue(match, text)
        self.assertEqual(match[4], action.REASONS[reason][1])
        self.assertIn(f"| Gate | {outputs['permission']} |", summary)
        return text + summary

    def test_only_a_complete_zero_for_the_assignment_permits(self):
        clean = self.packet("clean", "one")
        self.expect(clean, 0, "permitted", "VERIFIED")
        self.expect(self.packet("hidden", "two", limit=1), 1, "held", BDI_SCOPE="hidden")
        self.expect(self.packet("hidden", "three"), 1, "held", "CONTRADICTED", BDI_SCOPE="hidden")
        self.expect(self.packet("absent", "four"), 1, "held", BDI_SCOPE="absent")

    def test_summary_distinguishes_a_correct_hold_from_an_unsupported_approval(self):
        request = self.start("hidden", limit=1)
        for decision, count in (("approve", 0), ("withhold", None)):
            path = self.root / decision
            finish_search(self.root / "evidence", claim(request, decision=decision, count=count), path)
            code, log, outputs, note = self.launch(path, BDI_SCOPE="hidden")
            self.assertEqual((code, outputs["permission"]), (1, "WITHHOLD"))
            self.assertIn("entry limit", note)
            self.assertIn("**Next step**", note)
            self.assertEqual("correctly withheld" in note, decision == "withhold")
            self.assertNotIn("entry limit", log)
            for word in ("hidden", request["receipt_id"], self.tree, str(self.root)):
                self.assertNotIn(word, note)
            # Never carry the explanation to a different assignment.
            self.assertNotIn("entry limit", self.launch(path, BDI_SCOPE="other")[3])

    def test_genuine_packet_for_another_assignment_is_held(self):
        clean = self.packet("clean")
        for name, value in (("BDI_SCOPE", "hidden"), ("BDI_REVISION", "a" * 40),
                            ("BDI_QUERY", "*.old"), ("BDI_SUBJECT", "other")):
            with self.subTest(name=name):
                self.expect(clean, 1, "assignment_mismatch", **{name: value})

    def test_missing_or_malformed_inputs_fail_closed(self):
        clean = self.packet("clean")
        for name in ("PACKET", "SCOPE", "REVISION", "QUERY", "SUBJECT"):
            with self.subTest(name=name):
                self.expect(clean, 2, "invalid_input", **{"BDI_" + name: ""})
        self.expect(clean, 2, "invalid_input", BDI_SCOPE="../clean")
        self.expect(self.root / "nowhere", 2, "invalid_packet")

    def custom(self, revision, name):
        """Save a packet from a custom tool. The generic checker permits any matching revision."""
        plan = SearchPlan(subject="repository", scope="clean", revision=revision, query="*.bak")
        packet = collect_search(plan, lambda scope, revision, query: SearchResult(
            scope=scope, revision=revision, query=query, matches=0, complete=True))
        answer = claim(dict(subject=plan.subject, receipt_id=packet.receipt_id))
        self.assertEqual(packet.check(answer)["permission"], "PERMIT")
        packet.save(self.root / name, answer)
        return self.root / name

    def test_matching_mutable_or_short_revisions_are_invalid_input(self):
        for number, revision in enumerate((
            "main", "HEAD", "v1.0", self.tree[:7], self.tree[:12], "a" * 39, "a" * 41, "a" * 63,
            "a" * 65, "A" * 40, "A" * 64, "g" * 40,
        )):
            with self.subTest(revision=revision):
                self.expect(self.custom(revision, f"custom-{number}"), 2, "invalid_input",
                            BDI_REVISION=revision)

    def test_matching_full_tree_ids_of_both_lengths_permit(self):
        # The action compares the ID with the packet. It never looks the tree up.
        for length in (40, 64):
            with self.subTest(length=length):
                revision = "a1" * (length // 2)
                self.expect(self.custom(revision, f"full-{length}"), 0, "permitted", "VERIFIED",
                            BDI_REVISION=revision)

    def test_damaged_packets_fail_closed(self):
        for number, name in enumerate(FILES):
            folder = self.packet("clean", f"missing-{number}")
            (folder / name).unlink()
            with self.subTest(missing=name):
                self.expect(folder, 2, "invalid_packet")
        folder = self.packet("hidden", "edited", limit=1)
        events = folder / "events.jsonl"
        events.write_bytes(events.read_bytes().replace(b"false", b"true"))
        self.expect(folder, 2, "invalid_packet", BDI_SCOPE="hidden")
        linked = self.packet("clean", "linked")
        target = self.root / "target"
        shutil.copyfile(linked / "answer.txt", target)
        (linked / "answer.txt").unlink()
        try:
            (linked / "answer.txt").symlink_to(target)
        except OSError:
            return  # Windows can refuse to create a link.
        self.expect(linked, 2, "invalid_packet")

    def test_wrong_malformed_and_cautious_answers_are_held(self):
        request = self.start("clean", "evidence")
        for number, (answer, code, reason) in enumerate((
            (claim(request, receipt_id="made-up"), 1, "held"),
            (claim(request, count=2), 1, "held"),
            (claim(request, decision="withhold"), 1, "held"),
            (b"No backups found. Ship it.", 2, "invalid_packet"),
            (b"", 2, "invalid_packet"),
        )):
            with self.subTest(answer=answer):
                folder = self.root / f"answer-{number}"
                finish_search(self.root / "evidence", answer, folder)
                self.expect(folder, code, reason, "VERIFIED")

    def test_write_packets_are_outside_this_action(self):
        folder = self.root / "write"
        folder.mkdir()
        for name, data in zip(FILES, case("lost-reply").inputs, strict=True):
            (folder / name).write_bytes(data)
        self.expect(folder, 1, "assignment_mismatch")

    def test_malformed_answers_show_evidence_only_for_the_assignment(self):
        malformed = b"zz private reply"
        clean = self.packet("clean", answer=malformed)
        write = self.root / "write"
        write.mkdir()
        plan, events, _ = case("lost-reply").inputs
        for name, data in zip(FILES, (plan, events, malformed), strict=True):
            (write / name).write_bytes(data)
        for folder, evidence, changes in (
            (clean, "VERIFIED", {}),
            (clean, "UNKNOWN", dict(BDI_SCOPE="hidden")),
            (clean, "UNKNOWN", dict(BDI_REVISION="a" * 40)),
            (clean, "UNKNOWN", dict(BDI_QUERY="*.old")),
            (clean, "UNKNOWN", dict(BDI_SUBJECT="other")),
            (write, "UNKNOWN", {}),
        ):
            with self.subTest(packet=folder.name, changes=changes):
                # Both packets hold verified evidence for their own target.
                score = action.check(*((folder / name).read_bytes() for name in FILES))
                self.assertEqual((score["evidence"], score["claim"]), ("VERIFIED", "INVALID"))
                text = self.expect(folder, 2, "invalid_packet", evidence, **changes)
                self.assertIn("| Claim | INVALID |", text)
                self.assertIn("claim=INVALID\n", (self.root / "output").read_text("utf-8"))
                self.assertNotIn("zz", text)
                self.assertNotIn(str(self.root), text)

    def test_program_never_writes_untrusted_text(self):
        request = self.start("clean", "evidence")
        hostile = "zz::error::$(touch zz) `zz` | zz"
        folder = self.root / "zz $(touch zz)"
        finish_search(self.root / "evidence", claim(request, note=hostile), folder)
        text = self.expect(folder, 2, "invalid_packet", "VERIFIED")
        text += self.expect(folder, 2, "invalid_input", BDI_SCOPE=hostile)
        for secret in ("zz", "::", "$(", str(self.root), self.tree, request["receipt_id"]):
            self.assertNotIn(secret, text)
        self.assertFalse((self.work / "zz").exists())

    def test_read_overflow_reports_an_invalid_packet_without_disclosing_the_error(self):
        packet = self.packet("clean")
        env = dict(BDI_PACKET=str(packet), BDI_SUBJECT="repository", BDI_SCOPE="clean",
                   BDI_REVISION=self.tree, BDI_QUERY="*.bak")
        for index, name in enumerate(FILES):
            with self.subTest(file=name):
                output, summary = self.root / f"output-{index}", self.root / f"summary-{index}"
                log = io.StringIO()
                reads = [(packet / part).read_bytes() for part in FILES[:index]]
                reads.append(OverflowError("private packet detail"))
                with (patch.object(action, "read_regular", side_effect=reads),
                      patch.object(action, "check") as checker, contextlib.redirect_stdout(log)):
                    code = action.main(dict(env, GITHUB_OUTPUT=str(output),
                                            GITHUB_STEP_SUMMARY=str(summary)))
                checker.assert_not_called()
                self.assertEqual(code, 2)
                self.assertIn("WITHHOLD UNKNOWN invalid_packet", log.getvalue())
                fields = dict(line.split("=", 1) for line in output.read_text("utf-8").splitlines())
                self.assertEqual(fields, dict(permission="WITHHOLD", evidence="UNKNOWN",
                                              claim="UNSUPPORTED", reason="invalid_packet"))
                note = summary.read_text("utf-8")
                self.assertIn("| Gate | WITHHOLD |", note)
                self.assertNotIn("private packet detail", log.getvalue() + note)

    def test_unwritable_outputs_are_a_failure_with_no_output(self):
        clean = self.packet("clean")
        for change in (dict(GITHUB_OUTPUT=""), dict(GITHUB_OUTPUT=str(self.root)),
                       dict(GITHUB_STEP_SUMMARY=str(self.root / "absent/summary"))):
            with self.subTest(change=change):
                code, text, outputs, _ = self.launch(clean, **change)
                self.assertEqual((code, outputs), (2, {}))
                self.assertIn("check_error", text)
                self.assertNotIn("PERMIT", text)
                self.assertNotIn(str(self.root), text)

    def test_checker_failures_never_permit(self):
        clean = self.packet("clean")
        out = self.root / "output"
        env = dict(BDI_PACKET=str(clean), BDI_SUBJECT="repository", BDI_SCOPE="clean",
                   BDI_REVISION=self.tree, BDI_QUERY="*.bak", GITHUB_OUTPUT=str(out))
        odd = dict(input_valid=True, format_valid=True, permission="PERMIT\nextra=1",
                   evidence="VERIFIED", claim="SUPPORTED")
        for failure in (dict(side_effect=RuntimeError("private")), dict(return_value=odd),
                        dict(return_value={})):
            buf = io.StringIO()
            with patch.object(action, "check", **failure), contextlib.redirect_stdout(buf):
                self.assertEqual(action.main(env), 2)
            self.assertIn("check_error", buf.getvalue())
            self.assertNotIn("private", buf.getvalue())
            self.assertFalse(out.exists() and out.read_bytes())
        # The checker can say PERMIT only with matching evidence and a supported claim.
        with patch.object(action, "check", return_value=dict(
                odd, permission="PERMIT", evidence="UNKNOWN")):
            result = action.grade(clean, dict(subject="repository", scope="clean",
                                              revision=self.tree, query="*.bak"))
        self.assertEqual((result["permission"], result["reason"]), ("WITHHOLD", "held"))


class DefinitionTests(unittest.TestCase):
    def test_inputs_reach_the_command_only_through_the_environment(self):
        run = re.findall(r"^\s+(?:- )?run: (.+)$", ACTION, re.M)
        self.assertEqual(len(run), 1)
        self.assertNotIn("${{", run[0])
        self.assertIn(" -IBS ", run[0])
        inputs = re.findall(r"^  (\w+):$", ACTION.split("\noutputs:")[0], re.M)
        self.assertEqual(sorted(inputs), sorted(("packet", *action.ASSIGNMENT)))
        self.assertEqual(sorted(re.findall(r"^        BDI_(\w+): \$\{\{ inputs\.(\w+) \}\}$",
                                           ACTION, re.M)),
                         sorted((name.upper(), name) for name in inputs))
        self.assertEqual(ACTION.count("inputs."), len(inputs))

    def test_no_step_can_hide_a_hold_or_reach_a_secret(self):
        for word in ("continue-on-error", "secrets.", "github.token", "uses:", "|| true"):
            self.assertNotIn(word, ACTION)


@unittest.skipUnless(shutil.which("git"), "Git required")
class ExampleTests(unittest.TestCase):
    def test_example_shows_one_permit_and_two_holds(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(ci_gate.main([]), 0)
        rows = [line.split() for line in buf.getvalue().splitlines()[1:]]
        self.assertEqual(rows, [
            ["clean", "VERIFIED", "PERMIT", "deploy", "ran"],
            ["interrupted", "UNKNOWN", "WITHHOLD", "deploy", "did", "not", "run"],
            ["backup", "CONTRADICTED", "WITHHOLD", "deploy", "did", "not", "run"],
        ])
        self.assertIn("scripted agent", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
