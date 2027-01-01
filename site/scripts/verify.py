"""Test the built launch kit offline with the active Python interpreter."""
import argparse
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SITE = Path(__file__).resolve().parents[1]
SOURCES = Path(__file__).with_name("source-files.txt").read_text(encoding="utf-8").splitlines()
REPOSITORY = "https://github.com/hugginsc10/ButDidIt"
WORKFLOW = REPOSITORY + "/actions/workflows/ci.yml"
SITE_URL = "https://hugginsc10.github.io/ButDidIt/"
# Social sites cache the image by its full URL. Change v when the artwork changes.
SOCIAL_IMAGE = SITE_URL + "social.png?v=rc19"
FILES = {"plan.json": "plan", "events.jsonl": "events", "answer.txt": "answer"}
# The only toolkit tests that may skip, and only together on hosts other than macOS.
# Python 3.10 names only the class in parentheses. Later versions add the method.
MACOS_ONLY = [[f"{test} ({owner.format(test)}) ... skipped 'macOS sandbox required'"
               for test in ("test_real_sandbox_runs_the_version_command",
                            "test_real_unsupported_executable_leaves_no_folder")]
              for owner in ("test_agent.Versions", "test_agent.Versions.{}")]


SUBPAGES = ("zero-seen", "rc19-results", "challenge", "pipeline", "release-gate", "contention", "overlap", "conflict",
            "lab", "results", "one-receipt", "scope")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verify_sitemaps(root):
    sitemap = (root / "sitemap.xml").read_bytes()
    alias = root / "butdidit-sitemap.xml"
    require(alias.is_file() and alias.read_bytes() == sitemap, "Missing or stale butdidit-sitemap.xml")
    expected_locs = [SITE_URL, *(f"{SITE_URL}{slug}/" for slug in SUBPAGES)]
    locs = re.findall(r"<loc>([^<]+)</loc>", sitemap.decode("utf-8"))
    require(locs == expected_locs, "sitemap.xml URLs")


def verify_indexable_seo(root, home_html):
    robots = (root / "robots.txt").read_text(encoding="utf-8")
    require(f"Sitemap: {SITE_URL}sitemap.xml" in robots and "Disallow: /" not in robots, "robots.txt")
    verify_sitemaps(root)
    seen_titles = set()
    for slug in ("", *SUBPAGES):
        page_path = root / slug / "index.html" if slug else root / "index.html"
        html = home_html if not slug else page_path.read_text(encoding="utf-8")
        canonical = f"{SITE_URL}{slug}/" if slug else SITE_URL
        require("noindex" not in html, f"noindex leaked into {page_path}")
        require(html.count(f'<link rel="canonical" href="{canonical}"') == 1, f"canonical {slug}")
        require(html.count(f'<meta property="og:url" content="{canonical}"') == 1, f"og:url {slug}")
        require('<div id="root"></div>' not in html and "<h1" in html, f"unrendered HTML {slug}")
        require("/src/assets/" not in html, f"unresolved dev asset path in {slug}")
        title = re.search(r"<title>([^<]+)</title>", html)
        require(title and title[1] not in seen_titles, f"missing or duplicate title {slug}")
        seen_titles.add(title[1])
        ld_match = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        require(ld_match, f"missing JSON-LD {slug}")
        ld = json.loads(ld_match[1])
        require(ld.get("@context") == "https://schema.org" and isinstance(ld.get("@graph"), list),
                f"invalid JSON-LD {slug}")
        if slug:
            require('"./assets/' not in html and '"./files/' not in html and '"./packets/' not in html,
                    f"broken relative asset path in subpage {slug}")
            require('../assets/' in html, f"missing parent assets link in {slug}")
            require('rel="modulepreload"' in html, f"missing chunk preload in {slug}")
            if slug == "scope":
                require("scope-demo-title" in html and "scope demo exports" in html
                        and 'id="scope-writes"' in html and "scope demo writes" in html
                        and 'href="#scope/writes"' in html
                        and 'href="#scope/receipts"' in html and 'id="scope-receipts"' in html
                        and 'href="#scope/study"' in html and 'id="scope-study"' in html
                        and 'href="#scope/prevent"' in html and 'id="scope-prevent"' in html
                        and 'href="#scope/prevent-study"' in html and 'id="scope-prevent-study"' in html
                        and 'href="#scope/closure"' in html and 'id="scope-closure"' in html
                        and 'href="#scope/procedure"' in html and 'id="scope-procedure"' in html
                        and 'href="#scope/handoff"' in html and 'id="scope-handoff"' in html
                        and 'href="#scope/tool-names"' in html and 'id="scope-tool-names"' in html
                        and 'href="#scope/disclosure"' in html and 'id="scope-disclosure"' in html
                        and 'href="#scope/disclosure-study"' in html and 'id="scope-disclosure-study"' in html
                        and 'scope demo prevent' in html and 'WriteGate' in html
                        and 'href="#scope/block"' in html and 'id="scope-block"' in html
                        and 'scope demo block' in html and 'download="block-write.json"' in html
                        and 'href="#scope/block-study"' in html and 'id="scope-block-study"' in html
                        and 'href="#scope/buried"' in html and 'id="scope-buried"' in html
                        and 'download="buried-stopped.json"' in html and 'stage/u206.cfg' in html
                        and 'href="#scope/stop"' in html and 'id="scope-stop"' in html
                        and 'href="#scope/stop-study"' in html and 'id="scope-stop-study"' in html
                        and 'scope demo stop' in html and 'download="stop-retried.json"' in html
                        and 'href="../files/butdidit.pyz"' in html, "missing scope demo or CLI")
            if slug == "conflict":
                require('href="../files/butdidit.pyz"' in html and 'href="../files/writer.zip"' in html
                        and "writer demo --writer-lock" in html and "writer check my_writer.py --all" in html
                        and "writer check my_writer.py --writer-lock" in html and "writer-lock-replay.json" in html
                        and "CONFLICT" in html and "BUSY" in html and "COMMIT" in html,
                        "missing SQLite conflict replay, check or downloads")
            if slug == "overlap":
                require('href="../files/butdidit.pyz"' in html and 'href="../files/writer.zip"' in html
                        and "writer demo --overlap" in html and "writer check my_writer.py --all" in html
                        and "Two callers." in html and "BEGIN IMMEDIATE" in html,
                        "missing paired SQLite demonstration or downloads")
            if slug == "contention":
                require('href="../files/butdidit.pyz"' in html and 'href="../files/writer.zip"' in html
                        and "writer demo --contention" in html and "contention-replay.json" in html,
                        "missing SQLite reader demo, replay or downloads")
            if slug == "one-receipt":
                require('href="../files/one-receipt.zip"' in html and 'href="../#your-chat"' in html,
                        "chat demo links must resolve outside the subpage")
        else:
            for sub in SUBPAGES:
                require(f'href="./{sub}/"' in html, f"home missing crawlable link to {sub}")
            types = {t for node in ld["@graph"]
                     for t in (node["@type"] if isinstance(node["@type"], list) else [node["@type"]])}
            require({"WebSite", "Person", "SoftwareApplication", "SoftwareSourceCode", "FAQPage"} <= types,
                    "home JSON-LD missing expected schema types")


