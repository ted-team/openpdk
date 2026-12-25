"""Offline generator checks. The full gate executes Calibre on real exports."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sdk import calibre, calibre_check, geom, rules, spec, technology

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
            self.assertEqual((PDK / "oa" / rel).read_text(), text)
        self.assertFalse((PDK / "OpenPDK").exists())
        drc = files["Calibre/drc/mini.drc"]
        for key in self.spec["rules"]:
            self.assertIn("\n" + key + " {", drc)
        self.assertIn("SIZE g_CT BY 0.06", drc)
        self.assertIn("EXTERNAL g_V1 < 0.24", drc)
        self.assertIn("NOT RECTANGLE g_CT == 0.2 BY == 0.2", drc)
        self.assertIn("g_NP AND g_PP", drc)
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
            self.assertIn("CONNECT g_M3 g_M4 BY g_V3", text)
            self.assertIn("SCONNECT ntap g_NW", text)
            self.assertIn("SCONNECT ptap psub", text)
            self.assertIn("ATTACH g_PO_text terminal_po", text)
            self.assertIn("ATTACH g_NW_text g_NW", text)
            self.assertIn("ATTACH g_SUB_text psub", text)
            self.assertIn('LVS POWER NAME "vdd" "_vdd_"', text)
            self.assertIn('LVS GROUND NAME "vss" "_vss_"', text)
            self.assertIn("TEXT LAYER g_M1 g_M2 g_M3 g_M4 g_PO_text g_NW_text g_SUB_text", text)
            self.assertIn("PORT LAYER TEXT g_M1 g_M2 g_M3 g_M4 g_PO_text g_NW_text g_SUB_text", text)
            self.assertIn("LAYER MAP 2 TEXTTYPE 1", text)
            self.assertIn("LAYER MAP 2 TEXTTYPE 2", text)
            self.assertIn("LAYER MAP 5 TEXTTYPE 0", text)
            self.assertIn(f"LAYER MAP {calibre.bulk_text(self.spec)} TEXTTYPE 0", text)
            self.assertIn("LVS REDUCE PARALLEL MOS YES", text)
            self.assertNotIn("\nVIRTUAL CONNECT", text)
            self.assertIn("TRACE PROPERTY mom NFINGER", text)
            self.assertIn("TRACE PROPERTY mom NLAYER", text)
        pex = files["Calibre/rcx/mini.pex"]
        self.assertIn("RESISTANCE SHEET g_M1 [2.0 0]", pex)
        self.assertIn("CAPACITANCE INTRINSIC g_M2 [0.0003 0]", pex)
        self.assertIn("RESISTANCE CONNECTION VIANAME g_V1 [0.05760 0]", pex)

    def test_derived(self):
        self.spec["rules"]["M1.W"][-1] = 0.31
        self.spec["technology"]["display"]["M1"][:2] = [64, 3]
        self.spec["rules"]["V1.W"][-1] = 0.26
        files = calibre.render(self.spec, "trial", "my_top")
        drc = files["Calibre/drc/trial.drc"]
        self.assertIn("INTERNAL g_M1 < 0.31", drc)
        self.assertIn('LAYOUT PRIMARY "my_top"', drc)
        self.assertIn("LAYER MAP 64 DATATYPE 3", drc)
        self.assertIn("LAYER MAP 64 TEXTTYPE 3", files["Calibre/lvs/trial.lvs"])
        self.assertIn("g_V1 [0.06760 0]", files["Calibre/rcx/trial.pex"])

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
                "sdk",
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

    def test_audit002_mom_per_layer_no_cross_short(self):
        for p in sorted((ROOT / "pdks").glob("*/pdk.json")):
            s = spec.load(p.parent / "requests")
            lib = p.parent.name
            files = calibre.render(s, lib)
            for rel in (f"Calibre/lvs/{lib}.lvs", f"Calibre/rcx/{lib}.pex"):
                text = files[rel]
                self.assertNotIn("mom_term", text)
                self.assertNotIn("CONNECT mom_term", text)
                for mk in ("M1", "M2", "M3", "M4"):
                    self.assertIn(f"DEVICE mom seed_mom_{mk} g_{mk}(A) g_{mk}(B)", text)
                    self.assertIn(f"mom_bad_{mk} = NOT RECTANGLE mom_gap_{mk}", text)
                self.assertIn("LVS REDUCE mom PARALLEL [", text)
                self.assertIn("TOLERANCE NFINGER 0 L_UM 0.0001", text)
                self.assertIn("NLAYER = SUM(NLAYER)", text)

    def test_audit003_zero_extension_drc_and_rules(self):
        drc = calibre.render(self.spec, "mini", kind="drc")["Calibre/drc/mini.drc"]
        self.assertIn("COINCIDENT INSIDE EDGE g_PO g_OD", drc)
        self.assertIn("po_od_coinc NOT INTERACT po_not_od", drc)
        self.assertIn("po_od_coinc NOT INTERACT od_not_po", drc)

        po_ext = self.spec["rules"]["PO.EXT.OD"]
        od_ext = self.spec["rules"]["OD.EXT.PO"]
        # Nominal transistor passes both
        nom = dict(OD=[(0.0, 0.0, 1.2, 1.0)], PO=[(0.5, -0.22, 0.7, 1.22)])
        self.assertTrue(rules.passes(po_ext, nom))
        self.assertTrue(rules.passes(od_ext, nom))
        # Zero PO endcap (both sides & one side): PO.EXT.OD rejects, OD.EXT.PO clean
        for po_rect in [(0.5, 0.0, 0.7, 1.0), (0.5, 0.0, 0.7, 1.22)]:
            lay = dict(OD=[(0.0, 0.0, 1.2, 1.0)], PO=[po_rect])
            self.assertFalse(rules.passes(po_ext, lay))
            self.assertTrue(rules.passes(od_ext, lay))
        # Zero OD extension (one side & both sides): OD.EXT.PO rejects, PO.EXT.OD clean
        for od_rect in [(0.0, 0.0, 0.7, 1.0), (0.5, 0.0, 0.7, 1.0)]:
            lay = dict(OD=[od_rect], PO=[(0.5, -0.22, 0.7, 1.22)])
            self.assertFalse(rules.passes(od_ext, lay))
            self.assertTrue(rules.passes(po_ext, lay))
        # Identical OD and PO boxes: both zero-extension rules fail
        both_zero = dict(OD=[(0.0, 0.0, 1.0, 1.0)], PO=[(0.0, 0.0, 1.0, 1.0)])
        self.assertFalse(rules.passes(po_ext, both_zero))
        self.assertFalse(rules.passes(od_ext, both_zero))

    def test_audit004_foundry_integrity_drc_lvs_and_rules(self):
        files = calibre.render(self.spec, "mini")
        drc = files["Calibre/drc/mini.drc"]
        lvs = files["Calibre/lvs/mini.lvs"]
        self.assertIn("OR (ct_od AND g_PO)", drc)
        self.assertIn("OR (g_CT NOT (g_OD OR g_PO))", drc)
        self.assertIn("(g_NP AND g_PP) OR (g_LVT AND g_HVT)", drc)
        self.assertIn("OR (g_OD NOT (g_NP OR g_PP))", drc)
        # LVS mutual exclusion of LVT/HVT prevents double-extracting 2 parallel MOS
        self.assertIn("seed_nch_lvt = (((gate AND g_LVT) NOT g_HVT)", lvs)
        self.assertIn("seed_nch_hvt = (((gate AND g_HVT) NOT g_LVT)", lvs)
        self.assertIn("seed_pch_lvt = (((gate AND g_LVT) NOT g_HVT)", lvs)
        self.assertIn("seed_pch_hvt = (((gate AND g_HVT) NOT g_LVT)", lvs)

        # rules.py catches all 4 foundry integrity faults
        routes = self.spec["technology"]["routes"]
        # (a) CT on channel gate
        ct_gate = dict(
            OD=[(0.0, 0.0, 1.4, 1.0)],
            PO=[(0.5, -0.22, 0.9, 1.22)],
            CT=[(0.6, 0.4, 0.8, 0.6)],
            M1=[(0.5, 0.3, 0.9, 0.7)],
            NP=[(-0.25, -0.25, 1.65, 1.25)],
        )
        self.assertFalse(rules.passes(self.spec["rules"]["PO.S.CT"], ct_gate, routes=routes))
        # (b) Floating CT (no OD and no PO)
        float_ct = dict(CT=[(0.0, 0.0, 0.2, 0.2)], M1=[(-0.1, -0.1, 0.3, 0.3)])
        self.assertFalse(rules.passes(self.spec["rules"]["OD.ENC.CT"], float_ct, routes=routes))
        # Valid poly CT (no OD, enclosed by PO) still passes OD.ENC.CT
        po_ct = dict(PO=[(-0.1, -0.1, 0.3, 0.3)], CT=[(0.0, 0.0, 0.2, 0.2)])
        self.assertTrue(rules.passes(self.spec["rules"]["OD.ENC.CT"], po_ct, routes=routes))
        # (c) LVT AND HVT overlap
        lvt_hvt = dict(LVT=[(0.0, 0.0, 1.0, 1.0)], HVT=[(0.5, 0.0, 1.5, 1.0)])
        self.assertFalse(rules.passes(self.spec["rules"]["NP.DISJOINT.PP"], lvt_hvt, routes=routes))
        # (d) Unimplanted OD
        unimp_od = dict(OD=[(0.0, 0.0, 1.0, 1.0)])
        self.assertFalse(rules.passes(self.spec["rules"]["NP.ENC.OD"], unimp_od, routes=routes))
        # Properly PP-implanted OD passes NP.ENC.OD
        pp_od = dict(OD=[(0.0, 0.0, 1.0, 1.0)], PP=[(-0.2, -0.2, 1.2, 1.2)])
        self.assertTrue(rules.passes(self.spec["rules"]["NP.ENC.OD"], pp_od, routes=routes))

        # stream_check wraps M1_OD in NP when implants exist
        self.assertIn('list("NP" "drawing")', technology.top(self.spec, "mini"))

        # All 44 boundary probes agree with rules.py across all 7 PDKs for delta=-1, 0, +1
        for p in sorted((ROOT / "pdks").glob("*/pdk.json")):
            s = spec.load(p.parent / "requests")
            for delta in (-1, 0, 1):
                lay = {k: [] for k in s["layers"]}
                for k, x0, y0, x1, y1 in calibre_check.probes(s, delta):
                    lay[k].append((x0, y0, x1, y1))
                failed = {
                    k
                    for k, r in s["rules"].items()
                    if not rules.passes(r, lay, routes=s["technology"]["routes"])
                }
                expected = {
                    k
                    for k, r in s["rules"].items()
                    if calibre_check.expected_violation(r, delta)
                }
                self.assertEqual(failed, expected, f"{p.parent.name} delta={delta}")

    def test_audit017_rules_euclidean_and_merged_polygons(self):
        routes = self.spec["technology"]["routes"]
        # Diagonal M1 spacing (M1.S = 0.24): hypot(0.20, 0.20)=0.2828 >= 0.24 PASSES; hypot(0.15, 0.15)=0.2121 < 0.24 FAILS
        self.assertTrue(
            rules.passes(
                self.spec["rules"]["M1.S"],
                dict(M1=[(0.0, 0.0, 1.0, 1.0), (1.2, 1.2, 2.2, 2.2)]),
                routes=routes,
            )
        )
        self.assertFalse(
            rules.passes(
                self.spec["rules"]["M1.S"],
                dict(M1=[(0.0, 0.0, 1.0, 1.0), (1.15, 1.15, 2.15, 2.15)]),
                routes=routes,
            )
        )
        # Composite T-shaped gate poly and split abutting gate poly pass PO.EXT.OD and OD.S.PO
        for po_rects in (
            [(0.5, -0.22, 0.7, 1.15), (0.3, 1.15, 0.9, 1.45)],
            [(0.5, -0.22, 0.7, 1.0), (0.5, 1.0, 0.7, 1.22)],
        ):
            lay = dict(
                OD=[(0.0, 0.0, 1.2, 1.0)],
                NP=[(-0.25, -0.25, 1.45, 1.25)],
                PO=po_rects,
            )
            rules.drc(self.spec, lay)
        # Short T-shaped gate poly fails PO.EXT.OD
        short_t = dict(
            OD=[(0.0, 0.0, 1.2, 1.0)],
            NP=[(-0.25, -0.25, 1.45, 1.25)],
            PO=[(0.5, -0.22, 0.7, 1.12), (0.3, 1.12, 0.9, 1.20)],
        )
        self.assertFalse(rules.passes(self.spec["rules"]["PO.EXT.OD"], short_t, routes=routes))
        # T-bar closer than OD.S.PO (0.05 < 0.10) fails OD.S.PO
        close_t = dict(
            OD=[(0.0, 0.0, 1.2, 1.0)],
            NP=[(-0.25, -0.25, 1.45, 1.25)],
            PO=[(0.5, -0.22, 0.7, 1.22), (0.3, 1.05, 0.9, 1.35)],
        )
        self.assertFalse(rules.passes(self.spec["rules"]["OD.S.PO"], close_t, routes=routes))
        # Shared-diffusion overlapping OD + coincident duplicate CT pass OD.S.PO and CT.S
        shared = dict(
            OD=[(0.0, 0.0, 1.4, 0.5), (1.04, 0.0, 2.32, 0.5)],
            PO=[(0.5, -0.22, 0.9, 0.72)],
            CT=[(1.12, 0.15, 1.32, 0.35), (1.12, 0.15, 1.32, 0.35)],
            M1=[(1.06, 0.09, 1.38, 0.41)],
            NP=[(-0.25, -0.25, 2.57, 0.75)],
        )
        rules.drc(self.spec, shared)

    def test_audit019_xrc_cap_si_suffix_parsing(self):
        text = "\n".join(
            [
                "* comment c99 n1 n2 999f",
                "c1 n1 VSS 250a",
                "c2 n1 VSS 1.5f",
                "c3 n1 VSS 0.002p",
                "c4 n1 VSS 1e-6n",
                "c5 n1 VSS 2e-9u",
                "c6 n1 VSS 3e-12m",
                "c7 n1 VSS 4.5e-15",
                "C8 N1 VSS 500AF",
                "c_0 IN VSS 0.75PF",
            ]
        )
        net_caps = calibre_check.parse_caps_ff(text, r"c\d+")
        top_caps = calibre_check.parse_caps_ff(text, r"c_\d+")
        self.assertEqual(len(net_caps), 8)
        self.assertEqual(len(top_caps), 1)
        expected_net = [0.25, 1.5, 2.0, 1.0, 2.0, 3.0, 4.5, 0.5]
        for got, exp in zip(net_caps, expected_net):
            self.assertAlmostEqual(got, exp, places=9)
        self.assertAlmostEqual(top_caps[0], 750.0, places=9)
        # Fail-closed on unsupported suffix
        with self.assertRaises(ValueError):
            calibre_check.parse_caps_ff("c1 n1 VSS 1.2q\n", r"c\d+")

    def test_standalone_mos_port_attachment_in_oa_and_ted_decks(self):
        for p in sorted((ROOT / "pdks").glob("*/pdk.json")):
            lib = p.parent.name
            s = spec.load(p.parent / "requests")
            bt = calibre.bulk_text(s)
            for rel in (
                p.parent / f"oa/Calibre/lvs/{lib}.lvs",
                p.parent / f"oa/Calibre/rcx/{lib}.pex",
                p.parent / f"ted/calibre/{lib}.lvs",
                p.parent / f"ted/calibre/{lib}.pex",
            ):
                text = rel.read_text(encoding="utf-8")
                self.assertIn("LAYER MAP 2 TEXTTYPE 1", text, rel)
                self.assertIn("LAYER MAP 2 TEXTTYPE 2", text, rel)
                self.assertIn("LAYER MAP 5 TEXTTYPE 0", text, rel)
                self.assertIn(f"LAYER MAP {bt} TEXTTYPE 0", text, rel)
                self.assertIn("ATTACH g_PO_text terminal_po", text, rel)
                self.assertIn("ATTACH g_NW_text g_NW", text, rel)
                self.assertIn("ATTACH g_SUB_text psub", text, rel)
                self.assertIn('LVS POWER NAME "vdd" "_vdd_"', text, rel)
                self.assertIn('LVS GROUND NAME "vss" "_vss_"', text, rel)
                self.assertNotIn("\nVIRTUAL CONNECT", text, rel)
