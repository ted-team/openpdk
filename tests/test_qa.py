from pathlib import Path
import shutil
import tempfile
import unittest

from pdksdk import qa, spec, schematic


class QaTests(unittest.TestCase):
    def setUp(self):
        self.pdk = Path(__file__).resolve().parents[1] / "pdks/mini"
        self.spec = spec.load(self.pdk / "requests")

    def test_coverage(self):
        s = self.spec
        rows = qa.manifest(s, "mini")
        self.assertEqual({r["status"] for r in rows.values()}, {"untested"})
        self.assertEqual(
            {k.split("/")[0] for k in rows},
            set(
                "model netlist design delivery symbol technology stream display cdf pcell drc lvs pex".split()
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
                for engine in ("ngspice", "spectre"):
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
            (p / "skill/pcell/unregistered.il").touch()
            with self.assertRaisesRegex(ValueError, "inventory mismatch"):
                qa.validate(p, self.spec, "mini")
