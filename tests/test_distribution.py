import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

from sdk import distribution as dist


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

    def test_bundled_licenses(self):
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk = self.root / "pdks" / name
            # The standalone mini archive contains no other nodes.
            if name != "mini" and not pdk.exists():
                continue
            with self.subTest(pdk=name):
                data = json.loads((pdk / "provenance.json").read_text())
                self.assertEqual(data["pdk"], name)
                self.assertEqual(data["license"], "MIT")
                self.assertEqual(
                    data["definition_sha256"],
                    hashlib.sha256((pdk / "pdk.json").read_bytes()).hexdigest(),
                )

    def test_reproducible(self):
        self.assertEqual(self.result["license"], "MIT")
        self.assertTrue((self.tree / dist.SCRIPT).stat().st_mode & 0o111)
        self.assertFalse((self.tree / "pdks/mini/verified").exists())
        self.assertFalse((self.tree / "pdks/mini/oa/mini/tech.db").exists())
        self.assertTrue((self.tree / "pdks/mini/oa/mini/libInit.il").is_file())
        self.assertTrue((self.tree / "pdks/mini/oa/skill/pcell/mom.il").is_file())
        self.assertTrue((self.tree / "pdks/mini/ted/mini.yaml").is_file())
        self.assertTrue((self.tree / "pdks/mini/ted/tpdk.json").is_file())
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

    def test_rogue_top_level_oa_file_rejected(self):
        rogue = self.tree / "pdks/mini/oa/rogue.il"
        rogue.write_text(";; unreviewed\n")
        with self.assertRaisesRegex(ValueError, "unreviewed input"):
            dist.package(self.tree, self.tree / "pdks/mini", self.archive)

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
