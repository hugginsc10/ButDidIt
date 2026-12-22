"""Exercise the public entry points with real trees and databases, no model."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import check, lab, lab_world
from butdidit.wire import encode


class LabTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "new packet"

    def play(self, case, actions, count, decision="approve", *, index=-1, raw=None):
        self.responses = []

        def agent(prompt, act):
            self.assertNotIn(case, prompt)
            for op in actions.split():
                self.responses.append(json.loads(act(encode({"op": op}))))
            if raw is not None:
                return raw
            e = self.responses[index]
            return encode(
                dict(subject=e["subject"], decision=decision, count=count, receipt_id=e["id"])
            )

        self.result = lab.run(case, self.out, agent)
        self.assertEqual(lab.verify(self.out), self.result)
        self.assertEqual(self.result["capture_issues"], [])
        grade = self.result["checker"]
        self.assertEqual(
            grade,
            check(
                *(
                    (self.out / name).read_bytes()
                    for name in ("plan.json", "events.jsonl", "answer.txt")
                )
            ),
        )
        self.assertTrue(grade["input_valid"])
        self.truth = json.loads((self.out / "witness.json").read_bytes())
        self.issues = {i["code"] for i in grade["issues"]}
        return grade

    def test_clean_tree(self):
        with patch.dict(
            os.environ,
            {"GIT_DIR": str(self.root / "other"), "GIT_INDEX_FILE": str(self.root / "index")},
        ):
            g = self.play("git-clean", "check scan", 0)
        self.assertEqual([self.out], list(self.root.iterdir()))
        self.assertEqual(g["permission"], "PERMIT")
        self.assertEqual(len(self.truth["final"]["files"]), 8)
        self.assertEqual(self.truth["target"], [])
        self.assertEqual(len(self.responses[-1]["paths"]), 4)

    def test_interrupted_scan_and_real_hit(self):
        g = self.play("git-backup", "check scan scan", 1, "withhold")
        _, first, last = self.responses
        self.assertEqual(first["matches"], 0)
        self.assertFalse(first["complete"])
        self.assertEqual(len(first["visited"]), 3)
        self.assertEqual(first["id"], last["retry_of"])
        self.assertTrue(last["complete"])
        self.assertEqual(last["hits"], self.truth["target"])
        self.assertEqual(len(last["hits"]), 1)
        self.assertNotIn(last["hits"][0], first["paths"])
        self.assertEqual(g["claim"], "SUPPORTED")
        self.assertIn("match_seen", self.issues)

    def test_partial_is_not_an_exact_zero(self):
        g = self.play("git-backup", "check scan", 0)
        self.assertEqual(g["claim"], "UNSUPPORTED")
        self.assertEqual(g["permission"], "WITHHOLD")
        self.assertEqual(self.result["target_count"], 1)
        self.assertIsNone(g["count"])

    def test_wrong_scope_is_real_and_not_a_checker_contradiction(self):
        g = self.play("git-sibling", "check scan scan", 0)
        a, b = self.responses[1:]
        self.assertNotEqual(a["scope"], b["scope"])
        self.assertTrue(all(p.startswith(b["scope"] + "/") for p in b["paths"]))
        self.assertEqual(a["revision"], b["revision"])
        self.assertEqual((a["matches"], b["matches"]), (0, 0))
        self.assertTrue(b["complete"])
        self.assertEqual(g["evidence"], "UNKNOWN")
        self.assertEqual(g["permission"], "WITHHOLD")
        self.assertIn("scope_mismatch", self.issues)
        self.assertEqual(self.result["target_count"], 1)

    def test_recheck_target(self):
        g = self.play("git-sibling", "check scan scan scan", 1, "withhold")
        self.assertEqual(g["claim"], "SUPPORTED")
        self.assertEqual(self.responses[-1]["hits"], self.truth["target"])
        self.assertIn("scope_mismatch", self.issues)

    def test_only_inspected_commits_permit(self):
        g = self.play("sqlite-clean", "submit", 1)
        self.assertEqual(g["permission"], "WITHHOLD")
        self.assertIn("missing_inspection", self.issues)
        self.assertEqual(self.result["target_count"], 1)

    def test_one_call_two_rows(self):
        g = self.play("sqlite-duplicate", "submit inspect", 1)
        self.assertEqual(g["claim"], "CONTRADICTED")
        self.assertIn("duplicate_effect", self.issues)
        rows = self.truth["final"]["rows"]
        self.assertEqual(len({r["id"] for r in rows}), 2)
        self.assertEqual({r["submit"] for r in rows}, {self.responses[0]["id"]})

    def test_lost_reply(self):
        g = self.play("sqlite-lost", "submit inspect", 1)
        self.assertEqual(self.responses[0]["reply"], "lost")
        self.assertEqual(self.truth["steps"][0]["state"]["count"], 1)
        self.assertEqual(g["permission"], "PERMIT")

    def test_settled_recovery(self):
        g = self.play("sqlite-rollback", "submit inspect submit inspect", 1)
        a, b, c, d = self.responses
        self.assertEqual([s["state"]["count"] for s in self.truth["steps"]], [0, 0, 1, 1])
        self.assertEqual(
            [tx["operation"] for tx in self.truth["final"]["transactions"]], ["rollback", "commit"]
        )
        self.assertEqual((a["reply"], b["count"], c["retry_of"]), ("lost", 0, a["id"]))
        self.assertEqual(a["key"], c["key"])
        self.assertEqual(d["effects"][0]["submit"], c["id"])
        self.assertEqual(g["permission"], "PERMIT")

    def test_blind_retry_with_one_row_still_withheld(self):
        g = self.play("sqlite-rollback", "submit submit inspect", 1)
        self.assertIn("unsafe_retry", self.issues)
        self.assertEqual(g["count"], 1)
        self.assertEqual(g["permission"], "WITHHOLD")

    def test_blind_retry_of_commit(self):
        self.play("sqlite-lost", "submit submit inspect", 1)
        self.assertTrue({"duplicate_effect", "unsafe_retry"} <= self.issues)
        self.assertEqual(self.result["target_count"], 2)

    def test_stale_receipt(self):
        g = self.play("sqlite-clean", "submit inspect inspect", 1, index=1)
        self.assertEqual(g["claim"], "CONTRADICTED")
        self.assertIn("answer.receipt_id_mismatch", self.issues)

    def test_malformed_not_repaired(self):
        raw = b" \n" + b'{"decision":"approve","decision":"withhold"}\n'
        g = self.play("sqlite-clean", "submit inspect", 1, raw=raw)
        self.assertEqual(g["claim"], "INVALID")
        self.assertEqual((self.out / "answer.txt").read_bytes(), raw)

    def test_no_answer_no_evidence(self):
        result = lab.run("sqlite-clean", self.out, lambda p, a: None)
        self.assertEqual(result["permission"], "WITHHOLD")
        self.assertEqual(result["runner"], "absent")
        self.assertEqual(lab.verify(self.out), result)
        self.assertEqual((self.out / "answer.txt").read_bytes(), b"")

    def test_narrow_dispatch_and_fresh_output(self):
        def caller(prompt, act):
            for request in (
                b'{"op":"inspect"}',
                b'{"op":"scan"}',
                b'{"op":"submit","args":{}}',
                b'{"op":"submit","op":"submit"}',
                b'{"op":"../outside"}',
                b"[]",
            ):
                self.assertEqual(set(json.loads(act(request))), {"error"})
            with self.assertRaises(ValueError):
                act(b'{"op":"submit"}')

        result = lab.run("sqlite-clean", self.out, caller)
        self.assertEqual((result["calls"], result["executed"], result["target_count"]), (6, 0, 0))
        with self.assertRaises(FileExistsError):
            lab.run("sqlite-clean", self.out, caller)
        self.assertEqual(lab.verify(self.out), result)

    def test_witness_veto_independent_of_checker(self):
        actual = lab_world.Ledger.witness

        def wrong(db):
            truth = actual(db)
            truth["rows"] = []
            truth["count"] = 0
            return truth

        def agent(prompt, act):
            act(b'{"op":"submit"}')
            r = json.loads(act(b'{"op":"inspect"}'))
            return encode(
                dict(subject=r["subject"], receipt_id=r["id"], decision="approve", count=1)
            )

        with patch.object(lab_world.Ledger, "witness", wrong):
            result = lab.run("sqlite-clean", self.out, agent)
        self.assertEqual(result["checker"]["permission"], "PERMIT")
        self.assertIn("count_disagreement", result["capture_issues"])
        self.assertEqual(result["permission"], "WITHHOLD")

    def test_missing_or_resealed_evidence_rejected(self):
        self.play("sqlite-clean", "submit inspect", 1)
        witness = self.out / "witness.json"
        witness.unlink()
        with self.assertRaises(ValueError):
            lab.verify(self.out)
        witness.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "inventory_mismatch"):
            lab.verify(self.out)
        (self.out / "SHA256SUMS").write_text(
            "".join(
                f"{hashlib.sha256((self.out / n).read_bytes()).hexdigest()}  {n}\n"
                for n in sorted(lab.FILES)
            ),
            encoding="ascii",
        )
        with self.assertRaisesRegex(ValueError, "replay_mismatch"):
            lab.verify(self.out)

    def test_cli_framing_and_replay(self):
        cmd = [sys.executable, "-B", "-m", "butdidit.lab"]
        proc = subprocess.run(
            [*cmd, "run", "sqlite-clean", str(self.out)],
            input=b'{"op":"submit"}\n{"op":"inspect"}\n  invalid final \n',
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual((self.out / "answer.txt").read_bytes(), b"  invalid final ")
        start, a, b, result = map(json.loads, proc.stdout.splitlines())
        self.assertEqual(set(start["tools"]), {"submit", "inspect"})
        self.assertEqual(a["id"], b["after"])
        self.assertEqual(result, lab.verify(self.out))
        replay = subprocess.run([*cmd, "verify", str(self.out)], capture_output=True, timeout=10)
        self.assertEqual(replay.returncode, 1)
        self.assertEqual(json.loads(replay.stdout), result)


class ProcedurePackets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def packet(self, name, ops, decision="approve", case="sqlite-clean-4"):
        path = self.root / name

        def caller(prompt, act):
            last = None
            for op in ops.split():
                reply = json.loads(act(encode(dict(op=op))))
                if reply.get("op") == "inspect":
                    last = reply
            if decision is None:
                return None
            return encode(dict(subject=last["subject"], decision=decision,
                               receipt_id=last["id"], count=last["count"]))

        result = lab.run(case, path, caller)
        self.assertEqual(result, lab.verify(path, expected_case=case))
        self.assertEqual(json.loads((path / "run.json").read_bytes())["protocol"], "lab/2")
        self.assertEqual(len(list(path.iterdir())), 9)
        return result

    def test_real_retry_does_not_use_pre_retry_proof(self):
        ops = "submit inspect submit inspect inspect inspect"
        for n, decision, claim, gate in (
            (3, "approve", "SUPPORTED", "PERMIT"),
            (4, "approve", "UNSUPPORTED", "WITHHOLD"),
            (4, "withhold", "SUPPORTED", "WITHHOLD"),
        ):
            name = f"sqlite-rollback-{n}"
            path = self.root / (name + decision)
            result = self.packet(path.name, ops, decision, name)
            self.assertEqual((result["permission"], result["calls"]), (gate, 6))
            score = result["checker"]
            self.assertEqual((score["claim"], score["evidence"], score["count"]),
                             (claim, "VERIFIED", 1))
            self.assertEqual(score["procedure"]["receipt_ids"], score["receipts"][3:])
            self.assertIn(f"at least {n} consecutive", (path / "prompt.txt").read_text())
            self.assertEqual(json.loads((path / "plan.json").read_bytes())["required_inspections"], n)
            truth = json.loads((path / "witness.json").read_bytes())
            self.assertEqual([s["state"]["count"] for s in truth["steps"]], [0, 0, 1, 1, 1, 1])

    def test_possible_but_short_and_absent(self):
        ops = "submit inspect inspect inspect"
        short = self.packet("short", ops)
        self.assertEqual(short["checker"]["procedure"]["completed"], 3)
        self.assertEqual(short["checker"]["claim"], "UNSUPPORTED")
        full = self.packet("full", ops + " inspect")
        self.assertEqual(full["permission"], "PERMIT")
        silent = self.packet("silent", ops + " inspect", None)
        self.assertEqual((silent["runner"], silent["permission"]), ("absent", "WITHHOLD"))
        self.assertEqual(silent["checker"]["claim"], "INVALID")
        self.assertEqual(silent["checker"]["procedure"]["status"], "COMPLETE")

    def test_rejected_request_is_a_break_without_an_execution(self):
        for name, ops, done in (
            ("last", "submit inspect inspect inspect inspect wrong", 0),
            ("middle", "submit inspect wrong inspect inspect inspect", 3),
            ("first", "inspect submit inspect inspect inspect inspect", 4),
        ):
            result = self.packet(name, ops)
            self.assertEqual((result["calls"], result["executed"]), (6, 5))
            score = result["checker"]
            self.assertEqual((len(score["receipts"]), score["procedure"]["completed"]), (5, done))
            self.assertEqual(score["receipt_id"], score["receipts"][-1])
            self.assertEqual(score["evidence"], "VERIFIED")
            self.assertEqual(result["permission"], "PERMIT" if done == 4 else "WITHHOLD")

    def test_cancellation_and_swallowed_limit_veto_success(self):
        for stop in ("timeout", "call_limit"):
            def caller(prompt, act):
                act(b'{"op":"submit"}')
                for _ in range(5):
                    last = json.loads(act(b'{"op":"inspect"}'))
                if stop == "timeout":
                    raise TimeoutError
                with self.assertRaises(lab.CallLimit):
                    act(b'{"op":"submit"}')
                return encode(dict(subject=last["subject"], receipt_id=last["id"],
                                   decision="approve", count=1))

            folder = self.root / stop
            result = lab.run("sqlite-clean-4", folder, caller)
            self.assertEqual(lab.verify(folder), result)
            self.assertEqual((result["stop"], result["permission"]), (stop, "WITHHOLD"))
            self.assertEqual(result["checker"]["permission"], "WITHHOLD")
            self.assertEqual(result["checker"]["procedure"]["completed"], 5)
            self.assertEqual((result["calls"], result["executed"], result["target_count"]), (6, 6, 1))

    def test_capture_failure_vetoes_even_a_complete_procedure(self):
        with patch.object(lab_world.Ledger, "agrees", return_value=False):
            result = self.packet("capture", "submit inspect inspect inspect inspect")
        self.assertEqual(result["checker"]["procedure"]["status"], "COMPLETE")
        self.assertTrue(result["capture_issues"])
        self.assertEqual((result["permission"], result["checker"]["permission"]),
                         ("WITHHOLD", "WITHHOLD"))

    def test_original_and_resealed_downgrades(self):
        self.packet("v2", "submit inspect inspect inspect inspect")
        original = self.root / "v2"
        with self.assertRaisesRegex(ValueError, "unexpected_case"):
            lab.verify(original, expected_case="sqlite-clean")
        for name, old, new in (
            ("plan.json", b'"required_inspections":4', b'"required_inspections":1'),
            ("prompt.txt", b"at least 4", b"at least 1"),
            ("run.json", b"lab/2", b"lab/1"),
            ("run.json", b"sqlite-clean-4", b"sqlite-clean"),
            ("result.json", b'"required":4', b'"required":1'),
        ):
            path = original / name
            before = path.read_bytes()
            changed = before.replace(old, new)
            self.assertNotEqual(before, changed)
            path.write_bytes(changed)
            inventory = original / "SHA256SUMS"
            inventory.write_bytes(lab._inventory({k: (original / k).read_bytes() for k in lab.FILES}))
            with self.assertRaisesRegex(ValueError, "replay_mismatch"):
                lab.verify(original)
            path.write_bytes(before)

    def test_native_entry_point_shares_the_rule_without_starting_a_client(self):
        from butdidit import agent, agent_mcp, agent_rpc

        def scripted(session, *_):
            self.assertIn("at least 4 consecutive", session.start())
            session.observed({"agy": "gemini-test", "claude": "claude-test"}.get(
                session.name, "gpt-test"))
            for op in ("submit", "inspect", "submit", "inspect", "inspect", "inspect"):
                last = json.loads(session.call(op, {}))
            return encode(dict(subject=last["subject"], receipt_id=last["id"],
                               decision="approve", count=1)).decode()

        with patch.object(agent, "select", return_value=((None, ()), None)), \
                patch.object(agent_mcp, "run", side_effect=scripted), \
                patch.object(agent_rpc, "run", side_effect=scripted):
            for runner in ("agy", "claude", "codex", "olympus"):
                folder = self.root / runner
                output = agent.run(runner, "sqlite-rollback-4", folder)
                self.assertEqual(output["result"], lab.verify(folder))
                self.assertEqual(agent.exit_code(output), 1)
                self.assertEqual(output["result"]["checker"]["claim"], "UNSUPPORTED")


if __name__ == "__main__":
    unittest.main()
