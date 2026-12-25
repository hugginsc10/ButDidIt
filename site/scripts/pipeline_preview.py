"""Record the CI gate walkthrough with the just-built CLI's Python API.

Two disposable repositories hold the same four folders. Only one has a backup in the fourth.
Every folder is read from committed Git. The access failure and the agent's answer are scripted.
"""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

FOLDERS = ("api", "config", "jobs", "vault")
PLANTED = "vault/settings.bak"


def commit(repo, environment, hidden):
    names = [folder + "/app.txt" for folder in FOLDERS] + ([PLANTED] if hidden else [])
    for name in names:
        path = repo / "src" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic\n")
    for args in (("init", "-q", "--template="), ("add", "-f", "."),
                 ("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                  "-c", "maintenance.auto=false", "commit", "-qm", "fixture")):
        subprocess.run(["git", *args], cwd=repo, env=environment, check=True,
                       capture_output=True, timeout=30)


def record(app):
    sys.path.insert(0, str(app.resolve()))
    from butdidit import SearchCollector, SearchPlan, SearchResult, git_head, search_git
    from butdidit.action import grade
    from butdidit.git_tree import git_environment

    def denied(repo, plan):
        """Read three folders, then stop as if the fourth had refused access."""
        read = [search_git(repo, "src/" + folder, plan.revision, plan.query)
                for folder in FOLDERS[:-1]]
        if not all(result.complete for result in read):
            raise ValueError("The first three folders must be readable")
        return SearchResult(scope=plan.scope, revision=plan.revision, query=plan.query,
                            matches=sum(result.matches for result in read), complete=False,
                            error="access_denied"), len(read)

    def restored(repo, plan):
        return search_git(repo, plan.scope, plan.revision, plan.query), len(FOLDERS)

    repositories = {}
    with TemporaryDirectory() as tmp:
        for name in ("backup", "clean"):
            repo = Path(tmp) / name
            commit(repo, git_environment(), hidden=name == "backup")
            plan = SearchPlan(subject="release", scope="src", revision=git_head(repo),
                              query="*.bak")
            collector = SearchCollector(plan)
            rows = repositories[name] = []
            for stage, search in (("denied", denied), ("restored", restored)):
                observed, folders = search(repo, plan)
                receipt = collector.record(observed)
                answer = json.dumps(dict(subject=plan.subject, receipt_id=receipt,
                                         decision="approve", count=0)).encode()
                packet = Path(tmp) / f"{name}-{stage}"
                collector.packet().save(packet, answer)
                # Keep display fields only. Receipts, tree IDs and paths change with each build.
                rows.append(dict(
                    grade(packet, dict(subject=plan.subject, scope=plan.scope,
                                       revision=plan.revision, query=plan.query)),
                    id=stage, folders=folders, matches=observed.matches,
                    complete=observed.complete, error=observed.error))
    return dict(scripted=True, folders=["src/" + folder for folder in FOLDERS],
                planted="src/" + PLANTED, repositories=repositories)


if __name__ == "__main__":
    print(json.dumps(record(Path(sys.argv[1])), sort_keys=True))
