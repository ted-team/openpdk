import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

from pdksdk import distribution as dist


class DistributionTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = Path(__file__).resolve().parents[1]
        self.archive = self.base / "mini.zip"
        self.result = dist.package(self.root, self.root / "pdks/mini", self.archive)
        self.tree = self.base / "installed"
        self.assertEqual(dist.install(self.archive, self.tree), self.result)

    def test_reproducible(self):
        self.assertEqual(self.result["license"], "MIT")
        self.assertTrue((self.tree / dist.SCRIPT).stat().st_mode & 0o111)
        self.assertFalse((self.tree / "pdks/mini/verified").exists())
        self.assertFalse((self.tree / "pdks/mini/mini/tech.db").exists())
        self.assertTrue((self.tree / "pdks/mini/mini/libInit.il").is_file())
        self.assertTrue((self.tree / "pdks/mini/skill/pcell/mom.il").is_file())
        for name in (
            "run.py",
            "model/tt.scs",
            "pcell/array.il",
            "design/fixtures.il",
            "pex/cases.csv",
        ):
            self.assertTrue((self.tree / "pdks/mini/qa" / name).is_file())
        with self.assertRaises(ValueError):
            dist.install(self.archive, self.tree)
        case = self.tree / "pdks/mini/qa/e2e/ota5t"
        self.assertTrue((case / "verify.py").is_file())
        self.assertTrue((case / "cases.csv").is_file())
        self.assertFalse((case / "mini_ota").exists())
        self.assertFalse((case / "ota5.gds").exists())
        second = self.base / "again.zip"
        (self.tree / "private.log").write_text("local")
        dist.package(self.tree, self.tree / "pdks/mini", second)
        self.assertEqual(second.read_bytes(), self.archive.read_bytes())

    def test_review_required(self):
        def reject():
            with self.assertRaises(ValueError):
                dist.package(self.tree, self.tree / "pdks/mini", self.archive)

        with self.assertRaises(ValueError):
            dist.package(self.tree, self.tree / "pdks/other", self.archive)
        script = self.tree / dist.SCRIPT
        old = script.read_bytes()
        script.write_text("/" + "home/user/example")
        reject()
        script.unlink()
        script.symlink_to(self.root / dist.SCRIPT)
        reject()
        script.unlink()
        script.write_bytes(old)
        src = self.tree / "pdks/mini/pdk.json"
        src.write_text(src.read_text() + " ")
        reject()
        policy = self.tree / dist.PROVENANCE
        obj = json.loads(policy.read_bytes())
        obj["definition_sha256"] = dist.sha256(src.read_bytes()).hexdigest()
        policy.write_text(json.dumps(obj))
        reject()

    def test_invalid_package_does_not_write(self):
        invalid = self.base / "invalid.zip"
        target = self.base / "empty"
        target.mkdir()
        for fault in ("../outside", "tamper", "symlink"):
            with ZipFile(self.archive) as src, ZipFile(invalid, "w") as out:
                for item in src.infolist():
                    data = src.read(item)
                    if item.filename == dist.SCRIPT:
                        if fault == "tamper":
                            data += b"\n"
                        if fault == "symlink":
                            item.external_attr = 0o120777 << 16
                    out.writestr(item, data)
                if fault == "../outside":
                    extra = ZipInfo(fault)
                    extra.external_attr = 0o100644 << 16
                    out.writestr(extra, b"escape")
            with self.assertRaises(ValueError):
                dist.install(invalid, target)
            self.assertFalse(any(target.iterdir()))
            self.assertFalse((self.base / "outside").exists())
