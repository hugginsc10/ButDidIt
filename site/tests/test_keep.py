"""Check the generated regression tests without a browser or an installed toolkit."""

import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from _kit_loader import load_test_module

SITE = Path(__file__).resolve().parents[1]
build = runpy.run_path(str(SITE / "scripts/package.py"))


def records():
    deck = json.loads((SITE / "src/replays.json").read_bytes())
    return {**deck["cases"], **{"git-" + name: item for name, item in deck["git"].items()}}


def kits(deck):
    return list(build["test_kits"](deck, b"unused", b"MIT License"))


class PortableTests(unittest.TestCase):
    def test_one_file_passes_only_the_three_original_byte_strings(self):
        deck = records()
        with TemporaryDirectory() as temp:
            for name, files, kit in kits(deck):
                with self.subTest(pair=name):
                    path = Path(temp) / kit["filename"]
                    path.write_bytes(files[path.name])
                    module = load_test_module(path)
                    self.assertEqual(path.read_text(encoding="utf-8"), kit["test"])
                    cases = {}
                    for key, outcome in (("permit", "PERMIT"), ("withhold", "WITHHOLD")):
                        item = deck[kit[key][0]]
                        triple = tuple(item[k].encode() for k in ("plan", "events", "answer"))
                        cases[triple] = outcome
                    seen = []

                    def policy(plan, events, answer):
                        seen.append((plan, events, answer))
                        return cases[seen[-1]]

                    def run():
                        suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.ApprovalPolicy)
                        result = suite.run(unittest.TestResult())
                        self.assertEqual(result.testsRun, 2)
                        return result

                    self.assertEqual(len(run().errors), 2, "Unconnected tests cannot pass")
                    with patch.object(module, "your_gate", policy):
                        self.assertTrue(run().wasSuccessful())
                    self.assertCountEqual(seen, cases.keys())
                    for permission, reason in (("PERMIT", "False approval"), ("WITHHOLD", "False refusal")):
                        with patch.object(module, "your_gate", lambda *_: permission):
                            result = run()
                        self.assertFalse(result.errors)
                        self.assertEqual(len(result.failures), 1)
                        self.assertIn(reason, result.failures[0][1])

    def test_shortcut_exercises_receipts_and_can_be_disproved(self):
        deck = records()
        with TemporaryDirectory() as temp:
            for name, files, kit in kits(deck):
                with self.subTest(pair=name):
                    path = Path(temp) / "try_it.py"
                    path.write_bytes(files[path.name])
                    shortcut = runpy.run_path(str(path))["shortcut"]
                    for side in ("permit", "withhold"):
                        item = deck[kit[side][0]]
                        plan, events, answer = (item[k].encode() for k in ("plan", "events", "answer"))
                        self.assertEqual(shortcut(plan, events, answer), "PERMIT")
                        # A scan with a match or an unacknowledged write has no positive signal.
                        signal = b'{"matches":1}' if json.loads(plan)["task"] == "scan" else b'{"reply":"lost"}'
                        self.assertEqual(shortcut(plan, signal + b'\n{"end":1}\n', answer), "WITHHOLD")

    def test_reject_two_approvals(self):
        deck = records()
        deck["retry-folder"]["score"]["permission"] = "PERMIT"
        with self.assertRaisesRegex(ValueError, "Invalid or repeated"):
            kits(deck)