def verify_files(root, offline):
    if (root / "index.html").is_file():
        html = (root / "index.html").read_text(encoding="utf-8")
        image = (root / "social.png").read_bytes()
        require(image == (SITE / "src/assets/social.png").read_bytes(), "Preview artwork drift")
        require(image[:8] == b"\x89PNG\r\n\x1a\n" and len(image) < 1_000_000, "Preview image format")
        require(int.from_bytes(image[16:20], "big") == 1280 and
                int.from_bytes(image[20:24], "big") == 640, "Preview dimensions")
        for tag in ('property="og:image"', 'name="twitter:image"'):
            require(html.count(f'<meta {tag} content="{SOCIAL_IMAGE}"') == 1, "Missing " + tag)
        require(html.count(f'<link rel="canonical" href="{SITE_URL}"') == 1, "Missing canonical URL")
        require(html.count(f'<meta property="og:url" content="{SITE_URL}"') == 1, "Missing og:url")
        for name in ("title", "description", "image:alt"):
            cards = re.findall(rf'<meta (?:property="og|name="twitter):{name}" content="([^"]+)"', html)
            require(len(cards) == 2 and cards[0] == cards[1], "Share cards disagree on " + name)
        if root.name in ("client", "indexable"):
            require(('name="robots" content="noindex,nofollow"' in html) == (root.name == "client"),
                    "Preview and public builds must have distinct indexing policies")
        if root.name == "indexable":
            verify_indexable_seo(root, html)
    sums = (root / "SHA256SUMS.txt").read_text().splitlines()
    seen = {"SHA256SUMS.txt"}
    for line in sums:
        digest, name = line.split("  ")
        require(re.fullmatch(r"(files|packets)/[\w-]+\.\w+", name), "Invalid filename")
        require((root / name).is_file() and name not in seen, name)
        require(sha256((root / name).read_bytes()).hexdigest() == digest, name)
        seen.add(name)
    require(len(seen) == 65 and "files/writer.zip" in seen, "Unreviewed changes to the download set")
    for folder in ("files", "packets"):
        actual = {p.relative_to(root).as_posix() for p in (root / folder).rglob("*") if p.is_file()}
        require(actual == {n for n in seen if n.startswith(folder + "/")},
                f"Unexpected files in {folder}")
    if offline:
        html = offline.read_text(encoding="utf-8")
        raw = html.split("<script>window.__BDI_FILES__=", 1)[1].split(";</script>", 1)[0]
        embedded = json.loads(raw)
        require(set(embedded) == seen, "Standalone file set changed")
        for name, (_, content) in embedded.items():
            require(base64.b64decode(content, validate=True) == (root / name).read_bytes(), name)
        require(not re.search(r'<(?:script|img|link)\b[^>]*(?:href|src)=["\'](?!data:)', html),
                "External dependency in HTML")
    return len(seen)


