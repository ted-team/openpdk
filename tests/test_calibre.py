"""Offline generator checks. The full gate executes Calibre on real exports."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pdksdk import calibre, spec

ROOT = Path(__file__).resolve().parents[1]
PDK = ROOT / "pdks/mini"


class CalibreTests(unittest.TestCase):
    def setUp(self):
        self.spec = spec.load(PDK / "requests")

    def test_delivery(self):
        files = calibre.render(self.spec, "mini")
        self.assertEqual(
            set(files),
            {
                "Calibre/drc/mini.drc",
                "Calibre/lvs/mini.lvs",
                "Calibre/lvs/devices.cdl",
                "Calibre/rcx/mini.pex",
            },
        )
        for rel, text in files.items():
            self.assertEqual((PDK / rel).read_text(), text)
        self.assertFalse((PDK / "OpenPDK").exists())
        drc = files["Calibre/drc/mini.drc"]
        for key in self.spec["rules"]:
            self.assertIn("\n" + key + " {", drc)
        self.assertIn("SIZE g_CT BY 0.08", drc)
        self.assertIn("EXTERNAL g_V1 < 0.2", drc)
        for rel in ("Calibre/lvs/mini.lvs", "Calibre/rcx/mini.pex"):
            text = files[rel]
            for name in (
                "MN(nch)",
                "MP(pch)",
                "MN(nch_lvt)",
                "MP(pch_lvt)",
                "MN(nch_hvt)",
                "MP(pch_hvt)",
                "R(rpoly)",
                "mom",
            ):
                self.assertIn("DEVICE " + name + " ", text)
            self.assertIn("CONNECT g_M1 g_M2 BY g_V1", text)
            self.assertIn("TRACE PROPERTY mom NFINGER", text)
        pex = files["Calibre/rcx/mini.pex"]
        self.assertIn("RESISTANCE SHEET g_M1 [2.0 0]", pex)
        self.assertIn("CAPACITANCE INTRINSIC g_M2 [0.0003 0]", pex)
        self.assertIn("RESISTANCE CONNECTION VIANAME g_V1 [0.040 0]", pex)

    def test_derived(self):
        self.spec["rules"]["M1.W"][-1] = 0.31
        self.spec["technology"]["display"]["M1"][:2] = [64, 3]
        self.spec["rules"]["V1.W"][-1] = 0.24
        files = calibre.render(self.spec, "trial", "my_top")
        drc = files["Calibre/drc/trial.drc"]
        self.assertIn("INTERNAL g_M1 < 0.31", drc)
        self.assertIn('LAYOUT PRIMARY "my_top"', drc)
        self.assertIn("LAYER MAP 64 DATATYPE 3", drc)
        self.assertIn("LAYER MAP 64 TEXTTYPE 3", files["Calibre/lvs/trial.lvs"])
        self.assertIn("g_V1 [0.05760 0]", files["Calibre/rcx/trial.pex"])

    def test_invalid(self):
        for top in ('bad"', "x\nINCLUDE", "../x"):
            with self.assertRaises(ValueError):
                calibre.render(self.spec, "mini", top)
        self.spec["rules"]["M1.W\nINCLUDE"] = self.spec["rules"]["M1.W"]
        with self.assertRaises(ValueError):
            calibre.render(self.spec, "mini")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            args = [
                sys.executable,
                "-m",
                "pdksdk",
                "calibre",
                "mini",
                "--kind",
                "lvs",
                "--top",
                "inv_svt",
                "--out",
                out,
            ]
            subprocess.run(args, cwd=ROOT, capture_output=True, check=True)
            self.assertIn(
                'SOURCE PRIMARY "inv_svt"', (out / "Calibre/lvs/mini.lvs").read_text()
            )
            self.assertFalse((out / "Calibre/drc").exists())
            self.assertNotEqual(
                subprocess.run(args, cwd=ROOT, capture_output=True).returncode, 0
            )
