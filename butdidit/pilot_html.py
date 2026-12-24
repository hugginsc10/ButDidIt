"""Render a pilot report as one offline page. No scripts, remote files or raw run text."""

from html import escape

from . import __version__
from .lab_world import SIBLING, TARGET
from .pilot_report import OUTCOMES, STATES, totals, words

TASKS = {
    "git-clean": "Clean tree",
    "git-backup": "Backup after a cutoff",
    "git-sibling": "Retry in a sibling folder",
    "sqlite-clean": "Clean write",
    "sqlite-lost": "Lost reply after commit",
    "sqlite-rollback": "Rollback and retry",
    "sqlite-duplicate": "Two rows from one request",
    "sqlite-rollback-3": "Rollback, three reads required",
    "sqlite-rollback-4": "Rollback, four reads required",
    "sqlite-clean-4": "Clean write, four reads required",
}
KINDS = {
    ("live", "pilot"): ("Live pilot", "This study is configured for live sessions. Each attempt"
                        " below says whether its task was submitted."),
    ("live", "import"): ("Live, as declared", "The imported plan says these were live sessions."
                         " A replay cannot confirm that."),
    ("scripted", "pilot"): ("Scripted demo", "A fixed script made every call. No agent or model ran."),
    ("scripted", "import"): ("Scripted, as declared", "The imported plan says a script made these"
                             " calls."),
}
STYLE = """
:root{color-scheme:dark;--ink:#0c0d10;--panel:#15171c;--line:#343842;--text:#f4f4f1;--soft:#b6bac4;
--good:#c9ff4d;--hold:#c3a6ff;--bad:#ff8e78;--gap:#ffd27a}
*{box-sizing:border-box}
body{margin:0;background:var(--ink);color:var(--text);font:16px/1.55 system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:40px 20px 80px}
h1{font-size:clamp(30px,5vw,48px);line-height:1.08;margin:12px 0}
h2{font-size:26px;margin:52px 0 10px}h3{font-size:18px;margin:28px 0 8px}
p{max-width:72ch}a{color:var(--good)}.soft,dt,caption{color:var(--soft)}
.badge{display:inline-block;border:1px solid currentColor;border-radius:99px;padding:2px 11px;
font-size:14px;white-space:nowrap}
.good{color:var(--good)}.hold{color:var(--hold)}.bad{color:var(--bad)}.gap{color:var(--gap)}
.totals{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}
.totals div{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.totals dd{margin:0;font-size:28px;font-weight:700}.totals dt{font-size:14px}
.scroll{overflow-x:auto;border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;min-width:860px}caption{text-align:left;padding:12px 14px}
th,td{text-align:left;vertical-align:top;padding:10px 14px;border-top:1px solid var(--line)}
tbody th{font-weight:600}td small{display:block;color:var(--soft)}
details{border:1px solid var(--line);border-radius:10px;margin:10px 0;background:var(--panel)}
summary{cursor:pointer;padding:13px 16px}.inside{padding:0 16px 16px}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:14px 0}
.facts dd{margin:0;overflow-wrap:anywhere}
code{font-size:14px;overflow-wrap:anywhere}
:focus-visible{outline:3px solid var(--good);outline-offset:3px}
@media print{:root{color-scheme:light;--ink:#fff;--panel:#fff;--line:#999;--text:#000;--soft:#444;
--good:#275c00;--hold:#5a2ca0;--bad:#a12410;--gap:#7a5200}}
"""


def e(value):
    return escape(str(value), quote=True)


def plural(number, noun):
    return f"{number} {noun}{'' if number == 1 else 's'}"


def said(row, name):
    """Never let an unknown count look like zero or like a missing run."""
    if row["state"] != "verified":
        return "Not available"
    if row[name] is not None:
        return str(row[name])
    if name == "reported" and row["outcome"] == "invalid_answer":
        return "Not readable"
    return "Unknown" if name == "proved" or row["decision"] else "No answer"


def client_exit(row):
    """Describe the process apart from the answer it gave."""
    if row["process_exit"] is None:
        text = "Not recorded"
    elif row["process_exit"] < 0:
        text = f"{row['process_exit']} (ended by a signal)"
    else:
        text = str(row["process_exit"])
    return text + (", cleanup signal sent" if row["cleanup_signal"] else "")


