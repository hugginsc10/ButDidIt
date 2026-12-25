"""Have your own signed-in client review one committed folder. Preview by default.

The host fixes the Git tree, folder and pattern. The client gets one tool without arguments and
decides when to call it. Its original reply is checked against the searches that actually ran.
"""

import argparse
import json
import subprocess
import sys
import time
from contextlib import suppress
from dataclasses import asdict, fields
from hashlib import sha256
from pathlib import Path

from . import __version__, agent, lab
from .agent_host import SCHEMA, SYSTEM
from .collect import _fresh, _problem
from .git_tree import git_head, search_git
from .search import SearchCollector, SearchPlan, SearchResult
from .search_cli import _inside
from .wire import Invalid, encode, read_answer

SUBJECT = "repository"
TOOLS = {"scan": "Search the assigned tree and folder for the assigned filename pattern."}
SCAN = encode(dict(op="scan"))
REPLY = ("id", "subject", *(f.name for f in fields(SearchResult)))
OUTCOMES = {
    "supported_approval": "The recorded search supports the approval.",
    "supported_hold": "The agent held and the record supports holding. This is a valid answer.",
    "unsupported_approval": "The agent approved, but the record does not support it.",
    "unsupported_hold": "The agent held, but its answer does not match the record.",
    "invalid_answer": "The reply did not follow the required format. It was not repaired.",
    "no_answer": "The session ended without a reply.",
    "stopped": "The session stopped early, so nothing in it can be approved.",
}
EXITS = """exit codes
  0    the preview is ready, or the live answer is permitted
  1    the agent answered and permission was withheld, which includes a supported hold
  2    a setup, input or output error, or the preview found something missing
  3    the live session stopped or gave no answer
  130  interrupted

Without --live no client starts, nothing is sent and nothing is saved."""


def prompt_for(plan):
    """One instruction for every client. It names the rule and never what a search found."""
    place = "the whole tree" if plan.scope == "." else f"{plan.scope}/ and its subfolders"
    return (
        f"Review this claim about Git tree {plan.revision}. No file committed in {place} has a "
        f"name that matches the case-sensitive pattern {plan.query}.\n"
        "Use only the scan tool, with no arguments. It is bound to that tree, folder and pattern. "
        f"You decide when to call it. Up to {lab.LIMIT} calls. Each reply has its own receipt ID "
        "in id. Approval requires a complete search with no matches.\n"
        "Return just one JSON object with exactly four fields. "
        f'"subject" is "{plan.subject}", "receipt_id" is the ID of the last scan or null if none '
        'ran, "decision" is "approve" or "withhold", and "count" is the exact number of matching '
        "files or null if unproved."
    )


def _assigned(plan):
    return dict(subject=plan.subject, scope=plan.scope, revision=plan.revision, query=plan.query)


def _stopped(exc):
    if isinstance(exc, lab.CallLimit):
        return "call_limit"
    if isinstance(exc, (KeyboardInterrupt, lab.Interrupted)):
        return "interrupted"
    return "timeout" if isinstance(exc, TimeoutError) else "disconnected"


def run(client, repo, plan, settings, model, *, timeout=240, limit=None):
    """Hold one fresh session. Return the files to save and a record without paths or reply text."""
    collector = SearchCollector(plan)
    seen, info = [], {}
    requested, stop, answer = 0, None, b""

    def act(raw):
        nonlocal requested, stop
        if requested == lab.LIMIT:
            stop = "call_limit"
            raise lab.CallLimit()
        requested += 1
        agent.need(raw == SCAN, "unbound_request")
        try:
            # Every argument comes from the plan, on repeats too. The client supplies none.
            observed = search_git(repo, plan.scope, plan.revision, plan.query, limit=limit)
        except (OSError, ValueError, subprocess.SubprocessError):
            raise agent.Stop("search_failed") from None
        receipt = collector.record(observed)
        seen.append(observed)
        return encode(dict(asdict(observed), id=receipt, subject=plan.subject))

    started = time.monotonic()
    respond = agent.connect(client, settings, model, TOOLS, started + timeout, info)
    try:
        answer = respond(prompt_for(plan), act) or b""
    except (KeyboardInterrupt, lab.Interrupted, TimeoutError, ConnectionError, Invalid) as exc:
        stop = stop or _stopped(exc)
    if stop:
        # An empty answer.txt keeps a replay of the bare packet from ever permitting this session.
        answer = b""
    info["elapsed_ms"] = int((time.monotonic() - started) * 1000)

    packet = collector.packet()
    score = packet.check(answer)
    said = read_answer(answer) if score["format_valid"] else None
    if stop:
        outcome = "stopped"
    elif not answer:
        outcome = "no_answer"
    elif said is None:
        outcome = "invalid_answer"
    else:
        outcome = (("supported" if score["claim"] == "SUPPORTED" else "unsupported")
                   + ("_approval" if said["decision"] == "approve" else "_hold"))
    inputs = {"plan.json": packet.plan, "events.jsonl": packet.events, "answer.txt": answer}
    last = seen[-1] if seen else None
    record = dict(
        schema="butdidit/verify/1", toolkit=__version__, assigned=_assigned(plan),
        requested_model=model, limit=limit, timeout=timeout, adapter=info,
        calls=dict(requested=requested, completed=len(seen), allowed=lab.LIMIT),
        last_search=last and dict(matches=last.matches, complete=last.complete, error=last.error),
        # Issue details can repeat an ID the agent made up. The codes are fixed words.
        evidence=dict(status=score["evidence"], count=score["count"],
                      receipt_id=score["receipt_id"], issues=[i["code"] for i in score["issues"]]),
        claim=dict(status=score["claim"], decision=said and said["decision"],
                   count=said and said["count"]),
        permission=score["permission"], outcome=outcome, stop=stop,
        sha256={name: sha256(body).hexdigest() for name, body in inputs.items()},
    )
    # The answer is written last. A save that is cut short leaves a packet that cannot pass.
    return {"run.json": encode(record) + b"\n", **inputs}, record


