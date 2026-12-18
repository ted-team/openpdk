import shutil
from pathlib import Path
import tempfile
from pdksdk import spectre
import unittest

from pdksdk.connectivity import compare, extract, pex, selftest


class ConnectivityTests(unittest.TestCase):
    def setUp(self):
        self.layout = {"M1": [(0, y, 5, y + 1) for y in (0, 2, 4, 6)]}
        self.ports = {
            "drain": ("M1", 0, 0.5),
            "source": ("M1", 0, 4.5),
            "bulk": ("M1", 0, 6.5),
        }
        self.devices = {
            name: dict(
                model="nch",
                params={"w": 1, "l": 0.2},
                pins={p: ("M1", x, 2 * i + 0.5) for i, p in enumerate("DGSB")},
            )
            for name, x in [("Mx", 1), ("My", 4)]
        }
        self.ref = {
            name: dict(row, pins=dict(D="drain", G="bias", S="source", B="bulk"))
            for name, row in self.devices.items()
        }

    def test_equivalent_geometry(self):
        self.layout["M1"][1:2] = [(0, 2, 2, 3), (2, 2, 3, 3), (2.5, 2, 5, 3)]
        for dx in (0, -22.5):

            def shift(point):
                return point[0], point[1] + dx, point[2]

            ports = {k: shift(p) for k, p in self.ports.items()}
            devices = {
                k: dict(d, pins={p: shift(t) for p, t in d["pins"].items()})
                for k, d in self.devices.items()
            }
            layout = {
                "M1": [(a + dx, b, c + dx, d) for a, b, c, d in self.layout["M1"]]
            }
            self.assertTrue(compare(extract(layout, devices, ports), self.ref))
            self.assertAlmostEqual(pex(layout, devices, ports)["cg_ff"], 10)

    def test_ports(self):
        extracted = extract(self.layout, self.devices, self.ports)
        self.assertTrue(compare(dict(extracted), self.ref, ports=self.ports))
        with self.assertRaisesRegex(ValueError, "missing external ports"):
            compare(dict(extracted), self.ref)
        with self.assertRaisesRegex(ValueError, "extra port"):
            compare(extracted, self.ref, ports={*self.ports, "unused"})
        with self.assertRaisesRegex(ValueError, "open terminal"):
            extract(self.layout, self.devices, dict(self.ports, probe=("M1", 8, 8)))

    def test_lvs_mutations(self):
        for field, value in [("model", "nch_hvt"), ("params", {"w": 2, "l": 0.2})]:
            broken = dict(self.devices, Mx=dict(self.devices["Mx"], **{field: value}))
            with self.assertRaisesRegex(ValueError, field):
                compare(extract(self.layout, broken, self.ports), self.ref)
        for fault, boxes in [
            ("open", [(0, 2, 2, 3), (3, 2, 5, 3)]),
            ("short", [(0, 0.5, 5, 3)]),
        ]:
            layout = {"M1": self.layout["M1"][:1] + boxes + self.layout["M1"][2:]}
            with self.assertRaisesRegex(ValueError, fault + "|port"):
                compare(extract(layout, self.devices, self.ports), self.ref)
        self.devices["My"]["pins"]["B"] = self.ports["source"]
        with self.assertRaisesRegex(ValueError, "My.B"):
            compare(extract(self.layout, self.devices, self.ports), self.ref)

    def test_crossing_and_via(self):
        layout = {"M1": [(0, 0, 5, 1)], "M2": [(0, 0, 1, 5)]}
        ports = dict(a=("M1", 2, 0.5), b=("M2", 0.5, 3))
        self.assertAlmostEqual(pex(layout, {}, ports)["cc_ff"], 0.1)
        layout["V1"] = [(0.1, 0.1, 0.3, 0.3)]
        with self.assertRaisesRegex(ValueError, "short"):
            extract(layout, {}, ports)
        layout["V1"] = [(0.9, 0.9, 1.1, 1.1)]
        with self.assertRaisesRegex(ValueError, "open V1"):
            extract(layout, {}, ports)

    def test_parallel_and_coupling(self):
        self.assertAlmostEqual(selftest()["cc_ff"], 0.35)

    def test_via_chain(self):
        layout = dict(
            M1=[(0, 0, 3, 1), (7, 0, 10, 1)],
            M2=[(2, 0, 8, 1)],
            V1=[(2.4, 0.4, 2.6, 0.6), (7.4, 0.4, 7.6, 0.6)],
        )
        devices = {"X": dict(model="probe", params={}, pins={"A": ("M1", 10, 0.5)})}
        rc = pex(layout, devices, {"input": ("M1", 0, 0.5)})
        self.assertAlmostEqual(rc["r_ohm"], 17)
        self.assertAlmostEqual(rc["cg_ff"], 4.8)
        self.assertAlmostEqual(rc["cc_ff"], 0)
        if shutil.which("spectre"):
            output = rc["devices"]["X"]["pins"]["A"]
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                (path / "chain.sp").write_text(
                    f"* RC chain\n{rc['spice']}\nI1 0 input 1m\nRload {output} 0 1000\n"
                )
                deck = spectre.header("chain.sp") + "save input\nbias dc\n"
                result = spectre.run(path / "rc", deck, {"bias.dc": ["input"]})
                self.assertAlmostEqual(result["bias.dc"][0][0], 1.017, places=5)
