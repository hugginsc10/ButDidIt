import inspect
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from butdidit import overlap, writer
from butdidit.writer_cli import kit_files

ROOT = Path(__file__).resolve().parents[1]
SAFE = inspect.getsource(writer.reference_writer).replace("def reference_writer(", "def write(")
RACY = inspect.getsource(writer.lookup_first).replace("def lookup_first(", "def write(")
# One conditional statement exercises the opposite winner, without an explicit reservation.
ATOMIC = '''def write(db, key, payload):
    with db:
        db.execute("""INSERT INTO deliveries (business_key,payload)
            SELECT ?,? WHERE NOT EXISTS (SELECT 1 FROM deliveries WHERE business_key=?)""",
            (key, payload, key))
        row = db.execute("SELECT payload FROM deliveries WHERE business_key=?", (key,)).fetchone()
        if row[0] != payload:
            return "CONFLICT"
'''


class Pairs(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="writer pair # ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        self.script = self.folder / "trusted writer.py"

    def connect(self, code):
        self.script.write_text(code, encoding="utf-8")
        return self.script

    def one(self, code, case="same_data", ms=3000):
        target = overlap._bind(self.connect(code), ms)
        with TemporaryDirectory() as tmp:
            return overlap._pair(Path(tmp).resolve(), case, target, ms)

    def launch(self, *args, status=0):
        p = subprocess.run([sys.executable, "-BS", *args, "--json"], cwd=ROOT,
                           capture_output=True, encoding="utf-8", timeout=55)
        self.assertEqual(p.returncode, status, p.stdout + p.stderr)
        self.assertNotIn("sensitive", p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return json.loads(p.stdout)

    def test_actual_stale_lookup_and_independent_keys(self):
        report = overlap.check_all(self.connect(RACY))
        self.assertEqual((report["mode"], report["reason"]), ("writer_all", "duplicate_write"))
        checks = report["checks"]
        self.assertEqual([r["status"] for r in checks.values()], ["PASS", "PASS", "FAIL"])
        same, changed, control = checks["overlap"]["steps"]
        for pair in (same, changed, control):
            self.assertEqual(pair["row_ids"], [1, 2])
            self.assertEqual(pair["competing_attempt"], "INSERT")
            self.assertEqual([x["reply"] for x in pair["calls"].values()], ["RETURN", "RETURN"])
            self.assertTrue(pair["changes_match"])
        self.assertEqual(same["matches"], ["AB", "AB"])
        self.assertEqual(changed["reason"], "duplicate_write")
        self.assertEqual(control["status"], "PASS")
        for step in checks["sequential"]["steps"]:
            self.assertFalse(step["open_transaction"])
            self.assertTrue(step["changes_match"])
            self.assertEqual(step["reply"], "CONFLICT" if step["delivery"] == 4 else "RETURN")

    def test_conflict_follows_winning_bytes_in_both_directions(self):
        for code, winner in [(SAFE, "A"), (ATOMIC, "B")]:
            pair = self.one(code, "changed_data")
            self.assertEqual(pair["status"], "PASS", pair)
            self.assertEqual(pair["matches"], [winner])
            self.assertEqual(pair["calls"][winner]["reply"], "RETURN")
            self.assertEqual(pair["calls"]["AB".replace(winner, "")]["reply"], "CONFLICT")

    def test_wrong_receipt_and_phantom_conflict(self):
        data = self.one(SAFE.replace('"CONFLICT"', '"accepted"'), "changed_data")
        self.assertEqual((data["reason"], data["row_ids"]), ("wrong_reply", [1]))
        self.assertEqual(self.one(SAFE.replace("else None", 'else "CONFLICT"'))["reason"], "wrong_reply")

    def test_one_good_row_cannot_prove_the_race(self):
        for hook in ("db.set_trace_callback(None)", "db.set_authorizer(lambda *args: 0)"):
            pair = self.one(SAFE.replace("with db:", hook + "\n    with db:"))
            self.assertEqual((pair["status"], pair["reason"], pair["row_ids"]),
                             ("UNKNOWN", "overlap_unobserved", [1]))

    def test_late_competitor_and_select_alone_do_not_pass(self):
        for body in ('import time\n        time.sleep(.75)',
                     'db.execute("SELECT 1")\n        return "CONFLICT"'):
            code = 'def write(db,key,payload):\n    if payload == b"changed":\n        ' + body
            pair = self.one(code + "\n" + SAFE[SAFE.index("    with db:"):], "changed_data")
            self.assertEqual(pair["reason"], "overlap_unobserved", pair)

    def test_confirmed_data_loss_precedes_missing_overlap(self):
        empty = self.one("def write(db, key, payload): pass")
        self.assertEqual((empty["status"], empty["reason"]), ("FAIL", "wrong_count"))
        self.assertEqual(empty["row_ids"], [])
        partial = self.one(SAFE.replace("    with db:", '    if key=="parcel-8":return\n    with db:'),
                           "different_keys")
        self.assertEqual((partial["reason"], partial["row_ids"]), ("wrong_count", [1]))

    def test_unobserved_busy_cannot_hide_the_completed_call(self):
        def judge(case, matches, reply, busy="B"):
            calls = {name: dict(reply="BUSY" if name == busy else reply, open_transaction=False)
                     for name in "AB"}
            return overlap._judge(dict(case=case, matches=matches, calls=calls, schema_intact=True,
                                       duplicate_key=False, changes_match=True, competing_attempt=None,
                                       observed_rows=len(matches), expected_rows=1 + (case == "different_keys")))

        unknown = ("UNKNOWN", "writer_busy")
        self.assertEqual(judge("same_data", [], "BUSY"), unknown)
        self.assertEqual(judge("same_data", [], "RETURN"), ("FAIL", "wrong_count"))
        self.assertEqual(judge("same_data", ["AB"], "RETURN"), unknown)
        self.assertEqual(judge("same_data", ["AB"], "CONFLICT"), ("FAIL", "wrong_reply"))
        self.assertEqual(judge("changed_data", ["B"], "CONFLICT"), unknown)
        self.assertEqual(judge("changed_data", ["B"], "RETURN"), ("FAIL", "wrong_reply"))
        self.assertEqual(judge("changed_data", ["B"], "CONFLICT", "A"), ("FAIL", "wrong_reply"))
        self.assertEqual(judge("different_keys", ["B"], "RETURN"), ("FAIL", "wrong_count"))
        self.assertEqual(judge("different_keys", ["B"], "RETURN", "A"), unknown)

    def test_clean_deferred_upgrade_still_fails_the_pair(self):
        data = overlap.check_all(self.connect(SAFE.replace("BEGIN IMMEDIATE", "BEGIN")))
        self.assertEqual([c["status"] for c in data["checks"].values()], ["PASS", "PASS", "FAIL"])
        for step in data["checks"]["overlap"]["steps"]:
            self.assertEqual(step["reason"], "writer_busy")
            self.assertTrue(all(c["open_transaction"] is False for c in step["calls"].values()))
            self.assertFalse(step["duplicate_key"])

    def test_early_failure_at_shortest_deadline_keeps_both_receipts(self):
        code = SAFE.replace("    with db:", '    if payload==b"changed":raise ValueError\n    with db:')
        pair = self.one(code, "changed_data", ms=500)
        self.assertEqual(pair["reason"], "writer_error")
        self.assertEqual(pair["calls"]["B"]["error_type"], "ValueError")

    def test_unexecuted_insert_cannot_promote_a_cte_read_to_a_write(self):
        code = SAFE.replace("    with db:", """    if payload == b"changed":
        db.executemany("INSERT INTO deliveries(business_key,payload) VALUES(?,?)", [])
        db.execute("WITH foo AS (SELECT 1) SELECT * FROM foo").fetchone()
        db.rollback()
        return "CONFLICT"
    with db:""")
        self.assertEqual(self.one(code, "changed_data")["reason"], "overlap_unobserved")

    def test_no_transaction_leak_after_a_busy_error(self):
        code = SAFE.replace("with db:", 'db.execute("PRAGMA busy_timeout=10")\n    with db:')
        busy = self.one(code)
        self.assertEqual((busy["status"], busy["reason"], busy["calls"]["B"]["reply"]),
                         ("FAIL", "writer_busy", "BUSY"))
        self.assertFalse(busy["calls"]["B"]["open_transaction"])
        self.assertEqual(busy["row_ids"], [1])
        leaking = self.one(SAFE.replace("with db:", "if True:"))
        self.assertEqual(leaking["reason"], "open_transaction")

    def test_faults_and_private_details_are_not_a_clean_result(self):
        for body, reason in (('raise RuntimeError("sensitive")', "writer_error"),
                             ("db.close()", "connection_unavailable"),
                             ("db.execute('DROP TRIGGER added')", "fixture_changed")):
            pair = self.one("def write(db,key,payload):\n    " + body)
            self.assertNotIn("sensitive", json.dumps(pair))
            self.assertEqual(pair["reason"], reason, pair)

    def test_timeout_kills_both_calls_and_keeps_the_fresh_read(self):
        code = ATOMIC + "    import time\n    time.sleep(10)\n"
        pair = self.one(code, ms=900)
        self.assertEqual((pair["reason"], pair["calls"], pair["row_ids"]), ("timeout", None, [1]))
        self.assertEqual(pair["status"], "UNKNOWN")

    def test_sequential_database_is_removed_when_worker_dies(self):
        marker = self.folder / "opened.txt"
        for code, why in [("os._exit(1)", "worker_error"), ("time.sleep(10)", "timeout")]:
            script = self.connect(f'''import os, time
from pathlib import Path
def write(db, key, payload):
    name = db.execute("PRAGMA database_list").fetchone()[2]
    Path({str(marker)!r}).write_text(name, encoding="utf-8")
    {code}
''')
            report = overlap._sequential(overlap._bind(script, 900), 900)
            self.assertEqual((report["status"], report["reason"]), ("UNKNOWN", why))
            db = Path(marker.read_text(encoding="utf-8"))
            self.assertEqual(db.name, "fixture.db")
            self.assertFalse(db.parent.exists())
            marker.unlink()

    def test_grouped_sequential_reports_connection_loss(self):
        script = self.connect("def write(db, key, payload): db.close()")
        check = overlap._sequential(overlap._bind(script, 3000), 3000)
        self.assertEqual((check["status"], check["reason"]), ("UNKNOWN", "connection_unavailable"))
        self.assertIsNone(check["steps"][0]["open_transaction"])

    def test_extra_delete_reinsert_is_not_a_valid_one_row(self):
        code = SAFE.replace("            db.rollback()", """            db.execute("DELETE FROM deliveries")
            db.execute("INSERT INTO deliveries VALUES(1,?,?)", (key,payload))""")
        pair = self.one(code)
        self.assertEqual((pair["row_ids"], pair["reason"]), ([1], "unexpected_state"))

    def test_script_binding_survives_an_edit_between_groups(self):
        self.connect(SAFE)
        target = overlap._bind(self.script, 3000)
        self.connect(SAFE + "# replacement\n")
        result = overlap._all(target, 3000)
        self.assertTrue(all(v["reason"] == "setup_error" for v in result["checks"].values()))

    def test_bad_file_and_deadlines(self):
        for value in (None, True, "3000", 499, 60001):
            with self.assertRaises(ValueError):
                overlap.check_all(self.script, deadline_ms=value)
        self.assertEqual(overlap.check_all(self.script)["reason"], "setup_error")
        self.assertEqual(overlap.check_overlap(self.connect("x = False"))["reason"], "setup_error")
        with patch.object(overlap, "_view", side_effect=OSError):
            pair = self.one(ATOMIC)
            self.assertEqual((pair["status"], pair["observed_rows"]), ("UNKNOWN", None))

    def test_portable_kit_reference_and_stub(self):
        for name, data in kit_files().items():
            (self.folder / name).write_bytes(data)
        script = self.folder / "try_writer.py"
        starter = script.read_text(encoding="utf-8")
        missing = self.launch(script, "--all", status=2)
        self.assertTrue(all(r["reason"] == "not_connected" for r in missing["checks"].values()))
        stub = 'raise WriterNotConnected("Connect your writer here")'
        script.write_text(starter.replace(stub, 'from writer_check import reference_writer\n'
                                         '    print("sensitive")\n    return reference_writer(db, key, payload)'),
                          encoding="utf-8")
        report = self.launch(script, "--all")
        self.assertEqual((report["mode"], report["status"]), ("writer_all", "PASS"))
        (self.folder / "writer_overlap.py").unlink()
        self.assertEqual(self.launch(script, "--overlap", status=2)["reason"], "setup_error")
        self.assertEqual(self.launch(script, "--all", status=2)["checks"], {})

    def test_zipapp_demo_and_cli_checks(self):
        archive = self.folder / "BDI kit.pyz"
        with ZipFile(archive, "w") as z:
            for p in (ROOT / "butdidit").glob("*.py"):
                z.write(p, "butdidit/" + p.name)
            z.writestr("__main__.py", "from butdidit.__main__ import main\nraise SystemExit(main())\n")
        args = ("-I", archive, "writer")
        demo = self.launch(*args, "demo", "--overlap")
        self.assertEqual((demo["mode"], demo["reproduced"]), ("overlap_demo", True))
        for name, report in demo["examples"].items():
            for step in report["checks"]["overlap"]["steps"]:
                original = step["events"]
                if name == "reference":
                    step["events"] = [e for e in original if e != "A.RETURN"] + ["A.RETURN"]
                    self.assertTrue(overlap._reproduced(name, report))
                for index in range(len(original)):
                    step["events"] = original[:index] + original[index+1:]
                    self.assertFalse(overlap._reproduced(name, report))
                step["events"] = original + ["B.COMMIT"]
                self.assertFalse(overlap._reproduced(name, report))
                step["events"] = original
        self.assertEqual(self.launch(*args, "overlap", self.connect(RACY), status=1)["status"], "FAIL")
        result = self.launch(*args, "check", self.connect(SAFE), "--all")
        self.assertEqual((result["mode"], result["status"]), ("writer_all", "PASS"))

    def test_missing_and_inconclusive_checks_never_green(self):
        with patch.object(overlap, "_sequential",
                          return_value=dict(mode="sequential", status="UNKNOWN", reason="timeout")):
            data = overlap.check_all(self.connect(SAFE))
        self.assertEqual((data["status"], data["reason"]), ("UNKNOWN", "timeout"))
        self.assertEqual(data["checks"]["overlap"]["status"], "PASS")
        self.assertEqual(overlap._combine([])[0], "UNKNOWN")
        with patch.object(overlap, "_overlap", return_value=dict(mode="overlap", status="PASS",
                                                                 reason="matched", steps=[])):
            result = overlap.check_all(self.script)
        self.assertEqual((result["status"], result["reason"]), ("UNKNOWN", "missing_result"))


if __name__ == "__main__":
    unittest.main()
