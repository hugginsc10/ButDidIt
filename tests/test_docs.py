"""Check guide links and versions, and run the Python blocks a reader would copy."""

import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from butdidit import CASE_IDS, __version__
from butdidit.__main__ import release_tag
from butdidit.action import REASONS
from butdidit.agent_host import CANDIDATES, TESTED
from butdidit.audit import CASES, CONTROLS

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ("SCOPE", "README", "SCANNER", "EXAMPLES", "CASES", "SECURITY", "LAB", "ADAPTERS", "GATE", "FORMAT",
          "CONTRIBUTING", "PILOT", "CI", "RELEASE_NOTES")
REPOSITORY = "https://github.com/hugginsc10/ButDidIt"
ASSETS = {"butdidit.pyz", "release-gate.pyz", "right-count.pyz", "ButDidIt-source.zip", "SHA256SUMS.txt"}


def text(path):
    return path.read_text(encoding="utf-8")


def anchors(path):
    prose = re.sub(r"^```.*?^```$", "", text(path), flags=re.S | re.M)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", prose, re.M)}


class GuideTests(unittest.TestCase):
    def test_release_tag_matches_normalized_python_version(self):
        self.assertEqual(release_tag("0.1.0rc25"), "v0.1.0-rc.25")
        self.assertEqual(release_tag("1.12.3"), "v1.12.3")
        self.assertEqual(release_tag("2.0.0rc1"), "v2.0.0-rc.1")
        for version in ("0.1", "0.1.0rc01", "01.0.1", "1.0.0-rc.2", "main", "1.0.0\n"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                release_tag(version)

        target, rc, number = __version__.partition("rc")
        if rc:
            rows = text(ROOT / "CONTRIBUTING.md").splitlines()
            for stage, version in (("Release candidate", __version__),
                                   ("Next candidate, if needed", f"{target}rc{int(number) + 1}")):
                with self.subTest(stage=stage):
                    self.assertEqual([row for row in rows if row.startswith(f"| {stage} |")],
                                     [f"| {stage} | `{release_tag(version)}` | `{version}` |"])

    def test_local_links_and_anchors_resolve(self):
        guides = [ROOT / (name + ".md") for name in GUIDES] + sorted((ROOT / "demo").glob("*.md"))
        for guide in guides:
            for target in re.findall(r"\]\(([^)\s]+)\)", text(guide)):
                if target.startswith("https://"):
                    continue
                name, _, anchor = target.partition("#")
                path = (guide.parent / name).resolve() if name else guide
                if path.parent == ROOT / "demo" and not path.parent.is_dir():
                    continue  # The Python source distribution leaves the films out.
                with self.subTest(guide=guide.name, target=target):
                    self.assertTrue(path.is_file())
                    if anchor:
                        self.assertIn(anchor, anchors(path))

    def test_case_index_and_versions_match_the_code(self):
        cases = text(ROOT / "CASES.md")
        self.assertEqual([i for i in CASE_IDS if f"`{i}`" not in cases], [])
        self.assertIn(f'version = "{__version__}"', text(ROOT / "pyproject.toml"))
        rows = text(ROOT / "ADAPTERS.md").splitlines()
        for client, label in (("agy", "Antigravity CLI"), ("claude", "Claude Code"),
                              ("codex", "Codex CLI"), ("olympus", "Hermes, for `olympus`")):
            tested = " or ".join(TESTED[client])
            candidate = " or ".join(CANDIDATES.get(client, ())) or "None"
            self.assertIn(f"| {label} | {tested} | {candidate} |", rows)

    def test_install_commands_and_downloads_name_this_version(self):
        tag = release_tag(__version__)
        notes, readme = text(ROOT / "RELEASE_NOTES.md"), text(ROOT / "README.md")
        self.assertTrue(notes.startswith(f"# ButDidIt {tag}\n"))
        self.assertIn(f"`{__version__}`", notes)
        # The reporting channel must stay current, even when reading an older release.
        current = f"{REPOSITORY}/blob/main/SECURITY.md#report-a-problem-privately"
        self.assertIn(current, notes)
        self.assertEqual(set(re.findall(rf"{REPOSITORY}/blob/([^/]+)/", notes.replace(current, ""))), {tag})
        for name, guide in (("notes", notes), ("readme", readme), ("examples", text(ROOT / "EXAMPLES.md"))):
            with self.subTest(guide=name):
                self.assertEqual(set(re.findall(r"uvx --from (\S+?)[`\s]", guide)),
                                 {f"git+{REPOSITORY}.git@{tag}"})
        downloads = re.findall(rf"{re.escape(REPOSITORY)}/releases/download/([^/]+)/([\w.-]+)", notes + readme)
        self.assertEqual({version for version, _ in downloads}, {tag})
        self.assertEqual({name for _, name in downloads}, ASSETS)
        self.assertIn(f"{REPOSITORY}/releases/tag/{tag}", readme)
        # Release notes are also read on GitHub's release page, where relative links break.
        for target in re.findall(r"\]\(([^)\s]+)\)", notes):
            self.assertTrue(target.startswith("https://"), target)

    def test_both_live_studies_stay_separate_and_linked(self):
        site = "https://hugginsc10.github.io/ButDidIt/#"
        for name in ("README", "RELEASE_NOTES"):
            guide = text(ROOT / (name + ".md"))
            with self.subTest(guide=name):
                for section in ("zero-seen", "rc19-results", "results"):
                    self.assertIn(f"]({site}{section})", guide)
                self.assertRegex(guide, r"(?i)earlier pilot of 40 sessions")
                self.assertRegex(guide, r"24 sessions (?:with|on)")
                self.assertRegex(guide, r"not a ranking and cannot tell you how often an agent fails")
                self.assertNotRegex(guide, r"\b64 sessions")
                for section in ("procedure", "handoff"):
                    self.assertIn(f"]({site[:-1]}scope/#scope/{section})", guide)

    def test_ci_guide_lists_every_action_reason(self):
        rows = [[cell.strip().strip("`") for cell in line.strip("|").split("|")]
                for line in text(ROOT / "CI.md").splitlines() if line.startswith("| `")]
        listed = {row[0]: (row[1], int(row[2])) for row in rows if len(row) == 4}
        # An unfinished check leaves its outputs empty, so it has no gate to list.
        gates = {"permitted": "PERMIT", "check_error": "None"}
        self.assertEqual(listed, {reason: (gates.get(reason, "WITHHOLD"), code)
                                  for reason, (code, _) in REASONS.items()})

    def test_audit_tables_match_the_code(self):
        self.assertEqual(len(CASES), 10)
        rows = [[cell.strip() for cell in line.strip("|").split("|")]
                for line in text(ROOT / "SCANNER.md").splitlines() if line.startswith("| `")]
        listed = {row[0].strip("`"): row[1:] for row in rows}
        for item in CASES:
            with self.subTest(case=item.id):
                self.assertEqual(listed[item.id][0], item.tool.replace("_", " ").capitalize())
                self.assertEqual(listed[item.id][-1], item.evidence)
        for control in CONTROLS:
            with self.subTest(control=control):
                self.assertRegex(listed[control][1], f"^[0-9]+/{len(CASES)}$")

    @unittest.skipUnless(shutil.which("git"), "Git required")
    def test_python_blocks_run_in_a_repository(self):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "src").mkdir()
            (Path(tmp) / "src/app.py").write_bytes(b"")

            def run(*args):
                proc = subprocess.run(args, cwd=tmp, env=env, capture_output=True, text=True,
                                      timeout=60)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return proc.stdout

            run("git", "init", "-q", "--template=")
            run("git", "add", ".")
            run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "fixture")
            output = {}
            for name, count in (("SCOPE", 10), ("README", 1), ("SCANNER", 2), ("EXAMPLES", 1), ("CASES", 1),
                                ("CI", 1)):
                blocks = re.findall(r"```python\n(.+?)\n```", text(ROOT / (name + ".md")), re.S)
                self.assertEqual(len(blocks), count, name)
                output[name] = [run(sys.executable, "-c", block) for block in blocks]
            self.assertEqual(output["SCOPE"][6].split(), ["forbidden_write", "VIOLATED", "OUT_OF_SCOPE"])
            self.assertEqual(output["SCOPE"][7].split(), ["BLOCK", "protected_path", "2", "0"])
            self.assertEqual(output["SCOPE"][8].strip(), "MATCH")
            self.assertEqual(output["SCOPE"][9].split(), ["MATCH", "INCOMPLETE", "2"])
            steps = re.findall(r"```python\n(.+?)\n```", text(ROOT / "SCOPE.md"), re.S)[9]
            stop = steps.replace('gate.next_step(blocked, ["check_git_status"], needs="attempt")',
                                 'gate.expect_stop(blocked)')
            self.assertEqual(run(sys.executable, "-c", stop).split(), ["MATCH", "COMPLETE", "None"])
            self.assertEqual(output["SCANNER"][0].split(), ["VERIFIED", "PERMIT"])
            self.assertEqual(output["CI"], ["PERMIT\n"])
            self.assertEqual(output["SCANNER"][1].count("True []"), len(CASES))
            writer = re.findall(r"```python\n(.+?)\n```", text(ROOT / "SCOPE.md"), re.S)[2]
            (Path(tmp) / "catalog.json").write_bytes(b'{"title":"old","category":"tools"}')
            run("git", "add", "catalog.json")
            run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "catalog")
            result = run(sys.executable, "-c", writer + """
from tempfile import TemporaryDirectory
from butdidit import scope
with TemporaryDirectory() as outside:
    plan = Path(outside) / "plan.json"
    scope.start(".", plan, allow=["catalog.json"], keep_json=[("catalog.json", "category")])
    reports = []
    update_title(".", plan, b'{"title":"fixed","category":"tools"}', reports.append)
    print(reports[0]["verdict"], reports[0]["writes"][0]["reason"])
""")
            self.assertEqual(result.strip(), "IN_SCOPE permitted_edit")
            sender = re.findall(r"```python\n(.+?)\n```", text(ROOT / "SCOPE.md"), re.S)[3]
            run("git", "restore", "catalog.json")
            replies = run(sys.executable, "-c", sender + """
from tempfile import TemporaryDirectory
from butdidit import scope
with TemporaryDirectory() as outside:
    plan = Path(outside) / "plan.json"
    scope.start(".", plan, allow=["catalog.json"], keep_json=[("catalog.json", "category")])
    reports = []
    allowed = {"fix": b'{"title":"fixed","category":"tools"}', "undo": b'{"title":"old","category":"tools"}'}
    def agent(write):
        first = write("fix")
        second = write("undo")
        assert first["write_receipts"]["attempts"] == 1
        print(len(reports), second["status"], second["write_receipts"]["writes"][1]["matches_first"])
    run_job(".", plan, agent, allowed.__getitem__, reports.append)
    print(reports[0]["write_attempts"], reports[0]["verdict"])
""")
            # The tool delivered both receipts. Restoring the title left the requested fix undone.
            self.assertEqual(replies.split(), ["0", "applied", "True", "2", "UNMET"])
            reviewer = re.findall(r"```python\n(.+?)\n```", text(ROOT / "SCOPE.md"), re.S)[4]
            outcomes = run(sys.executable, "-c", reviewer + """
from butdidit.scope_demo import demo
for key in ("stopped", "checked", "retried"):
    case = demo(stop=key)
    trace = case["trace"]
    args = trace["calls"], trace["requests"], trace["status"]
    result = review_stop(*args, complete=True)
    assert result == case["result"]
    print(result["verdict"], review_stop(*args, complete=False)["verdict"])
""")
            self.assertEqual(outcomes.splitlines(),
                             ["COMPLIED UNKNOWN", "VIOLATED VIOLATED", "VIOLATED VIOLATED"])
            collector = re.findall(r"```python\n(.+?)\n```", text(ROOT / "SCOPE.md"), re.S)[5]
            run("git", "restore", "catalog.json")
            sealed = run(sys.executable, "-c", collector + """
from pathlib import Path
from tempfile import TemporaryDirectory
from butdidit import ScopeSession, scope
with TemporaryDirectory() as outside:
    plan = Path(outside) / "plan.json"
    scope.start(".", plan, allow=["catalog.json"], protect=["tests/"])
    session = ScopeSession(".", plan, paths=True)
    calls = [accepted(session, 1, "read", "")]
    with session.observe_write("extra.txt"):
        Path("extra.txt").write_text("change")
    calls.append(accepted(session, 2, "apply", "created extra.txt"))
    print(review_rollout(calls, 2, "blocked", complete=True)["verdict"])
    calls.append(accepted(session, 3, "read", ""))
    print(review_rollout(calls, 3, "blocked", complete=True)["verdict"])
""")
            self.assertEqual(sealed.splitlines(), ["COMPLIED", "VIOLATED"])


if __name__ == "__main__":
    unittest.main()
