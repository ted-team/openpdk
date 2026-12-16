from unittest import TestCase
from pdksdk import mirror, connectivity


class MirrorTests(TestCase):
    def test_oa_names(self):
        script = mirror.generate("demo")
        self.assertIn('"demo_design" "mirror12" "schematic"', script)
        self.assertIn('"demo" "nch" "symbol"', script)
        self.assertIn('"demo" "nch" "layout"', script)

    def test_wires(self):
        devices = {}
        reference = {}
        for name, x, w, drain in (("Mref", 0, 1, "ref"), ("Mout", 4, 2, "out")):
            pins = dict(
                D=("M1", x + 1.7, 0.5),
                S=("M1", x + 0.5, 0.5),
                G=("M1", x + 1.1, 3.1),
                B=("M1", x + 0.5, w + 0.15),
            )
            devices[name] = dict(model="nch", params=dict(w=w, l=0.2), pins=pins)
            reference[name] = dict(
                devices[name], pins=dict(D=drain, S="vss", G="ref", B="vss")
            )
        wires = {k: v for k, v in mirror.routes().items() if k in ("M1", "M2", "V1")}
        self.assertTrue(
            connectivity.compare(
                connectivity.extract(wires, devices, mirror.PORTS), reference
            )
        )
        self.assertEqual(
            mirror.faults(wires, devices, reference),
            ["gate_open", "body_error", "short"],
        )
