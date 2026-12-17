import csv
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from pdksdk import characterize
from pdksdk.spec import load
from pdksdk.build import generate


class CharacterizationTests(unittest.TestCase):
    def test_reference(self):
        # Unit beta. In triode the drain derivative includes d(1+lambda*Vds)/dVds.
        self.assertEqual(characterize._reference(0.1, 1, 0.3, 1), (0, 0, 0))
        for vd, expected in [
            (0.25, (0.21984375, 0.25125, 0.758125)),
            (1, (0.51, 1.02, 0.01)),
        ]:
            for a, b in zip(characterize._reference(1.2, vd, 0.2, 1), expected):
                self.assertAlmostEqual(a, b)

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_model_sweeps_and_drift(self):
        spec = load(Path(__file__).resolve().parents[1] / "pdks/mini/requests")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(temp.name)
        generate(spec, "probe", Path.cwd())
        report = characterize.run(spec)
        root = Path("characterization")
        summary = root / "summary.json"
        self.assertEqual(report, json.loads(summary.read_text()))
        curves = json.loads((root / "curves.json").read_text())
        self.assertEqual(set(report), set(curves))
        self.assertEqual(len(report), 8)
        for name, corners in report.items():
            self.assertEqual(corners.keys(), spec["corners"].keys())
            for corner, entry in corners.items():
                rows = 0
                for fn in entry["csv"]:
                    with open(fn) as stream:
                        table = list(csv.DictReader(stream))
                    self.assertEqual(
                        len(table), len(curves[name][corner][Path(fn).stem])
                    )
                    rows += len(table)
                self.assertEqual(rows, entry["points"])
                for fn in entry["svg"]:
                    ET.parse(fn)
        self.assertEqual(report["nch"]["tt"]["points"], 98)
        self.assertGreater(report["pch"]["ff"]["ion_A"], report["pch"]["ss"]["ion_A"])
        self.assertAlmostEqual(report["mom"]["tt"]["cap_l4_m4_fF"], 2.16)
        self.assertAlmostEqual(report["rpoly"]["tt"]["sheet_ohm"], 100)
        self.assertIsNone(curves["nch"]["tt"]["idvg"][0]["gm_id_per_V"])
        model = Path("tt.model")
        deck = model.read_text()
        for before, after, reason in [
            ("kp=100u", "kp=120u", "Id"),
            ("rsh=100", "rsh=90", "ohm"),
            ("nfinger-1", "nfinger+1", "fF"),
        ]:
            with self.subTest(before=before):
                model.write_text(deck.replace(before, after, 1))
                # Limit mutation probes to the single corner under test.
                with self.assertRaisesRegex(ValueError, reason):
                    characterize.run(dict(spec, corners={"tt": spec["corners"]["tt"]}))
                self.assertFalse(summary.exists())
