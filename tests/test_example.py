from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from pdksdk import example, workspace
from pdksdk import __main__ as cli


class ExampleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict("os.environ", HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.root = self.home / "checkout"
        self.pdk = self.root / "pdks/mini"
        shutil.copytree(cli.PDKS / "mini", self.pdk)

    def test_fresh_replay(self):
        def contents():
            return {
                f.relative_to(self.root): f.read_bytes()
                for f in self.root.rglob("*")
                if f.is_file()
            }

        before = contents()
        with patch.object(cli, "PDKS", self.root / "pdks"):
            for cmd in ["build", "reproduce", "check"]:
                with patch("sys.argv", ["pdksdk", cmd, "mini"]):
                    cli.main()
        out = workspace.state(self.pdk)
        self.assertTrue(out.is_relative_to(self.home / ".ted"))
        self.assertNotEqual(out, workspace.state(self.home / "other/pdks/mini"))
        self.assertEqual(len(list((out / "builds").glob("*/build.il"))), 1)
        self.assertEqual(
            len(list((out / "runs").glob("*/pdks/mini/requests/*.json"))), 8
        )
        self.assertEqual(before, contents())

    def test_kit_drift(self):
        (self.pdk / "models/ngspice/tt.model").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "tt.model"):
            example.reproduce(self.pdk, False)

    def test_native_gate_binding(self):
        native = self.pdk / "mini/tech.db"
        native.write_bytes(b"initial")

        def inputs(portable=False):
            return cli.health.gate_inputs(self.root, self.pdk, portable=portable)

        full = inputs()
        portable = inputs(True)
        self.assertIn("oa/tech.db", full["files"])
        self.assertNotIn("oa/tech.db", portable["files"])
        self.assertEqual(full, inputs())
        native.write_bytes(b"changed")
        self.assertNotEqual(full, inputs())
        self.assertEqual(portable, inputs(True))
        (self.pdk / "skill/pcell/mom.il").write_text("changed")
        self.assertNotEqual(portable, inputs(True))

    def test_delivery(self):
        target = example.deliver(self.pdk, False)
        self.assertEqual((target / "cds.lib").read_text(), "DEFINE mini ./mini\n")
        self.assertEqual(len(list((target / "skill/pcell").glob("*.il"))), 8)
        for name in ("nch", "mom"):
            for category in ("pcell", "cdf", "symbol"):
                key = f"skill/{category}/{name}.il"
                self.assertIn(key, (target / "skill/build.il").read_text())
                self.assertEqual(
                    (target / key).read_bytes(), (self.pdk / key).read_bytes()
                )
        self.assertIn('include "tt.sp"', (target / "models/spectre/tt.scs").read_text())
        self.assertTrue((target / "models/spectre/tt.sp").is_file())
        self.assertFalse((target / "views.txt").exists())
        self.assertFalse((target / "mini/tech.db").exists())

    def test_delivery_drift(self):
        for path in (
            "skill/pcell/mom.il",
            "Calibre/lvs/mini.lvs",
            "mini/libInit.il",
            "mapfile",
        ):
            f = self.pdk / path
            old = f.read_bytes()
            f.unlink()
            with self.assertRaisesRegex(ValueError, path):
                example.reproduce(self.pdk, False)
            f.write_bytes(old)

    def test_manual_drift(self):
        book = self.pdk / "PDK.md"
        book.write_text(book.read_text().replace("<!-- pdk:pcell/nch -->", ""))
        with self.assertRaisesRegex(ValueError, "pcell/nch"):
            example.reproduce(self.pdk, False)
