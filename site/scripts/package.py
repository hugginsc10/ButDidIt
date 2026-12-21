"""Prepare only the allowlisted toolkit and reproducible packets for local preview."""
import argparse
import json
import re
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
FILES = PUBLIC / "files"
SOURCES = """
CONTRIBUTING.md FORMAT.md LICENSE README.md pyproject.toml two_zeros.py
butdidit/__init__.py butdidit/__main__.py butdidit/checker.py
butdidit/fixtures.py butdidit/suite.py butdidit/wire.py
examples/test_your_checker.py
tests/test_cases.py tests/test_checker.py tests/test_cli.py tests/test_two_zeros.py
demo/preview.jpg demo/ButDidIt.mp4 demo/transcript.md demo/ButDidIt.vtt
""".split()
LICENSES = (
    "react", "react-dom", "scheduler", "@tabler/icons-react",
    "@fontsource-variable/inter", "@fontsource-variable/geist-mono",
)
FILM_FILES = ("preview.jpg", "ButDidIt.mp4", "ButDidIt.vtt")
INPUTS = {"plan.json": "plan", "events.jsonl": "events", "answer.txt": "answer"}


def write_zip(path, folder, entries):
    with ZipFile(path, "w") as archive:
        for name, body in sorted(entries.items()):
            info = ZipInfo(f"{folder}/{name}")
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            encoding = ZIP_STORED if name.endswith((".mp4", ".jpg")) else ZIP_DEFLATED
            archive.writestr(info, body, compress_type=encoding, compresslevel=9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="reviewed toolkit source directory")
    parser.add_argument("portrait", type=Path, help="matching 9:16 MP4")
    args = parser.parse_args()
    src = args.source.resolve()
    source = {}
    for name in SOURCES:
        if (src / name).resolve() != src / name:
            raise ValueError(f"Unexpected link in {name}")
        source[name] = (src / name).read_bytes()
    replays = json.loads((ROOT / "src/replays.json").read_bytes())
    launcher = FILES / "butdidit.pyz"
    if sha256(launcher.read_bytes()).hexdigest() != replays["launcher"]:
        raise ValueError("Re-record with the selected launcher first")
    with ZipFile(launcher) as app:
        for name, body in source.items():
            if (name == "LICENSE" or name.startswith("butdidit/")) and app.read(name) != body:
                raise ValueError(f"Standalone app and source disagree on {name}")
    write_zip(FILES / "ButDidIt-source.zip", "butdidit-source", source)
    for name in FILM_FILES:
        (FILES / name).write_bytes(source["demo/" + name])
    (FILES / "ButDidIt-vertical.mp4").write_bytes(args.portrait.read_bytes())
    (FILES / "LICENSE.txt").write_bytes(source["LICENSE"])
    (FILES / "FORMAT.md").write_bytes(source["FORMAT.md"])
    notice = ["ButDidIt? website · third-party notices\n"]
    for package in LICENSES:
        directory = ROOT / "node_modules" / package
        version = json.loads((directory / "package.json").read_bytes())["version"]
        notice.extend([f"{package} {version}", (directory / "LICENSE").read_text().strip()])
    (FILES / "NOTICES.txt").write_text("\n\n".join(notice) + "\n", encoding="utf-8")
    packets = PUBLIC / "packets"
    packets.mkdir(exist_ok=True)
    records = dict(replays["cases"])
    for category, prefix in (("git", "git-"), ("prefixes", "first-")):
        for key, record in replays[category].items():
            records[prefix + key] = record
    if len(records) != 31 or not all(re.fullmatch(r"[A-Za-z0-9-]+", n) for n in records):
        raise ValueError("Review the new case selection")
    for key, record in records.items():
        payload = {dest: record[field].encode() for dest, field in INPUTS.items()}
        write_zip(packets / (key + ".zip"), key, payload)
    allowed = {"files/" + key for key in (*FILM_FILES, "ButDidIt-vertical.mp4",
               "ButDidIt-source.zip", "butdidit.pyz", "LICENSE.txt", "FORMAT.md", "NOTICES.txt")}
    allowed.update("packets/" + key + ".zip" for key in records)
    unexpected = {p.relative_to(PUBLIC).as_posix() for p in PUBLIC.rglob("*")
                  if p.is_file()} - allowed - {"SHA256SUMS.txt"}
    if unexpected:
        raise ValueError(f"Unexpected public files {unexpected}")
    sums = [sha256((PUBLIC / name).read_bytes()).hexdigest() + "  " + name for name in sorted(allowed)]
    (PUBLIC / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="ascii")
    print(f"Packed {len(source)} source files, {len(records)} replays, {len(sums)} checksums")


if __name__ == "__main__":
    main()