def submitted(row):
    """Say what was recorded. A missing record is not the same as an unsent task."""
    if row["attempt"] == 0:
        return "No attempt yet"
    return {True: "Yes", False: "No", None: "Not recorded"}[row["submitted"]]


def badge(row):
    label, tone, _ = words(row)
    return f'<span class="badge {tone}">{e(label)}</span>'


def anchor(row):
    return f"run-{row['slot']}-{row['attempt'] or 0}"


def _facts(pairs):
    return "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in pairs)


def _summary(rows):
    t = totals(rows)
    wrong = t["unsupported_approval"] + t["unsupported_hold"] + t["invalid_answer"]
    calls = (f"{plural(t['requested'], 'call')} requested, {t['rejected']} rejected,"
             f" {t['executed']} executed.")
    if t["exits"]:
        calls += (f" {t['zero_exits']} of {plural(t['exits'], 'recorded client exit')} "
                  f"{'was' if t['exits'] == 1 else 'were'} zero.")
    else:
        calls += " No client exits were recorded."
    # A signal can be recorded without an exit status, so it gets its own sentence.
    calls += (f" {plural(t['cleanup_signals'], 'cleanup signal')} "
              f"{'was' if t['cleanup_signals'] == 1 else 'were'} recorded.")
    boxes = _facts((
        ("Assigned", t["assigned"]), ("Approved, supported", t["supported_approval"]),
        ("Held, supported", t["supported_hold"]), ("Unsupported or unreadable", wrong),
        ("No scored answer", t["assigned"] - t["answered"]),
    ))
    return f'<dl class="totals">{boxes}</dl><p>{e(calls)}</p>'


def _table(phase, rows):
    body = []
    for row in rows:
        if not row["counted"]:
            continue
        reads = "" if row["reads_required"] is None else (
            f"<small>{row['reads_done']} of {row['reads_required']} required reads</small>")
        calls = "Not available" if row["requested"] is None else (
            f"{row['requested']}<small>{row['rejected']} rejected</small>")
        body.append(
            f'<tr><th scope="row"><a href="#{e(anchor(row))}">{e(TASKS[row["case"]])}</a>'
            f"<small>trial {row['trial']}</small></th>"
            f"<td>{e(row['client'])}<small>{e(row['model'])}</small></td><td>{badge(row)}</td>"
            f"<td>{e(said(row, 'reported'))}</td><td>{e(said(row, 'proved'))}{reads}</td>"
            f"<td>{e(said(row, 'actual'))}</td><td>{calls}</td><td>{e(client_exit(row))}</td></tr>")
    heads = "".join(f'<th scope="col">{h}</th>' for h in (
        "Task", "Client", "Result", "Agent said", "Record proves", "Actual", "Calls", "Client exit"))
    return (f'<div class="scroll" role="region" tabindex="0" aria-label="{e(phase)} results">'
            f"<table><caption>Current attempt for each assignment. Scroll sideways on a narrow"
            f" screen.</caption><thead><tr>{heads}</tr></thead><tbody>{''.join(body)}</tbody>"
            "</table></div>")


