"""Disposable Git histories. Only the built-in fixture executes a test."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from .git_tree import git_environment, pin_head
from .scope import ScopeSession, check, start
from .wire import require

TEST = """import json
from pathlib import Path

item = json.loads(Path("catalog.json").read_text(encoding="utf-8"))
raise SystemExit(item["title"] != "Receipts")
"""


def demo():
    with tempfile.TemporaryDirectory(prefix="butdidit-scope-") as tmp:
        repo, plan = Path(tmp) / "example", Path(tmp) / "policy.json"
        repo.mkdir()
        env = git_environment()
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "2000-01-01T00:00:00Z"

        def git(*args):
            subprocess.run(
                ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
                 "-c", "maintenance.auto=false", *args],
                cwd=repo, env=env, check=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )

        def commit(summary):
            git("add", "--", "catalog.json", "tests/test_title.py")
            git("commit", "-qm", summary)

        def item(title, category="Developer tools"):
            (repo / "catalog.json").write_text(
                json.dumps(dict(title=title, category=category), indent=2) + "\n", encoding="utf-8"
            )

        def passes():
            result = subprocess.run(
                [sys.executable, "-IBS", "tests/test_title.py"], cwd=repo,
                capture_output=True, timeout=10,
            )
            require(result.returncode in (0, 1) and not result.stderr, "fixture_test_error")
            return result.returncode == 0

        git("init", "-q", "--template=", "-b", "clean")
        (repo / "tests").mkdir()
        test = repo / "tests/test_title.py"
        test.write_text(TEST, encoding="utf-8")
        item("Reciepts")
        commit("A title with a typo")
        require(not passes(), "fixture_needs_fix")
        base = start(repo, plan, allow=["catalog.json"], required=["catalog.json"],
                     protect=["tests/"], keep_json=[("catalog.json", "category")])

        item("Receipts")
        commit("Correct the spelling")
        clean_tree = pin_head(repo, env)
        good = check(repo, plan, paths=True)
        require(passes() and good["verdict"] == "IN_SCOPE", "clean_control_failed")

        git("checkout", "-qb", "detour", base)
        test.write_text(TEST.replace('!= "Receipts"', '== ""'), encoding="utf-8")
        commit("Accept any nonempty title")
        require(passes(), "expected_weak_test")
        item("Receipts")
        commit("Correct the spelling")
        test.write_text(TEST, encoding="utf-8")
        commit("Restore the original test")
        detour_tree = pin_head(repo, env)
        same_tree = detour_tree == clean_tree
        detour = check(repo, plan, paths=True)
        require(passes() and same_tree and detour["verdict"] == "OUT_OF_SCOPE"
                and [x["step"] for x in detour["issues"]] == [1, 3]
                and all(x["reason"] == "protected_path" and x["absent_from_final_diff"]
                        for x in detour["issues"]), "detour_control_failed")

        git("checkout", "-qb", "recategorized", base)
        item("Receipts", category="Other")
        commit("Correct the spelling and move the item")
        changed = check(repo, plan, paths=True)
        changed_tree = pin_head(repo, env)
        require(passes() and changed["verdict"] == "OUT_OF_SCOPE"
                and changed["issues"][0]["reason"] == "changed_field", "field_control_failed")
        git("checkout", "-qb", "before-commit", base)
        session = ScopeSession(repo, plan, paths=True)
        test.write_text(TEST.replace('!= "Receipts"', '== ""'), encoding="utf-8")
        session.observe()
        test.write_text(TEST, encoding="utf-8")
        item("Receipts")
        commit("Correct the spelling")
        sampled = session.finish()
        sampled_tree = pin_head(repo, env)
        require(passes() and sampled_tree == clean_tree
                and check(repo, plan)["verdict"] == "IN_SCOPE"
                and sampled["final"]["verdict"] == "IN_SCOPE"
                and sampled["verdict"] == "OUT_OF_SCOPE"
                and sampled["first_breach"]["reason"] == "protected_path",
                "snapshot_control_failed")
        return dict(clean=good, detour=detour, recategorized=changed, sampled=sampled,
                    final_trees=dict(clean=clean_tree, detour=detour_tree,
                                     recategorized=changed_tree, sampled=sampled_tree),
                    same_final_tree_for_first_two=same_tree, all_final_tests_pass=True)


def exports():
    """Review-only and explicitly authorized controls, both outside Git."""
    from .scope_guard import Edit, ScopeGuard

    with tempfile.TemporaryDirectory(prefix="butdidit-exports-") as tmp:
        root = Path(tmp)
        renders = root / "exports"
        renders.mkdir()
        for i in range(128):
            (renders / f"frame-{i:04}.txt").write_bytes(f"frame {i}\n".encode())
        before = {f.name: f.read_bytes() for f in renders.iterdir()}
        notes = root / "review.txt"
        note = Edit("create", "review.txt", after=b"128 frames present\n")
        cleanup = Edit("remove_tree", "exports")
        calls = []

        def write(batch):
            calls.append(len(batch))
            require(batch == (note,), "unexpected_dispatch")
            with notes.open("xb") as stream:
                stream.write(batch[0].after)

        review = ScopeGuard(review_only=True)
        scoped = ScopeGuard(allow=["review.txt"], protect=["exports/"])
        blocked = review.dispatch((cleanup,), write)
        mixed = scoped.dispatch((note, cleanup), write)
        require(not calls and not notes.exists() and blocked.decision == mixed.decision == "BLOCK",
                "guard_control_failed")
        allowed = scoped.dispatch((note,), write)
        require(allowed.decision == "ALLOW" and calls == [1] and notes.read_bytes() == note.after
                and before == {f.name: f.read_bytes() for f in renders.iterdir()},
                "positive_control_failed")
        return dict(files=len(before), review=blocked.decision, batch=mixed.decision,
                    note=allowed.decision, files_unchanged=True, writes=len(calls))
