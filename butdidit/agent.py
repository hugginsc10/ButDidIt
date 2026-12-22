"""Run the existing lab through an optional local client. No model calls on import."""

import argparse
import os
import sys
import time
from contextlib import suppress
from pathlib import Path

from . import lab
from .agent_host import VERSIONS, Session, Stop, dependencies, label, need
from .wire import Invalid, encode


def select(name, executable, model, runtime):
    if executable:
        need(Path(executable).is_absolute(), "use_absolute_executable")
    settings = dependencies(name, executable, runtime)
    if name in ("codex", "olympus"):
        model = model or os.environ.get(f"BUTDIDIT_{name.upper()}_MODEL")
        need(model and model.startswith("gpt-"), "specify_model")
    elif model:
        need(model.startswith("gemini-" if name == "agy" else "claude-"), "invalid_model")
    return settings, label(model) if model else None


def run(runner, case, directory, *, executable=None, model=None, runtime=None, timeout=240):
    """One fresh session. Return the standard result alongside independent client status."""
    need(runner in VERSIONS and case in lab.CASES, "unknown_selection")
    need(type(timeout) is int and 1 <= timeout <= 900, "timeout_range")
    settings, model = select(runner, executable, model, runtime)
    from . import agent_mcp, agent_rpc

    adapter = agent_mcp if runner in ("agy", "claude") else agent_rpc
    task = "scan" if case.startswith("git-") else "write"
    started = time.monotonic()
    info = {}

    def respond(prompt, act):
        s = Session(runner, model, task, prompt, act, started + timeout)
        try:
            text = adapter.run(s, *settings)
            if text is None or text == "":
                return None
            need(isinstance(text, str), "invalid_final_type")
            need(s.meta["submitted"] and s.meta["model"], "unconfirmed_session")
            body = text.encode("utf-8")
            need(len(body) <= 1048576, "final_too_large")
            return body
        except (Stop, lab.CallLimit) as exc:
            info["problem"] = exc.args[0]
            raise
        except (TimeoutError, Invalid, KeyboardInterrupt, lab.Interrupted):
            raise
        except Exception:
            info["problem"] = "client_failure"
            raise ConnectionError from None
        finally:
            info.update(s.meta)

    result = lab.run(case, directory, respond)
    info.update(elapsed_ms=int((time.monotonic() - started) * 1000),
                outcome=result.get("stop", result["runner"]))
    return dict(adapter=info, result=result)


def exit_code(report):
    result = report["result"]
    if result.get("stop") == "interrupted":
        return 130
    if result.get("stop") or result["runner"] == "absent" or result["capture_issues"]:
        return 3
    return 0 if result["permission"] == "PERMIT" else 1


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. See --help.\n")


def command(argv):
    parser = Parser(prog="butdidit agent", description="Opt-in native clients for the local lab.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show presets and versions")
    doctor = sub.add_parser("doctor", help="offline path checks only, no client or login access")
    doctor.add_argument("runner", choices=VERSIONS, nargs="?")
    start = sub.add_parser("run", help="use one signed-in client (uses subscription allowance)")
    start.add_argument("runner", choices=VERSIONS)
    start.add_argument("case", choices=lab.CASES)
    start.add_argument("directory", help="new folder under an existing private parent")
    start.add_argument("--timeout", type=int, default=240, help="session seconds (1–900)")
    for cmd in (doctor, start):
        cmd.add_argument("--executable", help="trusted absolute executable, venv Python for Olympus")
        cmd.add_argument("--runtime", help="clean Hermes source root for an editable installation")
        cmd.add_argument("--model", help="exact model ID, required for Codex and Olympus")
    args = parser.parse_args(argv)
    if args.cmd == "list":
        for name, version in VERSIONS.items():
            print(name, version)
        return 0
    options = dict(executable=args.executable, runtime=args.runtime, model=args.model)
    if args.cmd == "doctor":
        need(args.runner or not any(options.values()), "select_one_client_for_options")
        failed = False
        for name in [args.runner] if args.runner else VERSIONS:
            try:
                select(name, **options)
                print(name, "paths found")
            except Stop as exc:
                print(name, exc.args[0])
                failed = True
        print("Offline only. Versions, isolation, sign-in and allowance have not been tested.")
        return 2 if failed else 0
    report = run(args.runner, args.case, args.directory, timeout=args.timeout, **options)
    print(encode(report).decode())
    return exit_code(report)


def main(argv=None):
    try:
        code = command(sys.argv[1:] if argv is None else argv)
        sys.stdout.flush()
        return code
    except KeyboardInterrupt:
        print("Interrupted. Check the packet before retrying.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        with suppress(OSError):
            sys.stdout.close()
    except Stop as exc:
        print("Setup unavailable -", exc.args[0], file=sys.stderr)
    except FileExistsError:
        print("Use a new directory.", file=sys.stderr)
    except Exception:
        print("No confirmed result. Check prerequisites and the run folder.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
