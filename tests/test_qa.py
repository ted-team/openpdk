from pathlib import Path
import shutil
import tempfile
import unittest

from sdk import qa, spec, schematic


class QaTests(unittest.TestCase):
    def setUp(self):
        self.pdk = Path(__file__).resolve().parents[1] / "pdks/mini"
        self.spec = spec.load(self.pdk / "requests")

    def test_low_voltage_testbench(self):
        s = self.spec
        for corner in s["corners"].values():
            corner["vdd"] = 0.9
        s["rules"]["PO.W"][-1] = 0.028
        s["testbench"] = dict(ring_l_um=0.03, bias_V=0.45, cm_V=0.65)
        files = qa.sources(s, "mock28")
        ring = files["e2e/ring5/ring5.scs"]
        self.assertIn("vsource dc=0.9", ring)
        self.assertEqual(ring.count("l=0.03u"), 2)
        ota = files["e2e/ota5t/verify.py"]
        self.assertIn("vsource dc=0.45", ota)
        self.assertIn("vsource dc=0.65 mag=0.5", ota)
        self.assertIn("l=0.028u", qa.bench(s, "tt"))

    def test_coverage(self):
        s = self.spec
        rows = qa.manifest(s, "mini")
        self.assertEqual({r["status"] for r in rows.values()}, {"untested"})
        self.assertEqual(
            {k.split("/")[0] for k in rows},
            set(
                "model netlist design delivery symbol technology stream display cdf pcell drc lvs pex e2e ted".split()
            ),
        )
        self.assertEqual(
            sum(k.startswith("pcell/") for k in rows),
            4 * len(list(schematic.devices(s))),
        )
        for name, _ in schematic.devices(s):
            for view in schematic.VIEWS:
                self.assertIn(f"symbol/{name}.{view}", rows)
            for c in s["corners"]:
                for engine in ("sweep", "spectre"):
                    self.assertIn(f"model/{name}.{c}.{engine}", rows)
        for key in s["rules"]:
            for phase in ("below", "equal", "above", "stream"):
                self.assertIn(f"drc/{key}.{phase}", rows)
        with self.assertRaisesRegex(ValueError, "QA failed"):
            qa.evaluate(s, "mini", {"pdk": "mini"})
        self.assertEqual(
            qa.manifest(s, "mini", {"calibre": {"violations": {}}})["drc/CT.W.equal"][
                "status"
            ],
            "fail",
        )

    def test_ota(self):
        import json

        path = self.pdk / "qa/e2e/ota5t"
        data = json.loads((path / "verification.json").read_text())

        def cases():
            rows = qa.manifest(self.spec, "mini", {"ota5t": data})
            return {
                k: v["status"] for k, v in rows.items() if k.startswith("e2e/ota5t/")
            }

        self.assertEqual(len(cases()), 11)
        self.assertEqual(set(cases().values()), {"pass"})
        del data["post"]["ss"]
        data["controls"]["extra_m2_out_delta_ff"] = 0
        data["controls"]["missing_tap_rejected"] = False
        self.assertEqual(cases()["e2e/ota5t/ss"], "fail")
        self.assertEqual(cases()["e2e/ota5t/extra_m2"], "fail")
        self.assertEqual(cases()["e2e/ota5t/no_tap"], "fail")
        self.assertNotIn("e2e/ota5t/verify.py", qa.sources(self.spec, "another"))

    def test_new_corner(self):
        s = self.spec
        s["corners"]["trial"] = s["corners"]["tt"]
        files = qa.sources(s, "trial")
        self.assertIn("model/trial.scs", files)
        self.assertIn("model/nch.trial.spectre", files["model/cases.csv"])
        self.assertIn('"trial_qa"', files["design/fixtures.il"])

    def test_incomplete_or_extra(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mini"
            shutil.copytree(self.pdk, p)
            qa.validate(p, self.spec, "mini")
            f = p / "qa/model/tt.scs"
            f.unlink()
            with self.assertRaisesRegex(ValueError, "missing or stale"):
                qa.validate(p, self.spec, "mini")
            f.write_text("stale")
            with self.assertRaisesRegex(ValueError, "missing or stale"):
                qa.validate(p, self.spec, "mini")
            qa.emit(p, self.spec, "mini")
            (p / "oa/skill/pcell/unregistered.il").touch()
            with self.assertRaisesRegex(ValueError, "inventory mismatch"):
                qa.validate(p, self.spec, "mini")


class RingTests(unittest.TestCase):
    def test_waveform(self):
        import math
        from sdk import ring

        wave = [
            (i * 1e-11, 0.6 + 0.6 * math.sin(math.tau * i / 100)) for i in range(3201)
        ]
        row = ring.analyze(wave, 1.2)
        self.assertAlmostEqual(row["delay_ps"], 100)
        self.assertTrue(ring.valid(row, 1.2, 1))
        self.assertFalse(ring.valid(row, 1.2, 1.1))
        for key, bad in (("spread", 0.1), ("duty", 0.1), ("low_V", 0.2), ("high_V", 1)):
            self.assertFalse(ring.valid(dict(row, **{key: bad}), 1.2, 1))
        with self.assertRaises(ValueError):
            ring.analyze(wave[:1800] + [(t, 0) for t, v in wave[1800:]], 1.2)

    def test_order(self):
        from sdk import ring

        data = {
            c + "_" + load: dict(freq_GHz=f * k)
            for c, f in [("tt", 2), ("ss", 1), ("ff", 3)]
            for load, k in [("5", 2), ("20", 1)]
        }
        self.assertTrue(ring.ordered(data))
        data["ss_5"]["freq_GHz"] = 5
        self.assertFalse(ring.ordered(data))
