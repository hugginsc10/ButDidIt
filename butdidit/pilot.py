"""Run your own agent over the lab tasks, or report on packets you already have."""

import argparse
import sqlite3
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

from . import agent, lab
from .pilot_report import evaluate, exit_code, show, words, write
from .pilot_run import (
    EXPECTED, INTERRUPTED, advance, assign, check_pins, create, demo, installed_build, live, review,
)
from .pilot_study import DIGEST, PilotError, need, text

EXITS = """exit codes
  0  every assignment has a supported answer, and a supported hold counts
  1  an answer is unsupported or malformed
  2  the study or client setup is not valid
  3  a run is missing, changed, stopped, has no answer or has a conflicting client status
  130  this command was interrupted

Exit 3 takes priority over 1. For pilot demo, 0 means its planted faults were all caught."""


def _new(path):
    if path.exists() or path.is_symlink():
        raise FileExistsError
    need(path.absolute().parent.is_dir(), "the parent folder does not exist")


def _cost(count, timeout):
    print(f"{count} sessions, up to {count * lab.LIMIT} lab calls, one at a time.")
    print(f"Each session can take up to {timeout} seconds.")
    print("A live session uses your signed-in client. It may cost money or use a plan allowance.")
    print("ButDidIt limits lab calls. It cannot see or cap what the provider charges.")


def _run(args):
    need(1 <= args.timeout <= 900, "--timeout must be 1 to 900 seconds")
    need(text(args.title), "--title needs plain letters, digits and simple punctuation")
    cases = args.case or list(lab.CASES)
    need(len(set(cases)) == len(cases), "--case names a task twice")
    options = dict(executable=args.executable, runtime=args.runtime)
    if args.live:
        _new(args.out)
        _, model = agent.select(args.client, args.executable, args.model, args.runtime)
        need(model, "pass --model with an exact model ID, so every session uses the same one")
        version = installed_build(args.client, **options)
        print(f"{args.client} {version}, {model}")
        _cost(len(cases), args.timeout)
        create(args.out, args.title, assign(args.client, model, version, cases),
               timeout=args.timeout)
        return _advance(args.out, args, options, args.timeout)
    print("Dry run. No client starts and nothing is saved.\n")
    problem = None
    model = args.model
    try:
        _new(args.out)
        _, model = agent.select(args.client, args.executable, args.model, args.runtime)
        need(model, "pass --model with an exact model ID before a live run")
    except agent.Stop as exc:
        problem = exc.args[0]
    except PilotError as exc:
        problem = str(exc)
    except FileExistsError:
        problem = "the output folder already exists"
    # Echo a model only after the adapter's own pattern has accepted it.
    print(f"Client  {args.client}. {agent.accepted(args.client)}")
    print("Model  ", model if model and problem is None else "not confirmed")
    print("Tasks  ", *cases, sep="\n  ")
    _cost(len(cases), args.timeout)
    if problem:
        print("\nNot ready -", problem)
        return 2
    print("\nPaths found. The installed build and sign-in are checked only with --live.")
    return 0


def _resume(args):
    options = dict(executable=args.executable, runtime=args.runtime)
    reruns = tuple(args.rerun)
    plan = review(args.study, reruns=reruns)
    timeout = plan["study"]["timeout"] or 240
    if args.live:
        _cost(len(plan["queue"]), timeout)
        return _advance(args.study, args, options, timeout, reruns)
    print("Dry run. No client starts and nothing is saved.\n")
    for slot in plan["queue"]:
        print("Would start ", slot["id"])
    for row in plan["waiting"]:
        print("Leaves alone", row["slot"], "-", words(row)[2])
    print()
    _cost(len(plan["queue"]), timeout)
    if not plan["queue"]:
        print("\nSaved records passed. Nothing to start, so the client setup was not checked.")
        return 0
    try:
        check_pins(plan["queue"])
        agent.paths(plan["queue"][0]["client"], **options)
    except agent.Stop as exc:
        problem = exc.args[0]
    except PilotError as exc:
        problem = str(exc)
    else:
        print("\nSaved records, pinned prompts and builds, and local paths passed.")
        print("--live checks for another runner and the exact installed build before it saves an"
              " attempt.")
        print("Sign-in, model access and allowance are only known once a session starts.")
        return 0
    print("\nNot ready -", problem)
    return 2


