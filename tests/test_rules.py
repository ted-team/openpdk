import unittest
from pathlib import Path
from unittest.mock import patch

from pdksdk import rules
from pdksdk.spec import load
from pdksdk.technology import resolve


class GridAndSpacingTests(unittest.TestCase):
    def setUp(self):
        self.spec = load(Path(__file__).resolve().parents[1] / "pdks/mini/requests")
        self.layout = {layer: [] for layer in self.spec["layers"]}

    def test_m2_spacing_both_axes(self):
        self.assertEqual(resolve(self.spec)[0]["M2"]["spacing"], 0.2)
        for distance in (0.1, 0.195, 0.2, 0.205):
            for dx, dy in ((1 + distance, 0), (0, 1 + distance)):
                self.layout["M2"] = [(0, 0, 1, 1), (dx, dy, dx + 1, dy + 1)]
                if distance < 0.2:
                    with self.assertRaisesRegex(ValueError, "M2.S"):
                        rules.drc(self.spec, self.layout)
                else:
                    rules.drc(self.spec, self.layout)

    def test_connected_fingers_and_disconnected_tip(self):
        self.layout["M2"] = [
            (0, 0.4, 0.4, 4.4),
            (0.8, 0.8, 1.2, 4.8),
            (0, 0, 1.2, 0.4),
            (0, 4.8, 1.2, 5.2),
        ]
        rules.drc(self.spec, self.layout)
        self.layout["M2"][0] = (0, 0.405, 0.4, 4.4)
        with self.assertRaisesRegex(ValueError, "M2.S"):
            rules.drc(self.spec, self.layout)

    def test_connectivity_and_via_spacing(self):
        self.layout["M1"] = [(0, 0, 1, 1), (1.1, 0, 2, 1), (0, 1, 2, 2)]
        rules.drc(self.spec, self.layout)
        self.layout["M1"] = [(0, 0, 1, 1), (1, 1, 2, 2)]
        with self.assertRaisesRegex(ValueError, "M1.S"):
            rules.drc(self.spec, self.layout)
        self.layout["M1"] = self.layout["M2"] = [(0, 0, 2, 2)]
        self.layout["V1"] = [(0.1, 0.1, 0.3, 0.3), (0.3, 0.1, 0.5, 0.3)]
        with self.assertRaisesRegex(ValueError, "V1.S"):
            rules.drc(self.spec, self.layout)

    def test_grid_and_legacy(self):
        self.layout["M1"] = [(-0.005, 0, 1, 1)]
        rules.drc(self.spec, self.layout)
        self.layout["M1"] = [(-0.001, 0, 1, 1)]
        with self.assertRaisesRegex(ValueError, "off-grid M1"):
            rules.drc(self.spec, self.layout)
        self.spec["technology"] = {}
        rules.drc(self.spec, self.layout)
        rules.boundaries(self.spec)

    def test_grid_boundary_probes(self):
        with patch.object(rules, "passes", wraps=rules.passes) as probe:
            rules.boundaries(self.spec)
        for call in probe.call_args_list:
            for rects in call.args[1].values():
                for rect in rects:
                    for v in rect:
                        self.assertAlmostEqual(v / 0.005, round(v / 0.005))
