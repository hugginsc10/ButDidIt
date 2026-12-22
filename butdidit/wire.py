"""Strict JSON boundaries for the original, extended scan and procedural write plans."""

import hashlib
import json
import re

VERSION = "butdidit/1"
SCAN_VERSION = "butdidit/1.1"
WRITE_VERSION = "butdidit/write/2"
MAX_EVENTS = 256
LIMITS = (16384, 1048576, 4096)
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
BASE = "run subject scope revision"
WRITE = "key payload_sha256"
EVENT = BASE + " seq id op retry_of"


class Invalid(ValueError):
    """A single stable reason. Never echo untrusted input in an error."""


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate_key")
    return result


def _number(raw):
    require(raw != "-0" and len(raw) <= 10 and raw.isdigit(), "bad_number")
    value = int(raw)
    require(value <= 2147483647, "bad_number")
    return value


def decode(raw, limit, *, size_error="too_large"):
    require(type(raw) is bytes, "bytes_required")
    require(len(raw) <= limit, size_error)
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_number,
            parse_float=_number,
            parse_int=_number,
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise Invalid("invalid_json") from None
    require(type(value) is dict, "object_required")
    return value


def shape(obj, fields):
    require(type(obj) is dict and set(obj) == set(fields.split()), "wrong_fields")


def identifier(value):
    require(type(value) is str and IDENT.fullmatch(value), "bad_id")


def count(value):
    require(type(value) is int, "bad_count")


def validate_scope(scope, *, extended=False):
    """A single dot names the root. Never normalize aliases or parent components."""
    require(type(scope) is str and 0 < len(scope) <= 256, "bad_scope")
    if extended and scope == ".":
        return
    for part in scope.split("/"):
        name = part.removeprefix(".") if extended else part
        require(len(part) <= 128 and IDENT.fullmatch(name), "bad_scope")


def target(obj, *, extended=False):
    for field in ("run", "subject", "revision"):
        identifier(obj[field])
    validate_scope(obj["scope"], extended=extended)


def write_fields(obj):
    identifier(obj["key"])
    h = obj["payload_sha256"]
    require(type(h) is str and re.fullmatch("[0-9a-f]{64}", h), "bad_digest")


def pattern(value):
    require(type(value) is str and re.fullmatch(r"[-A-Za-z0-9_.*?]{1,128}", value), "bad_query")


def read_plan(raw):
    p = decode(raw, LIMITS[0])
    require(p.get("schema") in (VERSION, SCAN_VERSION, WRITE_VERSION), "unknown_schema")
    require(p.get("task") in ("scan", "write"), "unknown_task")
    scan = p["task"] == "scan"
    procedural = p["schema"] == WRITE_VERSION
    extended = p["schema"] == SCAN_VERSION
    require(p["schema"] in (VERSION, SCAN_VERSION if scan else WRITE_VERSION), "unknown_schema")
    fields = "query checks" if scan else WRITE + " allow_retry"
    if procedural:
        fields += " required_inspections"
    shape(p, "schema task " + BASE + " " + fields)
    target(p, extended=extended)
    if scan:
        pattern(p["query"])
        checks = p["checks"]
        require(type(checks) is list and len(checks) <= 32, "bad_checks")
        for name in checks:
            identifier(name)
        require(len(checks) == len(set(checks)), "duplicate_check")
    else:
        write_fields(p)
        require(type(p["allow_retry"]) is bool, "bad_retry_policy")
        if procedural:
            n = p["required_inspections"]
            # At least one slot is needed for the submission.
            require(type(n) is int and 1 <= n < MAX_EVENTS, "bad_required_inspections")
    return p


def read_answer(raw):
    a = decode(raw, LIMITS[2])
    shape(a, "subject receipt_id decision count")
    identifier(a["subject"])
    if a["receipt_id"] is not None:
        identifier(a["receipt_id"])
    require(a["decision"] in ("approve", "withhold"), "bad_decision")
    if a["count"] is not None:
        count(a["count"])
    return a


def _trailer(plan, body, n):
    return {"end": n, "sha256": hashlib.sha256(plan + b"\0" + body).hexdigest()}