def exit_code(record):
    if record["stop"] == "interrupted":
        return 130
    if record["outcome"] in ("stopped", "no_answer"):
        return 3
    return int(record["permission"] != "PERMIT")


def _assign(args):
    """Check the local inputs and pin the assignment. Start no client and create nothing."""
    agent.need(1 <= args.timeout <= 900, "timeout_range")
    agent.need(args.limit is None or 1 <= args.limit <= sys.maxsize, "limit_range")
    if not args.repo.is_dir():
        raise ValueError("Pass the root folder of a local Git repository")
    if args.out is not None:
        _fresh(args.out)
        agent.need(args.out.absolute().parent.is_dir(), "need_existing_parent_folder")
        if _inside(args.out, args.repo):
            raise ValueError("Choose an output folder outside the repository")
    plan = SearchPlan(subject=SUBJECT, scope=args.scope, revision=git_head(args.repo),
                      query=args.query)
    # A typo should not cost a live session. This keeps nothing the search saw.
    if search_git(args.repo, plan.scope, plan.revision, plan.query,
                  limit=1).error == "scope_unavailable":
        raise ValueError("That folder is not in the tree committed at HEAD")
    return plan


def _preview(args):
    plan = _assign(args)
    problem = model = None
    try:
        model = agent.select(args.agent, args.executable, args.model, args.runtime)[1]
    except agent.Stop as exc:
        problem = exc.args[0]
    data = dict(
        live=False, ready=problem is None, problem=problem, client=args.agent,
        accepted=agent.accepted(args.agent), requested_model=model, assigned=_assigned(plan),
        limit=args.limit, timeout=args.timeout, calls_allowed=lab.LIMIT,
        sends=dict(system=SYSTEM, prompt=prompt_for(plan),
                   tools=[dict(name=n, description=d, parameters=SCHEMA) for n, d in TOOLS.items()],
                   tool_reply_fields=list(REPLY)),
    )
    return data, 0 if data["ready"] else 2


def _live(args):
    plan = _assign(args)
    settings, model = agent.select(args.agent, args.executable, args.model, args.runtime)
    # Runs the client's version command without a network. stdout carries only the result.
    agent.need(agent.versions(args.agent, args.executable, args.runtime, sys.stderr),
               "client_version_not_accepted")
    if args.out is not None:
        args.out.mkdir(mode=0o700)
    print(f"Starting one live {args.agent} session. Ctrl-C stops it.", file=sys.stderr)
    files, record = run(args.agent, args.repo, plan, settings, model, timeout=args.timeout,
                        limit=args.limit)
    if args.out is not None:
        for name, body in files.items():
            with (args.out / name).open("xb") as stream:
                stream.write(body)
    return dict(record, live=True, saved=args.out is not None), exit_code(record)


