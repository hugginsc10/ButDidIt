"""Study files for pilots. A frozen assignment list, attempt records and safe paths."""

import json
import os
import re
import tempfile
from contextlib import suppress

from .agent_host import VERSIONS
from .lab_world import CASES, sha

SCHEMA = "butdidit/pilot/1"
PLAN = "study.json"
LIMIT = 1048576
# Every value a report can show starts with a letter or digit, so none can open a formula.
TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._+:/()-]{0,95}")
NAME = re.compile(r"[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?")
CODE = re.compile(r"[a-z][a-z0-9_.]{0,63}")
DIGEST = re.compile(r"[0-9a-f]{64}")
PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._ -]{0,127}(?:/[A-Za-z0-9_][A-Za-z0-9._ -]{0,127}){0,15}")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
BUILD = re.compile(r"[0-9][0-9A-Za-z.+-]{0,63}")
STAMP = re.compile(r"[0-9]{4}(?:-[0-9]{2}){2}T[0-9]{2}(?::[0-9]{2}){2}\+00:00")
FAMILIES = dict(agy="gemini-", claude="claude-", codex="gpt-", olympus="gpt-")
STUDY_FIELDS = ("schema", "kind", "origin", "title", "timeout", "slots")
SLOT_FIELDS = ("id", "phase", "trial", "client", "model", "client_version", "toolkit", "case",
               "prompt_sha256", "packet", "packet_sha256", "adapter")
STATUS = dict(client=TEXT, model=TEXT, version=TEXT, codex_version=TEXT, submitted=bool,
              process_exit=int, cleanup_signal=bool, elapsed_ms=int, problem=CODE, denial=CODE,
              outcome=CODE)
LINK = {"slot", "attempt", "study_sha256"}
RECORDS = dict(started=LINK | {"previous", "started_at"},
               finished=LINK | {"adapter", "recovered", "packet_sha256"})


class PilotError(ValueError):
    """A reason that is safe to print. Never put file contents or full paths in it."""


def need(condition, reason):
    if not condition:
        raise PilotError(reason)


def text(value):
    # A colon and slash together would admit URLs and Windows drive paths.
    return type(value) is str and TEXT.fullmatch(value) is not None and ":/" not in value


def match(pattern, value):
    if pattern is TEXT:
        return text(value)
    return type(value) is str and pattern.fullmatch(value) is not None


def load(raw):
    """Read a JSON object. Unlike the evidence format, a process exit can be negative."""
    need(len(raw) <= LIMIT, "a JSON file is larger than 1 MiB")

    def unique(pairs):
        value = dict(pairs)
        need(len(value) == len(pairs), "a JSON file repeats a key")
        return value

    def refuse(_):
        raise PilotError("a JSON file has a number that is not finite")

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=refuse)
    except PilotError:
        raise
    except (ValueError, RecursionError):
        raise PilotError("a JSON file is not valid") from None
    need(type(value) is dict, "a JSON file must hold one object")
    return value


def read(path):
    need(path.is_file() and not path.is_symlink(), f"{path.name} is missing or is a link")
    with path.open("rb") as f:
        return f.read(LIMIT + 1)


