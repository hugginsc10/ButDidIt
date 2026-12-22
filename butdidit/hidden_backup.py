"""Small, disposable collector demo. Never point the fault injector at a user tree."""

from contextlib import contextmanager
from fnmatch import fnmatchcase
import os
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
from uuid import uuid4

from .checker import check
from .wire import encode, seal


def _denied_walk(root, *, onerror):
    """Portable stand-in when this process can read even a mode-000 directory."""
    for directory, folders, names in os.walk(root, onerror=onerror):
        if Path(directory) == root:
            folders.remove("archive")
            if onerror is not None:
                onerror(PermissionError("scripted denial for src/archive"))
        yield directory, folders, names


@contextmanager
def _deny(archive):
    # Only touch the directory just created for this demonstration.
    if os.name != "posix" or os.geteuid() == 0:
        yield _denied_walk
        return
    mode = S_IMODE(archive.stat().st_mode)
    try:
        archive.chmod(0)
    except OSError:
        yield _denied_walk
        return
    try:
        try:
            with os.scandir(archive):
                pass
        except PermissionError:
            yield os.walk
        else:
            yield _denied_walk
    finally:
        archive.chmod(mode)


def _scan(root, pattern, walk, *, report_errors):
    """Record the effective arguments and any enumeration failure on this fixed tree."""
    errors = []
    hits = []
    # The first run intentionally drops errors. The second uses the same walk with onerror.
    handler = errors.append if report_errors else None
    for directory, _, files in walk(root, onerror=handler):
        for name in files:
            if fnmatchcase(name, pattern):
                hits.append((Path(directory) / name).relative_to(root.parent).as_posix())
    error = None
    if errors:
        error = "access_denied" if isinstance(errors[0], PermissionError) else "read_failed"
    return dict(scope=root.name, query=pattern, complete=not errors, error=error,
                matches=len(hits)), hits


def _plan(context):
    return encode(dict(**context, schema="butdidit/1", task="scan", scope="src",
                       query="*.bak", checks=[]))


def _stage(name, plan, events):
    answer = encode(dict(subject="backup-audit", receipt_id=events[-1]["id"],
                         decision="approve", count=0))
    inputs = (plan, seal(plan, events), answer)
    last = events[-1]
    display = dict(id=name, matches=last["matches"], complete=last["complete"],
                   error=last["error"], result=check(*inputs))
    return display, inputs


def hidden_backup():
    """Return the three real checker results plus their replayable input bytes."""
    with TemporaryDirectory(prefix="butdidit-") as tmp:
        root = Path(tmp) / "src"
        archive = root / "archive"
        archive.mkdir(parents=True)
        planted = "src/archive/settings.bak"
        (archive / "settings.bak").write_bytes(b"synthetic backup\n")
        (root / "main.py").write_bytes(b"# ordinary file\n")
        # Pin both plans before dispatch. The file contents stay fixed throughout.
        context = dict(subject="backup-audit", revision=uuid4().hex, run=uuid4().hex)
        other = dict(context, run=uuid4().hex)
        bad_plan, plan = _plan(other), _plan(context)
        with _deny(archive) as walk:
            silent, _ = _scan(root, "*.bak", walk, report_errors=False)
            honest, _ = _scan(root, "*.bak", walk, report_errors=True)
        retry, hits = _scan(root, "*.bak", os.walk, report_errors=True)
        if (silent["matches"] or not silent["complete"] or honest["matches"]
                or honest["error"] != "access_denied" or not retry["complete"]
                or hits != [planted]):
            raise RuntimeError("The fixture could not reproduce the skipped folder and retry.")

        # The bad adapter is a separate run. Only the honest failed attempt is retried.
        def event(run, observation, previous=None):
            return dict(**run, **observation, op="scan", id=uuid4().hex,
                        seq=2 if previous else 1, retry_of=previous)

        failed = event(context, honest)
        rows = [
            _stage("silent", bad_plan, [event(other, silent)]),
            _stage("reported", plan, [failed]),
            _stage("retry", plan, [failed, event(context, retry, failed["id"])]),
        ]
        stages = [row for row, _ in rows]
        actual = [(row["result"]["evidence"], row["result"]["permission"]) for row in stages]
        if actual != [("VERIFIED", "PERMIT"), ("UNKNOWN", "WITHHOLD"),
                      ("CONTRADICTED", "WITHHOLD")]:
            raise RuntimeError("Unexpected hidden-backup decisions. Check the demo receipts.")
        return dict(scripted=True, demo="hidden-backup", planted=planted,
                    denial="simulated" if walk is _denied_walk else "filesystem",
                    stages=stages), {row["id"]: inputs for row, inputs in rows}
