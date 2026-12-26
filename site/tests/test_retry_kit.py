"""Run each retry kit the way a visitor would, then break it and expect the right failure."""

from copy import deepcopy
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from _kit_loader import load_test_module

SITE = Path(__file__).resolve().parents[1]
build = runpy.run_path(str(SITE / "scripts/package.py"))
VERSION = re.search(r'^__version__ = "(.+)"$',
                    (SITE.parent / "butdidit/__init__.py").read_text(encoding="utf-8"), re.M)[1]
TIMINGS = ["clean", "seen", "before", "during", "after", "conflict"]
TESTS = {"test_observed_reads", "test_receipt_decision", "test_release_authorization",
         "test_final_rows"}


class RetryKits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory(prefix="retry kit ")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        build["toolkit"](cls.root)
        cls.gate = (cls.root / "release-gate.pyz").read_bytes()

    def kits(self, gate=None, version=VERSION):
        return dict(build["retry_kits"](gate or self.gate, version, b"MIT License\n"))

    def save(self, folder, members):
        folder.mkdir()
        for name, data in members.items():
            (folder / name).write_bytes(data)
        test, = folder.glob("test_*.py")
        return test

    def run_kit(self, test, ran=4):
        result = subprocess.run([sys.executable, "-B", str(test)], cwd=self.root,
                                capture_output=True, text=True, timeout=120)
        self.assertIn(f"Ran {ran} tests", result.stderr)
        failed = set(re.findall(r"^FAIL: (test_\w+)", result.stderr, re.M))
        return result.returncode, failed, result.stderr

    def test_every_kit_repeats_the_real_writes_and_passes(self):
        kits = self.kits()
        self.assertEqual(list(kits), ["retry-" + timing for timing in TIMINGS])
        for name, members in kits.items():
            with self.subTest(kit=name):
                module = "test_butdidit_" + name.replace("-", "_") + ".py"
                self.assertEqual(set(members), {module, "README.md", "LICENSE", "release-gate.pyz"})
                self.assertEqual(members["release-gate.pyz"], self.gate)
                for text in (members[module], members["README.md"]):
                    self.assertNotIn(b"$", text)
                    self.assertIn(VERSION.encode(), text)
                code, failed, err = self.run_kit(self.save(self.root / name, members))
                self.assertEqual((code, failed), (0, set()), err)
                self.assertNotIn("skipped", err)

    def test_expectations_cover_both_databases_without_reading_a_recording(self):
        cases = json.loads((SITE / "scripts/retries.json").read_bytes())
        self.assertEqual([case["timing"] for case in cases], TIMINGS)
        rows = {(case["timing"], name): case[name] for case in cases for name in ("legacy", "unique")}
        self.assertEqual(len(rows), 12)
        for (timing, name), row in rows.items():
            with self.subTest(timing=timing, database=name):
                extra = name == "legacy" and timing != "clean"
                seen = extra and timing == "seen"
                self.assertEqual(row, dict(
                    reads=[1, 2, 2] if seen else [1, 1, 1],
                    receipt="WITHHOLD" if seen else "PERMIT",
                    authorized=not (extra and timing in ("seen", "before", "conflict")),
                    rows=[42, 93] if extra else [42]))

    def test_each_kind_of_change_fails_its_own_test(self):
        changes = {
            "test_observed_reads": dict(reads=[1, 1, 3]),
            "test_receipt_decision": dict(permission="ERROR"),
            "test_release_authorization": dict(authorized=None),
            "test_final_rows": dict(row_ids=[42, 93, 94], final=3),
        }
        self.assertEqual(set(changes), TESTS)
        for name, members in self.kits().items():
            test = self.save(self.root / ("changed-" + name), members)
            module = load_test_module(test)
            actual = module.replay()
            for policy in ("legacy", "unique"):
                for expected, change in changes.items():
                    runs = deepcopy(actual)
                    runs[policy].update(change)
                    replay = Mock(return_value=runs)
                    suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.RetryRegression)
                    with self.subTest(kit=name, database=policy, change=expected), \
                            patch.object(module, "replay", replay):
                        result = suite.run(unittest.TestResult())
                        # One replay, so no test can grade a different run from the others.
                        replay.assert_called_once_with()
                        self.assertEqual((result.testsRun, result.errors), (4, []))
                        # A failure inside subTest names the subtest, which starts with the test.
                        self.assertEqual({str(case).split()[0] for case, _ in result.failures}, {expected})

    def test_a_gate_without_its_unique_key_fails(self):
        # Repin the changed gate, so only its behavior can fail the kit.
        path = self.root / "release-gate.pyz"
        with ZipFile(path) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        source = members["__main__.py"]
        original = b"Destination(folder, SCOPE, REVISION, policy)"
        self.assertEqual(source.count(original), 1)
        members["__main__.py"] = source.replace(original, original.replace(b"policy", b'"legacy"'))
        changed = self.root / "changed-gate.pyz"
        build["write_zip"](changed, members)
        kits = self.kits(changed.read_bytes())
        for timing, expected in (
            ("clean", set()),
            ("seen", TESTS),
            ("before", {"test_release_authorization", "test_final_rows"}),
            ("after", {"test_final_rows"}),
        ):
            with self.subTest(timing=timing):
                test = self.save(self.root / ("no-key-" + timing), kits["retry-" + timing])
                code, failed, err = self.run_kit(test)
                self.assertEqual((code, failed), (int(bool(expected)), expected), err)

    def test_a_changed_missing_or_older_gate_never_passes(self):
        def damage(folder):
            gate = folder / "release-gate.pyz"
            gate.write_bytes(gate.read_bytes() + b"\n")

        def remove(folder):
            (folder / "release-gate.pyz").unlink()

        for label, version, change, reason in (
            ("damaged", VERSION, damage, "release-gate.pyz changed"),
            ("missing", VERSION, remove, "FileNotFoundError"),
            ("version", "0.0.0", None, "Expected ButDidIt 0.0.0"),
        ):
            with self.subTest(label):
                test = self.save(self.root / label, self.kits(version=version)["retry-before"])
                if change:
                    change(test.parent)
                code, _, err = self.run_kit(test, ran=0)
                # Newer Pythons exit 5 when setup fails before any test runs.
                self.assertIn(code, (1, 5))
                self.assertIn(reason, err)
                self.assertIn("ERROR: setUpClass", err)
                self.assertIn("(errors=1)", err)


if __name__ == "__main__":
    unittest.main()