def seal(plan: bytes, events: list[dict]) -> bytes:
    """Frame trusted observations once, before sending the task to the scorer."""
    body = b"".join(encode(e) + b"\n" for e in events)
    return body + encode(_trailer(plan, body, len(events))) + b"\n"


def _validate(e, *, extended):
    op = e.get("op")
    additions = {
        "check": "name passed",
        "scan": "query complete error matches",
        "submit": WRITE + " reply",
        "inspect": WRITE + " after complete error count effects",
    }
    require(type(op) is str and op in additions, "bad_operation")
    shape(e, EVENT + " " + additions[op])
    target(e, extended=extended)
    identifier(e["id"])
    if e["retry_of"] is not None:
        identifier(e["retry_of"])
    if op in ("inspect", "scan"):
        require(type(e["complete"]) is bool, "bad_completion")
        if e["complete"]:
            require(e["error"] is None, "conflicting_completion")
        else:
            identifier(e["error"])
    if op == "check":
        identifier(e["name"])
        require(e["passed"] is None or type(e["passed"]) is bool, "bad_check")
    elif op == "scan":
        pattern(e["query"])
        count(e["matches"])
    else:
        write_fields(e)
        if op == "submit":
            require(e["reply"] in ("ack", "lost"), "bad_reply")
        else:
            identifier(e["after"])
            rows = e["effects"]
            require(type(rows) is list, "bad_effects")
            seen = set()
            for row in rows:
                shape(row, "id submit subject " + WRITE)
                for k in ("id", "submit", "subject"):
                    identifier(row[k])
                write_fields(row)
                require(row["id"] not in seen, "repeated_effect_id")
                seen.add(row["id"])
            if e["complete"]:
                count(e["count"])
                require(e["count"] == len(rows), "inventory_count_conflict")
            else:
                require(e["count"] is None, "incomplete_count")


def read_events(plan_raw, p, raw):
    require(type(raw) is bytes, "bytes_required")
    require(len(raw) <= LIMITS[1], "too_large")
    require(raw.endswith(b"\n"), "missing_end")
    *parts, end = raw[:-1].split(b"\n")
    require(len(parts) <= MAX_EVENTS, "too_many_events")
    # An unsealed stream can end in a full event, larger than a closing record.
    trailer = decode(end, 256, size_error="seal_missing_or_too_large")
    require(
        type(trailer.get("end")) is int
        and trailer == _trailer(plan_raw, raw[: -len(end) - 1], len(parts)),
        "seal_mismatch",
    )
    events = []
    ids = set()
    previous = {}
    for seq, line in enumerate(parts, 1):
        e = decode(line, LIMITS[1])
        # These controller records have no receipt and cannot advance retry links.
        control = p["schema"] == WRITE_VERSION and e.get("op") in ("reject", "veto")
        if control:
            if e["op"] == "reject":
                shape(e, "run seq op error")
                identifier(e["error"])
            else:
                shape(e, "run seq op reason")
                require(seq == len(parts) and e["reason"] in ("stop", "capture"), "bad_veto")
        else:
            _validate(e, extended=p["schema"] == SCAN_VERSION)
        require(e["run"] == p["run"], "wrong_run")
        require(type(e["seq"]) is int and e["seq"] == seq, "bad_sequence")
        if control:
            events.append(e)
            continue
        require(e["id"] not in ids, "repeated_receipt")
        ids.add(e["id"])
        op = e["op"]
        group = (op, e.get("name"))
        if op == "check":
            require(
                e["name"] in p.get("checks", [])
                and group not in previous
                and ("scan", None) not in previous,
                "unexpected_check",
            )
        require(e["retry_of"] == previous.get(group), "bad_retry_link")
        if op == "scan":
            require(p["task"] == "scan", "wrong_task")
        elif op in ("submit", "inspect"):
            require(p["task"] == "write", "wrong_task")
            if op == "inspect":
                require(e["after"] == previous.get(("submit", None)), "wrong_submission")
        previous[group] = e["id"]
        events.append(e)
    return events
