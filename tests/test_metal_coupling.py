"""Run with OPENPDK_XRC=1 to exercise the shipped decks with Calibre."""
import os
from pathlib import Path
import re
import tempfile
import unittest

from sdk import calibre, calibre_check, geom, spec


PDKS = Path(__file__).resolve().parents[1] / "pdks"


def probe_layout(data, path):
    import klayout.db as db

    tech = data["technology"]
    layout = db.Layout()
    layout.dbu = 1 / tech["dbu"]
    cell = layout.create_cell("TOP")

    def shapes(layer):
        return cell.shapes(layout.layer(*tech["display"][layer][:2]))

    for x, prefix, top in [(0, "BARE", 2), (20, "MOM", 2), (40, "STACK", 4)]:
        boxes, pins, _ = geom.mom_layout(data, "MOM", 4, 4, 2, top)
        for layer, a, b, c, d in boxes:
            if prefix != "BARE" or layer != "MOM":
                shapes(layer).insert(db.DBox(x + a, b, x + c, d))
        for pin, [(layer, a, b, c, d)] in pins.items():
            shapes(layer).insert(db.DText(prefix + pin, x + (a + c) / 2, (b + d) / 2))

    for x, prefix, gap in [(60, "NEAR", 0.4), (80, "FAR", 0.8), (100, "CROSS", None)]:
        for pin in "AB":
            layer = "M1" if gap is None and pin == "B" else "M2"
            shapes(layer).insert(db.DBox(x, 0, x + 0.4, 100))
            shapes(layer).insert(db.DText(prefix + pin, x + 0.2, 0.2))
            if gap is not None:
                x += 0.4 + gap
    layout.write(str(path))


class MetalCoupling(unittest.TestCase):
    def test_shipped_decks(self):
        for pdk in sorted(PDKS.glob("*/pdk.json")):
            root = pdk.parent
            data = spec.load(root / "requests")
            for embed, folder in [(False, "oa/Calibre/rcx"), (True, "ted/calibre")]:
                deck = (root / folder / (root.name + ".pex")).read_text()
                expected = calibre.extraction(data, "TOP", True, embed=embed)
                self.assertEqual(deck.splitlines(), expected)
                self.assertEqual(deck.count("CAPACITANCE NEARBODY "), 4)
                self.assertEqual(deck.count("CAPACITANCE CROSSOVER "), 6)
                self.assertEqual(deck.count("PEX IGNORE CAPACITANCE DEVICE "), 4)

    @unittest.skipUnless(os.getenv("OPENPDK_XRC") == "1", "requires Calibre xRC")
    def test_geometry(self):
        for pdk in sorted(PDKS.glob("*/pdk.json")):
            with self.subTest(
                pdk=pdk.parent.name
            ), tempfile.TemporaryDirectory() as tmp:
                self.check_geometry(pdk.parent, Path(tmp))

    def check_geometry(self, root, work):
        data = spec.load(root / "requests")
        probe_layout(data, work / "layout.gds")
        deck = root / "oa/Calibre/rcx" / (root.name + ".pex")
        calibre_check.run_xrc(work, str(deck))
        top = (work / "pex.sp").read_text()
        # Distributed terminal resistances can leave one primitive per layer.
        for prefix, count in [("MOM", 1), ("STACK", 3)]:
            devices = re.findall(
                rf"^X\d+ N_{prefix}A_\S+ N_{prefix}B_\S+ MOM NFINGER=4 L_UM=4 NLAYER=(\d+)",
                top,
                re.M,
            )
            self.assertEqual(sum(map(int, devices)), count)
        calls = (work / "pex.sp.TOP.pxi").read_text()
        caps = {}
        for line in calls.splitlines():
            if line.lower().startswith("cc_"):
                _, a, b, _ = line.split()
                key = tuple(sorted((a, b)))
                caps[key] = (
                    caps.get(key, 0) + calibre_check.parse_caps_ff(line, r"cc_\d+")[0]
                )
        # Any extra pair here would double count the marked MOM or couple distant probes.
        self.assertEqual(
            set(caps), {(p + "A", p + "B") for p in ("NEAR", "FAR", "CROSS", "BARE")}
        )
        self.assertGreater(caps["BAREA", "BAREB"], 0)
        self.assertAlmostEqual(caps["NEARA", "NEARB"], 12.5, places=3)
        self.assertAlmostEqual(caps["FARA", "FARB"], 6.25, places=3)
        self.assertAlmostEqual(caps["CROSSA", "CROSSB"], 4, places=3)