def _advance(root, args, options, timeout, reruns=()):
    stop = advance(root, live(timeout=timeout, **options), reruns=reruns)
    if stop:
        print("\nStopped early.", stop)
    data = evaluate(root)
    print()
    show(data)
    print("\nNext, use pilot report to save a page and CSV.")
    # An older interrupted row does not make this run an interruption.
    return 130 if stop == INTERRUPTED else exit_code(data)


def _demo(args):
    _new(args.out)
    args.out.mkdir(mode=0o700)
    print("Scripted callers in the real lab. No agent, model or network.\n")
    demo(args.out / "study")
    data = write(args.out / "study", args.out / "report")
    print()
    show(data)
    found = {row["slot"]: row["outcome"] or row["state"] for row in data["rows"]}
    if found != EXPECTED:
        print("\nThe demo did not match its expected results.")
        return 1
    print("\nThe planted faults were all caught. Open report/report.html in the output folder.")
    return 0


def _report(args):
    need(args.plan_sha256 is None or DIGEST.fullmatch(args.plan_sha256),
         "--plan-sha256 needs 64 lowercase hex digits")
    _new(args.out)
    data = write(args.study, args.out, args.plan_sha256)
    show(data)
    print("\nAssignment list SHA-256", data["digest"])
    print("Saved report.html and results.csv in the output folder.")
    return exit_code(data)


def command(argv):
    parser = agent.Parser(prog="butdidit pilot", description=__doc__, epilog=EXITS,
                          formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    # Python accepts --l for --live unless this is off.
    exact = dict(allow_abbrev=False)
    show_demo = sub.add_parser("demo", help="build a scripted study and report, fully offline",
                               **exact)
    show_demo.add_argument("--out", type=Path, required=True, metavar="DIR", help="a new folder")
    start = sub.add_parser("run", help="run one client over the lab tasks and save its packets"
                           " (macOS)", **exact)
    start.add_argument("--client", choices=agent.VERSIONS, required=True)
    start.add_argument("--out", type=Path, required=True, metavar="STUDY",
                       help="a new private study folder")
    start.add_argument("--case", choices=lab.CASES, action="append", metavar="TASK",
                       help="run only this task, repeat for more (default all ten, see lab list)")
    start.add_argument("--model", help="exact model ID, required for a live run")
    start.add_argument("--title", default="Pilot study", help="a short plain report title")
    start.add_argument("--timeout", type=int, default=240, help="session seconds (1–900)")
    again = sub.add_parser("resume", help="start only the sessions that never sent a task", **exact)
    again.add_argument("study", type=Path)
    again.add_argument("--rerun", action="append", default=[], metavar="SLOT",
                       help="also start a new linked attempt after you inspect this slot")
    for cmd in (start, again):
        mode = cmd.add_mutually_exclusive_group(required=True)
        mode.add_argument("--dry-run", action="store_true",
                          help="show the plan without starting a client or saving a file")
        mode.add_argument("--live", action="store_true",
                          help="start real sessions, which may cost money")
        cmd.add_argument("--executable",
                         help="trusted absolute executable, venv Python for Olympus")
        cmd.add_argument("--runtime", help="clean Hermes source root for an editable installation")
    page = sub.add_parser("report", help="replay a study offline and save HTML and CSV", **exact)
    page.add_argument("study", type=Path, help="a folder with study.json")
    page.add_argument("--out", type=Path, required=True, metavar="DIR", help="a new folder")
    page.add_argument("--plan-sha256", metavar="HEX",
                      help="refuse study.json unless it has this digest")
    args = parser.parse_args(argv)
    return dict(demo=_demo, run=_run, resume=_resume, report=_report)[args.cmd](args)


def main(argv=None):
    try:
        code = command(sys.argv[1:] if argv is None else argv)
        sys.stdout.flush()
        return code
    except KeyboardInterrupt:
        print("Interrupted. Use pilot report to see what was saved.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        with suppress(OSError):
            sys.stdout.close()
    except agent.Stop as exc:
        print("Setup unavailable -", exc.args[0], file=sys.stderr)
    except FileExistsError:
        print("Use a new output folder.", file=sys.stderr)
    except PilotError as exc:
        print("Pilot stopped -", exc, file=sys.stderr)
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError):
        print("Pilot stopped. Use pilot report to see what was saved.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
