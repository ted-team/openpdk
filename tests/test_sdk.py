import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pdksdk import __main__ as cli
from pdksdk.spec import load
from pdksdk.rules import boundaries, passes
from pdksdk.fixture import identify


class SDKTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = patch.dict("os.environ", HOME=str(self.root))
        home.start()
        self.addCleanup(home.stop)
        cli.example.unpack(cli.PDKS / "mini", self.root / "source")
        self.source = self.root / "source/requests"
        self.pdk = self.root / "pdks/demo"
        self.req = self.pdk / "requests"
        for key, value in [("ROOT", self.root), ("PDKS", self.root / "pdks")]:
            stub = patch.object(cli, key, value)
            stub.start()
            self.addCleanup(stub.stop)
        shutil.copytree(self.source, cli.PDKS / "mini/requests")
        self.call("init", "demo")

    def call(self, *args):
        with patch("sys.argv", ["pdksdk", *map(str, args)]):
            cli.main()

    def test_replay(self):
        for f in sorted(self.source.glob("*.json"))[1:]:
            self.call("add", "demo", f)
            self.call("build", "demo")
        self.assertEqual(load(self.req), load(self.source))
        self.assertEqual(len(list((cli.state(self.pdk) / "builds").iterdir())), 7)

    def test_unknown_layer_and_duplicate(self):
        for rule in [{"BAD": ["width", "XX", 1]}, {"OD.W": ["width", "OD", 1]}]:
            f = self.root / "50-bad.json"
            f.write_text(json.dumps(dict(goal="test", source="test", rules=rule)))
            with self.assertRaises(ValueError):
                self.call("add", "demo", f)
            self.assertFalse((self.req / f.name).exists())

    def test_marker_overlap(self):
        spec = load(self.source)
        box = (0, 0, 1, 1)
        with self.assertRaisesRegex(ValueError, "conflicting markers"):
            identify(box, dict(LVT=[box], HVT=[box]), spec["mos"])

    def test_rules(self):
        spec = load(self.source)
        self.assertEqual(len(boundaries(spec)), 14)
        for side in range(4):
            metal = [-0.1, -0.1, 1.1, 1.1]
            metal[side] += 0.03 if side < 2 else -0.03
            self.assertFalse(
                passes(spec["rules"]["M1.ENC.CT"], dict(M1=[metal], CT=[(0, 0, 1, 1)]))
            )

    def test_failed_run_preserves_verified(self):
        latest = cli.state(self.pdk) / "verified/LATEST"
        latest.parent.mkdir(parents=True)
        latest.write_text("old")
        with patch.object(
            cli.subprocess, "check_output", side_effect=FileNotFoundError("missing")
        ):
            with self.assertRaises(FileNotFoundError):
                self.call("test", "demo")
        self.assertEqual(latest.read_text(), "old")
        report = next((cli.state(self.pdk) / "runs").glob("*/report.json"))
        self.assertEqual(json.loads(report.read_text())["status"], "FAIL")

    def capture(self, *args):
        from contextlib import redirect_stdout
        from io import StringIO

        with redirect_stdout(StringIO()) as buf:
            try:
                self.call(*args)
            except SystemExit as exc:
                return exc.code, buf.getvalue()
        return 0, buf.getvalue()

    def test_help(self):
        for path in [[], ["query"], ["query", "model"]]:
            code, text = self.capture("help", *path)
            self.assertEqual(code, 0)
            self.assertEqual(text, self.capture(*path, "-h")[1])
        self.assertIn("--corner", self.capture("query", "model")[1])

    def test_ensure(self):
        args = ("query", "pcell", "demo", "MOM", "--exact", "--json")
        code, text = self.capture(*args)
        self.assertEqual((code, json.loads(text)["matches"]), (1, []))
        self.assertEqual(len(list(self.req.iterdir())), 1)
        self.call("ensure", "demo", "mom")
        files = {p: p.read_bytes() for p in self.req.iterdir()}
        self.call("ensure", "demo", "MOM")
        self.assertEqual(files, {p: p.read_bytes() for p in self.req.iterdir()})
        self.assertEqual(
            json.loads(self.capture(*args)[1])["matches"][0]["name"], "mom"
        )
        for kind in ("pcell", "lvs", "model"):
            self.assertEqual(self.capture("query", kind, "demo", "mom电容")[0], 0)

    def test_query(self):
        code, text = self.capture(
            "query", "model", "mini", "pch_lvt", "--corner", "FF", "--json"
        )
        row = json.loads(text)["matches"][0]
        self.assertEqual(code, 0)
        self.assertEqual(list(row["corners"]), ["ff"])
        self.assertAlmostEqual(row["corners"]["ff"]["vth0_V"], -0.36773)
        code, text = self.capture(
            "query", "drc", "mini", "M1.ENC.CT", "--exact", "--json"
        )
        self.assertEqual(json.loads(text)["matches"][0]["min_um"], 0.08)
        base = cli.state(self.pdk) / "verified"
        path = base / "old/generated"
        path.mkdir(parents=True)
        (path / "manifest.json").write_text(json.dumps(load(self.req)))
        (base / "LATEST").write_text("old")
        self.call("ensure", "demo", "mom")
        self.assertEqual(
            self.capture("query", "pcell", "demo", "mom", "--verified")[0], 1
        )

    def test_mom_short(self):
        from pdksdk.mom import extract

        layout = {
            "M2": [
                (0, 0, 2.8, 0.4),
                (0, 3.2, 2.8, 3.6),
                (0, 0.4, 0.4, 2.8),
                (0.8, 0.8, 1.2, 3.2),
                (1.6, 0.4, 2, 2.8),
                (2.4, 0.8, 2.8, 3.2),
            ],
            "MOM": [(0, 0, 2.8, 3.6)],
        }
        spec = load(self.source)
        self.assertEqual(extract(layout, spec), ("mom", 2.4, 4))
        layout["M2"][2] = (0, 0.4, 0.4, 3.2)
        with self.assertRaisesRegex(ValueError, "connectivity"):
            extract(layout, spec)

    def test_mom_parameters(self):
        from pdksdk.mom import dimensions

        dimensions(2, 5)
        for length, count in [(0.4, 2), (-1, 4), (4, 1), (4, 2.5)]:
            with self.assertRaises(ValueError):
                dimensions(length, count)
        code, text = self.capture("query", "pcell", "mini", "mom", "--exact", "--json")
        self.assertEqual(code, 0)
        row = json.loads(text)["matches"][0]
        self.assertEqual(row["params_um"], ["l"])
        self.assertEqual(row["params_int"], ["m"])

    def test_doc_inventory_and_no_partial_output(self):
        template = cli.PDKS / "mini/manual"
        shutil.copytree(self.source.parent / "manual", template)
        self.call("init", "other")
        self.call("ensure", "other", "mom")
        pdk = cli.PDKS / "other"
        dest = pdk / "PDK.md"
        self.call("doc", "other", "--check")
        self.assertFalse(dest.exists())
        self.call("doc", "other")
        before = dest.read_text()
        self.assertIn("manual/pcell/mom.svg", before)
        self.assertIn("manual/drc/M2.W.svg", before)
        self.assertIn("pdksdk test other", before)
        self.assertNotIn("rpoly", before)
        (pdk / "manual/pcell/mom.svg").unlink()
        (pdk / "manual/pcell/nch.md").write_text("TODO")
        (pdk / "manual/drc/OD.W.svg").write_text("<svg")
        code, out = self.capture("doc", "other", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads(out)["errors"]), 3)
        self.assertEqual(dest.read_text(), before)

    def test_doc_drc_binding(self):
        template = cli.PDKS / "mini"
        shutil.copytree(self.source.parent / "manual", template / "manual")
        self.call("doc", "mini")
        before = (template / "PDK.md").read_text()
        self.assertEqual(before.count("](manual/pcell/"), 8)
        self.assertEqual(before.count("](manual/drc/"), 14)
        self.call("doc", "mini")
        self.assertEqual(before, (template / "PDK.md").read_text())
        request = template / "requests/20-enclosure.json"
        request.write_text(request.read_text().replace("0.08", "0.09"))
        code, out = self.capture("doc", "mini", "--check", "--json")
        self.assertEqual(code, 1)
        self.assertIn("M1.ENC.CT.svg", out)

    def test_technology(self):
        from pdksdk.build import generate
        from pdksdk.technology import resolve

        spec = load(self.source)
        tech = spec["technology"]
        output = self.root / "generated"
        generate(spec, "other", output)
        rows = (output / "layermap").read_text().splitlines()
        tf = (output / "tech.tf").read_text()
        drf = (output / "display.drf").read_text()
        self.assertEqual(len(rows), len(spec["layers"]))
        for layer, (g, d) in tech["display"].items():
            self.assertIn(f"{layer} drawing {g} {d}", rows)
            self.assertIn(
                f"({layer} drawing opdk_5_other_dark_{len(layer)}_{layer}_drawing ", tf
            )
            self.assertIn(
                f"(display opdk_5_other_dark_{len(layer)}_{layer}_drawing ", drf
            )
        self.assertIn("VIA12 M1 M2", tf)
        self.assertIn("mfgGridResolution", tf)
        tech["display"]["V1"][:2] = tech["display"]["M1"][:2]
        with self.assertRaisesRegex(ValueError, "GDS pair"):
            resolve(spec)
        spec = load(self.source)
        spec["technology"]["grid_um"] = 0.003
        with self.assertRaisesRegex(ValueError, "off-grid"):
            resolve(spec)
        spec = load(self.source)
        spec["technology"]["display"].pop("CT")
        with self.assertRaisesRegex(ValueError, "cover all"):
            resolve(spec)

    def test_gds_mutations(self):
        from collections import Counter
        from pdksdk.stream import compare_gds

        try:
            import klayout.db as db
        except ImportError:
            self.skipTest("KLayout Python module unavailable")
        spec = load(self.source)
        expected = {k: Counter() for k in spec["layers"]}
        expected["V1"][(0, 0, 200, 200)] = 1
        gds = self.root / "fixture.gds"
        for layer, dx, error in [
            (11, 0, None),
            (11, 5, "geometry mismatch"),
            (11, 1, "geometry mismatch"),
            (511, 0, "unmapped"),
        ]:
            layout = db.Layout()
            layout.dbu = 0.001
            cell = layout.create_cell("stream_check")
            cell.shapes(layout.layer(layer, 0)).insert(db.Box(dx, 0, 200 + dx, 200))
            layout.write(str(gds))
            if error:
                with self.assertRaisesRegex(ValueError, error):
                    compare_gds(gds, spec, expected)
            else:
                self.assertEqual(compare_gds(gds, spec, expected)["V1"], 1)

    def test_layer_extension(self):
        for src in sorted(self.source.glob("*.json"))[1:]:
            self.call("add", "demo", src)
        new = self.root / "90-marker.json"
        new.write_text(
            json.dumps(
                dict(
                    goal="marker",
                    source="test",
                    layers=["MARK"],
                    technology=dict(display={"MARK": [30, 1, "#55aacc", "outline"]}),
                )
            )
        )
        self.call("add", "demo", new)
        code, text = self.capture("query", "layer", "demo", "MARK", "--exact", "--json")
        self.assertEqual(code, 0)
        item = json.loads(text)["matches"][0]
        self.assertEqual((item["number"], item["gds"], item["datatype"]), (12, 30, 1))
        code, text = self.capture("query", "tech", "demo", "--json")
        self.assertEqual(len(json.loads(text)["matches"]), 4)

    def test_schematic_inventory(self):
        from pdksdk.schematic import devices, geometry

        self.assertEqual(len(list(devices(load(self.source)))), 8)
        self.assertEqual(geometry("p")[0]["S"], (0, 4))
        self.assertEqual(geometry("n")[0]["D"], (0, 4))
        code, text = self.capture("query", "symbol", "mini", "mom", "--json")
        self.assertEqual(code, 0)
        entry = json.loads(text)["matches"][0]
        self.assertEqual(entry["cdf"], {"l": "4", "m": "4"})
        self.assertEqual(entry["views"], ["symbol", "spectre", "auCdl", "auLvs"])

    def test_schematic_netlist_mutations(self):
        from pdksdk.netlist import verify_deck

        rows = {"Mn": ("nch", ["out", "in", "vss", "vss"], dict(w="1u", l="0.2u"))}
        good = "MMn out in vss vss nch W=1u L=0.2u"
        verify_deck(good, rows, True)
        for bad in [
            good.replace("vss vss", "vss vdd"),
            good.replace(" W=1u", ""),
            good.replace("nch", "nch_hvt"),
        ]:
            with self.assertRaises(ValueError):
                verify_deck(bad, rows, True)
        cap = {"DUT": ("mom", ["a", "b"], dict(l="4", m="5"))}
        verify_deck("DUT (a b) mom l_um=4 nfinger=5", cap, False)
        with self.assertRaises(ValueError):
            verify_deck("DUT (a b) mom l_um=4 m=5", cap, False)
