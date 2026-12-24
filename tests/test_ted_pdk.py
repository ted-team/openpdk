from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest
from unittest.mock import patch

from sdk import __main__ as cli
from sdk import capture, qa, ted_pdk
from sdk.spec import load

PRIVATE_RE = re.compile(r"/(?:home|Users|EDA|mnt|data|scratch|root)/", re.I)


class TedPdkTests(unittest.TestCase):
    def setUp(self):
        self.mini = cli.PDKS / "mini"
        self.spec = load(self.mini / "requests")

    def test_emit_and_audit_match_shipped_ted_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "ted"
            ted_pdk.emit(self.spec, "mini", out, oa_rel="../oa")
            self.assertEqual(ted_pdk.audit(out, self.spec, "mini"), [])
            self.assertEqual(ted_pdk.audit(self.mini / "ted", self.spec, "mini"), [])

            # Byte-for-byte determinism vs shipped pdks/mini/ted
            shipped = self.mini / "ted"
            for rel in sorted(ted_pdk.expected_files(self.spec, "mini")):
                a = (out / rel).read_bytes()
                b = (shipped / rel).read_bytes()
                self.assertEqual(a, b, f"drift in ted/{rel}")
                self.assertFalse(
                    PRIVATE_RE.search(a.decode("utf-8")),
                    f"private path leaked in ted/{rel}",
                )

    def test_audit_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "ted"
            shutil.copytree(self.mini / "ted", copy)
            self.assertEqual(ted_pdk.audit(copy, self.spec, "mini"), [])

            # Tampered content triggers digest drift
            drc_y = copy / "drc.yaml"
            old = drc_y.read_text(encoding="utf-8")
            drc_y.write_text(old + "\n# tampered\n", encoding="utf-8")
            errs = ted_pdk.audit(copy, self.spec, "mini")
            self.assertTrue(any("digest drift" in e for e in errs))
            drc_y.write_text(old, encoding="utf-8")

            # Missing required file rejected
            (copy / "guardring_types.yaml").unlink()
            errs = ted_pdk.audit(copy, self.spec, "mini")
            self.assertTrue(any("guardring_types.yaml" in e for e in errs))

            # Unexpected stray file rejected
            shutil.copyfile(self.mini / "ted/guardring_types.yaml", copy / "guardring_types.yaml")
            (copy / "stray.txt").write_text("extra", encoding="utf-8")
            errs = ted_pdk.audit(copy, self.spec, "mini")
            self.assertTrue(any("unexpected stray.txt" in e for e in errs))

    def test_cli_ted_check_and_emit(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out_ted"
            with patch("sys.argv", ["sdk", "ted", "mini", "--out", str(out), "--json"]):
                with redirect_stdout(StringIO()) as buf:
                    cli.main()
            res = json.loads(buf.getvalue())
            self.assertTrue(res["ok"])
            self.assertTrue((out / "tpdk.json").is_file())

            with patch("sys.argv", ["sdk", "ted", "mini", "--out", str(out), "--check", "--json"]):
                with redirect_stdout(StringIO()) as buf:
                    cli.main()
            res2 = json.loads(buf.getvalue())
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["errors"], [])

    def test_oa_only_degradation_when_ted_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "mini"
            bundle.mkdir()
            shutil.copytree(self.mini / "oa", bundle / "oa")
            shutil.copytree(self.mini / "qa", bundle / "qa")
            self.assertFalse((bundle / "ted").exists())
            # Detached OA-only bundle validates cleanly without ted/
            qa.validate(bundle, self.spec, "mini", detached=True)
            # Capture backend automatically degrades to OA when ted/ is absent
            self.assertEqual(capture._resolve_backend(bundle, "auto"), "oa")
            # Explicit ted backend fails cleanly when ted/ is absent
            with self.assertRaisesRegex(ValueError, "missing TED directory"):
                capture._resolve_backend(bundle, "ted")

    def test_audit005_route_direction_and_audit010_zero_fringe(self):
        # Single source of truth: M1:V, M2:H, M3:V, M4:H across spec, route.json, and techfile
        expected_dirs = {"M1": "vertical", "M2": "horizontal", "M3": "vertical", "M4": "horizontal"}
        self.assertEqual(
            {k: v["direction"] for k, v in self.spec["technology"]["routes"].items()},
            expected_dirs,
        )
        route = json.loads((self.mini / "ted/virtuoso/route.json").read_text(encoding="utf-8"))
        for ml, exp_dir in expected_dirs.items():
            self.assertEqual(route["metals"][ml]["direction"], exp_dir)
            layer_yaml = (self.mini / f"ted/layers/{ml}-drawing.yaml").read_text(encoding="utf-8")
            self.assertRegex(layer_yaml, r"c0:\n  - [0-9.eE+-]+\n  - 0(?:\.0)?\n")

        # Tampering route.json direction fails audit
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "ted"
            shutil.copytree(self.mini / "ted", copy)
            rj = copy / "virtuoso/route.json"
            rdata = json.loads(rj.read_text(encoding="utf-8"))
            rdata["metals"]["M1"]["direction"] = "horizontal"
            rj.write_text(json.dumps(rdata, indent=2) + "\n", encoding="utf-8")
            errs = ted_pdk.audit(copy, self.spec, "mini")
            self.assertTrue(any("M1.direction=horizontal != vertical" in e for e in errs))

    def test_audit011_check_bundle_requires_ted_unless_oa_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "mini"
            bundle.mkdir()
            shutil.copytree(self.mini / "oa", bundle / "oa")
            shutil.copytree(self.mini / "qa", bundle / "qa")
            with patch.dict("os.environ", {"HOME": tmp}):
                with self.assertRaisesRegex(ValueError, "missing TED"):
                    qa.check_bundle(bundle, self.mini, self.spec, self.mini, oa_only=False)
                # Explicit --oa-only permits missing ted/
                qa.check_bundle(bundle, self.mini, self.spec, self.mini, oa_only=True)

    def test_metal001_and_size001_spec_validators(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "demo"
            cli.example.unpack(self.mini, base)
            # 1. Off-grid rule rejected
            r0 = base / "requests/00-base.json"
            orig = r0.read_text(encoding="utf-8")
            d = json.loads(orig)
            d["rules"]["M1.W"][-1] = 0.231
            r0.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "off-grid"):
                load(base / "requests")
            # 2. Odd-grid cut width rejected
            d = json.loads(orig)
            d["rules"]["CT.W"][-1] = 0.225
            r0.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "off-grid cut center"):
                load(base / "requests")
            r0.write_text(orig, encoding="utf-8")
            # 3. Non-monotonic BEOL width rejected (M3.W < M2.W in 60-technology.json)
            r60 = base / "requests/60-technology.json"
            orig60 = r60.read_text(encoding="utf-8")
            d60 = json.loads(orig60)
            d60["rules"]["M3.W"][-1] = 0.24
            d60["technology"]["routes"]["M3"]["width_um"] = 0.24
            r60.write_text(json.dumps(d60, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-monotonic BEOL width"):
                load(base / "requests")
            r60.write_text(orig60, encoding="utf-8")
            # 4. Invalid SIZE-001 testbench key rejected
            tb = base / "requests/30-corners.json"
            tb_orig = tb.read_text(encoding="utf-8")
            td = json.loads(tb_orig)
            td["testbench"]["ota_dp_nf"] = -2
            tb.write_text(json.dumps(td, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid circuit testbench ota_dp_nf"):
                load(base / "requests")
            tb.write_text(tb_orig, encoding="utf-8")
            # Restored passes cleanly
            load(base / "requests")


if __name__ == "__main__":
    unittest.main()
