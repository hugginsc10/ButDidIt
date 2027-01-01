"""Build the toolkit with Python alone, or stage all downloads for a website build."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from string import Template
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

SITE = Path(__file__).resolve().parents[1]
ROOT = SITE.parent
SOURCES = Path(__file__).with_name("source-files.txt").read_text(encoding="utf-8").splitlines()
LICENSES = (
    "react", "react-dom", "scheduler", "@tabler/icons-react",
    "@fontsource-variable/inter", "@fontsource-variable/geist-mono",
)
FILM_FILES = ("preview.jpg", "ButDidIt.mp4", "ButDidIt.vtt",
              "hidden-backup.jpg", "hidden-backup.mp4", "hidden-backup.vtt",
              "right-count.jpg", "right-count.mp4", "right-count.vtt")
PORTRAITS = ("ButDidIt-vertical.mp4", "hidden-backup-vertical.mp4", "right-count-vertical.mp4")
INPUTS = {"plan.json": "plan", "events.jsonl": "events", "answer.txt": "answer"}
ENTRY = b"from butdidit.__main__ import main\nraise SystemExit(main())\n"


def write_zip(path, entries, prefix=""):
    # Fixed order, timestamps and permissions keep rebuilds independent of the worktree.
    with ZipFile(path, "w") as archive:
        for name, body in sorted(entries.items()):
            info = ZipInfo(prefix + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            method = ZIP_STORED if name.endswith((".mp4", ".jpg")) else ZIP_DEFLATED
            archive.writestr(info, body, compress_type=method, compresslevel=9)


def toolkit(destination):
    source = {}
    for name in SOURCES:
        if not re.fullmatch(r"(?:butdidit/|examples/|demo/|tests/)?[\w.-]+", name) or ".." in name:
            raise ValueError(f"Unexpected source path {name}")
        if name in source or (ROOT / name).resolve() != ROOT / name:
            raise ValueError(f"Repeated or linked source path {name}")
        source[name] = (ROOT / name).read_bytes()
    app = {n: data for n, data in source.items() if n.startswith("butdidit/")}
    app.update({"LICENSE": source["LICENSE"], "__main__.py": ENTRY})
    destination.mkdir(parents=True, exist_ok=True)
    write_zip(destination / "butdidit.pyz", app)
    # Both demos embed the same toolkit modules as the CLI.
    for name in ("right-count", "release-gate"):
        entry = "examples/" + name.replace("-", "_") + ".py"
        demo = {**app, "__main__.py": source[entry]}
        for member in ("examples/__init__.py", "examples/receipts.py"):
            demo[member] = source[member]
        write_zip(destination / (name + ".pyz"), demo)
    write_zip(destination / "ButDidIt-source.zip", source, "butdidit-source/")
    return source


def checksums(directory, names):
    lines = [sha256((directory / name).read_bytes()).hexdigest() + "  " + name
             for name in sorted(names)]
    (directory / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")


def frozen_inputs(record):
    """Render the original bytes as literals, one line per receipt, never as code."""
    plan, events, answer = (record[field].encode() for field in INPUTS.values())
    lines = "".join(f"        {line!r}\n" for line in events.splitlines(keepends=True))
    return f"(\n    {plan!r},\n    (\n{lines}    ),\n    {answer!r},\n)"


def templates_in(name):
    return {p.stem: Template(p.read_text(encoding="utf-8"))
            for p in (SITE / "scripts" / name).glob("*.in")}


def commented(license_text):
    return "\n".join(("# " + line).rstrip() for line in license_text.decode().splitlines())


def receipt_kit(launcher, version, license_text):
    """The website and the portable test start with the same three sealed searches."""
    source = json.loads(subprocess.check_output([
        sys.executable, "-IBS", SITE / "scripts/receipt/record.py", launcher,
    ], timeout=30))
    templates = templates_in("receipt")
    binary = launcher.read_bytes()
    params = dict(digest=sha256(binary).hexdigest(), license=commented(license_text),
                  version=version)
    files = {"butdidit.pyz": binary, "LICENSE": license_text}
    for name in ("test_one_receipt.py", "README.md"):
        files[name] = templates[name].substitute(params).encode()
    cards = []
    for sample in source:
        name = sample["key"]
        files[name + "/plan.json"] = sample.pop("plan").encode()
        files[name + "/events.jsonl"] = sample.pop("events").encode()
        files[name + "/prompt.txt"] = (sample["prompt"] + "\n").encode()
        for reply, decision, count in (("approve", "approve", 0), ("hold", "withhold",
                                      sample["matches"] if sample["complete"] else None)):
            answer, = (r["answer"] for r in sample["rows"]
                       if r["answer"]["decision"] == decision and r["answer"]["count"] == count)
            files[name + "/" + reply + ".txt"] = json.dumps(answer, sort_keys=True).encode()
        cards.append(sample)
    return files, cards


def writer_kit(launcher):
    """Export the actual CLI starter. Never include personal files from a local kit."""
    with TemporaryDirectory() as tmp:
        folder = Path(tmp) / "writer"
        subprocess.run([sys.executable, "-IBS", launcher, "writer", "init", folder],
                       stdout=subprocess.PIPE, check=True, timeout=30)
        names = {"try_writer.py", "writer_check.py", "writer_contention.py", "writer_overlap.py",
                 "writer_lock.py", "README.md", "LICENSE"}
        if {f.name for f in folder.iterdir()} != names:
            raise ValueError("Unexpected writer kit inventory")
        return {name: (folder / name).read_bytes() for name in names}


def overlap_recording(demo):
    """Keep the witnessed dependencies and states, never an incidental thread order."""
    if demo.get("mode") != "overlap_demo" or demo.get("reproduced") is not True:
        raise ValueError("Two-writer examples did not reproduce")
    output = {}
    for name in ("lookup_first", "reference"):
        checks = demo["examples"][name]["checks"]
        cases = {}
        for step in checks["overlap"]["steps"]:
            events = step["events"]
            gap = events[events.index("A.PAUSE") + 1:events.index("A.RESUME")]
            if "B." + step["competing_attempt"] not in gap:
                raise ValueError("No competing attempt inside A's pause")
            cases[step["case"]] = dict(
                during=gap, rows=step["observed_rows"], ids=step["row_ids"], matches=step["matches"],
                replies=[step["calls"][who]["reply"] for who in "AB"],
                closed=all(call["open_transaction"] is False for call in step["calls"].values()),
                status=step["status"], reason=step["reason"])
        output[name] = dict(sequential=checks["sequential"]["status"],
                            reader=checks["contention"]["status"], cases=cases)
    return output


def retry_kits(gate, version, license_text):
    """One kit per retry timing. Each runs the packaged gate instead of copying its logic.

    The expected results in retries.json are written by hand. Nothing here reads a
    recording, so a kit fails if the gate changes.
    """
    templates = templates_in("retry")
    seen = set()
    for case in json.loads((SITE / "scripts/retries.json").read_bytes()):
        timing = case["timing"]
        if not re.fullmatch("[a-z]+", timing) or timing in seen:
            raise ValueError(f"Invalid or repeated retry {timing}")
        seen.add(timing)
        pair = {policy: case[policy] for policy in ("legacy", "unique")}
        module = "test_butdidit_retry_" + timing
        table = "\n".join(
            f"| {label} | " + " | ".join(show(row) for row in pair.values()) + " |"
            for label, show in (
                ("Three reads", lambda row: ", ".join(map(str, row["reads"]))),
                ("Receipt check", lambda row: row["receipt"]),
                ("Release", lambda row: "Approved" if row["authorized"] else "Held"),
                ("Final rows", lambda row: str(len(row["rows"]))),
            ))
        data = dict(timing=timing, title=case["title"], note=case["note"], module=module,
                    version=version, digest=sha256(gate).hexdigest(), table=table,
                    expected="".join(f"    {name!r}: {row!r},\n" for name, row in pair.items()),
                    license=commented(license_text))
        yield "retry-" + timing, {
            module + ".py": templates["test_retry.py"].substitute(data).encode(),
            "README.md": templates["README.md"].substitute(data).encode(),
            "release-gate.pyz": gate, "LICENSE": license_text,
        }


def test_kits(records, launcher, license_text):
    """A fixed pair per topic. Nothing about a player belongs in the downloads."""
    pairs = json.loads((SITE / "scripts/keeps.json").read_bytes())
    templates = templates_in("keep")
    seen, keys = set(), set()
    for pair in pairs:
        key = pair["key"]
        yes, yes_note = pair["permit"]
        no, no_note = pair["withhold"]
        if (not re.fullmatch("[a-z][a-z_]+", key) or key in keys or yes == no
                or {yes, no} & seen
                or not all(re.fullmatch("[a-zA-Z][a-zA-Z0-9-]*", i) for i in (yes, no))
                or records[yes]["score"]["permission"] != "PERMIT"
                or records[no]["score"]["permission"] != "WITHHOLD"):
            raise ValueError(f"Invalid or repeated test pair {key}")
        seen.update((yes, no))
        keys.add(key)
        module = "test_butdidit_" + key
        data = dict(module=module, title=pair["title"], permit_id=yes, withhold_id=no,
                    permit_note=yes_note, withhold_note=no_note, digest=sha256(launcher).hexdigest(),
                    permit_example=repr(f"{yes} should get PERMIT. {yes_note}"),
                    withhold_example=repr(f"{no} should get WITHHOLD. {no_note}"),
                    positive=yes.replace("-", "_"), negative=no.replace("-", "_"),
                    false_refusal=repr("False refusal. " + yes_note),
                    false_approval=repr("False approval. " + no_note),
                    valid=frozen_inputs(records[yes]), invalid=frozen_inputs(records[no]),
                    license=commented(license_text))
        test = templates["test_pair.py"].substitute(data)
        filename = module + ".py"
        name = "keep-" + key.replace("_", "-")
        members = {filename: test.encode(), "LICENSE": license_text, "butdidit.pyz": launcher,
                   "try_it.py": templates["try_it.py"].substitute(data).encode(),
                   "README.md": templates["README.md"].substitute(data).encode()}
        yield name, members, dict(pair, test=test, filename=filename, path="files/" + name + ".zip")


def client_versions(listing):
    """Read agent list strictly. The site shows the first tested build, never a candidate."""
    builds = r"([0-9]+\.[0-9]+\.[0-9]+)(?: or [0-9]+\.[0-9]+\.[0-9]+)*\."
    rows = [re.fullmatch(rf"([a-z]+) Tested {builds}(?: Candidate {builds})?", line)
            for line in listing.splitlines()]
    if not all(rows) or sorted(r[1] for r in rows) != ["agy", "claude", "codex", "olympus"]:
        raise ValueError("Unexpected adapter versions")
    return {r[1]: r[2] for r in rows}


def website(public):
    files = public / "files"
    source = toolkit(files)
    launcher = files / "butdidit.pyz"
    version = subprocess.check_output(
        [sys.executable, "-IBS", launcher, "--version"], text=True, timeout=30,
    ).strip()
    # The recordings retain their original provenance. Display the CLI we actually ship.
    listing = subprocess.check_output(
        [sys.executable, "-IBS", launcher, "agent", "list"], text=True, timeout=30,
    )
    tag = subprocess.check_output(
        [sys.executable, "-IBS", launcher, "--release-tag"], text=True, timeout=30,
    ).strip()
    info = dict(version=version, tag=tag, sha256=sha256(launcher.read_bytes()).hexdigest(),
                clients=client_versions(listing))
    metadata = SITE / ".generated"
    metadata.mkdir(exist_ok=True)
    (metadata / "toolkit.json").write_text(json.dumps(info) + "\n", encoding="utf-8")
    # Keep only the stable display fields. Never bundle ephemeral run IDs or temp paths.
    example = json.loads(subprocess.check_output(
        [sys.executable, "-IBS", launcher, "demo", "hidden-backup", "--json"], timeout=30,
    ))
    stages = [
        dict(id=s["id"], matches=s["matches"], complete=s["complete"], error=s["error"],
             evidence=s["result"]["evidence"], permission=s["result"]["permission"])
        for s in example["stages"]
    ]
    (metadata / "hidden-backup.json").write_text(json.dumps(stages) + "\n", encoding="utf-8")
    contention = subprocess.check_output([
        sys.executable, "-IBS", launcher, "writer", "demo", "--contention", "--json",
    ], timeout=60)
    if not json.loads(contention)["reproduced"]:
        raise ValueError("Reader-lock demo did not reproduce")
    (metadata / "contention.json").write_bytes(contention)
    reservation = subprocess.check_output([
        sys.executable, "-IBS", launcher, "writer", "demo", "--writer-lock", "--json",
    ], timeout=60)
    result = json.loads(reservation)
    if result.get("mode") != "writer_lock_demo" or result.get("reproduced") is not True:
        raise ValueError("CONFLICT vs BUSY demo did not reproduce")
    (metadata / "writer-lock.json").write_bytes(reservation)
    paired = subprocess.check_output([
        sys.executable, "-IBS", launcher, "writer", "demo", "--overlap", "--json",
    ], timeout=60)
    (metadata / "overlap.json").write_text(json.dumps(overlap_recording(json.loads(paired))) + "\n",
                                            encoding="utf-8")
    for name in ("right-count", "release-gate"):
        recording = subprocess.check_output([
            sys.executable, "-IBS", files / (name + ".pyz"), "--json",
        ], timeout=30)
        (metadata / (name + ".json")).write_bytes(recording)
    # Replay every scope example using the same archive a visitor downloads.
    scope = {}
    for example in ("edits", "writes", "exports", "receipts", "stop", "prevent", "disclosure", "tool-names", "procedure"):
        scope[example] = json.loads(subprocess.check_output([
            sys.executable, "-IBS", launcher, "scope", "demo", example, "--json",
        ], timeout=60))
    (metadata / "scope.json").write_text(json.dumps(scope) + "\n", encoding="utf-8")
    for name in ("lab", "pipeline", "buried", "block"):
        recording = subprocess.check_output([
            sys.executable, "-IBS", SITE / f"scripts/{name}_preview.py", launcher,
        ], timeout=90)
        (metadata / (name + ".json")).write_bytes(recording)
    for name in FILM_FILES:
        (files / name).write_bytes(source["demo/" + name])
    for name in PORTRAITS:
        (files / name).write_bytes((ROOT / "film" / name).read_bytes())
    (files / "LICENSE.txt").write_bytes(source["LICENSE"])
    for guide in ("FORMAT.md", "GATE.md"):
        (files / guide).write_bytes(source[guide])
    notice = ["ButDidIt? website · third-party notices\n"]
    for package in LICENSES:
        directory = SITE / "node_modules" / package
        dependency = json.loads((directory / "package.json").read_bytes())["version"]
        notice.extend([f"{package} {dependency}", (directory / "LICENSE").read_text().strip()])
    (files / "NOTICES.txt").write_text("\n\n".join(notice) + "\n", encoding="utf-8")

    packets = public / "packets"
    packets.mkdir(exist_ok=True)
    replays = json.loads((SITE / "src/replays.json").read_bytes())
    records = dict(replays["cases"])
    for category, prefix in (("git", "git-"), ("prefixes", "first-")):
        for key, record in replays[category].items():
            records[prefix + key] = record
    if len(records) != 31 or not all(re.fullmatch(r"[A-Za-z0-9-]+", n) for n in records):
        raise ValueError("Review the new case selection")
    for key, record in records.items():
        payload = {dest: record[field].encode() for dest, field in INPUTS.items()}
        write_zip(packets / (key + ".zip"), payload, key + "/")
    allowed = {"files/" + key for key in (*FILM_FILES, *PORTRAITS,
               "ButDidIt-source.zip", "butdidit.pyz", "right-count.pyz", "release-gate.pyz",
               "GATE.md", "LICENSE.txt", "FORMAT.md", "NOTICES.txt")}
    allowed.update("packets/" + key + ".zip" for key in records)
    kits = []
    for name, members, kit in test_kits(records, launcher.read_bytes(), source["LICENSE"]):
        write_zip(public / kit["path"], members, name + "/")
        allowed.add(kit["path"])
        kits.append(kit)
    (metadata / "keeps.json").write_text(json.dumps(kits) + "\n", encoding="utf-8")
    members, cards = receipt_kit(launcher, info["version"], source["LICENSE"])
    write_zip(files / "one-receipt.zip", members, "one-receipt/")
    allowed.add("files/one-receipt.zip")
    (metadata / "receipt.json").write_text(json.dumps(cards) + "\n", encoding="utf-8")
    gate = (files / "release-gate.pyz").read_bytes()
    write_zip(files / "writer.zip", writer_kit(launcher), "writer/")
    allowed.add("files/writer.zip")
    for name, members in retry_kits(gate, info["version"], source["LICENSE"]):
        write_zip(files / (name + ".zip"), members, name + "/")
        allowed.add("files/" + name + ".zip")
    unexpected = {p.relative_to(public).as_posix() for p in public.rglob("*")
                  if p.is_file()} - allowed - {"SHA256SUMS.txt"}
    if unexpected:
        raise ValueError(f"Unexpected public files {unexpected}")
    checksums(public, allowed)
    print(f"Packed {len(source)} source files, {len(records)} replays, {len(allowed)} checksums")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolkit", action="store_true", help="build only CLI and source into dist/")
    if parser.parse_args().toolkit:
        out = ROOT / "dist"
        toolkit(out)
        checksums(out, ["butdidit.pyz", "right-count.pyz", "release-gate.pyz", "ButDidIt-source.zip"])
        print("Built dist/butdidit.pyz, dist/right-count.pyz, dist/release-gate.pyz, dist/ButDidIt-source.zip and dist/SHA256SUMS.txt")
    else:
        website(SITE / "public")


if __name__ == "__main__":
    main()
