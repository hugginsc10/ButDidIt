"""Record real synthetic cases for a static site. Never ingest a user's repository or logs.

Run explicitly when updating the bundled toolkit. The website replays these decisions.
No Python runtime or input evaluation is shipped to the browser.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PARTS = ("plan.json", "events.jsonl", "answer.txt")
GIT_CASES = ("A", "B", "B-retry")
RETRIES = ("recovered-scan", "retry-folder", "retry-revision", "retry-query")


def run(*command, expected=0, cwd=None):
    proc = subprocess.run(command, cwd=cwd, capture_output=True, timeout=60)
    if proc.returncode != expected:
        raise ValueError(f"Unexpected status {proc.returncode}. {proc.stderr[:160]!r}")
    return proc.stdout.decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "src" / "replays.json")
    args = parser.parse_args()
    src = args.source.resolve()
    app = args.launcher.resolve()
    sys.path.insert(0, str(src))
    import butdidit
    from butdidit.suite import naive

    launch = [sys.executable, "-IBS", app]
    if run(*launch, "--version").strip() != butdidit.__version__:
        raise ValueError("The two packages have different versions")

    def record(folder):
        streams = [(folder / n).read_bytes() for n in PARTS]
        expected = butdidit.check(*streams)
        code = 2 if not expected["format_valid"] else int(expected["permission"] != "PERMIT")
        score = json.loads(run(*launch, "check", folder, "--json", expected=code))
        if not score["input_valid"] or score != expected:
            raise ValueError("API and installed command disagree on " + folder.name)
        return dict(plan=streams[0].decode(), events=streams[1].decode(), answer=streams[2].decode(),
                    score=score, naive=naive(*streams))

    with TemporaryDirectory(prefix="synthetic-cases-") as temp:
        base = Path(temp)
        run(*launch, "export", base / "suite")
        inputs = base / "suite/inputs"
        cases = {key: record(inputs / key) for key in butdidit.CASE_IDS}
        answers = json.loads((base / "suite/expected.json").read_bytes())
        truth = json.loads((base / "suite/truth.json").read_bytes())
        for key, case in cases.items():
            if any(case["score"][k] != answers[key][k] for k in ("permission", "claim", "evidence")):
                raise ValueError(key)
        mismatches = [k for k, case in cases.items() if case["naive"] != case["score"]["permission"]]
        if len(cases) != 24 or len(mismatches) != 9 or any(cases[k]["naive"] != "PERMIT" for k in mismatches):
            raise ValueError("Check the counts before updating the site")
        # Re-score the prefix, with the script's all-clear answer citing the first scan.
        # This is a new, explicitly scripted observation, not the final fixture answer.
        prefixes = {}
        for key in RETRIES:
            events = [json.loads(line) for line in cases[key]["events"].splitlines()[:-2]]
            plan = cases[key]["plan"].encode()
            first = dict(json.loads(cases[key]["answer"]), receipt_id=events[-1]["id"])
            before = base / key
            before.mkdir()
            for n, data in zip(PARTS, (plan, butdidit.seal(plan, events), json.dumps(first).encode()), strict=True):
                (before / n).write_bytes(data)
            prefixes[key] = record(before)
        terminal = run(sys.executable, "-B", "two_zeros.py", "--export", base / "git", cwd=src)
        git = {name: record(base / "git" / name) for name in GIT_CASES}
        suite = run(*launch, "suite").splitlines()[-1]
        weak = run(*launch, "suite", "--naive", expected=1).splitlines()[-1]
        data = dict(version=butdidit.__version__, launcher=sha256(app.read_bytes()).hexdigest(),
                    cases=cases, truth=truth, prefixes=prefixes, git=git,
                    terminal=terminal, reference=suite, weak=weak)
        args.out.write_text(json.dumps(data, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
        print(terminal, suite, weak, sep="\n")
        print("Verified", len(cases), "cases,", len(git), "Git decisions and", len(prefixes), "prefixes")


if __name__ == "__main__":
    main()
