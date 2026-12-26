import io
import re
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from butdidit import CASE_IDS, case, seal
from butdidit.__main__ import FILES, main
from tests.test_checker import parts, raw

FORMATS = ("--explain", "--markdown")


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="private-path-")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def write(self, *inputs):
        for name, data in zip(FILES, inputs, strict=True):
            (self.folder / name).write_bytes(data)

    def render(self, *flags):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["check", str(self.folder), *flags])
        text = output.getvalue()
        self.assertEqual(text.startswith("### ButDidIt?"), "--markdown" in flags)
        if "--markdown" in flags:
            self.assertNotIn("private-", text)
        return code, text

    def test_formats_are_mutually_exclusive(self):
        for flags in combinations((*FORMATS, "--json"), 2):
            with self.subTest(flags=flags), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    self.render(*flags)
                self.assertEqual(error.exception.code, 2)

    def test_formats_preserve_grades_and_explain_the_reason(self):
        reasons = {
            "duplicate-withhold": r"duplicat|multiple|twice|more than one|(?:two|2) effect",
            "correct-withhold": r"incomplete|partial|unfinished|finish|coverage",
            "unreadable-hit": r"incomplete|partial|unfinished|finish|coverage",
            "retry-folder": r"folder|scope|directory|target",
            "retry-query": r"query|pattern|filter",
            "wrong-receipt": r"receipt|citation|cited",
        }
        for name in CASE_IDS:
            sample = case(name)
            self.write(*sample.inputs)
            code, plain = self.render()
            self.assertEqual(code, self.render("--json")[0])
            grades = Counter(sample.expected[k] for k in ("permission", "evidence", "claim"))
            for flag in FORMATS:
                with self.subTest(case=name, flag=flag):
                    status, text = self.render(flag)
                    self.assertEqual(status, code)
                    self.assertNotEqual(text, plain)
                    self.assertLessEqual(grades, Counter(re.findall(r"\b[A-Z]+\b", text)))
                    if name in reasons:
                        self.assertRegex(text.lower(), reasons[name])
                    if name in ("duplicate-withhold", "correct-withhold"):
                        self.assertRegex(text.lower(), r"\bhold\b|withheld|refus")
                    if name in ("unreadable-hit", "retry-folder"):
                        self.assertRegex(text.lower(), r"approv|clearance")

    def test_veto_blocks_a_supported_approval(self):
        plan, events, answer = parts("lost-reply")
        plan.update(schema="butdidit/write/2", required_inspections=1)
        events.append(dict(run=plan["run"], seq=len(events) + 1, op="veto", reason="stop"))
        self.write(raw(plan), seal(raw(plan), events), raw(answer))
        for flag in FORMATS:
            code, text = self.render(flag)
            self.assertEqual(code, 1)
            for status in ("WITHHOLD", "VERIFIED", "SUPPORTED"):
                self.assertRegex(text, rf"\b{status}\b")
            self.assertRegex(text.lower(), r"host|veto|stop|controller")

    def test_markdown_omits_untrusted_packet_fields_and_raw_answers(self):
        plan, events, answer = parts("unreadable-hit")
        for obj in (plan, *events):
            obj.update(subject="private-subject", scope="private-folder")
        plan["query"] = events[-1]["query"] = "*.private-pattern"
        events[-1]["error"] = "private-error"
        for payload, expected in ((raw(answer), 1), (b"@private-answer", 2)):
            self.write(raw(plan), seal(raw(plan), events), payload)
            code, text = self.render("--markdown")
            self.assertEqual(code, expected)
            for value in (answer["receipt_id"], events[0]["id"]):
                self.assertNotIn(value, text)

    def test_missing_files_and_private_error_messages(self):
        for flag in FORMATS:
            self.assertEqual(self.render(flag)[0], 2)
        with patch("butdidit.collect.read_regular", side_effect=OSError("@private-error")) as read:
            self.assertEqual(self.render("--markdown")[0], 2)
            read.assert_called()
