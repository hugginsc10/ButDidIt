"""The ZIP must match the checkout even if the old ZIP still matches its checksum."""

from io import BytesIO
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
compare_source = runpy.run_path(str(SCRIPTS / "verify.py"))["compare_source"]


class SourceArchive(unittest.TestCase):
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
