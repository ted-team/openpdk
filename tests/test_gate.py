from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from sdk import gate
from sdk import __main__ as cli
from sdk.spec import load


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.base = cli.PDKS / "mini"
        self.spec = load(self.base / "requests")

    def inventory(self, edited=False):
        lines = []
        alternate = {name: p for _, name, index, p in gate.cases(self.spec) if index}
        for ref, name, _, params in gate.cases(self.spec):
            if edited:
                params = alternate[name]
            fields = " ".join(f"{k}={v}" for k, v in params.items())
            boxes = gate.expected_rectangles(self.spec, name, params)
            w, h = [
                max(b[i + 2] for b in boxes) - min(b[i] for b in boxes) for i in (1, 2)
            ]
            coords = "".join("|" + " ".join(map(str, b)) for b in boxes)
            for key, pins in gate.expected_pins(self.spec, name, params).items():
                for pin in pins:
                    coords += "#" + " ".join(
                        [key, pin["layer"], pin["purpose"], *map(str, pin["bbox_um"])]
                    )
            lines.append(f"{ref} {name} {len(boxes)} {w:g} {h:g} {fields}{coords}")
        return "\n".join(lines)

    def test_inventory_and_parameter_failures(self):
        text = self.inventory()
        lines = text.splitlines()
        self.assertEqual(len(gate.verify_instances(self.spec, text)), 16)
        first = lines[0]
        parts = first.split("|", 1)[0].split()
        n0, w0, h0 = parts[2], parts[3], parts[4]
        ct0 = next(seg for seg in first.split("|")[1:] if seg.startswith("CT "))
        for broken in [
            "\n".join(lines[:-1]),
            text + "\n" + lines[0],
            text.replace("m=7", "m=4"),
            text.replace(f"{n0} {w0} {h0}", f"{n0} {float(w0)-0.1:g} {h0}", 1),
            text.replace(f"{n0} {w0} {h0}", f"1 {w0} {h0}", 1),
            text.replace("|" + ct0, "", 1).replace(f"nch {n0}", f"nch {int(n0)-1}", 1),
            text.replace("|" + ct0, "|" + ct0.replace("0.08", "0.09", 1), 1),
            text.replace("|LVT ", "|HVT ", 1),
            text.replace("|M2 ", "|M1 ", 1),
        ]:
            self.assertNotEqual(text, broken)
            with self.assertRaises(ValueError):
                gate.verify_instances(self.spec, broken)

    def test_terminal_failures(self):
        text = self.inventory()
        for before, after in [
            ("#B NW drawing", "#B M1 drawing"),
            ("#D M1 drawing", "#S M1 drawing"),
            ("#G PO drawing", "#G M1 drawing"),
            ("#A M1 drawing", "#A M2 drawing"),
            ("#B M2 drawing", "#B M2 pin"),
        ]:
            self.assertIn(before, text)
            with self.assertRaisesRegex(ValueError, "terminal"):
                gate.verify_instances(self.spec, text.replace(before, after, 1))

    def test_edit_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for stage in ("acceptance", "edited", "restored"):
                (path / (stage + ".tsv")).write_text(
                    self.inventory(edited=stage == "edited")
                )
            self.assertEqual(len(gate.verify_stages(self.spec, path)), 16)
            for stage in ("edited", "restored"):
                file = path / (stage + ".tsv")
                original = file.read_text()
                file.write_text(self.inventory(edited=stage != "edited"))
                with self.assertRaisesRegex(ValueError, "parameter mismatch"):
                    gate.verify_stages(self.spec, path)
                file.write_text(original)

    def test_unmapped_device_and_terminal(self):
        rows = {
            "DUT": (
                "mom",
                ["a", "b"],
                dict(l="4", m="5", botLayer="2", topLayer="2", nlayer="1"),
            )
        }
        obj = dict(
            name="DUT",
            cellName="mom",
            libName="mini",
            instTerms=[dict(name="A", net="a"), dict(name="B", net="b")],
            parameters=[
                dict(name="l", defValue="4", value="4"),
                dict(name="m", defValue="4", value="5"),
                dict(name="botLayer", defValue="2", value="2"),
                dict(name="topLayer", defValue="2", value="2"),
                dict(name="nlayer", defValue="1", value="1"),
                dict(name="model", value="mom"),
            ],
            simInfos={"spectre": {}, "auCdl": {}, "auLvs": {}},
        )
        data = dict(
            topCell=dict(cellName="dut", libName="mini", viewName="schematic"),
            subckts={"mini/dut": dict(instances=[obj])},
        )
        gate.verify_json(data, "mini", "dut", rows, self.spec)
        obj["instTerms"][1]["net"] = "a"
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            gate.verify_json(data, "mini", "dut", rows, self.spec)
        obj["instTerms"][1]["net"] = "b"
        obj["parameters"][1]["value"] = "6"
        with self.assertRaisesRegex(ValueError, "CDF mismatch"):
            gate.verify_json(data, "mini", "dut", rows, self.spec)

    def test_failed_gate_preserves_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdk = root / "fixture"
            pdk.mkdir()
            home = patch.dict("os.environ", HOME=tmp)
            home.start()
            self.addCleanup(home.stop)
            releases = cli.state(pdk) / "verified"
            releases.mkdir(parents=True)
            for name in ("LATEST", "ACCEPTED"):
                (releases / name).write_text("previous")
            with patch.object(
                cli, "gate_preflight", return_value={"unit_tests": 1}, create=True
            ), patch.object(cli, "ROOT", root), patch.object(
                cli.subprocess, "check_output", return_value="fixture"
            ), patch.object(
                cli, "run", side_effect=ValueError("bridge failed")
            ):
                with self.assertRaisesRegex(ValueError, "bridge failed"):
                    cli.test(pdk, self.spec, True)
            for name in ("LATEST", "ACCEPTED"):
                self.assertEqual((releases / name).read_text(), "previous")
            report = json.loads(
                next((cli.state(pdk) / "runs").glob("*/report.json")).read_text()
            )
            self.assertEqual(report["status"], "FAIL")
            self.assertEqual(report["error"], "bridge failed")

    def test_spectre_header(self):
        rows = {"Mn": ("nch", ["out", "in", "vss", "vss"], dict(w="1u", l="0.2u"))}
        text = "// input\nsimulator lang=spectre\nglobal 0\nMn (out in vss vss) nch w=1u l=0.2u\nsimulatorOptions options"
        gate.verify_spectre(text, rows)
        with self.assertRaisesRegex(ValueError, "device count"):
            gate.verify_spectre(
                text.replace("global 0", "global 0\nX1 (out in) extra"), rows
            )
