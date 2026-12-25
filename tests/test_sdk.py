import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from sdk import __main__ as cli
from sdk.spec import load
from sdk.rules import boundaries, passes
from sdk.fixture import identify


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
        with patch("sys.argv", ["sdk", *map(str, args)]):
            cli.main()

    def test_replay(self):
        for f in sorted(self.source.glob("*.json"))[1:]:
            self.call("add", "demo", f)
            self.call("build", "demo")
        self.assertEqual(load(self.req), load(self.source))
        self.assertEqual(len(list((cli.state(self.pdk) / "builds").iterdir())), 9)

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
        self.assertEqual(len(boundaries(spec)), 44)
        for side in range(4):
            metal = [-0.1, -0.1, 1.1, 1.1]
            metal[side] += 0.05 if side < 2 else -0.05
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
            self.assertEqual(self.capture("query", kind, "demo", "mom capacitor")[0], 0)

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
        self.assertEqual(json.loads(text)["matches"][0]["min_um"], 0.06)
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
        from sdk.mom import extract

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
        self.assertEqual(extract(layout, spec), ("mom", 2.4, 4, 1))
        layout["M2"][2] = (0, 0.4, 0.4, 3.2)
        with self.assertRaisesRegex(ValueError, "connectivity"):
            extract(layout, spec)

    def test_mom_parameters(self):
        from sdk.mom import dimensions

        dimensions(2, 5)
        for length, count in [(0.4, 2), (-1, 4), (4, 1), (4, 2.5)]:
            with self.assertRaises(ValueError):
                dimensions(length, count)
        code, text = self.capture("query", "pcell", "mini", "mom", "--exact", "--json")
        self.assertEqual(code, 0)
        row = json.loads(text)["matches"][0]
        self.assertEqual(row["params_um"], ["l"])
        self.assertEqual(row["params_int"], ["m", "botLayer", "topLayer"])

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
        self.assertIn("sdk test other", before)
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
        self.assertEqual(before.count("](manual/drc/"), 44)
        self.call("doc", "mini")
        self.assertEqual(before, (template / "PDK.md").read_text())
        request = template / "requests/20-enclosure.json"
        request.write_text(request.read_text().replace("0.06", "0.07"))
        code, out = self.capture("doc", "mini", "--check", "--json")
        self.assertEqual(code, 1)
        self.assertIn("M1.ENC.CT.svg", out)

    def test_technology(self):
        from sdk.build import generate
        from sdk.technology import pin_label_layers, resolve

        spec = load(self.source)
        tech = spec["technology"]
        output = self.root / "generated"
        generate(spec, "other", output)
        rows = (output / "layermap").read_text().splitlines()
        tf = (output / "tech.tf").read_text()
        drf = (output / "display.drf").read_text()
        self.assertEqual(len(rows), len(spec["layers"]) + 2 * len(pin_label_layers(spec)))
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
        from sdk.stream import compare_gds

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
        new = self.root / "95-marker.json"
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
        self.assertEqual((item["number"], item["gds"], item["datatype"]), (18, 30, 1))
        code, text = self.capture("query", "tech", "demo", "--json")
        self.assertEqual(len(json.loads(text)["matches"]), 8)

    def test_schematic_inventory(self):
        from sdk.schematic import devices, geometry

        self.assertEqual(len(list(devices(load(self.source)))), 8)
        self.assertEqual(geometry("p")[0]["S"], (0, 4))
        self.assertEqual(geometry("n")[0]["D"], (0, 4))
        code, text = self.capture("query", "symbol", "mini", "mom", "--json")
        self.assertEqual(code, 0)
        entry = json.loads(text)["matches"][0]
        self.assertEqual(
            entry["cdf"],
            {"l": "4", "m": "4", "botLayer": "2", "topLayer": "2", "nlayer": "1"},
        )
        self.assertEqual(entry["views"], ["symbol", "spectre", "auCdl", "auLvs"])

    def test_schematic_netlist_mutations(self):
        from sdk.netlist import verify_deck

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
        cap = {
            "DUT": (
                "mom",
                ["a", "b"],
                dict(l="4", m="5", botLayer="2", topLayer="2", nlayer="1"),
            )
        }
        verify_deck("DUT (a b) mom l_um=4 nfinger=5 nlayer=1", cap, False)
        with self.assertRaises(ValueError):
            verify_deck("DUT (a b) mom l_um=4 m=5 nlayer=1", cap, False)

    def _all_pdk_specs(self):
        repo_pdks = Path(__file__).resolve().parents[1] / "pdks"
        specs = []
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk_dir = repo_pdks / name
            if (pdk_dir / "pdk.json").is_file() or (pdk_dir / "requests").is_dir():
                specs.append((name, load(pdk_dir / "requests")))
        self.assertEqual(len(specs), 7)
        return specs

    def test_audit001_rpoly_no_double_m(self):
        import re
        from sdk import build, spectre

        specs = self._all_pdk_specs()
        self.assertTrue(specs)
        for name, spec in specs:
            out = self.root / f"audit001_{name}"
            build.generate(spec, name, out)
            for corner in spec["corners"]:
                scs = (out / f"{corner}.scs").read_text()
                m = re.search(r"subckt rpoly \(a b\).*?ends rpoly", scs, re.S)
                self.assertIsNotNone(m, f"{name}/{corner} missing subckt rpoly")
                block = m.group(0)
                self.assertIn("parameters w=1u l=4u\n", block)
                self.assertNotIn("/m", block)
                self.assertNotIn("m=1", block)

        if shutil.which("spectre"):
            mini_out = self.root / "audit001_mini"
            deck = (
                spectre.header("tt.scs")
                + """V1 (n1 0) vsource dc=1
R1 (n1 0) rpoly w=1u l=4u m=1
V2 (n2 0) vsource dc=1
R2 (n2 0) rpoly w=1u l=4u m=2
V3 (n3 0) vsource dc=1
R3 (n3 0) rpoly w=1u l=4u m=4
V4 (n4 0) vsource dc=1
X2 (n4 0) rpoly w=1u l=4u m=2
save V1:p V2:p V3:p V4:p
bias dc
"""
            )
            row = spectre.run(
                mini_out / "rpoly_m_check",
                deck,
                {"bias.dc": ["V1:p", "V2:p", "V3:p", "V4:p"]},
            )["bias.dc"][0]
            ohms = [-1.0 / i for i in row]
            for actual, expected in zip(ohms, (400.0, 200.0, 100.0, 200.0)):
                self.assertAlmostEqual(actual, expected, places=5)

    def test_audit006_rpoly_res_pad_grid_sweep(self):
        from sdk import build, geom, rules

        for name, spec in self._all_pdk_specs():
            m = geom.metrics(spec)
            g = m["grid"]
            n_lo = round(m["min_res_w"] / g)
            n_hi = round(m["res_w"] / g)
            self.assertLessEqual(n_lo, n_hi)
            for n in range(n_lo, n_hi + 1):
                w_um = round(n * g, 9)
                boxes, _, _ = geom.rpoly_layout(spec, "RES", w_um, m["res_w"])
                layout = {}
                for layer, x0, y0, x1, y1 in boxes:
                    layout.setdefault(layer, []).append((x0, y0, x1, y1))
                (res_box,) = layout["RES"]
                res_h = round(res_box[3] - res_box[1], 9)
                self.assertGreaterEqual(
                    res_h,
                    m["res_w"] - 1e-9,
                    f"{name} w={w_um}: RES height {res_h} < RES.W {m['res_w']}",
                )
                rules.drc(spec, layout)
            layers = {k: i for i, k in enumerate(spec["layers"], 1)}
            pcell = build._rpoly_pcell("rpoly", layers["RES"], spec, layers)
            self.assertIn("resPad=ceiling(max(0.0", pcell)

    def test_audit008_parse_um_and_callbacks(self):
        from sdk import build, geom, mom, schematic

        cases = [
            ("4u", 4.0),
            ("1000u", 1000.0),
            ("1m", 1000.0),
            ("2.5m", 2500.0),
            ("28n", 0.028),
            ("0.028u", 0.028),
            ("4", 4.0),
            ("0.028", 0.028),
            ("0.005", 0.005),
            ("4e-6", 4.0),
            ("1e-3", 1000.0),
            ("1E-3", 1000.0),
            ("1e2", 100.0),
            ("1e+06u", 1000000.0),
            (" 4u ", 4.0),
            ("0", 0.0),
            ("0u", 0.0),
            (4, 4.0),
            (4.0, 4.0),
            (0.028, 0.028),
            (4e-6, 4.0),
            (1e-3, 1000.0),
            (2.5e-3, 2500.0),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertAlmostEqual(geom.parse_um(raw), expected, places=9)
        for bad in ("bad", "", "   ", "4um", "4 u", "nan", "inf", True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    geom.parse_um(bad)

        spec = load(self.source)
        self.assertEqual(
            geom.mom_layout(spec, "MOM", "4u", 4)[0],
            geom.mom_layout(spec, "MOM", 4, 4)[0],
        )
        cb = schematic.callbacks(spec)
        self.assertIn("opdkSnapGrid(opdkParseUm(cdfgData->l->value))", cb)
        self.assertNotIn("< 1e-3", cb)
        layers = {k: i for i, k in enumerate(spec["layers"], 1)}
        for code in (
            build._mos_pcell("nch", "n", None, spec, layers),
            build._rpoly_pcell("rpoly", layers["RES"], spec, layers),
            mom.pcell("mini", "mom", spec, layers),
        ):
            self.assertNotIn("< 1e-3", code)

    def test_audit014_round_half_away_from_zero(self):
        from decimal import Decimal, ROUND_HALF_UP
        from sdk import geom, rules

        for g in (0.005, 0.001):
            dg = Decimal(str(g))
            for k in range(-20, 21):
                half = Decimal(k) + (Decimal("0.5") if k >= 0 else Decimal("-0.5"))
                val = float(half * dg)
                expected = float(
                    half.quantize(Decimal("1"), rounding=ROUND_HALF_UP) * dg
                )
                self.assertAlmostEqual(geom.snap(val, g), expected, places=9)

        for name, spec in self._all_pdk_specs():
            m = geom.metrics(spec)
            g = m["grid"]
            dg = Decimal(str(g))
            for step in range(50):
                wf_dec = Decimal(str(m["min_wf"])) + Decimal(step) * dg
                wf = float(wf_dec)
                boxes, _, info = geom.mos_layout(spec, "n", None, wf, m["po_w"], 1)
                span_dec = Decimal(str(m["ct_w"])) + Decimal(info["nct"] - 1) * Decimal(
                    str(m["ct_pitch"])
                )
                q = (wf_dec - span_dec) / Decimal("2") / dg
                expected_y0 = float(
                    q.quantize(Decimal("1"), rounding=ROUND_HALF_UP) * dg
                )
                if expected_y0 < m["od_enc_ct"] - 1e-9:
                    expected_y0 = m["od_enc_ct"]
                ct_ys = sorted(b[2] for b in boxes if b[0] == "CT")
                self.assertAlmostEqual(
                    ct_ys[0],
                    expected_y0,
                    places=9,
                    msg=f"{name} step={step} wf={wf}",
                )
                layout = {}
                for layer, x0, y0, x1, y1 in boxes:
                    layout.setdefault(layer, []).append((x0, y0, x1, y1))
                rules.drc(spec, layout)
