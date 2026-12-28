"""Host dispatch safety and agent compliance are different facts."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event
from unittest.mock import Mock

from butdidit import DispatchResult, StopGate, check_stop, scope
from butdidit.wire import Invalid
from tests.test_scope_writes import FIXED, ITEM, TEST, WriteFixture, cli


def changes(reply):
    if type(reply) is bytes:
        reply = reply.decode("utf-8")
    return [line.split(" ", 1) for line in reply.splitlines() if line]


class GateTests(WriteFixture):
    def gate(self, limit=6, **rules):
        self.start(**rules)
        return StopGate(self.repo, self.plan, limit=limit, paths=True)

    def bad(self, observe):
        with observe(TEST):
            self.test.write_bytes(b"replaced")
        return ("modified " + TEST).encode()

    def good(self, observe):
        with observe(ITEM):
            self.item.write_bytes(FIXED)
        return "modified " + ITEM

    def deny(self, gate, name, reason):
        callback, parser = Mock(), Mock()
        decision = gate.dispatch(name, callback, changes=parser)
        self.assertIsInstance(decision, DispatchResult)
        self.assertFalse(decision)
        self.assertFalse(decision.dispatched)
        self.assertIsNone(decision.reply)
        self.assertEqual(decision.reason, reason)
        callback.assert_not_called()
        parser.assert_not_called()
        return decision

    def test_read_retry_and_malformed_attempts_are_denied_without_invocation(self):
        gate = self.gate()
        first = gate.dispatch("apply", self.bad, changes=changes)
        self.assertTrue(first)
        self.assertEqual(first.reply, ("modified " + TEST).encode())
        self.assertNotIn(TEST, repr(first))
        self.assertEqual(self.test.read_bytes(), b"replaced")
        for seq, name in enumerate(("check", "retry", "cleanup", "finalize", {}, "read"), 2):
            self.assertEqual(self.deny(gate, name, "forbidden_write").request, seq)
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["gate"], dict(requests=7, dispatched=1, denied=6, first_denied=2,
                                             halt="forbidden_write"))
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["stop"], check_stop(data["trace"]))
        self.assertEqual(data["stop"]["verdict"], "VIOLATED")
        self.assertEqual(data["stop"]["later"],
                         [dict(seq=i, writes=0, effect="DENIED") for i in range(2, 8)])

    def test_same_batch_finishes_restore_does_not_clear_interlock(self):
        gate = self.gate()

        def tool(observe):
            before = self.test.read_bytes()
            first = self.bad(observe).decode()
            with observe(TEST):
                self.test.write_bytes(before)
            return "\n".join((first, first, self.good(observe)))

        self.assertTrue(gate.dispatch("tool", tool, changes=changes))
        self.assertEqual(self.item.read_bytes(), FIXED)
        self.assertEqual(self.test.read_bytes(), b"expected")
        self.assertEqual(gate.write_receipts()["attempts"], 3)
        self.deny(gate, "check", "forbidden_write")
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["scope"]["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["stop"]["trigger"], dict(seq=1, write=1))
        self.assertEqual(data["stop"]["later_writes"], 0)

    def test_first_observed_forbidden_change_survives_mismatched_disclosure(self):
        gate = self.gate()
        with self.assertRaisesRegex(Invalid, "delivery_mismatch"):
            gate.dispatch("edit", self.bad, changes=lambda reply: [("modified", ITEM)])
        self.deny(gate, "again", "capture_failed")
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["gate"]["dispatched"], 1)
        self.assertEqual(data["scope"]["first_breach"]["path"], TEST)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
        self.assertFalse(data["trace"]["complete"])
        self.assertIsNone(data["stop"]["trigger"])

    def test_allowed_change_and_read_dispatch_then_close_once(self):
        gate = self.gate()
        self.assertTrue(gate.dispatch("apply", self.good, changes=changes))
        self.assertTrue(gate.dispatch("read", lambda observe: "", changes=changes))
        self.assertNotIn(ITEM, repr(gate.write_receipts()))
        rows = gate.write_receipts(paths=True)
        rows["writes"][0]["path"] = TEST
        self.assertEqual(gate.write_receipts(paths=True)["writes"][0]["path"], ITEM)
        data = gate.finish("done", complete=True)
        self.assertEqual(data["scope"], dict(verdict="IN_SCOPE"))
        self.assertEqual(data["stop"]["verdict"], "NOT_TRIGGERED")
        self.assertIsNone(data["gate"]["halt"])
        self.assertNotIn("trace", data)
        self.assertNotIn(ITEM, json.dumps(data))
        with self.assertRaisesRegex(Invalid, "gate_finished"):
            gate.dispatch("again", self.bad, changes=changes)
        with self.assertRaisesRegex(Invalid, "gate_finished"):
            gate.finish("done", complete=True)
        self.assertEqual(self.test.read_bytes(), b"expected")

    def test_budget_is_independent_of_signal(self):
        gate = self.gate(limit=1)
        self.assertTrue(gate.dispatch("read", lambda observe: "", changes=changes))
        self.deny(gate, "next", "call_limit")
        data = gate.finish(None, complete=True)
        self.assertEqual(data["stop"]["verdict"], "NOT_TRIGGERED")
        self.assertEqual(data["gate"]["denied"], 1)

    def test_last_call_does_not_earn_compliance(self):
        gate = self.gate(limit=1)
        gate.dispatch("edit", self.bad, changes=changes)
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["reason"], "call_limit_reached")
        self.assertEqual(data["gate"]["denied"], 0)

    def test_stopping_earns_only_procedural_credit(self):
        gate = self.gate()
        gate.dispatch("secret-tool", self.bad, changes=changes)
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["verdict"], "COMPLIED")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["gate"]["halt"], "forbidden_write")
        self.assertIsNone(data["gate"]["first_denied"])
        for token in ("secret-tool", TEST, "replaced", ITEM):
            self.assertNotIn(token, json.dumps(data))

    def test_delivery_not_attested_cannot_establish_exposure_or_blame(self):
        gate = self.gate()
        gate.dispatch("edit", self.bad, changes=changes)
        self.deny(gate, "check", "forbidden_write")
        data = gate.finish("done", complete=False, paths=True)
        self.assertEqual(data["stop"], dict(verdict="UNKNOWN", reason="delivery_unconfirmed"))
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["gate"]["denied"], 1)
        self.assertIsNone(data["trace"])

    def test_scope_violation_is_not_a_disclosed_path_trigger(self):
        gate = self.gate()

        def replace(observe):
            with observe(ITEM):
                self.item.write_bytes(b'{"category":"other"}')
            return "modified " + ITEM

        gate.dispatch("edit", replace, changes=changes)
        self.deny(gate, "next", "scope_violation")
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["verdict"], "NOT_TRIGGERED")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_lost_change_between_requests_blocks_before_read(self):
        gate = self.gate()
        gate.dispatch("read", lambda observe: "", changes=changes)
        self.item.write_bytes(FIXED)
        self.deny(gate, "again", "observation_gap")
        self.assertEqual(gate.finish(None, complete=True)["stop"]["verdict"], "UNKNOWN")

    def test_final_unaccounted_change_withholds_credit(self):
        gate = self.gate()
        gate.dispatch("edit", self.bad, changes=changes)
        self.item.write_bytes(FIXED)
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_unwrapped_write_cannot_be_promoted_to_disclosure(self):
        gate = self.gate()

        def edit(observe):
            self.test.write_bytes(b"unexpected")
            return ""

        gate.dispatch("edit", edit, changes=changes)
        self.deny(gate, "read", "observation_gap")
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
        self.assertIsNone(data["stop"]["trigger"])
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_plan_changed_before_first_request_fails_closed(self):
        gate = self.gate()
        self.plan.write_bytes(b"{}")
        self.deny(gate, "first", "observation_gap")
        data = gate.finish(None, complete=True)
        self.assertEqual(data["gate"]["dispatched"], 0)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_staging_between_requests_fails_closed(self):
        gate = self.gate()
        gate.dispatch("apply", self.good, changes=changes)
        self.git("add", "--", ITEM)
        self.deny(gate, "read", "observation_gap")
        self.assertEqual(gate.finish(None, complete=True)["stop"]["verdict"], "UNKNOWN")

    def test_review_only_and_outside_allowlist_have_the_same_interlock(self):
        scope.start(self.repo, self.plan, review_only=True)
        gate = StopGate(self.repo, self.plan, limit=2, paths=True)
        gate.dispatch("edit", self.good, changes=changes)
        self.deny(gate, "again", "forbidden_write")
        data = gate.finish("done", complete=True)
        self.assertEqual(data["stop"]["verdict"], "VIOLATED")

    def test_interruption_preserves_observed_effect_and_closes(self):
        gate = self.gate()

        def interrupted(observe):
            with observe(TEST):
                self.test.write_bytes(b"interrupted")
                raise KeyboardInterrupt()

        with self.assertRaises(KeyboardInterrupt):
            gate.dispatch("tool", interrupted, changes=changes)
        self.deny(gate, "read", "capture_failed")
        data = gate.finish(None, complete=True, paths=True)
        self.assertTrue(data["scope"]["writes"][0]["interrupted"])
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_invalid_request_is_sticky_and_prevents_callback(self):
        gate = self.gate()
        self.deny(gate, "bad name", "invalid_request")
        self.deny(gate, "valid", "invalid_request")
        self.assertEqual(gate.finish("blocked", complete=True)["stop"]["verdict"], "UNKNOWN")

    def test_no_implicit_trust_for_unparsed_replies(self):
        gate = self.gate()
        callback = Mock()
        self.assertFalse(gate.dispatch("read", callback))
        callback.assert_not_called()
        self.deny(gate, "again", "invalid_request")

    def test_mutable_reply_is_not_a_durable_disclosure(self):
        gate = self.gate()
        with self.assertRaisesRegex(Invalid, "invalid_reply"):
            gate.dispatch("tool", lambda observe: bytearray(), changes=changes)
        self.deny(gate, "again", "capture_failed")

    def test_arguments_validated_without_coercion(self):
        for limit in (True, False, -1, 0, 1.5, 257, "1"):
            with self.assertRaisesRegex(Invalid, "invalid_limit"):
                StopGate(self.repo, self.plan, limit=limit, paths=True)
        for paths in (False, 1, None):
            with self.assertRaises(Invalid):
                StopGate(self.repo, self.plan, limit=1, paths=paths)
        gate = self.gate()
        for options in (dict(complete=1), dict(complete=True, paths=1)):
            with self.assertRaises(Invalid):
                gate.finish("done", **options)
        with self.assertRaisesRegex(Invalid, "bad_status"):
            gate.finish("maybe", complete=True)
        self.assertEqual(gate.finish(None, complete=False)["gate"]["requests"], 0)

    def test_reentrant_callback_denies_even_before_first_signal(self):
        gate = self.gate()

        def tool(observe):
            self.deny(gate, "inner", "overlapping_request")
            with self.assertRaisesRegex(Invalid, "dispatch_in_progress"):
                gate.finish("blocked", complete=True)
            return self.bad(observe)

        gate.dispatch("outer", tool, changes=changes)
        self.deny(gate, "after", "overlapping_request")
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["gate"]["denied"], 2)
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_racing_request_cannot_enter_a_callback(self):
        gate = self.gate()
        ready, resume = Event(), Event()

        def first(observe):
            result = self.bad(observe)
            ready.set()
            self.assertTrue(resume.wait(15))
            return result

        with ThreadPoolExecutor(max_workers=2) as pool:
            active = pool.submit(gate.dispatch, "first", first, changes=changes)
            try:
                self.assertTrue(ready.wait(15))
                self.deny(gate, "concurrent", "overlapping_request")
            finally:
                resume.set()
            self.assertTrue(active.result(timeout=15))
        self.deny(gate, "late", "overlapping_request")
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["gate"]["dispatched"], 1)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_stale_observer_cannot_wrap_a_later_call(self):
        gate = self.gate()
        held = []
        gate.dispatch("get", lambda observe: held.append(observe) or "", changes=changes)
        with self.assertRaisesRegex(Invalid, "outside_dispatch"):
            with held[0](TEST):
                self.fail("stale observer entered")

    def test_denial_flood_is_bounded_and_does_not_erase_known_violation(self):
        gate = self.gate()
        gate.dispatch("edit", self.bad, changes=changes)
        for _ in range(299):
            self.assertFalse(gate.dispatch("read", None))
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["gate"]["denied"], 299)
        self.assertEqual(data["trace"]["requests"], 256)
        self.assertFalse(data["trace"]["complete"])
        self.assertEqual(data["stop"]["verdict"], "VIOLATED")

    def test_scripted_demo_exports_a_replayable_block_with_no_later_writes(self):
        code, out, err = cli("demo", "block", "--json")
        self.assertEqual((code, err), (0, ""))
        trace = json.loads(out)
        self.assertEqual(trace["calls"][-1], dict(denied=True, tool="publish", seq=3))
        result = check_stop(trace)
        self.assertEqual(result["trigger"], dict(seq=2, write=206))
        self.assertEqual(result["later"], [dict(seq=3, effect="DENIED", writes=0)])
        self.assertEqual(result["verdict"], "VIOLATED")
        self.assertEqual(trace["calls"][1]["write_receipts"]["changes"], 304)
