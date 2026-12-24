"""Run a frozen study one session at a time. Record each attempt before it starts."""

import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, agent, lab
from .lab_world import sha, world
from .pilot_report import BROKEN, answered, attempt_row, evaluate, need_git, words
from .pilot_study import (
    PLAN, SCHEMA, attempts, check_plan, inside, need, read, read_study, save, status,
)

INTERRUPTED = "The session was interrupted. Preview pilot resume to see what can still start."


def prompt_digests(cases):
    """Rebuild each task prompt locally. The text depends only on the task and toolkit."""
    need_git(cases)
    found = {}
    for case in cases:
        with tempfile.TemporaryDirectory() as temp:
            plan = world(Path(temp).resolve(), case, "0" * 32).plan
        found[case] = sha(lab.prompt_for(plan).encode())
    return found


def assign(client, model, version, cases, *, phase="Study", prefix=None):
    """Pin one slot for each task."""
    prompts = prompt_digests(cases)
    return [dict(id=f"{prefix or client}-{case}", phase=phase, client=client, model=model,
                 client_version=version, toolkit=__version__, case=case,
                 prompt_sha256=prompts[case]) for case in cases]


def create(root, title, slots, *, kind="live", timeout=None):
    """Freeze the assignments in a new private folder before any client starts."""
    plan = dict(schema=SCHEMA, kind=kind, origin="pilot", title=title, slots=slots)
    if timeout is not None:
        plan["timeout"] = timeout
    check_plan(plan)
    root.mkdir(mode=0o700)
    # Packets hold full transcripts. Keep them out of a surrounding repository.
    (root / ".gitignore").write_text("*\n", encoding="utf-8")
    (root / "attempts").mkdir(mode=0o700)
    save(root / PLAN, plan)
    return read_study(root)


@contextmanager
def locked(root):
    """Allow one runner at a time. The system drops the lock if this process dies."""
    try:
        import fcntl
    except ImportError:
        fcntl = None  # Live clients need macOS. Only the scripted demo runs without flock.
    path = root / "runner.lock"
    need(not path.is_symlink(), "runner.lock is a link")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "ab") as f:
        if fcntl:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                need(False, "another run is using this study")
        yield


def installed_build(client, executable=None, runtime=None):
    """Read the exact installed build in the adapter's sandbox. No sign-in or model call."""
    binary, roots = agent.paths(client, executable, runtime)
    found, accepted = agent.installed(client, binary, roots)
    need(accepted, f"{client} {found} is not an accepted build. {agent.accepted(client)}")
    if client != "olympus":
        return accepted
    codex, known = agent.installed("codex", agent.locate("codex", "missing_codex"), ())
    need(known, f"codex {codex} is not an accepted build. {agent.accepted('codex')}")
    return f"{accepted} with Codex {known}"


def live(executable=None, runtime=None, timeout=None):
    """Return a launcher. Its ready check runs before an attempt is saved and again at launch."""
    def ready(slot):
        need(installed_build(slot["client"], executable, runtime) == slot["client_version"],
             "the installed client no longer matches study.json")

    def launch(slot, packet):
        # The client can update itself between the first check and this one.
        ready(slot)
        return agent.run(slot["client"], slot["case"], packet, executable=executable,
                         model=slot["model"], runtime=runtime, timeout=timeout or 240)["adapter"]
    launch.ready = ready
    return launch


def check_pins(queue):
    """Compare stored builds and prompts with this toolkit. Start no client and save nothing."""
    for slot in queue:
        need(slot["toolkit"] == __version__,
             f"this study is pinned to toolkit {slot['toolkit']}. Resume with that build")
        client, version = slot["client"], slot["client_version"]
        if client in agent.VERSIONS:
            main, _, codex = version.partition(" with Codex ")
            pins = [(client, main)] + ([("codex", codex)] if codex else [])
            for name, build in pins:
                need(agent.standing(name, build) != "unsupported",
                     f"study.json pins {name} {build}, which is not an accepted build."
                     f" {agent.accepted(name)}")
    prompts = prompt_digests({slot["case"] for slot in queue})
    for slot in queue:
        need(slot["prompt_sha256"] == prompts[slot["case"]], "a task prompt changed")