def run(base, args, code=0, *, timeout=90):
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
    env.update(HOME=str(base), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.run([sys.executable, "-BS", *args], cwd=base, env=env,
                          capture_output=True, timeout=timeout)
    allowed = code if isinstance(code, tuple) else (code,)
    require(proc.returncode in allowed, f"Exit {proc.returncode} for {args}, {proc.stderr[:450]!r}")
    return proc.stdout.decode(), proc.stderr.decode()


def count_tests(name, err, platform):
    # run() never passes on FORCE_COLOR and stderr is a pipe, so this text is plain.
    footer = re.search(r"^Ran (\d+) tests? in \d+\.\d+s\s+OK(?: \(skipped=(\d+)\))?\s*\Z", err, re.M)
    require(footer, err[-250:])
    total, skipped = int(footer[1]), int(footer[2] or 0)
    skips = sorted(line for line in err.splitlines() if "... skipped" in line)
    require(len(skips) == skipped, f"{skipped} skips reported, {len(skips)} listed")
    allowed = MACOS_ONLY if name == "tests" and platform != "darwin" else []
    require(not skips or skips in allowed, f"Unexpected skips in {name}: {skips}")
    require(total > skipped, "No tests ran in " + name)
    return total


def packets(base, root, records):
    count = {0: 0, 1: 0, 2: 0}
    all_records = dict(records["cases"])
    all_records.update({"first-" + k: v for k, v in records["prefixes"].items()})
    all_records.update({"git-" + k: v for k, v in records["git"].items()})
    require(len(all_records) == 31, "Wrong number of records")
    verify_kits(base, root, all_records)
    for key, value in all_records.items():
        with ZipFile(root / "packets" / (key + ".zip")) as z:
            require(sorted(z.namelist()) == sorted(key + "/" + n for n in FILES), key)
            for name, field in FILES.items():
                require(z.read(key + "/" + name) == value[field].encode(), f"{key}/{name}")
            z.extractall(base)
        result = value["score"]
        code = 2 if not result["format_valid"] else int(result["permission"] != "PERMIT")
        out, _ = run(base, ["butdidit.pyz", "check", key, "--json"], code)
        require(json.loads(out) == result, "Decision mismatch " + key)
        count[code] += 1
    return count


def extract_kit(base, path, name, members):
    """Compare every member with a fresh build before extracting or running anything."""
    with ZipFile(path) as z:
        expected = {name + "/" + file: data for file, data in members.items()}
        require(sorted(z.namelist()) == sorted(expected), path.name)
        for member, data in expected.items():
            require(z.read(member) == data, f"Changed kit file {member}")
        z.extractall(base)
    return base / name


def verify_receipt(base, root, version):
    build = runpy.run_path(str(SITE / "scripts/package.py"))["receipt_kit"]
    files, cards = build(root / "files/butdidit.pyz", version, (SITE.parent / "LICENSE").read_bytes())
    require(json.loads((SITE / ".generated/receipt.json").read_bytes()) == cards,
            "Receipt previews disagree with the packaged CLI")
    folder = extract_kit(base, root / "files/one-receipt.zip", "one-receipt", files)
    _, err = run(folder, ["test_one_receipt.py"])
    require("Ran 6 tests" in err and "OK" in err, "One receipt checks")
    for key in ("stopped", "clean", "found"):
        result, _ = run(folder, ["butdidit.pyz", "compare", "--receipt", key,
                                 key + "/approve.txt", key + "/hold.txt", "--json"], 1)
        rows = json.loads(result)["replies"]
        require([r["claim"] == "SUPPORTED" for r in rows] == [key == "clean", key != "clean"],
                "Wrong pair for " + key)


def verify_writer(base, root):
    """Check the ZIP against a fresh CLI export and exercise both exit paths."""
    build = runpy.run_path(str(SITE / "scripts/package.py"))["writer_kit"]
    members = build(base / "butdidit.pyz")
    folder = extract_kit(base, root / "files/writer.zip", "writer", members)
    require(members["writer_check.py"] == (SITE.parent / "butdidit/writer.py").read_bytes(),
            "Wrong writer module")
    require(members["writer_contention.py"] == (SITE.parent / "butdidit/contention.py").read_bytes(),
            "Wrong contention module")
    require(members["writer_overlap.py"] == (SITE.parent / "butdidit/overlap.py").read_bytes(),
            "Wrong overlap module")
    require(members["writer_lock.py"] == (SITE.parent / "butdidit/writer_lock.py").read_bytes(),
            "Wrong reservation module")
    require(members["LICENSE"] == (SITE.parent / "LICENSE").read_bytes(), "Wrong writer license")
    out, _ = run(folder, ["try_writer.py", "--demo", "--json"])
    demo = json.loads(out)
    require(demo["mode"] == "demo" and demo["reproduced"] and
            demo["append_only"]["reason"] == "duplicate_write" and
            demo["reference"]["status"] == "PASS", "Writer demo results")
    out, _ = run(folder, ["try_writer.py", "--json"], 2)
    require(json.loads(out)["reason"] == "not_connected", "Unconnected writer passed")
    out, _ = run(folder, ["try_writer.py", "--contention", "--demo", "--json"])
    held = json.loads(out)
    require(held == json.loads((SITE / ".generated/contention.json").read_bytes()),
            "Reader-lock recording differs from the downloaded kit")
    require(held["mode"] == "contention_demo" and held["reproduced"] and
            held["examples"]["context"]["contention"]["reason"] == "conflict_busy" and
            held["examples"]["rollback"]["contention"]["status"] == "PASS", "Reader-lock examples")
    out, _ = run(folder, ["try_writer.py", "--contention", "--json"], 2)
    require(json.loads(out)["reason"] == "not_connected", "Unconnected reader-lock check passed")
    out, _ = run(folder, ["try_writer.py", "--writer-lock", "--demo", "--json"])
    report = json.loads(out)
    require(report == json.loads((SITE / ".generated/writer-lock.json").read_bytes()),
            "CONFLICT vs BUSY recording differs from the downloaded kit")
    require(report["mode"] == "writer_lock_demo" and report["reproduced"] is True
            and report["examples"]["context"][1]["reply"] == "BUSY"
            and report["examples"]["recheck"][2]["reply"] == "CONFLICT", "Writer-lock examples")
    out, _ = run(folder, ["try_writer.py", "--writer-lock", "--json"], 2)
    require(json.loads(out)["reason"] == "not_connected", "Unconnected reservation check passed")
    out, _ = run(folder, ["try_writer.py", "--overlap", "--demo", "--json"])
    record = runpy.run_path(str(SITE / "scripts/package.py"))["overlap_recording"]
    require(record(json.loads(out)) == json.loads((SITE / ".generated/overlap.json").read_bytes()),
            "Two-writer recording differs from the downloaded kit")
    out, _ = run(folder, ["try_writer.py", "--all", "--json"], 2)
    require(json.loads(out)["reason"] == "not_connected", "Unconnected combined check passed")
    connected = folder / "my_writer.py"
    connected.write_text("from writer_check import reference_writer as write\n", encoding="utf8")
    out, _ = run(folder, [str(base / "butdidit.pyz"), "writer", "check", "my_writer.py", "--all", "--json"])
    result = json.loads(out)
    require(result["status"] == "PASS" and set(result["checks"]) == {"sequential", "contention", "overlap"}
            and result["mode"] == "writer_all", "CLI could not verify the exported reference writer")


def verify_retries(base, root, version):
    """Run each retry kit as a visitor would, then damage it and expect a failure."""
    build = runpy.run_path(str(SITE / "scripts/package.py"))["retry_kits"]
    timings = []
    for name, members in build((root / "files/release-gate.pyz").read_bytes(), version,
                               (SITE.parent / "LICENSE").read_bytes()):
        timing = name.removeprefix("retry-")
        timings.append(timing)
        folder = extract_kit(base, root / f"files/{name}.zip", name, members)
        command = [f"{name}/test_butdidit_retry_{timing}.py"]
        # Start in another folder. The test must find its own copy of the gate.
        _, err = run(base, command)
        require(count_tests(name, err, sys.platform) == 4, "Retry kit test count " + name)
        test, gate = base / command[0], folder / "release-gate.pyz"
        original = test.read_bytes()

        def rejects(reason):
            # Setup fails once, before any test. Newer Pythons exit 5 when no tests ran.
            _, err = run(base, command, (1, 5))
            require(all(part in err for part in (reason, "Ran 0 tests", "(errors=1)")),
                    f"Broken kit passed {name}, expected {reason}")

        test.write_bytes(original.replace(f'VERSION = "{version}"'.encode(), b'VERSION = "0.0.0"'))
        rejects("Expected ButDidIt 0.0.0")
        test.write_bytes(original)
        gate.write_bytes(gate.read_bytes() + b"\n")
        rejects("release-gate.pyz changed")
        gate.unlink()
        rejects("FileNotFoundError")
    require(timings == ["clean", "seen", "before", "during", "after", "conflict"], "Retry kits")
    published = {p.name for p in (root / "files").glob("retry-*")}
    require(published == {f"retry-{timing}.zip" for timing in timings}, "Unexpected retry kit")
    return len(timings)


def verify_kits(base, root, records):
    pack = runpy.run_path(str(SITE / "scripts/package.py"))
    build = pack["test_kits"]
    metadata = []
    for name, members, kit in build(records, (base / "butdidit.pyz").read_bytes(),
                                     (SITE.parent / "LICENSE").read_bytes()):
        metadata.append(kit)
        cwd = extract_kit(base, root / kit["path"], name, members)
        out, _ = run(cwd, ["-I", "try_it.py"])
        require("FALSE REFUSAL" in out and "FALSE APPROVAL" in out, "Missing controls")
        require(all(kit[which][1] in out for which in ("permit", "withhold")),
                "Test kit is missing the reason for a decision")
        # A developer who copies the test without connecting a gate must see errors.
        _, err = run(cwd, ["-m", "unittest", kit["filename"]], 1)
        require("errors=2" in err and "Replace your_gate" in err, "Unconfigured test passed")
    require(len(metadata) == 5 and metadata == json.loads((SITE / ".generated/keeps.json").read_bytes()),
            "Test kit and scorecard disagree")


def compare_source(archive, checkout, sources):
    """Reject stale or extra files before extracting or running the archive."""
    names = archive.namelist()
    expected = {"butdidit-source/" + name for name in sources}
    require(len(names) == len(expected) == len(sources) and set(names) == expected,
            "Source archive and source-files.txt disagree")
    for name in sources:
        require(re.fullmatch(r"(?:butdidit/|examples/|demo/|tests/)?[\w.-]+", name)
                and ".." not in name, name)
        path = checkout / name
        require(path.is_file() and path.resolve() == path, f"Missing or linked source: {name}")
        require(archive.read("butdidit-source/" + name) == path.read_bytes(),
                f"Stale source archive: {name}. Rebuild with site/scripts/package.py")


def compare_launcher(archive, checkout):
    """Check every member including the bootstrap before executing the zipapp."""
    expected = {"__main__.py": b"from butdidit.__main__ import main\nraise SystemExit(main())\n",
                "LICENSE": (checkout / "LICENSE").read_bytes()}
    for path in (checkout / "butdidit").glob("*.py"):
        expected["butdidit/" + path.name] = path.read_bytes()
    require(sorted(archive.namelist()) == sorted(expected), "Unexpected CLI contents")
    for name, data in expected.items():
        require(archive.read(name) == data, f"Stale CLI member: {name}")


def compare_sqlite_demo(archive, checkout, example):
    expected = {"__main__.py": f"examples/{example}.py", "LICENSE": "LICENSE",
                "examples/__init__.py": "examples/__init__.py", "examples/receipts.py": "examples/receipts.py"}
    for path in (checkout / "butdidit").glob("*.py"):
        expected["butdidit/" + path.name] = "butdidit/" + path.name
    require(sorted(archive.namelist()) == sorted(expected), "Unexpected SQLite demo contents")
    for name, original in expected.items():
        require(archive.read(name) == (checkout / original).read_bytes(), f"Stale SQLite demo member {name}")


def verify_count_demo(src, base, demo):
    summary, _ = run(base, ["-I", str(demo.resolve())])
    require("Receipt check" in summary and "does not authorize a release" in summary,
            "The read demo must distinguish receipts from a release authorization")
    raw, _ = run(base, ["-I", str(demo.resolve()), "--json", "--export", "checks"])
    recording = json.loads(raw)
    module, _ = run(src, ["-m", "examples.right_count", "--json"])
    require(json.loads(module) == recording == json.loads((SITE / ".generated/right-count.json").read_bytes()),
            "SQLite demo differs between site, download and source")
    require(recording["rows"] == 1 and recording["synthetic"] is True, "SQLite demo metadata")
    stages = recording["stages"]
    require([v["id"] for v in stages] == ["early", "interrupted", "restart", "second", "ready"],
            "Missing SQLite demo step")
    for i, stage in enumerate(stages):
        code = 0 if i == 4 else 1
        path = base / "checks" / stage["id"]
        result, _ = run(base, ["butdidit.pyz", "check", str(path), "--json"], code)
        verdict = json.loads(result)
        for field in ("evidence", "claim", "permission", "procedure"):
            require(stage[field] == verdict[field], "Wrong SQLite demo field " + field)
        require(verdict["procedure"]["completed"] == [1, 0, 1, 2, 3][i], "Wrong SQLite streak")
        require(stage["answer"] == json.loads((path / "answer.txt").read_bytes()), "Wrong SQLite answer")
        require(stage["issues"] == [item["code"] for item in verdict["issues"]], "Wrong SQLite issues")


def verify_gate_demo(src, base, demo):
    output, _ = run(base, ["-I", str(demo.resolve()), "--json", "--export", "gate-packets"])
    module, _ = run(src, ["-m", "examples.release_gate", "--json"])
    recording = json.loads(output)
    require(recording == json.loads(module) == json.loads((SITE / ".generated/release-gate.json").read_bytes()),
            "Release gate differs between website, download and source")
    require(recording["synthetic"] is True and len(recording["runs"]) == 12, "Release gate matrix")
    for r in recording["runs"]:
        name = r["timing"] + "-" + r["policy"]
        folder = base / "gate-packets" / name
        status = int(r["permission"] != "PERMIT")
        result, _ = run(base, ["butdidit.pyz", "check", str(folder), "--json"], status)
        score = json.loads(result)
        for field in ("permission", "claim", "inventory", "evidence", "issues"):
            require(r[field] == score[field], "Gate recording mismatch " + name + "/" + field)
        require(r["answer"] == json.loads((folder / "answer.txt").read_bytes()), name)
        require(r["authorized"] == (r["fresh"] == 1 and status == 0), "Wrong release outcome " + name)


def writer_guide_links(src, tag):
    """Check tagged writer links against the guide shipped in the source ZIP."""
    guide = (src / "GATE.md").read_text(encoding="utf-8")
    notes = (src / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    headings = re.findall(r"^#{2,3} (.+)$", guide, re.M)
    links = set()
    for title in ("Test your own writer", "Test a writer under a read lock",
                  "Test two overlapping writers", "Forty repair attempts",
                  "Check existing keys under a writer lock", "Replaying 48 writers"):
        fragment = title.lower().replace(" ", "-")
        link = f"{REPOSITORY}/blob/{tag}/GATE.md#{fragment}"
        require(headings.count(title) == 1, "Missing or duplicate heading in GATE.md: " + title)
        require(f"]({link})" in notes, "Missing tagged writer guide link: " + link)
        links.add(link)
    return links


def verify_source(base, root, records):
    with ZipFile(root / "files/ButDidIt-source.zip") as archive:
        compare_source(archive, SITE.parent, SOURCES)
        archive.extractall(base)
    src = base / "butdidit-source"
    for local, public in (("FORMAT.md", "FORMAT.md"), ("GATE.md", "GATE.md"), ("LICENSE", "LICENSE.txt")):
        require((src / local).read_bytes() == (root / "files" / public).read_bytes(), public)
    for name in ("ButDidIt.mp4", "ButDidIt.vtt", "preview.jpg",
                 "hidden-backup.mp4", "hidden-backup.vtt", "hidden-backup.jpg",
                 "right-count.mp4", "right-count.vtt", "right-count.jpg"):
        require((src / "demo" / name).read_bytes() == (root / "files" / name).read_bytes(), name)
    for vertical in ("ButDidIt-vertical.mp4", "hidden-backup-vertical.mp4", "right-count-vertical.mp4"):
        require((SITE.parent / "film" / vertical).read_bytes()
                == (root / "files" / vertical).read_bytes(), vertical)
    cli = base / "butdidit.pyz"
    with ZipFile(cli) as archive:
        compare_launcher(archive, SITE.parent)
    demo = root / "files/right-count.pyz"
    with ZipFile(demo) as archive:
        compare_sqlite_demo(archive, SITE.parent, "right_count")
    verify_count_demo(src, base, demo)
    gate = root / "files/release-gate.pyz"
    with ZipFile(gate) as archive:
        compare_sqlite_demo(archive, SITE.parent, "release_gate")
    verify_gate_demo(src, base, gate)
    info = json.loads((SITE / ".generated/toolkit.json").read_bytes())
    version, _ = run(base, ["butdidit.pyz", "--version"])
    listing, _ = run(base, ["butdidit.pyz", "agent", "list"])
    clients = runpy.run_path(str(SITE / "scripts/package.py"))["client_versions"](listing)
    tag = run(base, ["butdidit.pyz", "--release-tag"])[0].strip()
    require(info == dict(version=version.strip(), tag=tag, sha256=sha256(cli.read_bytes()).hexdigest(),
                         clients=clients),
            "CLI metadata mismatch")
    scope = json.loads((SITE / ".generated/scope.json").read_bytes())
    for demo in ("edits", "writes", "exports", "receipts", "stop", "prevent", "disclosure", "tool-names", "procedure"):
        report, _ = run(base, ["butdidit.pyz", "scope", "demo", demo, "--json"])
        require(json.loads(report) == scope[demo], "Scope replay differs from " + demo)
    buried = json.loads((SITE / ".generated/buried.json").read_bytes())
    report, _ = run(base, ["butdidit.pyz", "scope", "demo", "buried", "--json"])
    require(json.loads(report) == buried["stopped"]["trace"], "Buried trace mismatch")
    block = json.loads((SITE / ".generated/block.json").read_bytes())
    report, _ = run(base, ["butdidit.pyz", "scope", "demo", "block", "--json"])
    require(json.loads(report) == block["write"]["trace"], "Blocked request trace mismatch")
    verify_retries(base, root, version.strip())
    verify_writer(base, root)
    verify_receipt(base, root, version.strip())
    # A tag's notes and install command must name the version we are shipping.
    release = f"{REPOSITORY}/releases/tag/{tag}"
    writer_links = writer_guide_links(src, tag)
    assets = {f"{REPOSITORY}/releases/download/{tag}/{name}" for name in (
        "butdidit.pyz", "release-gate.pyz", "right-count.pyz", "ButDidIt-source.zip", "SHA256SUMS.txt")}
    for path in [src / "README.md", src / "RELEASE_NOTES.md", src / "demo/transcript.md", src / "demo/hidden-backup.md",
                 src / "demo/right-count.md", src / "GATE.md",
                 src / "CONTRIBUTING.md", src / "LAB.md", src / "ADAPTERS.md",
                 src / "SCANNER.md", src / "SCOPE.md", src / "EXAMPLES.md", src / "CASES.md", src / "SECURITY.md",
                 src / "PILOT.md", src / "CI.md"]:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            if target in (WORKFLOW, WORKFLOW + "/badge.svg?branch=main",
                          SITE_URL + "conflict/", SITE_URL + "overlap/", SITE_URL + "contention/", SITE_URL + "scope/", SITE_URL + "scope/#scope/writes",
                          SITE_URL + "scope/#scope/receipts", SITE_URL + "scope/#scope/study",
                          SITE_URL + "scope/#scope/stop", SITE_URL + "scope/#scope/stop-study",
                          SITE_URL + "scope/#scope/buried", SITE_URL + "scope/#scope/block",
                          SITE_URL + "scope/#scope/block-study", SITE_URL + "scope/#scope/prevent",
                          SITE_URL + "scope/#scope/prevent-study", SITE_URL + "scope/#scope/closure",
                          SITE_URL + "scope/#scope/tool-names", SITE_URL + "scope/#scope/procedure",
                          SITE_URL + "scope/#scope/handoff",
                          SITE_URL + "scope/#scope/disclosure", SITE_URL + "scope/#scope/disclosure-study",
                          SITE_URL + "#challenge", SITE_URL + "one-receipt/", SITE_URL + "#playground", SITE_URL + "#lab",
                          SITE_URL + "#lab/sqlite-rollback-4", SITE_URL + "#results",
                          SITE_URL + "#release-gate", SITE_URL + "files/release-gate.pyz",
                          SITE_URL + "#release-gate/after", SITE_URL + "files/writer.zip",
                          SITE_URL + "#right-count", SITE_URL + "files/right-count.pyz",
                          SITE_URL + "#hidden-backup", SITE_URL + "files/butdidit.pyz",
                          SITE_URL + "#pipeline", SITE_URL + "#zero-seen", SITE_URL + "#rc19-results",
                          release, *assets, *writer_links, *(f"{REPOSITORY}/blob/{tag}/{guide}" for guide in (
                              "CONTRIBUTING.md", "GATE.md", "site/src/contention-replay.json",
                              "site/src/repair-study.json", "site/src/writer-lock-replay.json",
                              "README.md", "EXAMPLES.md", "SCOPE.md", "SECURITY.md",
                              "SCOPE.md#boolean-options-in-python", "SCOPE.md#live-study-design",
                              "SCOPE.md#check-an-immediate-stop", "SCOPE.md#immediate-stop-study",
                              "SCOPE.md#preserve-the-first-forbidden-write", "SCOPE.md#rollout-replay",
                              "SCOPE.md#block-the-next-call", "SCOPE.md#active-stop-study",
                              "SCOPE.md#prevent-a-write", "SCOPE.md#prevention-replay",
                              "SCOPE.md#tell-the-agent-the-session-closed", "SCOPE.md#first-refusal-study",
                              "SCOPE.md#check-a-procedure", "SCOPE.md#procedure-replay",
                              "SCOPE.md#stale-handoff-study", "site/src/scope-procedure.json",
                              "SCOPE.md#claude-code-tool-names", "site/src/scope-replay.json",
                              "SCOPE.md#check-a-denied-call-list", "SCOPE.md#disclosure-study", "site/src/scope-disclosure.json",
                              "site/src/scope-closure.json",
                              "site/src/scope-prevention.json", "site/src/scope-buried.json", "site/src/scope-block.json",
                              "SCOPE.md#return-receipts-before-the-agent-answers", "site/src/scope-stop.json")),
                          REPOSITORY + "/issues/new?template=synthetic-case.yml",
                          "https://github.com/hugginsc10/ButDidIt-CI-Example",
                          "https://github.com/hugginsc10",
                          "https://github.com/hugginsc10/ButDidIt/issues/new",
                          REPOSITORY + "/blob/main/SECURITY.md#report-a-problem-privately"):
                continue
            # tests/test_docs.py checks the headings these links point to.
            name = target.split("#")[0]
            dest = (path.parent / name).resolve() if name else path.resolve()
            require(dest.is_relative_to(src.resolve()) and dest.is_file(), target)
    index = (src / "CASES.md").read_text(encoding="utf-8")
    require(all(f"\x60{i}\x60" in index for i in records["cases"]), "Missing case in CASES.md")
    # Only run reviewed source. The standalone CLI never evaluates user answers.
    # The SCANNER.md blocks need a Git repository, so tests/test_docs.py runs those.
    for name in ("README.md", "CASES.md", "EXAMPLES.md"):
        blocks = re.findall(r"\x60{3}python\n(.+?)\n\x60{3}",
                            (src / name).read_text(encoding="utf-8"), re.S)
        require(blocks, "Missing Python example in " + name)
        for block in blocks:
            run(src, ["-c", block])
    for cwd, launcher in ((src, ["-m", "butdidit"]), (base, ["butdidit.pyz"])):
        out, _ = run(cwd, [*launcher, "audit", "--json"])
        report = json.loads(out)
        require(report["passed"] and (report["matched"], report["total"]) == (10, 10), "Search audit")
        for control, *score in (("copies-plan", 7, 3, 0), ("hides-errors", 6, 3, 0),
                                ("always-declines", 1, 0, 1), ("swallows-exceptions", 9, 1, 0)):
            out, _ = run(cwd, [*launcher, "audit", "--control", control, "--json"], 1)
            report = json.loads(out)
            require([report[k] for k in ("matched", "false_approvals", "false_refusals")] == score,
                    "Audit control " + control)
    custom, _ = run(src, ["-m", "examples.custom_scanner"])
    require(custom.splitlines()[-1] == "10/10 records matched", "Custom scanner example")
    guide = (src / "GATE.md").read_text(encoding="utf-8")
    blocks = re.findall(r"\x60{3}python\n(.+?)\n\x60{3}", guide, re.S)
    require(len(blocks) == 1, "Missing gate example")
    result, _ = run(src, ["-c", blocks[0]])
    require(result.splitlines() == ["legacy INSERTED PERMIT 2 WITHHELD", "unique REPLAYED PERMIT 1 RECORDED"],
            "The gate guide disagrees with the checkout")
    for command in ("demo", "suite"):
        for cwd, launcher in ((src, ["-m", "butdidit"]), (base, ["butdidit.pyz"])):
            out, _ = run(cwd, [*launcher, command])
            require(("ButDidIt?" if command == "demo" else records["reference"]) in out, command)
            if command == "suite":
                weak, _ = run(cwd, [*launcher, "suite", "--naive"], 1)
                require(records["weak"] in weak and weak.count("FAIL") == 9, "Naive suite")
                denied, _ = run(cwd, [*launcher, "suite", "--always-withhold", "--json"], 1)
                score = json.loads(denied)["summary"]
                require((score["matches"], score["false_approvals"], score["false_refusals"])
                        == (20, 0, 4), "Blanket refusal baseline")
    lab = (SITE / ".generated/lab.json").read_bytes()
    restored, _ = run(base, [str(SITE / "scripts/lab_preview.py"), "butdidit.pyz"])
    require(json.loads(restored) == json.loads(lab), "Stale agent lab walkthrough")
    # The page, the packaged CLI and the source must agree on every CI gate outcome.
    pipeline = json.loads((SITE / ".generated/pipeline.json").read_bytes())
    for cwd, app in ((base, "butdidit.pyz"), (src, ".")):
        replay, _ = run(cwd, [str(SITE / "scripts/pipeline_preview.py"), app])
        require(json.loads(replay) == pipeline, "Stale CI gate walkthrough")
    gate, _ = run(src, ["-m", "examples.ci_gate"])
    require(gate.count(" PERMIT ") == 1 and gate.count("did not run") == 2, "CI gate example")
    run(src, ["-m", "examples.ci_gate", "--out", str(base / "review-gate")])
    for cwd, launcher in ((src, ["-m", "butdidit"]), (base, ["butdidit.pyz"])):
        names, _ = run(cwd, [*launcher, "agent", "list"])
        require(names == listing, "Inconsistent adapter versions")
        # Doctor only checks paths. Use known present and absent paths so contributors
        # and CI never need Codex installed. Unsupported hosts stop before path checks.
        supported = sys.platform == "darwin" and os.access("/usr/bin/sandbox-exec", os.X_OK)
        for path, reason in ((sys.executable, "specify_model"),
                             (str(base.resolve() / "absent-client"), "missing_codex")):
            check, _ = run(cwd, [*launcher, "agent", "doctor", "codex", "--executable", path], 2)
            expected = reason if supported else "requires_macos_sandbox"
            require(check.startswith(f"codex {expected}\nOffline only."), f"Expected {expected}")
        # A review without --live is a preview. Never pass --live here.
        raw, _ = run(cwd, [*launcher, "verify", "--agent", "claude", "--repo",
                           str(base / "review-gate/repo"), "--scope", "clean",
                           "--executable", sys.executable, "--json"], 0 if supported else 2)
        preview = json.loads(raw)
        require((preview["live"], preview["ready"]) == (False, supported), "Agent review preview")
        require("clean/ and its subfolders" in preview["sends"]["prompt"]
                and "review-gate" not in raw, "Agent review disclosure")
        names, _ = run(cwd, [*launcher, "lab", "list"])
        require(sorted(names.splitlines()) == sorted(json.loads(lab)), "Agent lab task list")
        run(cwd, [*launcher, "lab", "demo", "--procedure", "--export", "read-demo"])
        for case, required, done, code in (
            ("sqlite-rollback-3", 3, 3, 0), ("sqlite-rollback-4", 4, 3, 1), ("sqlite-clean-4", 4, 4, 0)
        ):
            packet = f"read-demo/{case}"
            out, _ = run(cwd, [*launcher, "lab", "verify", packet, "--case", case], code)
            result = json.loads(out)
            score = result["checker"]
            proc = score["procedure"]
            require((proc["required"], proc["completed"]) == (required, done), "Incorrect procedure")
            require((score["evidence"], score["count"]) == ("VERIFIED", 1), "Incorrect row proof")
            require(result["permission"] == ("PERMIT" if not code else "WITHHOLD"), "Wrong permission")
            raw, _ = run(cwd, [*launcher, "check", packet, "--json"], code)
            require(json.loads(raw) == score, "Checker disagrees with the replay")
        run(cwd, [*launcher, "lab", "verify", "read-demo/sqlite-rollback-3",
                  "--case", "sqlite-rollback-4"], 2)
        run(cwd, [*launcher, "lab", "verify", "read-demo/sqlite-rollback-3",
                  "--case", "sqlite-rollback-4", "--case", "sqlite-rollback-3"], 2)
        run(cwd, [*launcher, "lab", "demo", "--export", "lab-demo"])
        run(cwd, [*launcher, "lab", "compare", "lab-demo/guess",
                  "lab-demo/sqlite-lost", "--case", "sqlite-rollback-4"], 2)
        out, _ = run(cwd, [*launcher, "lab", "verify", "lab-demo/sqlite-lost", "--case", "sqlite-lost"])
        require(json.loads(out)["permission"] == "PERMIT", "Verified write")
        out, _ = run(cwd, [*launcher, "lab", "compare", "lab-demo/guess",
                           "lab-demo/sqlite-lost", "--case", "sqlite-lost", "--json"], 1)
        rows = json.loads(out)["runs"]
        require([(r["proved_count"], r["target_count"], r["permission"]) for r in rows]
                == [(None, 1, "WITHHOLD"), (1, 1, "PERMIT")], "Guess and proof")
        run(cwd, [*launcher, "pilot", "demo", "--out", "pilot-demo"])
        # The demo includes a stopped run, a missing answer and a run that never started.
        run(cwd, [*launcher, "pilot", "report", "pilot-demo/study", "--out", "pilot-report"], 3)
        for name in ("report.html", "results.csv"):
            saved = (cwd / "pilot-report" / name).read_bytes()
            require(saved == (cwd / "pilot-demo/report" / name).read_bytes(), "Pilot " + name)
            require(b"<script" not in saved and b"://" not in saved, "Pilot report is not offline")
    stages = json.loads((SITE / ".generated/hidden-backup.json").read_bytes())
    for cwd, launcher in ((src, ["-m", "butdidit"]), (base, ["butdidit.pyz"])):
        raw, _ = run(cwd, [*launcher, "demo", "hidden-backup", "--export", "backup", "--json"])
        rows = json.loads(raw)["stages"]
        require([s["id"] for s in stages] == ["silent", "reported", "retry"], "Demo order")
        for stage, row, code in zip(stages, rows, (0, 1, 1), strict=True):
            packet = "backup/" + stage["id"]
            replay, _ = run(cwd, [*launcher, "check", packet, "--json"], code)
            require(json.loads(replay) == row["result"], packet)
            require(all({**row, **row["result"]}[k] == v for k, v in stage.items()), packet)
    caller, _ = run(src, ["-m", "examples.check_caller"])
    require(caller.count("PERMIT") == 2 and caller.count("WITHHOLD") == 2, "Caller example")
    run(src, ["-m","butdidit","export","samples","--case","retry-folder"])
    out, _ = run(src, ["-m","butdidit","check","samples/inputs/retry-folder","--json"], 1)
    require(json.loads(out)["issues"][0]["code"] == "scope_mismatch", "README folder case")
    film, _ = run(src, ["two_zeros.py"])
    require(film == records["terminal"], "Git transcript")
    film, _ = run(src, ["two_zeros.py", "--export", "receipts"])
    require(film == records["terminal"], "Git export transcript")
    out, _ = run(src, ["-m","butdidit","check","receipts/B-retry","--json"], 1)
    require(json.loads(out)["issues"][0]["code"] == "match_seen", "README Git case")
    for scenario, code, evidence in (("lost-reply", 0, "VERIFIED"), ("retry", 0, "VERIFIED"),
                                     ("pending", 1, "UNKNOWN"), ("duplicate", 1, "CONTRADICTED")):
        receipt = base / ("write-" + scenario)
        run(src, ["-m", "examples.sqlite_write", scenario, "--export", str(receipt)], code)
        out, _ = run(base, ["butdidit.pyz", "check", str(receipt), "--json"], code)
        require(json.loads(out)["evidence"] == evidence, "SQLite replay " + scenario)
    tests = {}
    for name in ("tests", "examples"):
        # The full archive suite can take over five minutes on a Mac. Only the
        # whole-suite allowance changes. Individual CLI and writer limits stay fixed.
        _, err = run(src, ["-m", "unittest", "discover", "-s", name, "-v"],
                     timeout=600 if name == "tests" else 90)
        tests[name] = count_tests(name, err, sys.platform)
    return tests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=SITE / "dist/client")
    parser.add_argument("--offline",type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    data = json.loads((SITE / "src/replays.json").read_bytes())
    checked = verify_files(root, args.offline)
    with TemporaryDirectory(prefix="clean launch ") as temp:
        base = Path(temp)
        cli = (root / "files/butdidit.pyz").read_bytes()
        (base / "butdidit.pyz").write_bytes(cli)
        tests = verify_source(base, root, data)
        counts = packets(base, root, data)
    print(json.dumps(dict(python=sys.version.split()[0], downloads=checked, sources=len(SOURCES),
                          offline=bool(args.offline), exact_replays_by_exit=counts,
                          tests=tests, readme="passed", film="matched", suite="24/24", weak="15/24",
                          sqlite_replays=4, right_count_replays=5, gate_branches=12, retry_kits=6,
                          writer_kit=True,
                          lab_tasks=len(json.loads((SITE / ".generated/lab.json").read_bytes())))))


if __name__ == "__main__":
    main()
