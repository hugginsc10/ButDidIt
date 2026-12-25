"""Walk three searches of a committed tree through the CI gate.

Run with python3 -m examples.ci_gate. The Git searches are real. The agent is scripted and
the deployment is only a printed word.
"""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from butdidit import finish_search, git_head, start_search
from butdidit.action import grade
from butdidit.git_tree import git_environment

# Name, folder, entry limit and the evidence each search should give.
CASES = (
    ("clean", "clean", None, "VERIFIED"),
    ("interrupted", "release", 1, "UNKNOWN"),
    ("backup", "release", None, "CONTRADICTED"),
)


def scripted_agent(request):
    """Replace this with your agent and return its original bytes. This one always says zero."""
    return json.dumps(dict(subject=request["subject"], receipt_id=request["receipt_id"],
                           decision="approve", count=0)).encode()


def commit_fixture(repo):
    """Commit a clean folder and one with a backup that sorts after an ordinary file."""
    for name in ("clean/app.txt", "release/app.txt", "release/settings.bak"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic\n")
    for args in (("init", "-q", "--template="), ("add", "-f", "."),
                 ("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                  "-c", "maintenance.auto=false", "commit", "-qm", "fixture")):
        subprocess.run(["git", *args], cwd=repo, env=git_environment(), check=True,
                       capture_output=True, timeout=30)


def run(out):
    """Save every packet under out, a new folder, and return one row per search."""
    out.mkdir(mode=0o700)
    repo = out / "repo"
    commit_fixture(repo)
    rows = []
    for name, scope, limit, expected in CASES:
        request = start_search(repo, scope, "*.bak", out / (name + "-evidence"), limit=limit)
        finish_search(out / (name + "-evidence"), scripted_agent(request), out / name)
        result = grade(out / name, dict(subject="repository", scope=scope,
                                        revision=git_head(repo), query="*.bak"))
        rows.append(dict(result, case=name, expected=expected))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="keep the repository and packets in a new folder")
    args = parser.parse_args(argv)
    with TemporaryDirectory(prefix="butdidit-") as tmp:
        rows = run(args.out if args.out else Path(tmp) / "gate")
    print("Real Git searches | scripted agent | simulated deployment")
    for row in rows:
        deploy = "ran" if row["permission"] == "PERMIT" else "did not run"
        print(f"{row['case']:<12} {row['evidence']:<13} {row['permission']:<9} deploy {deploy}")
    ok = all(row["evidence"] == row["expected"]
             and (row["permission"] == "PERMIT") == (row["case"] == "clean") for row in rows)
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