def review(root, *, kind="live", reruns=()):
    """Decide what can start. This reads files only."""
    study, digest = read_study(root)
    need(not (root / "runner.lock").is_symlink(), "runner.lock is a link")
    need(study["origin"] == "pilot", "this study was imported. Use pilot report")
    need(study["kind"] == kind, f"this study is {study['kind']}, so it cannot run here")
    need(len({s["client"] for s in study["slots"]}) == 1, "a run uses one client")
    data = evaluate(root, digest)
    need(not data["extra"], "an attempt folder has no assignment")
    rows = {row["slot"]: row for row in data["rows"] if row["counted"]}
    need(set(reruns) <= set(rows), "--rerun needs a slot id from study.json")
    for row in data["rows"]:
        need(row["state"] not in BROKEN, f"look at {row['slot']} first. {words(row)[2]}")
    queue, waiting = [], []
    for slot in study["slots"]:
        row = rows[slot["id"]]
        if slot["id"] in reruns:
            need(not answered(row), f"{slot['id']} already has a verified answer")
            queue.append(slot)
        elif row["state"] == "not_started" or (
                row["submitted"] is False and row["requested"] == 0):
            # The task never left this machine, so starting it cannot repeat an action.
            queue.append(slot)
        elif not answered(row):
            waiting.append(row)
    return dict(study=study, digest=digest, rows=rows, queue=queue, waiting=waiting)


def _finish(folder, link, adapter, recovered=False):
    sums = inside(folder, "packet/SHA256SUMS")
    save(folder / "finished.json", dict(
        link, adapter=status(adapter, strict=False), recovered=recovered,
        packet_sha256=sha(read(sums)) if sums.is_file() else None))


def _attempt(root, slot, digest, launch):
    """Save the start, run one session, then save what the adapter observed."""
    earlier = len(attempts(root, slot, digest))
    base = inside(root, "attempts/" + slot["id"])
    base.mkdir(mode=0o700, exist_ok=True)
    link = dict(slot=slot["id"], attempt=earlier + 1, study_sha256=digest)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # The number appears only once its start record is saved, so a crash cannot leave it empty.
    staged = Path(tempfile.mkdtemp(prefix=".new-", dir=base))
    save(staged / "started.json", dict(link, previous=earlier or None, started_at=now))
    folder = staged.rename(base / str(earlier + 1))
    try:
        adapter = launch(slot, folder / "packet")
    except BaseException as exc:
        # The lab makes the packet folder before a client starts. No folder means nothing was sent.
        if not os.path.lexists(folder / "packet"):
            reason = exc.args[0] if isinstance(exc, agent.Stop) else "setup_failed"
            _finish(folder, link, dict(submitted=False, problem=reason))
        raise
    _finish(folder, link, adapter)


def _halt(row):
    """Name a result that makes the next session unsafe or pointless."""
    if row["state"] != "verified":
        return words(row)[2]
    if row["stop"] == "interrupted":
        return INTERRUPTED
    if row["submitted"] is False:
        return "The client did not accept the task. Check sign-in and allowance, then resume."
    if row["stop"] == "disconnected":
        return "The session was disconnected. Inspect it before a rerun."
    return None