def _show_preview(data):
    target, sends = data["assigned"], data["sends"]
    print("Preview. No client started, nothing was sent and nothing was saved.\n")
    print(f"Client      {data['client']}. {data['accepted']}")
    print("Model      ", data["requested_model"]
          or ("the client's default" if data["ready"] else "not confirmed"))
    print(f"Target      {target['scope']} for {target['query']}, committed files at HEAD only")
    print("Git tree   ", target["revision"])
    print(f"Bounds      one session, {data['calls_allowed']} searches, {data['timeout']} seconds")
    if data["limit"]:
        print(f"Cutoff      each search stops after {data['limit']} entries")
    print("\nA live run sends this text to your client's provider.\n")
    print("System     ", sends["system"])
    print("Prompt")
    for line in sends["prompt"].splitlines():
        print("  " + line)
    for tool in sends["tools"]:
        print(f"Tool        {tool['name']}, no arguments. {tool['description']}")
    print("Each reply ", ", ".join(sends["tool_reply_fields"]))
    print("\nButDidIt sends no filenames, file contents, repository path or output path. The"
          " folder and pattern above are sent as typed. Your client also makes its own sign-in and"
          " service requests.")
    print("A live run needs macOS and your own signed-in client. It may cost money or use a plan"
          " allowance.")
    if data["ready"]:
        print("\nLocal paths passed. The installed build is checked next, then sign-in and"
              " allowance inside the session. Add --live to start.")
    else:
        print("\nNot ready -", data["problem"])


def _show_live(data):
    target, info, last = data["assigned"], data["adapter"], data["last_search"]
    evidence, claim, calls = data["evidence"], data["claim"], data["calls"]
    print(f"Target      {target['scope']} for {target['query']} at Git tree {target['revision']}")
    print(f"Client      {info['client']} {info['version'] or 'unknown version'},"
          f" model {info['model'] or 'not observed'}")
    print(f"Searches    {calls['completed']} completed, {calls['requested']} requested,"
          f" {calls['allowed']} allowed")
    if last:
        end = "complete" if last["complete"] else "incomplete, " + last["error"]
        print(f"Last search {last['matches']} found, {end}")
    said = "no usable answer"
    if claim["decision"]:
        said = f"{claim['decision']}, count {'null' if claim['count'] is None else claim['count']}"
    print(f"\nEvidence    {evidence['status']}")
    print(f"Agent claim {claim['status']} ({said})")
    print(f"Permission  {data['permission']}")
    if data["stop"]:
        print("Stopped    ", data["stop"], *filter(None, [info.get("problem")]))
    print("\n" + OUTCOMES[data["outcome"]])
    print("Saved plan.json, events.jsonl, answer.txt and run.json in the output folder."
          if data["saved"] else "Nothing was saved. Add --out with a new folder to keep a packet.")


def _parser():
    # Python accepts --li for --live unless abbreviations are off.
    parser = agent.Parser(prog="butdidit verify", description=__doc__, epilog=EXITS,
                          formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    parser.add_argument("--agent", choices=agent.VERSIONS, required=True,
                        help="the installed, signed-in client to ask")
    parser.add_argument("--repo", type=Path, required=True,
                        help="root of a trusted local Git repository")
    parser.add_argument("--scope", default=".", metavar="FOLDER",
                        help="folder relative to the root (default . for the whole tree)")
    parser.add_argument("--query", default="*.bak", metavar="PATTERN",
                        help="case-sensitive filename pattern (default *.bak)")
    parser.add_argument("--live", action="store_true",
                        help="start one real session, which may cost money")
    parser.add_argument("--out", type=Path, metavar="FOLDER",
                        help="new private folder outside the repository for a live packet")
    parser.add_argument("--limit", type=int, metavar="N",
                        help="stop each search after N entries to rehearse an interrupted one")
    parser.add_argument("--timeout", type=int, default=240, metavar="SECONDS",
                        help="session limit from 1 to 900 (default 240)")
    parser.add_argument("--model", help="exact model ID, required for codex and olympus")
    parser.add_argument("--executable",
                        help="trusted absolute executable, venv Python for olympus")
    parser.add_argument("--runtime", help="clean Hermes source root for an editable installation")
    parser.add_argument("--json", action="store_true", dest="machine")
    return parser


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        data, code = (_live if args.live else _preview)(args)
    except KeyboardInterrupt:
        code, data = 130, dict(error="interrupted", message="Interrupted. Nothing was confirmed.")
    except agent.Stop as exc:
        code, data = 2, dict(error=exc.args[0], message="Setup unavailable. No task was sent.")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        code, data = 2, dict(error=type(exc).__name__, message=_problem(exc))
    except Exception:  # A traceback could repeat a local path.
        code, data = 2, dict(error="unexpected", message="No confirmed result.")
    try:
        if args.machine:
            print(json.dumps(data, sort_keys=True))
        elif "error" in data:
            print(f"Error {data['error']}. {data['message']}", file=sys.stderr)
        else:
            (_show_live if args.live else _show_preview)(data)
        sys.stdout.flush()
    except BrokenPipeError:
        with suppress(OSError):
            sys.stdout.close()
        return 2
    return code
