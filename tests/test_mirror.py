from pathlib import Path
from unittest import TestCase
from sdk import geom, mirror, connectivity
from sdk.spec import load


class MirrorTests(TestCase):
    def setUp(self):
        self.spec = load(Path(__file__).resolve().parents[1] / "pdks/mini/requests")

    def test_oa_names(self):
        script = mirror.generate(self.spec, "demo")
        self.assertIn('"demo_design" "mirror12" "schematic"', script)
        self.assertIn('"demo" "nch" "symbol"', script)
        self.assertIn('"demo" "nch" "layout"', script)

    def test_wires(self):
        geo = mirror.geometry(self.spec)
        devices = {}
        reference = {}
        # Include PCell M1 S/D bars + route wires so connectivity sees the exact physical metal network
        wires = {k: list(v) for k, v in geo["routes"].items() if k in ("M1", "M2", "V1")}
        for name, x, w, nf, drain, gcx in (
            ("Mref", geo["x_ref"], 1.0, 1, "ref", geo["gct_ref_x"]),
            ("Mout", geo["x_out"], 2.0, 2, "out", geo["gct_out_x"]),
        ):
            boxes, pins, _ = geom.mos_layout(self.spec, "n", None, w, 0.2, nf)
            for layer, a, b, c, d in boxes:
                if layer == "M1":
                    wires["M1"].append((round(a + x, 9), b, round(c + x, 9), d))
            s_box = pins["S"][0]
            d_box = pins["D"][0]
            dev_pins = dict(
                S=("M1", round((s_box[1] + s_box[3]) / 2 + x, 9), (s_box[2] + s_box[4]) / 2),
                D=("M1", round((d_box[1] + d_box[3]) / 2 + x, 9), (d_box[2] + d_box[4]) / 2),
                G=("M1", gcx, geo["gate_y"]),
                B=("M1", geo["ports"]["vss"][1], geo["y_tap_c"]),
            )
            devices[name] = dict(model="nch", params=dict(w=w, l=0.2, nf=nf), pins=dev_pins)
            reference[name] = dict(
                devices[name], pins=dict(D=drain, S="vss", G="ref", B="vss")
            )
        self.assertTrue(
            connectivity.compare(
                connectivity.extract(wires, devices, geo["ports"]), reference
            )
        )
        self.assertEqual(
            mirror.faults(self.spec, wires, devices, reference),
            ["gate_open", "body_error", "short"],
        )