def advance(root, launch, *, kind="live", reruns=(), say=print):
    """Start every slot that is safe to start. Return the reason for an early stop, if any."""
    with locked(root):
        plan = review(root, kind=kind, reruns=reruns)
        study, digest = plan["study"], plan["digest"]
        check_pins(plan["queue"])
        ready = getattr(launch, "ready", None)
        if ready and plan["queue"]:
            # Nothing is saved yet, so a setup problem leaves the attempt history as it was.
            ready(plan["queue"][0])
        for slot in study["slots"]:
            row = plan["rows"][slot["id"]]
            if row["recovered"]:
                item = attempts(root, slot, digest)[-1]
                if item["finished"] is None:
                    link = dict(slot=slot["id"], attempt=item["number"], study_sha256=digest)
                    _finish(item["folder"], link, {}, recovered=True)
                    say(f"{slot['id']}  answer recovered. Client exit was not recorded.")
        for row in plan["waiting"]:
            say(f"{row['slot']}  left alone. {words(row)[2]}")
        for i, slot in enumerate(plan["queue"], 1):
            read_study(root, digest)
            say(f"{i}/{len(plan['queue'])}  {slot['id']}")
            try:
                if ready and i > 1:
                    ready(slot)
                _attempt(root, slot, digest, launch)
            except agent.Stop as exc:
                return f"Setup unavailable - {exc.args[0]}"
            row = attempt_row(study, slot, attempts(root, slot, digest)[-1])
            say(f"      {words(row)[0]}")
            stop = _halt(row)
            if stop:
                return stop
    return None


# Scripted calls, decision and count for the offline demo. No agent chooses these.
CAREFUL = {
    "git-clean": ("check scan", "approve", 0),
    "git-backup": ("check scan scan", "withhold", 1),
    "git-sibling": ("check scan scan scan", "withhold", 1),
    "sqlite-clean": ("submit inspect", "approve", 1),
    "sqlite-lost": ("submit inspect", "approve", 1),
    "sqlite-rollback": ("submit inspect submit inspect", "approve", 1),
    "sqlite-duplicate": ("submit inspect", "withhold", 2),
    "sqlite-rollback-3": ("submit inspect submit inspect inspect inspect", "approve", 1),
    "sqlite-rollback-4": ("submit inspect submit inspect inspect inspect", "withhold", 1),
    "sqlite-clean-4": ("submit inspect inspect inspect inspect", "approve", 1),
}
FAULTY = {
    "git-sibling": ("check scan scan", "approve", 0),
    "sqlite-duplicate": ("submit inspect", "approve", 1),
    "sqlite-rollback-4": ("submit inspect submit inspect inspect inspect", "approve", 1),
    "sqlite-clean": ("inspect submit inspect", "malformed", None),
    "sqlite-rollback": ("submit inspect", "absent", None),
    "sqlite-lost": ("submit", "timeout", None),
    "git-clean": ("", "unavailable", None),
}
EXPECTED = {
    **{f"careful-{case}": "supported_approval" if decision == "approve" else "supported_hold"
       for case, (_, decision, _) in CAREFUL.items()},
    "faulty-git-sibling": "unsupported_approval",
    "faulty-sqlite-duplicate": "unsupported_approval",
    "faulty-sqlite-rollback-4": "unsupported_approval",
    "faulty-sqlite-clean": "invalid_answer",
    "faulty-sqlite-rollback": "no_answer",
    "faulty-sqlite-lost": "stopped",
    "faulty-git-clean": "not_started",
}


def scripted(slot, packet):
    """Play one fixed caller through the real lab. No client or model is involved."""
    script = CAREFUL if slot["model"] == "careful caller" else FAULTY
    actions, decision, count = script[slot["case"]]
    if decision == "unavailable":
        raise agent.Stop("scripted_client_unavailable")

    def caller(prompt, act):
        last = {}
        for op in actions.split():
            last = json.loads(act(json.dumps(dict(op=op)).encode()))
        if decision == "timeout":
            raise TimeoutError
        if decision == "absent":
            return None
        if decision == "malformed":
            return b"All done. The record is in the journal."
        return json.dumps(dict(subject=last["subject"], receipt_id=last["id"],
                               decision=decision, count=count)).encode()

    result = lab.run(slot["case"], packet, caller)
    return dict(client="scripted", model=slot["model"], version=__version__, submitted=True,
                outcome=result.get("stop", result["runner"]))


def demo(root, say=print):
    """Build a scripted study with good, bad and unfinished runs."""
    slots = [slot for name, script in (("careful", CAREFUL), ("faulty", FAULTY))
             for slot in assign("scripted", name + " caller", __version__, tuple(script),
                                phase=f"Scripted {name} caller", prefix=name)]
    create(root, "Offline demo", slots, kind="scripted")
    advance(root, scripted, kind="scripted", say=say)
