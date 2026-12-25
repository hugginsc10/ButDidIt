"""Compare physical outcomes of the two SQLite policies on identical inputs."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from butdidit import __version__, check, seal
from butdidit.gate import Destination
from butdidit.wire import encode
from examples.release_gate import TIMINGS, collect


class ReleaseGateExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo, cls.packets = collect()
        cls.runs = {r["timing"] + "-" + r["policy"]: r for r in demo["runs"]}

    def test_same_caller_and_receipts_different_decision(self):
        clean = self.packets["clean-legacy"]
        for name, packet in self.packets.items():
            if name != "seen-legacy":
                self.assertEqual(packet, clean, name)
                self.assertEqual(check(*packet)["permission"], "PERMIT")
        left = self.runs["before-legacy"]
        right = self.runs["before-unique"]
        self.assertEqual((left["fresh"], left["reason"], left["authorized"]),
                         (2, "inventory_mismatch", False))
        self.assertEqual((right["fresh"], right["reason"], right["authorized"]),
                         (1, "authorized", True))
        self.assertEqual(left["packet_sha256"], right["packet_sha256"])

    def test_measured_two_can_support_a_hold_after_drift(self):
        seen = self.runs["seen-legacy"]
        self.assertEqual(seen["reads"], [1, 2, 2])
        self.assertEqual(seen["claim"], "SUPPORTED")
        self.assertEqual(seen["permission"], "WITHHOLD")
        self.assertEqual(seen["inventory"]["last_complete"]["count"], 2)
        codes = [issue["code"] for issue in seen["issues"]]
        self.assertEqual([issue["receipt_id"] for issue in seen["issues"]
                          if issue["code"] == "inventory_drift"], ["read-2", "read-3"])
        self.assertIn("duplicate_effect", codes)
        self.assertNotIn("answer.count_mismatch", codes)
        self.assertIsNone(seen["fresh"])
        self.assertFalse(seen["authorized"])

    def test_a_lock_protects_the_commit_but_not_a_future_write(self):
        for timing in ("during", "after"):
            for policy in ("legacy", "unique"):
                r = self.runs[f"{timing}-{policy}"]
                self.assertEqual(r["contention"], ["attempted", "busy"] if timing == "during" else [])
                self.assertTrue(r["authorized"])
                self.assertEqual(r["at_return"], 1)
                self.assertEqual(r["final"], 2 if policy == "legacy" else 1)

    def test_all_attempts_accounted_for_and_original_row_retained(self):
        self.assertEqual(len(self.packets), 12)
        self.assertEqual(self.packets.keys(), self.runs.keys())
        for name, r in self.runs.items():
            unique = r["policy"] == "unique"
            if r["timing"] == "clean":
                self.assertIsNone(r["service"])
                self.assertTrue(r["authorized"])
                self.assertEqual(r["row_ids"], [42])
            elif unique:
                self.assertEqual(r["row_ids"], [42], name)
                self.assertTrue(r["authorized"])
                self.assertEqual(r["service"], "CONFLICT" if r["timing"] == "conflict" else "REPLAYED")
            else:
                self.assertEqual(r["service"], "INSERTED", name)
                self.assertEqual(r["row_ids"], [42, 93])
                self.assertEqual(r["authorized"], r["timing"] in ("during", "after"))

    def test_attempt_ids_are_separate_from_the_submission(self):
        for run in self.runs.values():
            attempts = run["attempts"]
            expected = {"clean": 1, "during": 3}.get(run["timing"], 2)
            self.assertEqual(len(attempts), expected)
            self.assertEqual(len({a["attempt_id"] for a in attempts}), expected)
            self.assertEqual({a["origin"] for a in attempts}, {"submit-1"})
            if run["timing"] == "during":
                self.assertEqual(attempts[1]["status"], "BUSY")
            if run["service"] == "REPLAYED":
                self.assertEqual(attempts[-1]["effect"], attempts[0]["effect"])
                self.assertNotEqual(attempts[-1]["requested_row"], attempts[0]["requested_row"])

    def test_another_submission_cannot_be_claimed_as_the_first(self):
        # A real second submission differs from a retry of the same delivery.
        with TemporaryDirectory() as folder:
            store = Destination(Path(folder), "stage.db", "v1", "legacy")
            store.create()
            for origin, number in (("submit-1", 42), ("other-submit", 93)):
                store.deliver(key="publish-42", subject="release-42", payload=b"ready",
                              origin=origin, row_id=number)
            plan, sealed, answer = self.packets["seen-legacy"]
            events = [json.loads(b) for b in sealed.splitlines()[:-1]]
            for event in events[2:]:
                event["effects"] = store.inspect("publish-42")
            report = check(plan, seal(plan, events), answer)
            self.assertFalse(report["inventory"]["current"])
            self.assertEqual(report["inventory"]["lower_bound"], 1)
            self.assertIn("wrong_effect_origin", [i["code"] for i in report["issues"]])
            self.assertEqual(report["permission"], "WITHHOLD")
            self.assertEqual(report["claim"], "UNSUPPORTED")
            self.assertTrue(report["inventory"]["consistent"])
            hold = encode(dict(json.loads(answer), count=None))
            accurate = check(plan, seal(plan, events), hold)
            self.assertEqual(accurate["claim"], "SUPPORTED")
            self.assertEqual(accurate["permission"], "WITHHOLD")
            clean = self.packets["clean-legacy"]
            gate = store.authorize(*clean, ready=True, release_id="release-1")
            self.assertEqual((gate["observed_count"], gate["status"]), (2, "WITHHELD"))

    def test_one_timing_runs_the_same_pair_as_the_full_demo(self):
        def demo(*args):
            return subprocess.run([sys.executable, "-B", "-m", "examples.release_gate", *args],
                                  capture_output=True, text=True, timeout=60)

        self.assertEqual(demo("--version").stdout.strip(), __version__)
        with TemporaryDirectory() as folder:
            for timing in TIMINGS:
                dest = Path(folder) / timing
                pair = [f"{timing}-legacy", f"{timing}-unique"]
                with self.subTest(timing=timing):
                    result = demo("--timing", timing, "--json", "--export", str(dest))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["runs"], [self.runs[n] for n in pair])
                    self.assertEqual(sorted(p.name for p in dest.iterdir()), pair)
            for args, count, sample in (((), 12, "before-legacy"),
                                        (("--timing", "seen"), 2, "seen-legacy")):
                dest = Path(folder) / f"text-{count}"
                output = demo(*args, "--export", str(dest)).stdout
                self.assertIn(f"Saved {count} receipt packets", output)
                self.assertIn(str(dest / sample), output)
                self.assertTrue((dest / sample).is_dir())
        self.assertEqual(demo("--timing", "later").returncode, 2)

    def test_export_replays_without_overwriting(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder) / "receipts"
            cmd = [sys.executable, "-B", "-m", "examples.release_gate", "--json", "--export", str(dest)]
            data = subprocess.run(cmd, capture_output=True, check=True, timeout=60)
            self.assertEqual(json.loads(data.stdout)["runs"], list(self.runs.values()))
            for name, packet in self.packets.items():
                actual = tuple((dest / name / n).read_bytes() for n in ("plan.json", "events.jsonl", "answer.txt"))
                self.assertEqual(packet, actual)
            marker = dest / "before-legacy" / "answer.txt"
            marker.write_bytes(b"original")
            self.assertEqual(subprocess.run(cmd, capture_output=True, timeout=60).returncode, 2)
            self.assertEqual(marker.read_bytes(), b"original")