def save(path, value):
    """Write one complete record. Never leave a partial file or replace an earlier record."""
    if os.path.lexists(path):
        raise FileExistsError(path.name)
    # A new private file with a random name. An existing link is never opened.
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(json.dumps(value, indent=2, sort_keys=True).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    except BaseException:
        with suppress(OSError):
            os.unlink(temp)
        raise


def inside(root, relative):
    """Follow a relative path under the study folder. Refuse every link on the way."""
    need(match(PATH, relative), "a study path must be relative, with plain folder names")
    path = root
    for part in relative.split("/"):
        path = path / part
        need(not path.is_symlink(), "a study path uses a link")
    return path


def status(value, *, strict=True):
    """Keep the adapter fields a report can show. Everything else is dropped."""
    kept = {}
    for name, kind in STATUS.items():
        item = value.get(name)
        if item is None:
            continue
        good = match(kind, item) if isinstance(kind, re.Pattern) else type(item) is kind
        need(good or not strict, f"adapter field {name} has the wrong type or characters")
        if good:
            kept[name] = item
    return kept


def _slot(number, raw, origin):
    where = f"slot {number}"
    need(type(raw) is dict, f"{where} must be an object")
    need(set(raw) <= set(SLOT_FIELDS), f"{where} has an unknown field")
    slot = {name: raw.get(name) for name in SLOT_FIELDS}
    slot["phase"] = "Study" if slot["phase"] is None else slot["phase"]
    slot["trial"] = 1 if slot["trial"] is None else slot["trial"]
    need(match(NAME, slot["id"]), f"{where} needs an id of lowercase letters, digits, . _ or -")
    need(slot["case"] in CASES, f"{where} needs a case from lab list")
    need(type(slot["trial"]) is int and 1 <= slot["trial"] <= 9999, f"{where} trial must be 1 or more")
    for field in ("phase", "client", "model"):
        need(text(slot[field]), f"{where} needs a short plain {field}")
    for field in ("client_version", "toolkit"):
        need(slot[field] is None or text(slot[field]), f"{where} has an invalid {field}")
    for field in ("prompt_sha256", "packet_sha256"):
        need(slot[field] is None or match(DIGEST, slot[field]),
             f"{where} {field} must be 64 lowercase hex digits")
    if origin == "import":
        need(match(PATH, slot["packet"]), f"{where} needs a relative packet folder")
        adapter = slot["adapter"]
        if type(adapter) is dict:
            need(set(adapter) <= set(STATUS), f"{where} adapter has an unknown field")
            status(adapter)
        else:
            need(adapter is None or match(PATH, adapter),
                 f"{where} adapter must be an object or a relative JSON file")
    else:
        need(all(slot[k] is None for k in ("packet", "packet_sha256", "adapter")),
             f"{where} belongs to a pilot run, so its packet is recorded per attempt")
        need(all(slot[k] for k in ("client_version", "toolkit", "prompt_sha256")),
             f"{where} is missing a pinned build or prompt")
    return slot


def _live_plan(slots):
    """The runner starts one exact client, model and build, once per task."""
    pins = {(s["client"], s["model"], s["client_version"], s["toolkit"]) for s in slots}
    need(len(pins) == 1, "a live pilot uses one client, model and build")
    ((client, model, version, _),) = pins
    need(client in VERSIONS, "a live pilot needs a known client")
    need(match(MODEL, model) and model.startswith(FAMILIES[client]),
         "a live pilot needs an exact model ID for its client")
    main, joined, codex = version.partition(" with Codex ")
    need(match(BUILD, main) and (match(BUILD, codex) if client == "olympus" else not joined),
         "a live pilot needs one exact client build")
    need(len({s["case"] for s in slots}) == len(slots), "a live pilot assigns each task once")
    need(all(s["id"] == f"{client}-{s['case']}" for s in slots),
         "a live pilot slot id must join its client and task")


def check_plan(raw):
    """Validate a whole assignment list before any packet is opened or client started."""
    need(raw.get("schema") == SCHEMA, f"study.json needs schema {SCHEMA}")
    need(set(raw) <= set(STUDY_FIELDS), "study.json has an unknown field")
    need(raw.get("kind") in ("live", "scripted"), "study.json kind must be live or scripted")
    need(raw.get("origin") in ("pilot", "import"), "study.json origin must be import")
    title = raw.get("title", "Pilot study")
    need(text(title), "study.json needs a short plain title")
    timeout = raw.get("timeout")
    need(timeout is None or (type(timeout) is int and 1 <= timeout <= 900),
         "study.json timeout must be 1 to 900 seconds")
    slots = raw.get("slots")
    need(type(slots) is list and 1 <= len(slots) <= 1000, "study.json needs 1 to 1000 slots")
    slots = [_slot(i, slot, raw["origin"]) for i, slot in enumerate(slots, 1)]
    for fields, reason in (
        (("id",), "two slots share an id"),
        (("phase", "client", "model", "client_version", "case", "trial"),
         "two slots share an assignment. Number repeats with trial"),
    ):
        need(len({tuple(s[f] for f in fields) for s in slots}) == len(slots), reason)
    packets = [s["packet"].casefold() for s in slots if s["packet"]]
    need(len(set(packets)) == len(packets), "two slots share a packet folder")
    if (raw["kind"], raw["origin"]) == ("live", "pilot"):
        _live_plan(slots)
    return dict(kind=raw["kind"], origin=raw["origin"], title=title, timeout=timeout, slots=slots)


def read_study(root, digest=None):
    """Return the checked plan and the digest of its exact bytes."""
    need(root.is_dir(), "the study folder does not exist")
    raw = read(root / PLAN)
    found = sha(raw)
    need(digest is None or found == digest, "study.json does not match the digest you gave")
    return check_plan(load(raw)), found


def adapter_status(root, slot):
    """Read optional client metadata. A saved agent run report works without changes."""
    adapter = slot["adapter"]
    if type(adapter) is str:
        adapter = load(read(inside(root, adapter)))
        if "adapter" in adapter:
            adapter = adapter["adapter"]
            need(type(adapter) is dict, "a saved adapter record is not an object")
    return status(adapter or {})


def _folder(path):
    """List a real folder. Refuse any link in it, even a dangling or hidden one."""
    need(path.is_dir() and not path.is_symlink(), "an attempt path is not a real folder")
    found = list(path.iterdir())
    need(not any(p.is_symlink() for p in found), "an attempt folder contains a link")
    return {p.name for p in found}


def _record(path, slot, number, digest):
    """Read one record exactly as the runner writes it. Never repair or skip a bad value."""
    record = load(read(path))
    need((record.get("slot"), record.get("attempt"), record.get("study_sha256"))
         == (slot["id"], number, digest), "study.json or an attempt record changed")
    need(set(record) == RECORDS[path.stem] and type(record["attempt"]) is int,
         "an attempt record has missing or unknown fields")
    if path.stem == "started":
        previous = record["previous"]
        need(previous is None if number == 1 else type(previous) is int and previous == number - 1,
             "an attempt does not follow the one before it")
        need(match(STAMP, record["started_at"]), "an attempt record has an invalid start time")
        return record
    adapter, recovered, pin = (record[k] for k in ("adapter", "recovered", "packet_sha256"))
    need(type(adapter) is dict and status(adapter) == adapter, "an adapter record is not valid")
    need(type(recovered) is bool and (pin is None or match(DIGEST, pin)),
         "an attempt record has an invalid value")
    # A recovered answer has no client status. Every other session records whether it was sent.
    need(not adapter if recovered else "submitted" in adapter, "an adapter record is incomplete")
    return record


def attempts(root, slot, digest):
    """List the attempts for a slot in order, with the record written on each side of a launch."""
    need((root / "attempts").is_dir(), "the attempts folder is missing")
    base = inside(root, "attempts/" + slot["id"])
    if not base.exists():
        return []
    names = {name for name in _folder(base) if not name.startswith(".")}
    need(names == {str(i) for i in range(1, len(names) + 1)}, "an attempt folder is missing or extra")
    found = []
    for number in range(1, len(names) + 1):
        folder = base / str(number)
        files = _folder(folder)
        need("started.json" in files, "an attempt has no start record")
        if "packet" in files:
            _folder(folder / "packet")
        item = dict(number=number, folder=folder, packet=folder / "packet", finished=None)
        for name in RECORDS:
            if name + ".json" in files:
                item[name] = _record(folder / (name + ".json"), slot, number, digest)
        found.append(item)
    return found


def unassigned(root, study):
    """Count attempt folders that no slot asked for."""
    base = root / "attempts"
    if study["origin"] != "pilot" or not base.is_dir():
        return 0
    known = {slot["id"] for slot in study["slots"]}
    return sum(not p.name.startswith(".") and p.name not in known for p in base.iterdir())
