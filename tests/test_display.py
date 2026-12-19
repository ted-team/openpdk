import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

from sdk import display, spec

ROOT = Path(__file__).resolve().parents[1]
MINI = ROOT / "pdks/mini"


class DisplayTests(unittest.TestCase):
    def test_standalone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = shutil.copyfile(display.__file__, root / "display.py")
            cmd = [sys.executable, "-I", "-S", script, "--out", "out"]
            (root / "map").write_text(
                "# test\nMetal1 drawing 5 1\nMetal1 pin 5 2 ; pin\n"
            )
            (root / "style").write_text('{"Metal1/pin":{"color":"#ff0000"}}')
            for args in [["--layermap", "map"], ["--layers", "Metal1", "Metal1/pin"]]:
                subprocess.run(
                    cmd + args + ["--overrides", "style"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                )
            folder = root / "out"
            drf = (folder / "display.drf").read_text()
            self.assertIn("255 0 0)", drf)
            self.assertIn("fill_cross", drf)
            self.assertIn("line_bold", drf)
            svg = ElementTree.parse(folder / "preview.svg")
            pixels = svg.findall(".//{*}pattern/{*}rect")
            self.assertEqual(
                {pixel.get("fill") for pixel in pixels}, {"#23ceff", "#ff0000"}
            )
            with self.assertRaisesRegex(ValueError, "overwrite"):
                display.write(display.plan("test", ["M2"]), folder)
            (root / "map").write_text("M1 drawing 1 -1")
            result = subprocess.run(
                cmd + ["--layermap", "map"], cwd=root, capture_output=True
            )
            self.assertIn(b"bad layermap line 1", result.stderr)

    def test_mini(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [sys.executable, "-m", "sdk", "display", "mini", "--out", tmp],
                cwd=ROOT,
                check=True,
                capture_output=True,
            )
            folder = Path(tmp)
            self.assertEqual(
                (folder / "display.drf").read_bytes(),
                (MINI / "oa/display.drf").read_bytes(),
            )
            self.assertIn(
                (folder / "techDisplays.tf").read_bytes(),
                (MINI / "oa/techfile").read_bytes(),
            )
            self.assertEqual(
                (folder / "preview.svg").read_bytes(),
                (MINI / "manual/display.svg").read_bytes(),
            )
            rows = json.loads((folder / "display.json").read_text())["entries"]
            self.assertEqual(len({r["packet"] for r in rows}), 27)
            self.assertEqual(
                [r["fill"] for r in rows if r["role"] == "metal" and r["purpose"] == "drawing"],
                ["hatch", "backhatch", "hatch", "backhatch"],
            )
            for r in rows:
                self.assertIn(
                    'drGetPacket("display" "' + r["packet"] + '")',
                    (MINI / "oa/skill/build.il").read_text(),
                )

    def test_stability_and_theme(self):
        dark = display.plan("lib", ["CUSTOM", "M1", "M2"])["entries"]
        self.assertEqual(dark[0], display.plan("lib", ["M4", "CUSTOM"])["entries"][1])
        self.assertNotEqual(dark[1]["color"], dark[2]["color"])
        self.assertNotEqual(
            dark[0]["color"],
            display.plan("lib", ["CUSTOM"], "light")["entries"][0]["color"],
        )
        self.assertNotEqual(
            dark[0]["packet"],
            display.plan("another", ["CUSTOM"])["entries"][0]["packet"],
        )

    def test_overlay(self):
        for theme in ("dark", "light"):
            rows = display.plan(
                "demo", ["OD", "PO", "CT", "M1", "V1", "M2", "M3", "NW"], theme
            )["entries"]

            def pixels(row):
                tile = display.TILES[row["fill"]]
                return {
                    (x, y)
                    for y in range(8)
                    for x in range(8)
                    if tile[y % len(tile)][x % len(tile[0])] == "1"
                }

            active, poly, contact, m1, via, m2, m3, well = map(pixels, rows)
            self.assertFalse(well)
            self.assertGreater(len(contact), len(m1))
            self.assertGreater(len(via), len(m2))
            self.assertEqual(len(m1), 8)
            self.assertEqual(len(m2), 8)
            self.assertTrue(m1 - m2 and m2 - m3)
            for base in (active, poly):
                self.assertGreaterEqual(len(base - m1 - m2), 8)
            self.assertEqual(len({r["color"] for r in rows}), len(rows))

    def test_legacy(self):
        s = spec.load(MINI / "requests")
        s["technology"]["display"]["OD"] += ["#010203", "stripe"]
        data = display.from_spec(
            s, "legacy", overrides={"OD/drawing": {"line": "dash"}}
        )
        row = data["entries"][0]
        self.assertEqual(
            (row["color"], row["fill"], row["line"]), ("#010203", "stripe", "dash")
        )
        self.assertIn("1 2 3)", display.render(data)[0])

    def test_invalid_input(self):
        for layers in [[], ["M1", "M1/drawing"], ["M1)"], ["M1/"], ["OD/a/b"]]:
            with self.assertRaises(ValueError):
                display.plan("demo", layers)
        for overrides in [
            {"M1": {"fill": "bad"}},
            {"M1": {"color": "red"}},
            {"M2": {}},
            {"M1": {}, "M1/drawing": {}},
            {"M1": {"typo": True}},
        ]:
            with self.assertRaises(ValueError):
                display.plan("demo", ["M1"], overrides=overrides)
