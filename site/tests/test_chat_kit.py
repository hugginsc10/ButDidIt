"""Cross-check the rendered data and extracted one-receipt exercise without Node or Git."""

import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
package = runpy.run_path(str(SCRIPTS / "package.py"))
verify = runpy.run_path(str(SCRIPTS / "verify.py"))
run = verify["run"]


class ChatKit(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory(prefix="one receipt ")
        self.addCleanup(space.cleanup)
        self.root = Path(space.name)
        package["toolkit"](self.root)
        launcher = self.root / "butdidit.pyz"
        self.version = run(self.root, ["butdidit.pyz", "--version"])[0].strip()
        self.files, self.cards = package["receipt_kit"](
            launcher, self.version, (SCRIPTS.parents[1] / "LICENSE").read_bytes())
        archive = self.root / "one-receipt.zip"
        package["write_zip"](archive, self.files, "one-receipt/")
        self.kit = verify["extract_kit"](self.root, archive, "one-receipt", self.files)

    def test_downloaded_exercise_runs_from_an_unrelated_directory(self):
        self.assertIn(self.version, (self.kit / "README.md").read_text(encoding="utf-8"))
        _, log = run(self.root, ["-I", "one-receipt/test_one_receipt.py"])
        self.assertIn("Ran 6 tests", log)
        self.assertIn("OK", log)

    def test_prompts_answers_and_notes_match_the_packaged_cli(self):
        self.assertEqual(len(self.cards), 3)
        self.assertEqual(len(self.files), 19)
        for card in self.cards:
            key = card["key"]
            prompt = (self.kit / key / "prompt.txt").read_bytes().decode()
            self.assertEqual(card["prompt"] + "\n", prompt)
            entry = json.loads(prompt.splitlines()[-1])
            self.assertEqual(entry["complete"], card["complete"])
            self.assertEqual(entry["matches_seen"], card["matches"])
            self.assertEqual(len(card["rows"]), 6)
            for i, row in enumerate(card["rows"]):
                reply = self.kit / "answer.txt"
                reply.write_bytes(json.dumps(row["answer"]).encode())
                dest = key + "-" + str(i)
                code = 0 if row["permission"] == "PERMIT" else 1
                run(self.kit, ["butdidit.pyz", "chat", "--reuse", key, "--answer", reply.name,
                               "--out", dest], code)
                note, _ = run(self.kit, ["butdidit.pyz", "check", dest, "--markdown"], code)
                self.assertEqual(note.strip(), row["note"])
                self.assertEqual((self.kit / dest / "answer.txt").read_bytes(), reply.read_bytes())

    def test_wrong_reply_and_damaged_launcher_cannot_pass(self):
        (self.kit / "stopped/hold.txt").write_bytes((self.kit / "stopped/approve.txt").read_bytes())
        _, log = run(self.kit, ["-I", "test_one_receipt.py"], 1)
        self.assertIn("failures=1", log)
        (self.kit / "butdidit.pyz").write_bytes(b"damaged")
        _, log = run(self.kit, ["-I", "test_one_receipt.py"], 1)
        self.assertIn("CLI checksum mismatch", log)
