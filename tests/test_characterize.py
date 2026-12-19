import csv
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from sdk import characterize
from sdk.spec import load
from sdk.build import generate


class CharacterizationTests(unittest.TestCase):
    def test_bsim4_parameters(self):
        from sdk.spec import mos_card, validate_bsim4

        # A synthetic schema fixture, independent of any calibrated PDK.
        params = dict.fromkeys(
            "u0 vsat ua_nm ub_e18 rdsw lint_nm voff nfactor eta0 dsub pclm pdiblc2 lvth0 delta pvag".split(),
            1,
        )
        targets = {"ion_uA": dict(svt=2, lvt=3, hvt=1)}
        pair = {p: dict(params=params, offset=0, spectre=targets) for p in "np"}
        corner = dict(cg_p=300, dv=0.01, vdd=1.8, bsim4=pair)
        validate_bsim4(corner)
        card = mos_card("pch", "p", dict(vto=0.4), corner)
        self.assertIn("level=54 version=4.8.1", card)
        self.assertIn("vth0=-0.41", card)
        params.update(lint_nm=1e-8, ua_nm=2e-7, ub_e18=3e-6)
        card = mos_card("nch", "n", dict(vto=0.4), corner)
        self.assertIn(" lint=1e-17 ", card)
        self.assertIn(" ua=2e-16 ub=3e-24 ", card)
        params["lint_nm"] = 90
        with self.assertRaises(ValueError):
            validate_bsim4(corner)

    def test_only_bsim4(self):
        spec = load(Path(__file__).resolve().parents[1] / "pdks/mini/requests")
        from sdk.spec import mos_card

        for c in spec["corners"].values():
            for pol in "np":
                for vt in spec["mos"].values():
                    card = mos_card("dut", pol, vt, c)
                    self.assertIn("level=54 version=4.8.1 toxe=", card)
                    self.assertIn(" cgdo=", card)

    @unittest.skipUnless(shutil.which("spectre"), "spectre unavailable")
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
        self.assertAlmostEqual(report["mom"]["tt"]["cap_l4_m4_fF"], 2.16, delta=2.16e-5)
        self.assertAlmostEqual(report["rpoly"]["tt"]["sheet_ohm"], 100)
        self.assertAlmostEqual(report["rpoly"]["tt"]["r_l4_w1_m2_ohm"], 200)
        self.assertIsNone(curves["nch"]["tt"]["idvg"][0]["gm_id_per_V"])
        for filename, before, after, reason in [
            ("tt.sp", "u0=447.45", "u0=400", "Ion"),
            ("tt.scs", "r=(100*l/w)", "r=(90*l/w)", "ohm"),
            (
                "tt.scs",
                "parameters w=1u l=4u\nRpoly (a b) resistor r=(100*l/w)",
                "parameters w=1u l=4u m=1\nRpoly (a b) resistor r=(100*l/w)/m",
                "ohm",
            ),
            ("tt.scs", "nfinger-1", "nfinger+1", "fF"),
        ]:
            with self.subTest(before=before):
                model = Path(filename)
                deck = model.read_text()
                self.assertIn(before, deck)
                model.write_text(deck.replace(before, after, 1))
                # Limit mutation probes to the single corner under test.
                with self.assertRaisesRegex(ValueError, reason):
                    characterize.run(dict(spec, corners={"tt": spec["corners"]["tt"]}))
                model.write_text(deck)
                self.assertFalse(summary.exists())
