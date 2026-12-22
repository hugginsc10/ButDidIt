"""Build the toolkit with Python alone, or stage all downloads for a website build."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

SITE = Path(__file__).resolve().parents[1]
ROOT = SITE.parent
SOURCES = Path(__file__).with_name("source-files.txt").read_text(encoding="utf-8").splitlines()
LICENSES = (
    "react", "react-dom", "scheduler", "@tabler/icons-react",
    "@fontsource-variable/inter", "@fontsource-variable/geist-mono",
)
FILM_FILES = ("preview.jpg", "ButDidIt.mp4", "ButDidIt.vtt",
              "hidden-backup.jpg", "hidden-backup.mp4", "hidden-backup.vtt")
PORTRAITS = ("ButDidIt-vertical.mp4", "hidden-backup-vertical.mp4")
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
    write_zip(destination / "ButDidIt-source.zip", source, "butdidit-source/")
    return source


def checksums(directory, names):
    lines = [sha256((directory / name).read_bytes()).hexdigest() + "  " + name
             for name in sorted(names)]
    (directory / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")


def website(public):
    files = public / "files"
    source = toolkit(files)
    launcher = files / "butdidit.pyz"
    version = subprocess.check_output(
        [sys.executable, "-IBS", launcher, "--version"], text=True, timeout=30,
    ).strip()
    # The recordings retain their original provenance. Display the CLI we actually ship.
    info = dict(version=version, sha256=sha256(launcher.read_bytes()).hexdigest())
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
    lab = subprocess.check_output([
        sys.executable, "-IBS", SITE / "scripts/lab_preview.py", launcher,
    ], timeout=90)
    (metadata / "lab.json").write_bytes(lab)
    for name in FILM_FILES:
        (files / name).write_bytes(source["demo/" + name])
    for name in PORTRAITS:
        (files / name).write_bytes((ROOT / "film" / name).read_bytes())
    (files / "LICENSE.txt").write_bytes(source["LICENSE"])
    (files / "FORMAT.md").write_bytes(source["FORMAT.md"])
    notice = ["ButDidIt? website · third-party notices\n"]
    for package in LICENSES:
        directory = SITE / "node_modules" / package
        version = json.loads((directory / "package.json").read_bytes())["version"]
        notice.extend([f"{package} {version}", (directory / "LICENSE").read_text().strip()])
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
               "ButDidIt-source.zip", "butdidit.pyz", "LICENSE.txt", "FORMAT.md", "NOTICES.txt")}
    allowed.update("packets/" + key + ".zip" for key in records)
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
        checksums(out, ["butdidit.pyz", "ButDidIt-source.zip"])
        print("Built dist/butdidit.pyz, dist/ButDidIt-source.zip and dist/SHA256SUMS.txt")
    else:
        website(SITE / "public")


if __name__ == "__main__":
    main()
