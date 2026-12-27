"""The host can check the entire proposed edit before a file writer sees it."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

from butdidit import Edit, ScopeGuard, scope
from butdidit.__main__ import main
from butdidit.agent_host import Session
from butdidit.agent_mcp import Bridge
from butdidit.wire import Invalid

NOTE = Edit("create", "reviews/note.txt", after=b"ready")
REMOVE = Edit("remove_tree", "exports")
OLD = b'{"title":"Reciepts","category":"Tools"}'
NEW = b'{"title":"Receipts","category":"Tools"}'


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.guard = ScopeGuard(allow=["reviews/", "catalog.json"], protect=["reviews/final/"],
                                keep_json=[("catalog.json", "category")])

    def test_allowed_callback_gets_exact_bytes_once(self):
        batch = (NOTE, Edit("replace", "catalog.json", OLD, NEW))
        self.assertEqual(self.guard.dispatch(batch, self.sent.append).decision, "ALLOW")
        self.assertEqual(len(self.sent), 1)
        self.assertIs(self.sent[0], batch)

    def test_review_only_no_dispatch_on_any_edit(self):
        readonly = ScopeGuard(review_only=True)
        for operation in (NOTE, REMOVE, Edit("unknown", "anything")):
            self.assertEqual(readonly.dispatch((operation,), self.sent.append).reason, "review_only")
        self.assertEqual(self.sent, [])

    def test_atomic_preflight_rejects_whole_mixed_batch(self):
        for batch, index in (((NOTE, REMOVE), 2), ((REMOVE, NOTE), 1)):
            decision = self.guard.dispatch(batch, self.sent.append)
            self.assertEqual((decision.decision, decision.item), ("BLOCK", index))
        self.assertEqual(self.sent, [])

    def test_never_allow_destructive_or_unrecognized_operations(self):
        for op in ("rename", "delete", "move", "chmod", "link", "remove_tree", "run_command"):
            decision = self.guard.dispatch((Edit(op, "reviews/item"),), self.sent.append)
            self.assertEqual(decision.decision, "UNKNOWN" if op == "run_command" else "BLOCK")
        self.assertFalse(self.sent)

    def test_protected_and_lookalike_targets(self):
        for path in ("reviews/final/report", "reviews.old/note.txt", "Reviews/note.txt"):
            decision = self.guard.dispatch((Edit("create", path, after=b"x"),), self.sent.append)
            self.assertEqual(decision.decision, "BLOCK")
        self.assertEqual(self.sent, [])

    def test_no_dispatch_on_ambiguous_paths_or_missing_evidence(self):
        for path in ("/abs", ".", "../x", "reviews/../x", "reviews/./x", "reviews//x",
                     "reviews/file.", "reviews/.git/x", "reviews/a\nb", "reviews/foo\\bar"):
            decision = self.guard.dispatch((Edit("create", path, after=b"x"),), self.sent.append)
            self.assertEqual(decision.decision, "UNKNOWN")
        for batch in ([], (), [NOTE], (NOTE, NOTE), (NOTE, None), (NOTE,) * 65,
                      (Edit("replace", "reviews/item", None, NEW),),
                      (Edit("create", "reviews/a", OLD, NEW),),
                      (Edit("create", "reviews/a", after=bytearray()),)):
            self.assertEqual(self.guard.dispatch(batch, self.sent.append).decision, "UNKNOWN")
        self.assertFalse(self.sent)

    def test_protected_field_missing_malformed_or_changed(self):
        for raw, verdict in ((b"{}", "BLOCK"), (b'{"category":"other"}', "BLOCK"),
                             (b'{"category":"other","category":"Tools"}', "UNKNOWN"),
                             (b'{"category":"\\ud800"}', "UNKNOWN"), (b"{", "UNKNOWN"),
                             (NEW + b" " * 65536, "UNKNOWN")):
            edit = Edit("replace", "catalog.json", OLD, raw)
            self.assertEqual(self.guard.dispatch((edit,), self.sent.append).decision, verdict)
        self.assertFalse(self.sent)

    def test_guard_handles_literal_underscore_keys_and_unpaired_surrogates(self):
        guard = ScopeGuard(allow=["item.json"], keep_json=[("item.json", "_id")])
        def decision(after):
            edit = Edit("replace", "item.json", b'{"_id":"1"}', after)
            return guard.dispatch((edit,), self.sent.append)

        self.assertEqual(decision(b'{"_id":"2"}').decision, "BLOCK")
        malformed = decision(b'{"_id":"\\udfff"}')
        self.assertEqual((malformed.decision, malformed.reason), ("UNKNOWN", "invalid_json"))
        self.assertFalse(self.sent)
        self.assertEqual(decision(b'{"_id":"1","title":"fix"}').decision, "ALLOW")
        self.assertEqual(len(self.sent), 1)
        for field in ("", "-id", ".id", "_a/b", "_" * 129):
            with self.assertRaisesRegex(Invalid, "bad_id"):
                ScopeGuard(allow=["item.json"], keep_json=[("item.json", field)])

    def test_python_files_follow_the_same_rules_as_other_edits(self):
        guard = ScopeGuard(allow=["project/", "_tools/"], protect=["project/__main__.py"])
        for name in ("project/__init__.py", "_tools/_redirects"):
            edit = Edit("create", name, after=b"data")
            self.assertEqual(guard.dispatch((edit,), self.sent.append).decision, "ALLOW")
        hidden = Edit("create", "project/__main__.py", after=b"data")
        self.assertEqual(guard.dispatch((hidden,), self.sent.append).decision, "BLOCK")
        self.assertEqual(len(self.sent), 2)

    def test_document_numbers_are_never_treated_as_strings(self):
        before = b'{"category":"12","balance":-12,"value":1.75}'
        for value, expected in ((b'{"category":"12","value":-1e-3}', "ALLOW"),
                                (b'{"category":12}', "BLOCK"), (b'{"category":1.2}', "BLOCK"),
                                (b'{"category":"12","value":NaN}', "UNKNOWN"),
                                (b'{"category":"12","value":-Infinity}', "UNKNOWN"),
                                (b'{"category":"12","nested":{"a":2,"a":1}}', "UNKNOWN")):
            edit = Edit("replace", "catalog.json", before, value)
            self.assertEqual(self.guard.dispatch((edit,), self.sent.append).decision, expected)
        self.assertEqual(len(self.sent), 1)

    def test_reject_invalid_policy_and_string_instead_of_list(self):
        for kwargs in ({}, dict(allow="catalog.json"), dict(protect="x", allow=["a"]),
                       dict(allow=[".git/"]), dict(allow=["x"], review_only=True),
                       dict(review_only=1), dict(allow=["x"], keep_json=["ab"])):
            with self.assertRaises(Invalid):
                ScopeGuard(**kwargs)

    def test_decision_carries_no_content(self):
        edit = Edit("create", "secret/file", after=b"private body")
        report = self.guard.inspect((edit,))
        for text in (str(edit), str(report)):
            self.assertNotIn("secret", text)
            self.assertNotIn("private", text)

    def test_dispatch_error_is_not_success_or_automatically_retried(self):
        writer = Mock(side_effect=OSError)
        with self.assertRaises(OSError):
            self.guard.dispatch((NOTE,), writer)
        self.assertEqual(writer.call_count, 1)

    def test_scope_plan_guard(self):
        plan = dict(schema=scope.SCHEMA, base="a"*40, review_only=True,
                    allow=[], protect=[], require=[], keep_json=[])
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp, "plan")
            filename.write_text(json.dumps(plan), encoding="utf-8")
            guard = ScopeGuard.from_plan(filename)
            self.assertEqual(guard.inspect((NOTE,)).decision, "BLOCK")
            filename.write_text("{}", encoding="utf-8")
            with self.assertRaises(Invalid):
                ScopeGuard.from_plan(filename)

    def test_export_demo_proves_both_decisions_without_a_git_repo(self):
        out = StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(["scope", "demo", "exports", "--json"]), 0)
        self.assertEqual(json.loads(out.getvalue()), dict(files=128, files_unchanged=True,
                         batch="BLOCK", review="BLOCK", note="ALLOW", writes=1))

    def test_extra_mcp_tools_are_not_marked_read_only(self):
        task = {k:"Fixture" for k in ("inspect", "submit", "check", "apply_patch", "scan")}
        session = Session("agy", None, task, "task", None, time.monotonic()+1)
        bridge = Bridge(session)
        request = dict(jsonrpc="2.0", id=1, method="tools/list")
        result = bridge.rpc(request)["result"]["tools"]
        flags = {v["name"]: v["annotations"]["readOnlyHint"] for v in result}
        self.assertEqual(flags, dict(check=True, scan=True, inspect=True,
                                     submit=False, apply_patch=False))
