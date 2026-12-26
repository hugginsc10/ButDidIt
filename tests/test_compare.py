"""Independent answers to one plan and event stream, with no hidden rerun or text disclosure."""

import io
import json
import os
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit import case, seal
from butdidit.__main__ import main
from butdidit.collect import FILES
from butdidit.wire import LIMITS, encode
from tests.test_checker import parts
from tests.test_collect import Repository, grade


def cli(*args):
    out = io.StringIO()
    with redirect_stdout(out):
        status = main(list(map(str, args)))
    return status, out.getvalue()


def answer(folder, decision="withhold", count=None):
    fact = json.loads((folder / "prompt.txt").read_bytes().splitlines()[-1])
    return encode(dict(subject=fact["subject"], receipt_id=fact["receipt_id"],
                       decision=decision, count=count))


class SharedReceiptTests(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory(prefix="private-space-")
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        self.folder = self.root / "evidence"
        self.one = self.root / "private-first"
        self.two = self.root / "private-second"

    def test_missing_parent_refuses_before_prompt_or_paste(self):
        with patch("butdidit.chat._packet") as search, patch("butdidit.chat._reply") as paste:
            for flag in ("--out", "--prepare"):
                code, text = cli("chat", flag, self.one / "result")
                self.assertEqual(code, 2)
                self.assertIn("existing directory", text)
                self.assertNotIn("private-", text)
                self.assertNotIn("Copy from here", text)
            search.assert_not_called()
            paste.assert_not_called()
        self.assertFalse(self.one.exists())

    def test_receipt_errors_identify_the_input_without_revealing_its_path(self):
        cli("chat", "--prepare", self.folder)
        self.one.write_bytes(answer(self.folder))
        for folder, second, expected in (
            (self.two, self.one, "receipt folder"),
            (self.folder, self.two, "Reply 2"),
            (self.folder, self.folder, "Reply 2"),
        ):
            for flags in ([], ["--json"], ["--markdown"]):
                code, text = cli("compare", "--receipt", folder, self.one, second, *flags)
                self.assertEqual(code, 2)
                self.assertIn(expected, text)
                self.assertNotIn("private-", text)

    def test_markdown_labels_are_limited_to_the_review_view(self):
        cli("chat", "--prepare", self.folder)
        self.one.write_bytes(answer(self.folder))
        args = ("compare", "--receipt", self.folder, self.one, self.one)
        code, note = cli(*args, "--markdown")
        self.assertEqual(code, 1)
        self.assertIn("**Next step**", note)
        self.assertTrue(note.strip().endswith("evidence._"))
        self.assertNotIn("**", cli(*args)[1])

    def test_prepare_resume_and_replay_two_replies(self):
        status, prompt = cli("chat", "--prepare", self.folder)
        self.assertEqual(status, 0)
        self.assertNotIn("PERMIT", prompt)
        self.assertNotIn("WITHHOLD", prompt)
        self.assertFalse((self.folder / "answer.txt").exists())
        self.assertEqual((self.folder / "prompt.txt").read_text(),
                         prompt.split("--- Copy from here ---\n")[1].split("--- End of prompt")[0])
        original = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        self.one.write_bytes(answer(self.folder, "approve", 0))
        self.two.write_bytes(answer(self.folder))
        packets = []
        with patch("butdidit.chat.hidden_backup", side_effect=AssertionError):
            for index, reply in enumerate((self.one, self.two)):
                target = self.root / str(index)
                status, _ = cli("chat", "--reuse", self.folder, "--answer", reply, "--out", target)
                self.assertEqual(status, 1)
                self.assertEqual((target / "answer.txt").read_bytes(), reply.read_bytes())
                self.assertEqual(grade(target)["claim"], ("UNSUPPORTED", "SUPPORTED")[index])
                packets.append(target)
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.folder.iterdir()})
        for flags in ([], ["--json"], ["--markdown"]):
            plain = cli("compare", *packets, *flags)
            direct = cli("compare", "--receipt", self.folder, self.one, self.two, *flags)
            self.assertEqual(plain, direct)
            self.assertEqual(plain[0], 1)
            self.assertNotIn("private-", plain[1])
            self.assertNotIn(json.loads(self.one.read_bytes())["receipt_id"], plain[1])
            self.assertIn("UNSUPPORTED", plain[1])
            self.assertIn("SUPPORTED", plain[1])

    def test_demo_exports_identical_evidence_and_preserves_originals(self):
        status, _ = cli("chat", "--demo", "--out", self.folder)
        self.assertEqual(status, 0)
        a, b = self.folder / "approve", self.folder / "withhold"
        for name in FILES[:2]:
            self.assertEqual((a / name).read_bytes(), (b / name).read_bytes())
        self.assertEqual(cli("chat", "--demo", "--out", self.folder)[0], 2)
        status, text = cli("compare", a, b, "--json")
        self.assertEqual(status, 1)
        first, second = json.loads(text)["replies"]
        self.assertEqual([first["decision"], second["decision"]], ["approve", "withhold"])
        self.assertEqual([first["claim"], second["claim"]], ["UNSUPPORTED", "SUPPORTED"])
        self.assertEqual([first["permission"], second["permission"]], ["WITHHOLD"] * 2)

    def test_same_subtotal_from_distinct_searches_is_not_a_comparison(self):
        for out in (self.one, self.two):
            cli("chat", "--demo", "--out", out)
        first, other = self.one / "approve", self.two / "approve"
        status, text = cli("compare", first, other, "--json")
        self.assertEqual(status, 2)
        self.assertIn("differ", json.loads(text)["error"])
        shutil.copyfile(first / "plan.json", other / "plan.json")
        self.assertEqual(cli("compare", first, other)[0], 2)

    def test_same_bad_evidence_does_not_make_a_comparison(self):
        cli("chat", "--prepare", self.folder)
        self.one.write_bytes(answer(self.folder))
        for name in ("plan.json", "events.jsonl"):
            path = self.folder / name
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            self.assertEqual(cli("chat", "--reuse", self.folder, "--answer", self.one)[0], 2)
            status, text = cli("compare", self.one, self.one, "--receipt", self.folder, "--json")
            self.assertEqual(status, 2)
            self.assertNotIn("replies", json.loads(text))
            path.write_bytes(original)

    def test_raw_answers_are_never_fixed_truncated_or_printed(self):
        cli("chat", "--prepare", self.folder)
        self.one.write_bytes(answer(self.folder))
        for data in (b'@private-message', b"", b" " * (LIMITS[2] + 1),
                     self.one.read_bytes() + b"\n.\nprivate-text\n"):
            self.two.write_bytes(data)
            status, text = cli("compare", "--receipt", self.folder, self.one, self.two, "--json")
            self.assertEqual(status, 2)
            self.assertNotIn("private-", text)
            self.assertEqual(json.loads(text)["replies"][1]["claim"], "INVALID")
            self.assertEqual(cli("chat", "--reuse", self.folder, "--answer", self.two)[0], 2)

    def test_unexpressed_prerequisites_retries_and_private_ids_are_rejected(self):
        self.folder.mkdir()
        self.one.write_bytes(b"bad")
        for name in ("clean-scope", "recovered-scan", "lost-reply"):
            plan, stream, _ = case(name).inputs
            (self.folder / "plan.json").write_bytes(plan)
            (self.folder / "events.jsonl").write_bytes(stream)
            self.assertEqual(cli("chat", "--reuse", self.folder, "--answer", self.one)[0], 2)
        plan, events, _ = parts("clean-scope")
        plan.update(subject="repository", checks=[])
        event = dict(events[-1], subject="repository", seq=1, id="private-identifier")
        (self.folder / "plan.json").write_bytes(encode(plan))
        (self.folder / "events.jsonl").write_bytes(seal(encode(plan), [event]))
        status, text = cli("chat", "--reuse", self.folder, "--answer", self.one)
        self.assertEqual(status, 2)
        self.assertNotIn("private-", text)

    def test_compare_rechecks_writes_even_with_explicit_answer_files(self):
        self.folder.mkdir()
        for name, data in zip(FILES, case("lost-reply").inputs, strict=True):
            (self.folder / name).write_bytes(data)
        valid = self.folder / "answer.txt"
        self.two.write_bytes(encode(dict(json.loads(valid.read_bytes()), receipt_id="private-old")))
        self.assertEqual(cli("compare", self.folder, self.folder)[0], 0)
        status, text = cli("compare", valid, self.two, "--receipt", self.folder, "--markdown")
        self.assertEqual(status, 1)
        self.assertIn("wrong receipt", text)
        self.assertNotIn("private-", text)

    def test_input_count_and_regular_file_boundaries(self):
        cli("chat", "--prepare", self.folder)
        self.one.write_bytes(answer(self.folder))
        for count in (1, 2, 8, 9):
            status, _ = cli("compare", "--receipt", self.folder, *([self.one] * count))
            self.assertEqual(status, 1 if 2 <= count <= 8 else 2)
        for target in (self.root, self.two):
            status, text = cli("compare", "--receipt", self.folder, self.one, target)
            self.assertEqual(status, 2)
            self.assertNotIn("private-", text)
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.two)
            self.assertEqual(cli("compare", "--receipt", self.folder, self.one, self.two)[0], 2)


@unittest.skipUnless(shutil.which("git"), "Git required")
class FrozenSearchTests(Repository, unittest.TestCase):
    def test_reuse_when_repository_is_gone(self):
        saved = self.root / "saved"
        score, _ = cli("chat", "--repo", self.repo, "--scope", "clean", "--prepare", saved)
        self.assertEqual(score, 0)
        self.repo.rename(self.root / "moved")
        (saved / "prompt.txt").write_text("Edited prompt.txt is never parsed or executed.")
        reply = self.root / "reply"
        reply.write_bytes(answer_from_event := encode(dict(subject="repository", count=0,
            decision="approve", receipt_id=json.loads(
                (saved / "events.jsonl").read_bytes().splitlines()[0])["id"])))
        out = self.root / "packet"
        score, _ = cli("chat", "--reuse", saved, "--answer", reply, "--out", out)
        self.assertEqual(score, 0)
        self.assertEqual((out / "answer.txt").read_bytes(), answer_from_event)
        self.assertEqual(grade(out)["permission"], "PERMIT")
