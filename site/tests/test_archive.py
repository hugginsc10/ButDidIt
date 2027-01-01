"""The ZIP must match the checkout even if the old ZIP still matches its checksum."""

from io import BytesIO
from pathlib import Path
import re
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
verify = runpy.run_path(str(SCRIPTS / "verify.py"))
compare_source = verify["compare_source"]
compare_launcher = verify["compare_launcher"]
build = runpy.run_path(str(SCRIPTS / "package.py"))


class IndexableSite(unittest.TestCase):
    def test_sitemap_copy_must_exist_and_match_every_byte(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            site = verify["SITE_URL"]
            locations = [site, *(site + slug + "/" for slug in verify["SUBPAGES"])]
            data = "".join(f"<url><loc>{loc}</loc></url>\n" for loc in locations).encode()
            (root / "sitemap.xml").write_bytes(data)
            alias = root / "butdidit-sitemap.xml"
            with self.assertRaisesRegex(ValueError, "butdidit-sitemap"):
                verify["verify_sitemaps"](root)
            alias.write_bytes(data.replace(b"\n", b"\r\n"))
            with self.assertRaisesRegex(ValueError, "butdidit-sitemap"):
                verify["verify_sitemaps"](root)
            alias.write_bytes(data)
            verify["verify_sitemaps"](root)


class SourceArchive(unittest.TestCase):
    @staticmethod
    def release_tag():
        return subprocess.check_output(
            [sys.executable, "-B", "-m", "butdidit", "--release-tag"],
            cwd=SCRIPTS.parents[1], text=True,
        ).strip()

    def test_guide_links_use_the_current_release_tag(self):
        root = SCRIPTS.parents[1]
        tag = self.release_tag()
        prefix = re.escape(verify["REPOSITORY"] + "/blob/")
        for name in verify["SOURCES"]:
            if name.endswith(".md"):
                with self.subTest(guide=name):
                    text = (root / name).read_text(encoding="utf-8")
                    for version in re.findall(prefix + r"(v[0-9][^/ ]*)/", text):
                        self.assertEqual(version, tag)

    def test_source_zip_writer_guides_link_to_results_at_the_release_tag(self):
        # The website data lives in the tagged repository, outside the toolkit ZIP.
        root = SCRIPTS.parents[1]
        prefix = f"{verify['REPOSITORY']}/blob/{self.release_tag()}/site/src/"
        for name in ("GATE.md", "RELEASE_NOTES.md"):
            doc = (root / name).read_text(encoding="utf-8")
            for record in ("contention-replay.json", "repair-study.json", "writer-lock-replay.json"):
                with self.subTest(guide=name, record=record):
                    self.assertIn(f"]({prefix}{record})", doc)
                    self.assertNotIn(f"](site/src/{record})", doc)

    def test_tagged_writer_links_require_the_archived_headings_and_current_tag(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            guide = root / "GATE.md"
            notes = root / "RELEASE_NOTES.md"
            original = (SCRIPTS.parents[1] / guide.name).read_text(encoding="utf-8")
            guide.write_text(original, encoding="utf-8")
            notes.write_bytes((SCRIPTS.parents[1] / notes.name).read_bytes())
            tag = self.release_tag()
            check = verify["writer_guide_links"]
            link = f"{verify['REPOSITORY']}/blob/{tag}/GATE.md#forty-repair-attempts"
            self.assertIn(link, check(root, tag))
            with self.assertRaisesRegex(ValueError, "Missing tagged writer guide link"):
                check(root, "stale-tag")
            for invalid in (original.replace("### Forty repair attempts", "### Renamed"),
                            original + "\n### Forty repair attempts\n"):
                guide.write_text(invalid, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "heading in GATE.md"):
                    check(root, tag)

    def test_toolkit_build_matches_both_manifests_without_node(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            build["toolkit"](root)
            with ZipFile(root / "butdidit.pyz") as archive:
                compare_launcher(archive, SCRIPTS.parents[1])
            for name in ("right-count", "release-gate"):
                with ZipFile(root / (name + ".pyz")) as archive:
                    verify["compare_sqlite_demo"](archive, SCRIPTS.parents[1], name.replace("-", "_"))
            with ZipFile(root / "ButDidIt-source.zip") as archive:
                compare_source(archive, SCRIPTS.parents[1], verify["SOURCES"])

    def test_rejects_extra_or_changed_cli_members_before_running(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "LICENSE").write_bytes(b"license")
            (root / "butdidit").mkdir()
            (root / "butdidit/__init__.py").write_bytes(b"current")
            members = {"LICENSE": b"license", "__main__.py": build["ENTRY"],
                       "butdidit/__init__.py": b"current"}
            for name in ("__main__.py", "butdidit/__init__.py", "extra.py"):
                with self.subTest(name=name), ZipFile(BytesIO(), "w") as archive:
                    for path, data in {**members, name: b"changed"}.items():
                        archive.writestr(path, data)
                    with self.assertRaisesRegex(ValueError, "Stale CLI member|Unexpected CLI"):
                        compare_launcher(archive, root)

    def test_rejects_changed_sqlite_demo_before_running(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            build["toolkit"](root)
            for name in ("right-count", "release-gate"):
                self.check_stale_entrypoint(root, name)

    def check_stale_entrypoint(self, root, name):
        with ZipFile(root / (name + ".pyz")) as good, ZipFile(BytesIO(), "w") as bad:
            for member in good.namelist():
                data = good.read(member)
                bad.writestr(member, data + b"\n# stale" if member == "__main__.py" else data)
            with self.assertRaisesRegex(ValueError, "Stale SQLite demo member __main__"):
                verify["compare_sqlite_demo"](bad, SCRIPTS.parents[1], name.replace("-", "_"))

    def test_stale_contributor_guide_fails_before_extraction(self):
        with TemporaryDirectory() as tmp, ZipFile(BytesIO(), "w") as archive:
            root = Path(tmp).resolve()
            name = "CONTRIBUTING.md"
            guide = root / name
            guide.write_bytes(b"Old instructions")
            archive.writestr("butdidit-source/" + name, guide.read_bytes())
            compare_source(archive, root, [name])
            guide.write_bytes(b"New instructions")
            with self.assertRaisesRegex(ValueError, "Stale source archive: CONTRIBUTING.md"):
                compare_source(archive, root, [name])

    def test_same_file_count_cannot_mask_a_substitution(self):
        with TemporaryDirectory() as tmp, ZipFile(BytesIO(), "w") as archive:
            archive.writestr("butdidit-source/unexpected.md", b"")
            with self.assertRaisesRegex(ValueError, "disagree"):
                compare_source(archive, Path(tmp).resolve(), ["README.md"])


class ClientVersions(unittest.TestCase):
    LINES = ("agy Tested 1.0.1. Candidate 1.0.2.", "claude Tested 2.0.1. Candidate 2.0.2 or 2.0.8.",
             "codex Tested 3.0.1 or 3.0.2.", "olympus Tested 4.0.1.")

    def test_keeps_the_first_tested_build(self):
        self.assertEqual(build["client_versions"]("\n".join(self.LINES) + "\n"), dict(
            agy="1.0.1", claude="2.0.1", codex="3.0.1", olympus="4.0.1"))

    def test_reads_the_listing_we_ship(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            build["toolkit"](root)
            listing = subprocess.check_output(
                [sys.executable, "-IBS", root / "butdidit.pyz", "agent", "list"], text=True,
                timeout=30)
        self.assertEqual(set(build["client_versions"](listing)),
                         {"agy", "claude", "codex", "olympus"})

    def test_rejects_anything_but_exact_builds_of_the_four_clients(self):
        *others, last = self.LINES
        for lines in (
            others, (*self.LINES, last), (*others, others[0]), (*others, "other Tested 4.0.1."),
            (*others, "olympus 4.0.1"), (*others, "olympus Tested 4.0.1"), (*others, ""),
            (*others, "olympus Tested 4.0.1-beta."), (*others, "olympus Tested 4.0."),
            (*others, "olympus Tested >=4.0.1."), (*others, "olympus Tested 4.0.1 or later."),
            (*others, "olympus Candidate 4.0.1."), (*others, "olympus Tested 4.0.1. Candidate 4."),
        ):
            with self.subTest(lines=lines), self.assertRaisesRegex(ValueError, "adapter versions"):
                build["client_versions"]("\n".join(lines))


class SuiteOutput(unittest.TestCase):
    SANDBOX = ("test_real_sandbox_runs_the_version_command "
               "(test_agent.Versions.test_real_sandbox_runs_the_version_command) "
               "... skipped 'macOS sandbox required'")
    UNSUPPORTED = ("test_real_unsupported_executable_leaves_no_folder "
                   "(test_agent.Versions.test_real_unsupported_executable_leaves_no_folder) "
                   "... skipped 'macOS sandbox required'")
    # Python 3.10 output, spelled out so every version tests both formats.
    SANDBOX_310 = ("test_real_sandbox_runs_the_version_command (test_agent.Versions) "
                   "... skipped 'macOS sandbox required'")
    UNSUPPORTED_310 = ("test_real_unsupported_executable_leaves_no_folder (test_agent.Versions) "
                       "... skipped 'macOS sandbox required'")

    def count(self, *skips, name="tests", platform="linux", ran="248 tests", result="OK"):
        lines = ["test_plain (test_agent.Versions.test_plain) ... ok", *skips, "", "-" * 70,
                 f"Ran {ran} in 9.864s", "", result, ""]
        return verify["count_tests"](name, "\n".join(lines), platform)

    def test_accepts_clean_suites_everywhere(self):
        for name in ("tests", "examples"):
            for platform in ("darwin", "linux", "win32"):
                with self.subTest(name=name, platform=platform):
                    self.assertEqual(self.count(name=name, platform=platform), 248)
                    self.assertEqual(self.count(name=name, platform=platform, ran="1 test"), 1)

    def test_accepts_both_macos_skips_on_other_hosts(self):
        for platform in ("linux", "win32"):
            with self.subTest(platform=platform):
                self.assertEqual(self.count(self.SANDBOX, self.UNSUPPORTED, platform=platform,
                                            result="OK (skipped=2)"), 248)

    def test_macos_and_examples_allow_no_skips(self):
        for options in (dict(platform="darwin"), dict(name="examples")):
            with self.subTest(**options), self.assertRaisesRegex(ValueError, "Unexpected skips"):
                self.count(self.SANDBOX, self.UNSUPPORTED, result="OK (skipped=2)", **options)

    def test_rejects_any_other_set_of_skips(self):
        both = (self.SANDBOX, self.UNSUPPORTED)
        unknown = "test_other (test_agent.Versions.test_other) ... skipped 'macOS sandbox required'"
        for skips in (both[:1], both[1:], (self.SANDBOX, self.SANDBOX), (*both, self.SANDBOX),
                      (self.SANDBOX, unknown), (*both, unknown),
                      (self.SANDBOX, self.UNSUPPORTED.replace("macOS sandbox required", "flaky")),
                      (self.SANDBOX, self.UNSUPPORTED.replace("test_agent.", "test_other."))):
            with self.subTest(skips=skips), self.assertRaisesRegex(ValueError, "Unexpected skips"):
                self.count(*skips, result=f"OK (skipped={len(skips)})")

    def test_rejects_skips_that_disagree_with_the_footer(self):
        both = (self.SANDBOX, self.UNSUPPORTED)
        for skips, result in ((both, "OK"), (both, "OK (skipped=1)"), (both, "OK (skipped=3)"),
                              ((), "OK (skipped=2)"), (both[:1], "OK (skipped=2)")):
            with self.subTest(skips=skips, result=result), \
                    self.assertRaisesRegex(ValueError, "skips reported"):
                self.count(*skips, result=result)

    def test_rejects_empty_suites(self):
        with self.assertRaisesRegex(ValueError, "No tests ran"):
            self.count(ran="0 tests")
        with self.assertRaisesRegex(ValueError, "No tests ran"):
            self.count(self.SANDBOX, self.UNSUPPORTED, ran="2 tests", result="OK (skipped=2)")
        with self.assertRaises(ValueError):
            self.count(ran="0 tests", result="NO TESTS RAN")

    def test_rejects_any_other_result(self):
        both = (self.SANDBOX, self.UNSUPPORTED)
        for result in ("OK (expected failures=1)", "OK (skipped=2, expected failures=1)",
                       "FAILED (errors=1)", "FAILED (failures=1, skipped=2)",
                       "FAILED (unexpected successes=1)", "OK (skipped=2)\nTraceback", ""):
            with self.subTest(result=result), self.assertRaises(ValueError):
                self.count(*both, result=result)
        with self.assertRaises(ValueError):
            verify["count_tests"]("tests", "OK\n", "linux")

    def test_accepts_the_python_310_pair_only_on_other_hosts(self):
        both = (self.SANDBOX_310, self.UNSUPPORTED_310)
        for platform in ("linux", "win32"):
            with self.subTest(platform=platform):
                self.assertEqual(self.count(*both, platform=platform, result="OK (skipped=2)"), 248)
        for options in (dict(platform="darwin"), dict(name="examples")):
            with self.subTest(**options), self.assertRaisesRegex(ValueError, "Unexpected skips"):
                self.count(*both, result="OK (skipped=2)", **options)

    def test_rejects_mixed_or_malformed_python_310_skips(self):
        first, second = both = (self.SANDBOX_310, self.UNSUPPORTED_310)
        for skips in ((first, self.UNSUPPORTED), (self.SANDBOX, second), (first, self.SANDBOX),
                      (*both, self.SANDBOX, self.UNSUPPORTED),
                      both[:1], both[1:], (first, first), (*both, first),
                      (first, second.replace("macOS sandbox required", "flaky")),
                      (first, second.replace("test_agent.", "test_other.")),
                      (first, second.replace("Versions", "Other")),
                      (first, second.replace("(test_agent.Versions)", "(test_agent)")),
                      (first, second.replace("Versions)", "Versions.test_other)")),
                      (first, second.replace("leaves_no_folder", "other"))):
            with self.subTest(skips=skips), self.assertRaisesRegex(ValueError, "Unexpected skips"):
                self.count(*skips, result=f"OK (skipped={len(skips)})")

    def test_python_310_pair_still_needs_a_matching_successful_footer(self):
        both = (self.SANDBOX_310, self.UNSUPPORTED_310)
        for result in ("OK", "OK (skipped=1)", "OK (skipped=3)"):
            with self.subTest(result=result), self.assertRaisesRegex(ValueError, "skips reported"):
                self.count(*both, result=result)
        for result in ("OK (skipped=2, expected failures=1)", "FAILED (failures=1, skipped=2)",
                       "OK (skipped=2)\nTraceback", ""):
            with self.subTest(result=result), self.assertRaises(ValueError):
                self.count(*both, result=result)
        with self.assertRaisesRegex(ValueError, "No tests ran"):
            self.count(*both, ran="2 tests", result="OK (skipped=2)")
