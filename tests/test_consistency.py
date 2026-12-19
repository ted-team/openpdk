import json
import tempfile
import unittest
from pathlib import Path

from sdk import consistency
from sdk.build import generate
from sdk.spec import load


class ConsistencyTests(unittest.TestCase):
    def setUp(self):
        requests = Path(__file__).resolve().parents[1] / "pdks/mini/requests"
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.source = requests
        self.spec = load(requests)
        generate(self.spec, "probe", self.folder)

    def statuses(self):
        rows = consistency.inspect(self.spec, "probe", self.folder)
        result = {(r["scope"], r["check"]): r["status"] for r in rows}
        self.assertEqual(len(rows), len(result))
        return result

    def test_contracts(self):
        defs = consistency.definitions(self.spec)
        self.assertEqual(defs["pch_lvt"]["terminals"], list("DGSB"))
        self.assertEqual(defs["mom"]["parameters"]["m"]["netlist"], "nfinger")
        self.assertEqual(defs["rpoly"]["parameters"]["l"]["cdf"], "4u")
        self.assertEqual(set(self.statuses().values()), {"pass"})

    def test_injected_drift(self):
        for file, old, new, scope, key in [
            ("build.il", '(w "1u")', '(w "1.1u")', "nch", "pcell"),
            ("callbacks.il", "opdkMosCB", "opdkBrokenCB", "@pdk", "inventory"),
            ("build.il", '?defValue "1u"', '?defValue "1"', "nch", "cdf"),
            ("build.il", 'dbMakeNet(cv "G")', 'dbMakeNet(cv "D")', "nch", "symbol"),
            ("build.il", "(D G S B)", "(S G D B)", "nch", "views"),
            ("build.il", "l_um l nfinger m", "l_um m nfinger l", "mom", "views"),
            (
                "build.il",
                'ddGetObj("probe") "nch"',
                'ddGetObj("probe") "duplicate"',
                "@pdk",
                "inventory",
            ),
            ("ff.sp", ".model pch_lvt ", ".model pch ", "pch_lvt", "model.ff"),
            ("ss.sp", "nch nmos", "nch pmos", "nch", "model.ss"),
            ("tt.scs", "nfinger=4", "nfinger=5", "mom", "model.tt"),
            ("tt.scs", 'include "tt.sp"', 'include "ss.sp"', "pch_hvt", "model.tt"),
            ("tech.tf", "minSpacing", "minWidth", "@tech", "tech"),
            ("display.drf", "_2_M2_drawing", "_2_M1_drawing", "@tech", "display"),
            ("layermap", "M1 drawing", "M1 label", "@tech", "layermap"),
        ]:
            with self.subTest(file=file, key=key):
                path = self.folder / file
                good = path.read_text()
                self.assertIn(old, good)
                path.write_text(good.replace(old, new, 1))
                self.assertEqual(self.statuses()[scope, key], "fail")
                path.write_text(good)

    def test_missing_artifacts(self):
        for file in ("manifest.json", "tt.sp", "build.il", "tech.tf"):
            (self.folder / file).unlink()
        actual = self.statuses()
        for item in [
            ("@pdk", "manifest"),
            ("nch", "model.tt"),
            ("mom", "symbol"),
            ("@tech", "tech"),
        ]:
            self.assertEqual(actual[item], "fail")

    def test_optional_modules(self):
        requests = self.folder / "requests"
        requests.mkdir()
        (requests / "00-base.json").write_text(
            json.dumps(self.spec["history"]["00-base.json"])
        )
        self.spec = load(requests)
        self.folder = self.folder / "base"
        generate(self.spec, "probe", self.folder)
        actual = self.statuses()
        self.assertEqual(actual["nch", "symbol"], "na")
        self.assertEqual(actual["@tech", "display"], "na")
        self.assertNotIn("fail", actual.values())
