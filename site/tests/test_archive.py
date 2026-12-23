"""The ZIP must match the checkout even if the old ZIP still matches its checksum."""

from io import BytesIO
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
verify = runpy.run_path(str(SCRIPTS / "verify.py"))
compare_source = verify["compare_source"]
compare_launcher = verify["compare_launcher"]
build = runpy.run_path(str(SCRIPTS / "package.py"))


class SourceArchive(unittest.TestCase):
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
