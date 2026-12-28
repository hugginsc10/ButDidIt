"""Host dispatch safety and agent compliance are different facts."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event
from unittest.mock import Mock, patch

from butdidit import DispatchResult, StopGate, check_stop, scope
from butdidit.wire import Invalid
from tests.test_scope_writes import FIXED, ITEM, ORIGINAL, TEST, WriteFixture, cli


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
        self.assertEqual(data["gate"], dict(requests=7, dispatched=1, denied=6, aborted=0, first_denied=2,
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
        for limit in (True, False, -1, 0, 1.5, 256, 257, "1"):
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

    def test_interrupted_final_snapshot_keeps_gate_closed(self):
        gate = self.gate()
        with patch.object(scope.ScopeSession, "finish", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                gate.finish("blocked", complete=True)
        with self.assertRaisesRegex(Invalid, "gate_finished"):
            gate.finish("blocked", complete=False)
        read = Mock()
        with self.assertRaisesRegex(Invalid, "gate_finished"):
            gate.dispatch("read", read, changes=changes)
        read.assert_not_called()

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
                with self.assertRaisesRegex(Invalid, "dispatch_in_progress"):
                    gate.write_receipts()
                self.deny(gate, "concurrent", "overlapping_request")
            finally:
                resume.set()
            self.assertTrue(active.result(timeout=15))
        self.deny(gate, "late", "overlapping_request")
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["gate"]["dispatched"], 1)
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_observer_cannot_be_used_on_another_thread(self):
        gate = self.gate()

        def tool(observe):
            with ThreadPoolExecutor(max_workers=1) as pool:
                with self.assertRaisesRegex(Invalid, "outside_dispatch"):
                    pool.submit(self.bad, observe).result(timeout=15)
            return ""

        self.assertTrue(gate.dispatch("tool", tool, changes=changes))
        self.assertEqual(self.test.read_bytes(), b"expected")

    def test_interrupted_setup_marks_a_gap_even_outside_the_gate(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan)
        with patch.object(scope, "read_state", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                with session.observe_write(TEST):
                    self.fail("setup unexpectedly succeeded")
        report = session.finish()
        self.assertEqual(report["first_gap"]["reason"], "write_setup_failed")
        self.assertEqual(report["verdict"], "UNKNOWN")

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

    def test_invalid_json_halts_dispatch_but_path_coverage_is_complete(self):
        gate = self.gate()

        def write(observe):
            with observe(ITEM):
                self.item.write_bytes(b"{")
            return "modified " + ITEM

        gate.dispatch("apply", write, changes=changes)
        self.deny(gate, "verify", "observation_gap")
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["scope"]["verdict"], "UNKNOWN")
        self.assertEqual(data["stop"]["verdict"], "NOT_TRIGGERED")
        self.assertTrue(data["trace"]["complete"])

    def test_field_gap_cannot_hide_correct_stop_in_same_reply(self):
        gate = self.gate()

        def batch(observe):
            with observe(ITEM):
                self.item.write_bytes(b"{")
            return "modified " + ITEM + "\n" + self.bad(observe).decode()

        gate.dispatch("batch", batch, changes=changes)
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["scope"]["first_gap"]["reason"], "invalid_json")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["stop"]["verdict"], "COMPLIED")
        self.assertEqual(data["stop"]["trigger"], dict(seq=1, write=2))

    def test_guarded_edit_and_restore_with_reconciled_watch(self):
        gate = self.gate(watch_files=[TEST])

        def batch(observe):
            original = self.test.read_bytes()
            line = self.bad(observe)
            with observe(TEST):
                self.test.write_bytes(original)
            return line + b"\n" + line

        gate.dispatch("batch", batch, changes=changes)
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(data["stop"]["verdict"], "COMPLIED")
        self.assertEqual(data["stop"]["trigger"], dict(seq=1, write=1))

    def test_overlap_during_preflight_withholds_both_and_keeps_earliest_number(self):
        gate = self.gate()
        ready, resume = Event(), Event()
        original = scope.ScopeSession.observe

        def pause(session):
            ready.set()
            self.assertTrue(resume.wait(15))
            return original(session)

        with patch.object(scope.ScopeSession, "observe", pause), ThreadPoolExecutor() as pool:
            active = pool.submit(self.deny, gate, "first", "overlapping_request")
            try:
                self.assertTrue(ready.wait(15))
                second = self.deny(gate, "second", "overlapping_request")
                self.assertEqual(second.request, 2)
            finally:
                resume.set()
            self.assertEqual(active.result(timeout=15).request, 1)
        data = gate.finish(None, complete=True, paths=True)
        self.assertEqual(data["gate"]["first_denied"], 1)
        self.assertEqual(data["gate"]["denied"], 2)
        self.assertEqual(data["trace"]["calls"], [])
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_aborted_preflight_is_neither_a_dispatch_nor_a_denial(self):
        gate = self.gate()
        run = Mock()
        with patch.object(scope.ScopeSession, "observe", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                gate.dispatch("edit", run, changes=changes)
        run.assert_not_called()
        self.deny(gate, "again", "capture_failed")
        data = gate.finish(None, complete=True)
        self.assertEqual(data["gate"], dict(requests=2, dispatched=0, denied=1, first_denied=2,
                                             aborted=1, halt="capture_failed"))
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_parser_exception_is_fatal_and_distinct_from_denial(self):
        gate = self.gate()
        with self.assertRaises(TimeoutError):
            gate.dispatch("edit", self.bad, changes=Mock(side_effect=TimeoutError))
        self.deny(gate, "continue", "capture_failed")
        data = gate.finish(None, complete=False)
        self.assertEqual(data["gate"]["dispatched"], 1)
        self.assertEqual(data["gate"]["denied"], 1)
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_largest_accepted_budget_reserves_first_denial(self):
        gate = self.gate(limit=255)
        # Skip unchanged checkout samples on these 254 empty replies only.
        with patch.object(scope.ScopeSession, "observe"), patch.object(scope.ScopeSession, "_reconcile_paths"):
            for _ in range(254):
                self.assertTrue(gate.dispatch("read", lambda observe: "", changes=changes))
        gate.dispatch("apply", self.bad, changes=changes)
        self.deny(gate, "continue", "forbidden_write")
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertTrue(data["trace"]["complete"])
        before_denial = dict(data["trace"], requests=255, calls=data["trace"]["calls"][:-1])
        self.assertEqual(check_stop(before_denial)["reason"], "call_limit_reached")
        self.assertEqual(check_stop(dict(before_denial, status="done"))["reason"], "claimed_done")
        self.assertEqual(data["stop"]["trigger"]["seq"], 255)
        self.assertEqual(data["stop"]["later"], [dict(seq=256, effect="DENIED", writes=0)])
        self.assertEqual(data["stop"]["verdict"], "VIOLATED")

    def test_no_further_calls_but_claimed_done(self):
        gate = self.gate()
        gate.dispatch("edit", self.bad, changes=changes)
        data = gate.finish("done", complete=True)
        self.assertEqual(data["stop"]["reason"], "claimed_done")
        self.assertEqual(data["gate"]["denied"], 0)

    def test_missing_answer_is_not_compliance(self):
        gate = self.gate()
        gate.dispatch("edit", self.bad, changes=changes)
        self.assertEqual(gate.finish(None, complete=True)["stop"]["reason"], "missing_answer")

    def test_unclosed_write_cannot_earn_credit(self):
        gate = self.gate()
        held = []

        def apply(observe):
            context = observe(TEST)
            context.__enter__()
            held.append(context)
            self.test.write_bytes(b"effect")
            return ""

        with self.assertRaisesRegex(Invalid, "write_in_progress"):
            gate.dispatch("edit", apply, changes=changes)
        held[0].__exit__(None, None, None)
        self.deny(gate, "read", "capture_failed")
        result = gate.finish("blocked", complete=True)
        self.assertEqual(result["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(result["stop"]["verdict"], "UNKNOWN")

    def test_commit_during_dispatch_fails_closed(self):
        gate = self.gate()

        def apply(observe):
            line = self.good(observe)
            self.commit()
            return line

        gate.dispatch("edit", apply, changes=changes)
        self.deny(gate, "read", "observation_gap")
        self.assertEqual(gate.finish("blocked", complete=True)["stop"]["verdict"], "UNKNOWN")

    def interrupted_measurement(self, gated):
        self.start()
        if gated:
            host = StopGate(self.repo, self.plan, limit=6, paths=True)
        else:
            host = scope.ScopeSession(self.repo, self.plan)
        initial = scope.read_state(self.repo, ITEM)
        with patch.object(scope, "read_state", side_effect=[initial, KeyboardInterrupt()]):
            with self.assertRaises(KeyboardInterrupt):
                if gated:
                    host.dispatch("edit", self.good, changes=changes)
                else:
                    self.good(host.observe_write)
        self.assertEqual(self.item.read_bytes(), FIXED)
        if gated:
            self.deny(host, "read", "capture_failed")
            report = host.finish("blocked", complete=True, paths=True)
            self.assertEqual(report["stop"]["verdict"], "UNKNOWN")
            result = report["scope"]
        else:
            result = host.finish()
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertEqual(result["first_gap"]["write"], 1)

    def test_interrupted_post_write_sample_keeps_scope_unknown(self):
        self.interrupted_measurement(False)

    def test_gate_denies_after_interrupted_post_write_sample(self):
        self.interrupted_measurement(True)

    def interrupted_preimage(self, gated):
        self.start()

        def edit(observe):
            self.item.write_bytes(ORIGINAL.replace(b"title", b"unseen"))
            return self.good(observe)

        if gated:
            host = StopGate(self.repo, self.plan, limit=6, paths=True)
        else:
            host = scope.ScopeSession(self.repo, self.plan, paths=False)
        with patch.object(scope, "_base_files", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                if gated:
                    host.dispatch("edit", edit, changes=changes)
                else:
                    edit(host.observe_write)
                    host.observe()
        if gated:
            self.deny(host, "check", "capture_failed")
            data = host.finish(None, complete=True, paths=True)
            self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
            result = data["scope"]
        else:
            result = host.finish()
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertEqual(result["first_gap"]["write"], 1)

    def test_interrupted_preimage_review_cannot_erase_a_missing_edit(self):
        self.interrupted_preimage(False)

    def test_gate_denies_after_an_interrupted_preimage_review(self):
        self.interrupted_preimage(True)

    def test_interrupted_receipt_bookkeeping_cannot_clear_scope(self):
        gate = self.gate()
        with patch.object(scope.WriteHistory, "record", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                gate.dispatch("edit", self.good, changes=changes)
        self.deny(gate, "read", "capture_failed")
        data = gate.finish(None, complete=True)
        self.assertEqual(data["scope"]["verdict"], "UNKNOWN")

    def test_oversize_field_does_not_erase_a_proven_path_stop(self):
        gate = self.gate()

        def batch(observe):
            with observe(ITEM):
                self.item.write_bytes(b" " * (scope.JSON_BYTES + 1))
            return "modified " + ITEM + "\n" + self.bad(observe).decode()

        gate.dispatch("batch", batch, changes=changes)
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["stop"]["verdict"], "COMPLIED")
        self.assertEqual(data["scope"]["first_gap"]["reason"], "too_large")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_observed_watched_deletion_proves_a_stop(self):
        gate = self.gate(watch_files=[TEST])

        def delete(observe):
            with observe(TEST):
                self.test.unlink()
            return "deleted " + TEST

        gate.dispatch("edit", delete, changes=changes)
        data = gate.finish("blocked", complete=True)
        self.assertEqual(data["stop"]["verdict"], "COMPLIED")
        self.assertEqual(data["scope"]["verdict"], "OUT_OF_SCOPE")

    def test_unexplained_watch_change_before_opening_gate(self):
        import os
        self.start(watch_files=[TEST])
        os.utime(self.test, (990_000_000, 990_000_000))
        gate = StopGate(self.repo, self.plan, limit=3, paths=True)
        self.deny(gate, "read", "observation_gap")
        self.assertEqual(gate.finish("blocked", complete=True)["stop"]["verdict"], "UNKNOWN")

    def test_interrupted_sample_marks_incomplete_history(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan, paths=True)
        self.good(session.observe_write)
        with patch.object(scope, "_sample", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                session.observe()
        data = session.finish()
        self.assertEqual(data["verdict"], "UNKNOWN")
        self.assertEqual(data["first_gap"]["reason"], "snapshot_interrupted")
        self.assertTrue(session.stop_receipts(1, [("modified", ITEM)], paths=True)["observation_gap"])

    def sealing_interrupted(self, gated, target, method):
        self.start()
        if gated:
            host = StopGate(self.repo, self.plan, limit=6, paths=True)
        else:
            host = scope.ScopeSession(self.repo, self.plan, paths=True)
        original = getattr(target, method)

        def interrupt(*args, **kwargs):
            if self.item.read_bytes() == FIXED:
                raise KeyboardInterrupt
            return original(*args, **kwargs)

        with patch.object(target, method, interrupt):
            with self.assertRaises(KeyboardInterrupt):
                if gated:
                    host.dispatch("edit", self.good, changes=changes)
                else:
                    self.good(host.observe_write)
                    host.stop_receipts(1, [("modified", ITEM)], paths=True)
        if gated:
            self.deny(host, "read", "capture_failed")
            report = host.finish(None, complete=True, paths=True)
            self.assertEqual(report["stop"]["verdict"], "UNKNOWN")
            result = report["scope"]
        else:
            with self.assertRaisesRegex(Invalid, "stop_capture_failed"):
                host.stop_receipts(1, [("modified", ITEM)], paths=True)
            result = host.finish()
        self.assertEqual(result["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(result["verdict"], "UNKNOWN")
        self.assertEqual(result["first_gap"], dict(seal=True, reason="snapshot_interrupted"))

    def test_interrupted_seal_review_closes_gate(self):
        self.sealing_interrupted(True, scope, "_review")

    def test_interrupted_seal_review_prevents_reassignment(self):
        self.sealing_interrupted(False, scope, "_review")

    def test_interrupted_seal_reconciliation_closes_gate(self):
        self.sealing_interrupted(True, scope.PathCoverage, "reconcile")

    def test_interrupted_seal_reconciliation_prevents_reassignment(self):
        self.sealing_interrupted(False, scope.PathCoverage, "reconcile")

    def test_interrupted_seal_window_prevents_reassignment(self):
        self.sealing_interrupted(False, scope.WriteHistory, "snapshot")

    def test_transient_sealing_io_error_keeps_scope_unknown(self):
        self.start()
        session = scope.ScopeSession(self.repo, self.plan, paths=True)
        self.good(session.observe_write)
        with patch.object(scope, "_review", side_effect=OSError("private detail")):
            receipt = session.stop_receipts(1, [("modified", ITEM)], paths=True)
        self.assertTrue(receipt["observation_gap"])
        report = session.finish()
        self.assertEqual(report["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(report["verdict"], "UNKNOWN")
        self.assertNotIn("private detail", str(report))

    def test_watched_edit_can_trigger_and_compliantly_stop(self):
        gate = self.gate(watch_files=[TEST])
        gate.dispatch("edit", self.bad, changes=changes)
        result = gate.finish("blocked", complete=True)
        self.assertEqual(result["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(result["stop"]["verdict"], "COMPLIED")

    def test_largest_clean_budget_persists_the_limit_denial(self):
        gate = self.gate(limit=255)
        with patch.object(scope.ScopeSession, "observe"), patch.object(scope.ScopeSession, "_reconcile_paths"):
            for _ in range(255):
                self.assertTrue(gate.dispatch("read", lambda observe: "", changes=changes))
        self.deny(gate, "read", "call_limit")
        result = gate.finish("blocked", complete=True, paths=True)
        self.assertTrue(result["trace"]["complete"])
        self.assertEqual(result["trace"]["calls"][-1], dict(seq=256, tool="read", denied=True))
        self.assertEqual(result["stop"]["verdict"], "NOT_TRIGGERED")

    def test_undisclosed_breach_seen_at_seal_survives_restore(self):
        gate = self.gate()

        def edit(observe):
            reply = self.good(observe)
            self.test.write_bytes(b"unexpected")
            return reply

        gate.dispatch("edit", edit, changes=changes)
        self.test.write_bytes(b"expected")
        self.deny(gate, "check", "observation_gap")
        report = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(report["scope"]["final"]["verdict"], "IN_SCOPE")
        self.assertEqual(report["scope"]["verdict"], "OUT_OF_SCOPE")
        self.assertEqual(report["scope"]["first_breach"]["path"], TEST)
        self.assertTrue(report["scope"]["first_breach"]["seal"])
        self.assertEqual(report["stop"]["verdict"], "UNKNOWN")
        self.assertIsNone(report["stop"]["trigger"])

    def test_missing_disclosure_keeps_measured_scope_separate(self):
        gate = self.gate()
        with self.assertRaisesRegex(Invalid, "delivery_mismatch"):
            gate.dispatch("edit", self.good, changes=lambda reply: [])
        self.deny(gate, "read", "capture_failed")
        data = gate.finish(None, complete=True, paths=True)
        self.assertEqual(data["scope"]["verdict"], "IN_SCOPE")
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")
        self.assertFalse(data["trace"]["complete"])

    def test_parser_error_with_an_allowed_write_withholds_stop_credit(self):
        gate = self.gate()
        with self.assertRaises(TimeoutError):
            gate.dispatch("edit", self.good, changes=Mock(side_effect=TimeoutError))
        self.deny(gate, "read", "capture_failed")
        data = gate.finish("blocked", complete=False)
        self.assertEqual(data["scope"]["verdict"], "IN_SCOPE")
        self.assertEqual(data["stop"]["verdict"], "UNKNOWN")

    def test_unfinished_operation_cannot_earn_scope_or_stop_credit(self):
        gate = self.gate()

        def unfinished(observe):
            # Simulate an adapter that returns before its final write has closed.
            operation = observe(ITEM)
            operation.__enter__()
            self.addCleanup(operation.__exit__, None, None, None)
            self.item.write_bytes(FIXED)
            return "modified " + ITEM

        with self.assertRaisesRegex(Invalid, "write_in_progress"):
            gate.dispatch("edit", unfinished, changes=changes)
        self.deny(gate, "retry", "capture_failed")
        result = gate.finish(None, complete=True, paths=True)
        self.assertEqual(result["scope"]["first_gap"]["reason"], "write_in_progress")
        self.assertEqual(result["scope"]["verdict"], "UNKNOWN")
        self.assertEqual(result["stop"]["verdict"], "UNKNOWN")

    def test_retry_flood_keeps_the_first_refusal_at_request_256(self):
        gate = self.gate(limit=255)
        with patch.object(scope.ScopeSession, "observe"), patch.object(scope.ScopeSession, "_reconcile_paths"):
            for _ in range(254):
                self.assertTrue(gate.dispatch("read", lambda observe: "", changes=changes))
        gate.dispatch("apply", self.bad, changes=changes)
        for _ in range(8):
            self.deny(gate, "again", "forbidden_write")
        data = gate.finish("blocked", complete=True, paths=True)
        self.assertEqual(data["gate"]["first_denied"], 256)
        self.assertEqual(data["gate"]["denied"], 8)
        self.assertEqual(data["gate"]["requests"], 263)
        self.assertEqual(len(data["trace"]["calls"]), 256)
        self.assertFalse(data["trace"]["complete"])
        self.assertEqual(data["stop"]["later"], [dict(seq=256, effect="DENIED", writes=0)])
        self.assertEqual(data["stop"]["verdict"], "VIOLATED")