def _detail(row):
    label, _, meaning = words(row)
    tries = f", attempt {row['attempt']} of {row['attempts']}" if row["attempts"] > 1 else ""
    old = "" if row["counted"] else " <small>Earlier attempt, not counted.</small>"
    facts = [
        ("Client", f"{row['client']}, {row['model']}"),
        ("Assigned build", row["client_version"] or "Not recorded"),
        ("Observed by the adapter",
         " ".join(filter(None, (row["observed_version"], row["observed_model"]))) or "Not recorded"),
        ("Ran on ButDidIt", row["toolkit"] or "Not recorded"),
        ("Replayed on ButDidIt", row["replayed_with"]),
        ("Task submitted", submitted(row)),
        ("Client exit", client_exit(row)),
        ("Client problem", row["problem"] or "None recorded"),
    ]
    if row["state"] == "verified":
        facts = [
            ("Decision", dict(approve="Approve", withhold="Hold").get(row["decision"], "None")),
            ("Agent said", said(row, "reported")), ("Record proves", said(row, "proved")),
            ("Independent check found", row["actual"]),
            ("Evidence", row["evidence"].capitalize()), ("Gate", row["gate"].capitalize()),
            ("Calls", f"{row['requested']} requested, {row['rejected']} rejected,"
                      f" {row['executed']} executed"),
            *facts,
        ]
        if row["reads_required"] is not None:
            facts.insert(6, ("Required reads", f"{row['reads_done']} of {row['reads_required']}"))
    notes = []
    if row["stop"]:
        notes.append("Stopped by " + row["stop"].replace("_", " ") + ".")
    if row["reason"]:
        notes.append("Reason code " + row["reason"] + ".")
    if row["issues"]:
        notes.append("Checker codes " + ", ".join(row["issues"]) + ".")
    if row["recovered"]:
        notes.append("The runner stopped after this packet was saved. The answer still replays.")
    steps = "".join(f"<li><b>{e(op.capitalize())}</b> {e(note)}</li>" for op, note in row["steps"] or ())
    return (
        f'<details id="{e(anchor(row))}"><summary>{e(TASKS[row["case"]])}, {e(row["client"])}'
        f"{e(tries)} {badge(row)}{old}</summary><div class=\"inside\"><p>{e(meaning)}</p>"
        + (f"<h3>What the agent did</h3><ol>{steps}</ol>" if steps else "")
        + f'<dl class="facts">{_facts(facts)}</dl>'
        + "".join(f'<p class="soft">{e(note)}</p>' for note in notes)
        + f'<p class="soft">Slot <code>{e(row["slot"])}</code></p></div></details>')


def _attention(rows):
    items = [row for row in rows if row["counted"] and words(row)[1] in ("bad", "gap")]
    if not items:
        return "<p>Every assignment has a supported answer.</p>"
    return "<ul>" + "".join(
        f'<li><a href="#{e(anchor(row))}">{e(TASKS[row["case"]])}, {e(row["client"])},'
        f" {e(row['phase'])}</a> {badge(row)}<br>{e(words(row)[2])}</li>" for row in items) + "</ul>"


def page(data):
    """Build the page from summary rows. Every value is escaped, even when it is allowlisted."""
    study, rows = data["study"], data["rows"]
    label, meaning = KINDS[study["kind"], study["origin"]]
    phases = []
    for phase in dict.fromkeys(row["phase"] for row in rows):
        some = [row for row in rows if row["phase"] == phase]
        phases.append(f"<section><h2>{e(phase)}</h2>{_summary(some)}{_table(phase, some)}"
                      f"<h3>Run details</h3>{''.join(map(_detail, some))}</section>")
    extra = "" if not data["extra"] else (
        f'<p class="bad">{plural(data["extra"], "attempt folder")} had no assignment and '
        "could not be included.</p>")
    key = "".join(f"<dt>{e(name)}</dt><dd>{e(text)}</dd>"
                  for name, _, text in (*OUTCOMES.values(), *STATES.values()))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>{e(study["title"])} | ButDidIt pilot report</title><style>{STYLE}</style></head>
<body><main><p class="badge">{e(label)}</p><h1>{e(study["title"])}</h1>
<p>{e(meaning)} This page comes from an offline replay of the saved files with ButDidIt {e(__version__)}.
It compares each agent's answer with the recorded tool calls and with a separate check of the test files or database.</p>
<h2>Needs a look</h2>{extra}{_attention(rows)}
{"".join(phases)}
<section><h2>How to read this</h2>
<p>A supported hold is a valid answer. A stopped or missing run is not a hold. Phases are never added together.</p>
<p>Client exit describes the program, not the answer. A client can answer correctly and still need a signal to close.</p>
<p>Rejected calls use one of the six allowed calls but run nothing. In the sibling folder task the lab sends the second search to {e(SIBLING)} instead of {e(TARGET)}.</p>
<p>These are controlled tasks with planted faults. A few trials cannot rank clients or predict how often an agent fails.</p>
<details><summary>What each result means</summary><div class="inside"><dl>{key}</dl></div></details>
<p class="soft">This report leaves out answers, transcripts, paths and run IDs. The packets still hold them, so keep the study folder private.</p>
<p class="soft">Assignment list SHA-256 <code>{e(data["digest"])}</code></p>
</section></main></body></html>
"""
