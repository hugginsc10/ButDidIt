"""Run the existing lab through an optional local client. No model calls on import."""

import argparse
import os
import re
import sys
import time
from contextlib import suppress
from pathlib import Path

from . import lab
from .agent_host import (
    VERSIONS, Session, Stop, accepted, dependencies, installed, label, locate, need, standing,
)
from .wire import Invalid, encode

FALLBACK = ("Install a listed build to run that client. The scripted tasks need no client."
            " Try lab demo with the same launcher.")


def paths(name, executable, runtime):
    if executable:
        need(Path(executable).is_absolute(), "use_absolute_executable")
    return dependencies(name, executable, runtime)


def select(name, executable, model, runtime):
    settings = paths(name, executable, runtime)
    if name in ("codex", "olympus"):
        model = model or os.environ.get(f"BUTDIDIT_{name.upper()}_MODEL")
        need(model and model.startswith("gpt-"), "specify_model")
    elif model:
        need(model.startswith("gemini-" if name == "agy" else "claude-"), "invalid_model")
    return settings, label(model) if model else None


def connect(runner, settings, model, task, deadline, info):
    """Return one native session as agent(prompt, act). Client status goes in info."""
    from . import agent_mcp, agent_rpc

    adapter = agent_mcp if runner in ("agy", "claude") else agent_rpc

    def respond(prompt, act):
        s = Session(runner, model, task, prompt, act, deadline)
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
    return respond


def run(runner, case, directory, *, executable=None, model=None, runtime=None, timeout=240):
    """One fresh session. Return the standard result alongside independent client status."""
    need(runner in VERSIONS and case in lab.CASES, "unknown_selection")
    need(type(timeout) is int and 1 <= timeout <= 900, "timeout_range")
    settings, model = select(runner, executable, model, runtime)
    task = "scan" if case.startswith("git-") else "write"
    started = time.monotonic()
    info = {}
    result = lab.run(case, directory,
                     connect(runner, settings, model, task, started + timeout, info))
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


def versions(name, executable, runtime, out=None):
    """Compare installed builds with the exact accepted ones. No packet, sign-in or model call."""
    binary, roots = paths(name, executable, runtime)
    checks = [(name, binary, roots)]
    if name == "olympus":
        checks.append(("codex", locate("codex", "missing_codex"), ()))
    good = True
    for client, path, extra in checks:
        try:
            found, match = installed(client, path, extra)
            status = standing(client, match)
        except Stop as exc:
            found, match, status = "unknown", None, exc.args[0]
        good &= match is not None
        part = f" {'Hermes' if client == 'olympus' else 'Codex'}" if name == "olympus" else ""
        print(f"{name}{part} installed={found} {status}. {accepted(client)}", file=out)
    return good


def drift(name, channels):
    """Compare versions typed by the maintainer with the accepted builds. Look nothing up."""
    seen = {}
    for item in channels:
        match = re.fullmatch(r"([a-z][a-z0-9-]{0,31})=([0-9][0-9A-Za-z.+-]{0,63})", item)
        need(match and match[1] not in seen, "use_channel=version_once")
        seen[match[1]] = match[2]
    found = {channel: standing(name, version) for channel, version in seen.items()}
    for channel, status in found.items():
        print(f"{name} {channel}={seen[channel]} {status}")
    print(name, accepted(name))
    if "unsupported" not in found.values():
        return True
    print("An unsupported build is refused until it is retested. See ADAPTERS.md.")
    return False


def preflight(args, options):
    """Check local options, then the folder, then the build. Create nothing."""
    need(1 <= args.timeout <= 900, "timeout_range")
    select(args.runner, **options)
    folder = Path(args.directory)
    if folder.exists() or folder.is_symlink():
        raise FileExistsError
    need(folder.parent.is_dir(), "need_existing_parent_folder")
    # stdout carries only the JSON report.
    if versions(args.runner, args.executable, args.runtime, sys.stderr):
        return True
    print("No task sent and no output folder created.", FALLBACK, file=sys.stderr)
    return False


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid arguments. See --help.\n")


def command(argv):
    parser = Parser(prog="butdidit agent", description="Opt-in native clients for the local lab.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show every tested and candidate build")
    tags = sub.add_parser("drift", help="compare registry versions you type with accepted builds",
                          description="Compare exact versions with the accepted builds. No network,"
                          " client or sign-in. Exit 0 if all are listed, 1 if any is not.")
    tags.add_argument("runner", choices=VERSIONS)
    tags.add_argument("channels", nargs="+", metavar="CHANNEL=VERSION",
                      help="such as stable=1.2.3, once per channel")
    doctor = sub.add_parser("doctor", help="offline path checks only, no client or login access")
    doctor.add_argument("runner", choices=VERSIONS, nargs="?")
    doctor.add_argument("--versions", action="store_true",
                        help="also start each client's version command in a sandbox without network")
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
        for name in VERSIONS:
            print(name, accepted(name))
        return 0
    if args.cmd == "drift":
        return 0 if drift(args.runner, args.channels) else 1
    options = dict(executable=args.executable, runtime=args.runtime, model=args.model)
    if args.cmd == "doctor":
        need(args.runner or not any(options.values()), "select_one_client_for_options")
        failed = False
        for name in [args.runner] if args.runner else VERSIONS:
            try:
                if args.versions:
                    failed |= not versions(name, args.executable, args.runtime)
                else:
                    select(name, **options)
                    print(name, "paths found")
            except Stop as exc:
                print(name, exc.args[0])
                failed = True
        if args.versions:
            print("No packet created. Model, sign-in, allowance and a live session were not tested.")
            if failed:
                print(FALLBACK)
        else:
            print("Offline only. Versions, isolation, sign-in and allowance have not been tested.")
        return 2 if failed else 0
    if not preflight(args, options):
        return 2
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
