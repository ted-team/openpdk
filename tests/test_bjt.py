"""Unit tests for synthetic NDA-free BJT (vertical PNP & DNW vertical NPN) full-chain support."""
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest

from sdk import (
    __main__ as cli,
    bjt,
    build,
    calibre,
    consistency,
    epdk,
    example,
    gate,
    geom,
    manual,
    netlist,
    qa,
    query,
    rules,
    schematic,
    ted_pdk,
)
from sdk.spec import load


def _group_by_layer(boxes):
    out = {}
    for lay, x1, y1, x2, y2 in boxes:
        out.setdefault(lay, []).append((x1, y1, x2, y2))
    return out


class BjtFullChainTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.mock40 = cli.PDKS / "mock40"
        self.mini = cli.PDKS / "mini"
        self.spec = load(self.mock40 / "requests")
        self.mini_spec = load(self.mini / "requests")

    def test_mock40_spec_loading_and_module_order(self):
        self.assertEqual(len(self.spec["layers"]), 20)
        self.assertEqual(self.spec["layers"][-3:], ["DNW", "PNP", "NPN"])
        self.assertEqual(len(self.spec["rules"]), 50)
        self.assertEqual(list(self.spec["bjt"]), ["pnp", "npn"])
        # 100-bjt.json must sort after 90-montecarlo.json
        hist_keys = list(self.spec["history"])
        self.assertEqual(hist_keys[-2:], ["90-montecarlo.json", "100-bjt.json"])
        # Non-BJT nodes remain backward compatible with zero BJT devices
        self.assertEqual(self.mini_spec["bjt"], {})
        self.assertNotIn("DNW", self.mini_spec["layers"])

    def test_bjt_validation_rejects_invalid_definitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "pdk"
            example.unpack(self.mock40, base)
            bjt_req = base / "requests/100-bjt.json"
            orig = json.loads(bjt_req.read_text(encoding="utf-8"))

            def try_bad(mutator, regex):
                d = copy.deepcopy(orig)
                mutator(d)
                bjt_req.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, regex):
                    load(base / "requests")

            # 1. Invalid polarity
            try_bad(lambda d: d["bjt"]["pnp"].update(polarity="lat"), "unsupported BJT polarity")
            # 2. NPN missing DNW well declaration
            try_bad(lambda d: d["bjt"]["npn"].pop("well"), "requires well='DNW'")
            # 3. Colliding marker layer
            try_bad(lambda d: d["bjt"]["npn"].update(marker="PNP"), "bad BJT marker")
            # 4. Invalid emitter min_w > default_w
            try_bad(lambda d: d["bjt"]["pnp"].update(min_w=5.0), "invalid BJT emitter dimensions")
            # 5. Non-positive Gummel-Poon parameter
            try_bad(lambda d: d["bjt"]["pnp"]["params"].update(bf=0.0), "must be > 0")
            # 6. Missing required Gummel-Poon parameter
            try_bad(lambda d: d["bjt"]["npn"]["params"].pop("vaf"), "invalid BJT Gummel-Poon")
            # 7. Invalid corner multiplier
            try_bad(
                lambda d: d["bjt"]["pnp"]["corners"]["ff"].update(bf_scale=-1.0),
                "invalid bjt.pnp.corners.ff",
            )

            # Restore valid definition and confirm clean load
            bjt_req.write_text(json.dumps(orig, indent=2) + "\n", encoding="utf-8")
            reloaded = load(base / "requests")
            self.assertEqual(reloaded, self.spec)

    def test_drc_boundaries_and_layout_cleanliness(self):
        # All 50 rules pass synthetic 3-point boundary probes
        rules.boundaries(self.spec)

        for name, d in self.spec["bjt"].items():
            for we, le in (
                (d["default_w"], d["default_l"]),
                (d["default_w"] * 2.0, d["default_l"]),
                (d["default_w"], d["default_l"] * 1.5),
                (d["min_w"], d["min_w"]),
            ):
                with self.subTest(device=name, we=we, le=le):
                    boxes, pins, meta = bjt.layout(self.spec, name, we, le)
                    shapes = _group_by_layer(boxes)
                    rules.drc(self.spec, shapes)
                    self.assertEqual(set(pins), {"C", "B", "E"})
                    self.assertEqual(len(pins["E"]), 1)
                    self.assertEqual(len(pins["B"]), 4)
                    self.assertEqual(len(pins["C"]), 4)
                    # Check exact well isolation invariant for NPN: DNW strictly inside NW outer edge
                    if name == "npn":
                        self.assertIn("DNW", shapes)
                        self.assertEqual(len(shapes["DNW"]), 1)
                        self.assertEqual(len(shapes["NW"]), 4)
                        dnw = shapes["DNW"][0]
                        nw_x0 = min(r[0] for r in shapes["NW"])
                        nw_x1 = max(r[2] for r in shapes["NW"])
                        self.assertGreater(dnw[0], nw_x0)
                        self.assertLess(dnw[2], nw_x1)
                    else:
                        self.assertNotIn("DNW", shapes)
                        self.assertEqual(len(shapes["NW"]), 1)

                    # Positive extraction check (with coordinate translation)
                    shifted = {
                        lay: [(x1 + 12.5, y1 - 7.25, x2 + 12.5, y2 - 7.25) for x1, y1, x2, y2 in rs]
                        for lay, rs in shapes.items()
                    }
                    dev, mw, ml = bjt.extract(shifted, self.spec, name)
                    self.assertEqual(dev, name)
                    self.assertAlmostEqual(mw, we, places=6)
                    self.assertAlmostEqual(ml, le, places=6)

                    # Negative extraction control 1: deleted marker
                    no_mk = {k: list(v) for k, v in shapes.items() if k != d["marker"]}
                    with self.assertRaisesRegex(ValueError, "marker"):
                        bjt.extract(no_mk, self.spec, name)

                    # Negative extraction control 2: tampered emitter OD width
                    tampered = {k: list(v) for k, v in shapes.items()}
                    tampered["OD"][0] = (0.0, 0.0, we + 0.1, le)
                    with self.assertRaisesRegex(ValueError, "geometry mismatch"):
                        bjt.extract(tampered, self.spec, name)

    def test_gummel_poon_dc_physics_corners_and_bandgap_dvbe(self):
        for name, d in self.spec["bjt"].items():
            pts = {
                c: bjt.dc_point(d, c, self.spec["corners"][c])
                for c in ("tt", "ff", "ss", "sf", "fs")
            }
            for c, pt in pts.items():
                self.assertGreater(pt["ic_A"], 0.0)
                self.assertGreater(pt["ib_A"], 0.0)
                self.assertGreater(pt["beta"], 1.0)

            # FF > TT > SS ordering for both Ic and beta
            self.assertGreater(pts["ff"]["ic_A"], pts["tt"]["ic_A"])
            self.assertGreater(pts["tt"]["ic_A"], pts["ss"]["ic_A"])
            self.assertGreater(pts["ff"]["beta"], pts["tt"]["beta"])
            self.assertGreater(pts["tt"]["beta"], pts["ss"]["beta"])

            # Skewed corners: SF = slow N / fast P, FS = fast N / slow P
            if d["polarity"] == "pnp":
                self.assertAlmostEqual(pts["sf"]["ic_A"], pts["ff"]["ic_A"], delta=pts["ff"]["ic_A"] * 0.01)
                self.assertAlmostEqual(pts["fs"]["ic_A"], pts["ss"]["ic_A"], delta=pts["ss"]["ic_A"] * 0.01)
            else:
                self.assertAlmostEqual(pts["sf"]["ic_A"], pts["ss"]["ic_A"], delta=pts["ss"]["ic_A"] * 0.01)
                self.assertAlmostEqual(pts["fs"]["ic_A"], pts["ff"]["ic_A"], delta=pts["ff"]["ic_A"] * 0.01)

            # Bandgap delta-Vbe sanity: 1x vs 8x area at fixed Vbe scales Ic linearly by ~8x
            # (equivalently delta_Vbe = nf * Vt * ln(8) produces identical Ic)
            vt = 1.380649e-23 * 300.15 / 1.602176634e-19
            dvbe = d["params"]["nf"] * vt * math.log(8.0)
            pt1 = bjt.dc_point(d, "tt", self.spec["corners"]["tt"], vbe_abs=0.65, vce_abs=0.80, area=1.0)
            pt8 = bjt.dc_point(
                d, "tt", self.spec["corners"]["tt"], vbe_abs=0.65 - dvbe, vce_abs=0.80, area=8.0
            )
            self.assertAlmostEqual(pt1["ic_A"], pt8["ic_A"], delta=pt1["ic_A"] * 0.02)

            # SPICE card formatting check
            card = bjt.spice_card(f"{name}_core", d, "tt", self.spec["corners"]["tt"])
            self.assertTrue(card.startswith(f".model {name}_core {d['polarity']} level=1 tnom=27 "))
            self.assertIn("bf=", card)
            self.assertIn("vaf=", card)

    def test_calibre_argus_rce_netlist_and_consistency(self):
        # 1. Calibre SVRF for mock40 contains DNW isolation & BJT devices
        decks = calibre.render(self.spec, "mock40")
        drc_svrf = decks["Calibre/drc/mock40.drc"]
        lvs_svrf = decks["Calibre/lvs/mock40.lvs"]
        for rname in ("DNW.W", "DNW.S", "PNP.W", "NPN.W", "PNP.DISJOINT.NPN", "NPN.ENC.DNW"):
            self.assertIn(rname, drc_svrf)
        for token in (
            "psub = die NOT g_DNW",
            "pwell_iso = g_DNW NOT g_NW",
            "ptap_iso = ((sd AND g_PP) NOT g_NW) AND g_DNW",
            "SCONNECT ptap_iso pwell_iso",
            "SCONNECT g_NW g_DNW",
            "LVS REDUCE PARALLEL BIPOLAR YES",
            "seed_pnp = (psd AND g_PNP) NOT g_DNW",
            "DEVICE Q(pnp) seed_pnp psub(C) g_NW(B) psd(E)",
            "TRACE PROPERTY Q(pnp) A A 0.001",
            "seed_npn = (nsd AND pwell_iso) AND g_NPN",
            "DEVICE Q(npn) seed_npn g_DNW(C) pwell_iso(B) nsd(E)",
            "TRACE PROPERTY Q(npn) A A 0.001",
        ):
            self.assertIn(token, lvs_svrf)

        # 2. Backward compatibility: mini SVRF has zero DNW/BJT pollution
        mini_lvs = calibre.render(self.mini_spec, "mini")["Calibre/lvs/mini.lvs"]
        self.assertIn("psub = die NOT g_NW", mini_lvs)
        self.assertNotIn("pwell_iso", mini_lvs)
        self.assertNotIn("DEVICE Q(pnp)", mini_lvs)
        self.assertNotIn("DEVICE Q(npn)", mini_lvs)

        # 3. Consistency contract check on generated mock40 build stage
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            build.generate(self.spec, "mock40", stage)
            rows = consistency.inspect(self.spec, "mock40", stage)
            failed = [r for r in rows if r.get("status") != "pass"]
            self.assertEqual(failed, [], f"consistency failures: {failed}")
            # Verify gate axial case count = 4 * 10 = 40 (and 2 * 10 = 20 without axes)
            self.assertEqual(len(list(gate.cases(self.spec))), 20)
            cases = list(gate.cases(self.spec, axes=True))
            self.assertEqual(len(cases), 40)
            for dev in ("pnp", "npn"):
                dev_cases = [c for c in cases if c[1] == dev]
                self.assertEqual(len(dev_cases), 4)
                for _, _, _, params in dev_cases:
                    rects = gate.expected_rectangles(self.spec, dev, params)
                    pins = gate.expected_pins(self.spec, dev, params)
                    self.assertGreater(len(rects), 50)
                    self.assertEqual(set(pins), {"C", "B", "E"})

        # 4. Netlist deck verification for 3-terminal BJT Spectre and native Q CDL
        for dev in ("pnp", "npn"):
            rows_map = {
                "DUT": (
                    dev,
                    ["c", "b", "e"],
                    {"we": "2u", "le": "2u", "ea": "4", "ep": "8", "m": "1"},
                )
            }
            spec_deck = f"DUT (c b e) {dev} we=2u le=2u m=1\n"
            cdl_deck = f"QDUT c b e {dev} M=1 $EA=4\n"
            netlist.verify_deck(spec_deck, rows_map, cdl=False)
            netlist.verify_deck(cdl_deck, rows_map, cdl=True)
            # Wrong terminal count / order must be rejected
            with self.assertRaises(ValueError):
                netlist.verify_deck(f"QDUT c b {dev} M=1 $EA=4\n", rows_map, cdl=True)
            # Wrong EA value must be rejected
            with self.assertRaises(ValueError):
                netlist.verify_deck(f"QDUT c b e {dev} M=1 $EA=9\n", rows_map, cdl=True)

    def test_shipped_mock40_deliverables_docs_queries_and_reproduce(self):
        # 1. TED & ePDK offline audits
        self.assertEqual(ted_pdk.audit(self.mock40 / "ted", self.spec, "mock40"), [])
        self.assertEqual(epdk.audit(self.mock40 / "epdk", oa_dir=self.mock40 / "oa"), [])
        self.assertTrue((self.mock40 / "epdk/mock40/bipolars.Cat").is_file())
        self.assertIn("opdkBjtCB", (self.mock40 / "epdk/tcl/callbacks.tcl").read_text(encoding="utf-8"))
        self.assertIn("opdkBjtCB", (self.mock40 / "oa/skill/callbacks.il").read_text(encoding="utf-8"))

        # 2. QA manifest & shipped file validation
        qa.validate(self.mock40, self.spec, "mock40")
        mf = qa.manifest(self.spec, "mock40")
        for key in (
            "pcell/I_pnp_0",
            "pcell/I_npn_0",
            "cdf/pnp.we",
            "cdf/npn.ea",
            "cdf/callbacks",
            "symbol/pnp.symbol",
            "symbol/npn.auCdl",
            "model/pnp.tt.spectre",
            "model/npn.tt.spectre",
            "model/pnp.tt.sweep",
            "model/npn.tt.sweep",
            "drc/DNW.W.below",
            "drc/NPN.ENC.DNW.equal",
            "drc/PNP.DISJOINT.NPN.below",
            "stream/DNW",
            "stream/PNP",
            "stream/NPN",
            "lvs/test_pnp_2x2",
            "lvs/test_npn_2x2",
            "lvs/test_pnp_2x2.bad",
            "lvs/test_npn_2x2.bad",
            "design/test_pnp_2x2.tt",
            "design/test_npn_2x2.tt",
        ):
            self.assertIn(key, mf, f"missing QA case {key}")

        # 3. Manual audit & single-source PDK.md check
        errs, _ = manual.audit(self.mock40 / "manual", self.spec)
        self.assertEqual(errs, [])

        # 4. Read-only query catalog covers BJT across every domain
        for kind, term in (
            ("layer", "DNW"),
            ("drc", "NPN.ENC.DNW"),
            ("model", "pnp"),
            ("model", "npn"),
            ("symbol", "pnp"),
            ("pcell", "npn"),
            ("lvs", "npn"),
        ):
            rows = [n for n, _, _ in query.catalog(self.spec, kind)]
            self.assertIn(term, rows, f"missing {term} in query {kind}")

        # 5. Full offline reproduce byte-identical check
        with tempfile.TemporaryDirectory() as tmp:
            target = example.rebuild(self.mock40, Path(tmp))
            self.assertTrue((target / "PDK.md").is_file())


if __name__ == "__main__":
    unittest.main()
