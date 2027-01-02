from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from sdk import __main__ as cli
from sdk import bjt, consistency, delivery, epdk, example, geom, health, qa
from sdk.spec import load, model


def _load_pcell_module(epdk_dir: Path, cell: str):
    pcell_dir = str(epdk_dir / "pcell")
    sys.path.insert(0, pcell_dir)
    try:
        spec = importlib.util.spec_from_file_location(
            f"_test_epdk_{epdk_dir.parent.name}_{cell}", epdk_dir / "pcell" / f"{cell}.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.pop(0)


def _norm_rects(rects):
    return sorted(
        (lay, round(x1, 6), round(y1, 6), round(x2, 6), round(y2, 6))
        for lay, x1, y1, x2, y2 in rects
    )


def _norm_pins(pins):
    return {k: _norm_rects(v) for k, v in pins.items()}


class EpdkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1]
        self.mini = cli.PDKS / "mini"
        self.spec = load(self.mini / "requests")

    def test_convert_and_audit_match_all_shipped_epdk_dirs(self):
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk = cli.PDKS / name
            if name != "mini" and not pdk.is_dir():
                continue
            with self.subTest(pdk=name):
                ep = pdk / "epdk"
                oa = pdk / "oa"
                self.assertTrue(ep.is_dir(), f"missing {ep}")
                self.assertEqual(epdk.audit(ep, oa_dir=oa), [])

                mf = json.loads((ep / "epdk.json").read_text(encoding="utf-8"))
                self.assertEqual(mf["format"], "openpdk-epdk")
                self.assertEqual(mf["lib"], name)
                expected_devs = sorted(consistency.definitions(load(pdk / "requests")))
                self.assertEqual(mf["devices"], expected_devs)

                # Convert from oa/ into a fresh temp directory (portable-only) and byte-compare
                with tempfile.TemporaryDirectory() as tmp:
                    out = Path(tmp) / "epdk"
                    res = epdk.convert(oa, out, compile_oa_db=False)
                    self.assertFalse(res["compiled"])
                    self.assertEqual(epdk.audit(out, oa_dir=oa), [])
                    for rel in mf["files"]:
                        self.assertEqual(
                            (out / rel).read_bytes(),
                            (ep / rel).read_bytes(),
                            f"mismatch in {name}/{rel}",
                        )
                    self.assertEqual(
                        (out / "epdk.json").read_bytes(),
                        (ep / "epdk.json").read_bytes(),
                    )

                # Verify authentic Empyrean Aether conventions
                tf = (ep / "techfile.tf").read_text(encoding="utf-8")
                self.assertIn("guardRing(", tf)
                self.assertIn("NTAP_RING", tf)
                self.assertIn("PTAP_RING", tf)
                self.assertIn('"HESDefaultSetup"', tf)
                self.assertIn('"LEFDefaultRouteSpec"', tf)
                self.assertNotIn("multipartPathTemplates", tf)

                init_tcl = (ep / name / "emyLibInit.tcl").read_text(encoding="utf-8")
                self.assertIn("emp_defineSpectreModelFiles", init_tcl)
                self.assertIn("emp_defineHspiceModelFiles", init_tcl)
                self.assertIn("iPDK_empyrean.tcl", init_tcl)

                hsp_lib = (ep / "models/hspice" / f"{name}.lib").read_text(encoding="utf-8")
                for corner in ("tt", "ff", "ss", "sf", "fs"):
                    self.assertIn(f".lib {corner}", hsp_lib)
                    self.assertIn(f".endl {corner}", hsp_lib)
                self.assertIn(".subckt rpoly", hsp_lib)
                self.assertIn(".subckt mom", hsp_lib)

                for dev in mf["devices"]:
                    cdf_txt = (ep / "cdf" / f"{dev}.cdf").read_text(encoding="utf-8")
                    for sim in ("hspiceD", "spectre", "auCdl", "auLvs", "ams"):
                        self.assertIn(sim, cdf_txt)
                    self.assertTrue((ep / "pcell" / f"{dev}.py").is_file())

                # No unconverted SVRF operators in Argus DRC/LVS decks; RCE decks present
                drc_txt = (ep / "Argus/DRC" / f"{name}.drc").read_text(encoding="utf-8")
                lvs_txt = (ep / "Argus/LVS" / f"{name}.lvs").read_text(encoding="utf-8")
                for deck in (drc_txt, lvs_txt):
                    self.assertNotIn(" NOT ", deck)
                    self.assertNotIn(" AND ", deck)
                    self.assertNotIn(" OR ", deck)
                    self.assertNotIn("SIZE ", deck)
                for ct_split in (
                    "ct_nsd =",
                    "ct_psd =",
                    "ct_po =",
                    "attach ( g_PO_text terminal_po )",
                    "attach ( g_NW_text g_NW )",
                    "attach ( g_SUB_text psub )",
                ):
                    self.assertIn(ct_split, lvs_txt)
                for rce_rel in (
                    f"RCE/{name}.etf",
                    f"RCE/{name}.map",
                    "RCE/rce.cmd",
                    "RCE/table.opt",
                ):
                    self.assertTrue((ep / rce_rel).is_file(), f"missing {name}/{rce_rel}")
                etf_txt = (ep / f"RCE/{name}.etf").read_text(encoding="utf-8")
                self.assertIn("$Empyrean_Technology_File", etf_txt)
                self.assertIn("CONDUCTOR g_M1", etf_txt)
                self.assertIn("VIA g_V1", etf_txt)
                self.assertIn("VIA ct_po", etf_txt)

    def test_pcm_python_pcells_match_sdk_geom_exactly(self):
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk = cli.PDKS / name
            if name != "mini" and not pdk.is_dir():
                continue
            spec = load(pdk / "requests")
            m = geom.metrics(spec)
            ep = pdk / "epdk"
            with self.subTest(pdk=name):
                # 1. All 6 MOS variants (single-finger default & multi-finger scaled)
                for vt_key, d in spec["mos"].items():
                    for pol in ("n", "p"):
                        dev = model(pol, vt_key)
                        mod = _load_pcell_module(ep, dev)
                        for w_s, l_s, nf_s in (
                            ("1u", f"{m['po_w']:g}u", "1"),
                            (f"{max(3.0, 3.0 * m['min_wf']):g}u", f"{round(m['po_w'] * 1.5, 6):g}u", "3"),
                        ):
                            got_r, got_p = mod.compute_geometry(w_s, l_s, nf_s)
                            want_r, want_p, _ = geom.mos_layout(
                                spec, pol, d["marker"], w_s, l_s, int(nf_s)
                            )
                            self.assertEqual(_norm_rects(got_r), _norm_rects(want_r), dev)
                            self.assertEqual(_norm_pins(got_p), _norm_pins(want_p), dev)
                        with self.assertRaises(ValueError):
                            mod.compute_geometry("1u", "0.001u", "1")
                        with self.assertRaises(ValueError):
                            mod.compute_geometry("1u", f"{m['po_w']:g}u", "0")

                # 2. Poly resistor
                rmod = _load_pcell_module(ep, "rpoly")
                for w_s, l_s in (
                    (f"{max(1.0, m['min_res_w']):g}u", "4u"),
                    (f"{round(max(2.0, m['min_res_w'] * 2), 6):g}u", "8u"),
                ):
                    got_r, got_p = rmod.compute_geometry(w_s, l_s)
                    want_r, want_p, _ = geom.rpoly_layout(spec, "RES", w_s, l_s)
                    self.assertEqual(_norm_rects(got_r), _norm_rects(want_r))
                    self.assertEqual(_norm_pins(got_p), _norm_pins(want_p))
                with self.assertRaises(ValueError):
                    rmod.compute_geometry("0.001u", "4u")

                # 3. Single-layer & stacked multi-layer MOM capacitor
                cmod = _load_pcell_module(ep, "mom")
                for l_s, m_s, b_s, t_s in (
                    ("4", "4", "2", "2"),
                    ("5", "5", "1", "3"),
                    ("6", "6", "1", "4"),
                ):
                    got_r, got_p = cmod.compute_geometry(l_s, m_s, b_s, t_s)
                    want_r, want_p, _ = geom.mom_layout(
                        spec, "MOM", l_s, int(m_s), int(b_s), int(t_s)
                    )
                    self.assertEqual(_norm_rects(got_r), _norm_rects(want_r))
                    self.assertEqual(_norm_pins(got_p), _norm_pins(want_p))
                with self.assertRaises(ValueError):
                    cmod.compute_geometry("4", "1", "2", "2")
                with self.assertRaises(ValueError):
                    cmod.compute_geometry("4", "4", "3", "2")

                # 4. BJT devices (vertical PNP & DNW vertical NPN when defined)
                for dev, d in spec.get("bjt", {}).items():
                    bmod = _load_pcell_module(ep, dev)
                    for we_s, le_s in (
                        (geom.format_um(d["default_w"]), geom.format_um(d["default_l"])),
                        (geom.format_um(d["default_w"] * 2.0), geom.format_um(d["default_l"])),
                        (geom.format_um(d["min_w"]), geom.format_um(d["min_w"])),
                    ):
                        got_r, got_p = bmod.compute_geometry(we_s, le_s)
                        want_r, want_p, _ = bjt.layout(spec, dev, we_s, le_s)
                        self.assertEqual(_norm_rects(got_r), _norm_rects(want_r), dev)
                        self.assertEqual(_norm_pins(got_p), _norm_pins(want_p), dev)
                    with self.assertRaises(ValueError):
                        bmod.compute_geometry("0.01u", geom.format_um(d["default_l"]))
                    with self.assertRaises(ValueError):
                        bmod.compute_geometry(geom.format_um(d["default_w"]), "0.01u")

    def test_audit_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "epdk"
            shutil.copytree(self.mini / "epdk", copy)
            self.assertEqual(epdk.audit(copy, oa_dir=self.mini / "oa"), [])

            # 1. Digest drift in portable file
            cb = copy / "tcl/callbacks.tcl"
            orig_cb = cb.read_text(encoding="utf-8")
            cb.write_text(orig_cb + "\n# tampered\n", encoding="utf-8")
            errs = epdk.audit(copy)
            self.assertTrue(any("digest drift" in e for e in errs))

            # 2. Private path leak fails even if epdk.json digest is updated!
            leak = "/" + "home/user/secret"
            leaked = orig_cb + f"\n# {leak}\n"
            cb.write_text(leaked, encoding="utf-8")
            mf_path = copy / "epdk.json"
            mf = json.loads(mf_path.read_text(encoding="utf-8"))
            orig_mf_bytes = mf_path.read_bytes()
            mf["files"]["tcl/callbacks.tcl"] = epdk._sha256_bytes(leaked.encode("utf-8"))
            mf_path.write_text(json.dumps(mf, indent=2) + "\n", encoding="utf-8")
            errs = epdk.audit(copy)
            self.assertTrue(any("private path leaked" in e for e in errs))
            cb.write_text(orig_cb, encoding="utf-8")
            mf_path.write_bytes(orig_mf_bytes)

            # 3. Missing required portable file
            drc = copy / "Argus/DRC/mini.drc"
            orig_drc = drc.read_bytes()
            drc.unlink()
            errs = epdk.audit(copy)
            self.assertTrue(any("missing Argus/DRC/mini.drc" in e for e in errs))
            drc.write_bytes(orig_drc)

            # 4. Unexpected stray file
            stray = copy / "stray.txt"
            stray.write_text("rogue\n", encoding="utf-8")
            errs = epdk.audit(copy)
            self.assertTrue(any("unexpected file stray.txt" in e for e in errs))
            stray.unlink()

            # 5. Missing compiled binary fails when require_compiled=True
            for p in list(copy.rglob("*")):
                if p.is_file() and epdk.is_native_rel(p.relative_to(copy).as_posix()):
                    p.unlink()
            self.assertEqual(epdk.audit(copy, require_compiled=False), [])
            errs = epdk.audit(copy, require_compiled=True)
            self.assertTrue(any("missing compiled binary" in e for e in errs))

    def test_svrf_to_argus_expression_parser(self):
        self.assertEqual(
            epdk._svrf_expr_to_argus("g_CT NOT (g_OD OR g_PO)"),
            "geom_not ( g_CT geom_or ( g_OD g_PO ) )",
        )
        self.assertEqual(
            epdk._svrf_expr_to_argus("g_MOM NOT (SIZE g_MOM BY -0.1)"),
            "geom_not ( g_MOM geom_size ( g_MOM by -0.1 ) )",
        )
        self.assertEqual(
            epdk._svrf_expr_to_argus("(g_MOM INTERACT mom_M1 == 2) NOT INTERACT mom_bad_M1"),
            "geom_not ( geom_interact ( g_MOM mom_M1 == 2 ) "
            "geom_interact ( geom_interact ( g_MOM mom_M1 == 2 ) mom_bad_M1 ) )",
        )
        self.assertEqual(
            epdk._svrf_expr_to_argus("((SIZE ct_od BY 0.08) NOT g_OD)"),
            "geom_not ( geom_size ( ct_od by 0.08 ) g_OD )",
        )

    def test_cli_standalone_script_and_integration(self):
        # 1. `python3 -m sdk help epdk`
        with patch("sys.argv", ["sdk", "help", "epdk"]):
            with redirect_stdout(StringIO()) as buf:
                with self.assertRaises(SystemExit) as ctx:
                    cli.main()
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--no-compile", buf.getvalue())
        self.assertIn("--verify", buf.getvalue())

        # 2. `python3 -m sdk epdk mini --check --json`
        with patch("sys.argv", ["sdk", "epdk", "mini", "--check", "--json"]):
            with redirect_stdout(StringIO()) as buf:
                cli.main()
        res = json.loads(buf.getvalue())
        self.assertTrue(res["ok"])
        self.assertEqual(res["errors"], [])

        # 3. `python3 -m sdk epdk mini --out <tmp> --no-compile --json`
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "epdk_cli"
            with patch(
                "sys.argv",
                ["sdk", "epdk", "mini", "--out", str(out), "--no-compile", "--json"],
            ):
                with redirect_stdout(StringIO()) as buf:
                    cli.main()
            res2 = json.loads(buf.getvalue())
            self.assertEqual(res2["lib"], "mini")
            self.assertFalse(res2["compiled"])
            self.assertEqual(epdk.audit(out, oa_dir=self.mini / "oa"), [])

            # 4. Standalone tools/oa2epdk.py CLI
            script_spec = importlib.util.spec_from_file_location(
                "_test_oa2epdk", self.root / "tools/oa2epdk.py"
            )
            oa2epdk = importlib.util.module_from_spec(script_spec)
            script_spec.loader.exec_module(oa2epdk)
            out2 = Path(tmp) / "epdk_script"
            with redirect_stdout(StringIO()) as buf:
                rc = oa2epdk.main(
                    [str(self.mini / "oa"), str(out2), "--no-compile", "--json"]
                )
            self.assertEqual(rc, 0)
            res3 = json.loads(buf.getvalue())
            self.assertTrue(res3["ok"])
            with redirect_stdout(StringIO()) as buf:
                rc2 = oa2epdk.main([str(self.mini / "oa"), str(out2), "--check", "--json"])
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(buf.getvalue())["ok"])

            # 5. health.static() includes @epdk/aether and fails when epdk is drifted
            with tempfile.TemporaryDirectory() as stage:
                cli.generate(self.spec, "mini", Path(stage))
                rows = health.static(self.mini, self.spec, Path(stage))
                ep_rows = [r for r in rows if r["scope"] == "@epdk/aether"]
                self.assertEqual(len(ep_rows), 1)
                self.assertEqual(ep_rows[0]["status"], "pass")

            # 6. delivery & qa.check_bundle require epdk unless --oa-only
            bundle = Path(tmp) / "mini"
            bundle.mkdir()
            shutil.copytree(self.mini / "oa", bundle / "oa")
            shutil.copytree(self.mini / "ted", bundle / "ted")
            shutil.copytree(self.mini / "qa", bundle / "qa")
            with patch.dict("os.environ", {"HOME": tmp}):
                with self.assertRaisesRegex(ValueError, "missing ePDK"):
                    qa.check_bundle(bundle, self.mini, self.spec, self.mini, oa_only=False)
                qa.check_bundle(bundle, self.mini, self.spec, self.mini, oa_only=True)

    def test_delivery_reproduce_and_distribution_with_epdk(self):
        from sdk import distribution as dist

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with patch.dict("os.environ", {"HOME": tmp}):
                # 1. deliver exports portable epdk/ without compiled OA/PCM binaries
                target = example.deliver(self.mini, False)
                self.assertTrue((target / "epdk/lib.defs").is_file())
                self.assertTrue((target / "epdk/epdk.json").is_file())
                self.assertTrue((target / "epdk/mini/emyLibInit.tcl").is_file())
                self.assertFalse((target / "epdk/mini/tech.db").exists())
                self.assertFalse((target / "epdk/mini/.pcpcell_mini.zip").exists())

                # 2. gate_inputs binds compiled epdk binaries only in non-portable mode
                pdk_copy = base / "checkout/pdks/mini"
                shutil.copytree(self.mini, pdk_copy)
                (pdk_copy / "epdk/mini/tech.db").write_bytes(b"bin1")
                full_in = health.gate_inputs(base / "checkout", pdk_copy, portable=False)
                port_in = health.gate_inputs(base / "checkout", pdk_copy, portable=True)
                self.assertIn("epdk/tech.db", full_in["files"])
                self.assertNotIn("epdk/tech.db", port_in["files"])

                # 3. reproduce detects epdk portable file drift
                (pdk_copy / "epdk/techfile.tf").unlink()
                with self.assertRaisesRegex(ValueError, "epdk/techfile.tf"):
                    example.reproduce(pdk_copy, False)

            # 4. Source ZIP ships portable epdk/ + tools/oa2epdk.py and excludes compiled binaries
            archive = base / "mini.zip"
            installed = base / "installed"
            dist.package(self.root, self.mini, archive)
            dist.install(archive, installed)
            self.assertTrue((installed / "tools/oa2epdk.py").is_file())
            self.assertTrue((installed / "tools/oa2epdk.py").stat().st_mode & 0o111)
            self.assertTrue((installed / "pdks/mini/epdk/epdk.json").is_file())
            self.assertTrue((installed / "pdks/mini/epdk/pcell/nch.py").is_file())
            self.assertTrue((installed / "pdks/mini/epdk/RCE/mini.etf").is_file())
            self.assertTrue((installed / "pdks/mini/qa/epdk/verify.py").is_file())
            self.assertTrue((installed / "pdks/mini/qa/epdk/cases.csv").is_file())
            self.assertTrue((installed / "pdks/mini/manual/qa/epdk.svg").is_file())
            self.assertTrue((installed / "sdk/epdk_qa.py").is_file())
            self.assertFalse((installed / "pdks/mini/epdk/mini/tech.db").exists())
            self.assertFalse((installed / "pdks/mini/epdk/mini/.pcpcell_mini.zip").exists())
            self.assertFalse((installed / "pdks/mini/epdk/RCE/mini.table").exists())

    def test_epdk_qa_parsers_and_cli_help(self):
        from sdk import epdk_qa

        self.assertTrue(epdk.is_native_rel("RCE/mini.table"))
        self.assertFalse(epdk.is_native_rel("RCE/mini.etf"))
        sample_dspf = (
            '*|DSPF 1.0\n*|PROGRAM "RCExplorer"\n'
            '*|NET in 5.0e-16\nR_1 in:1 in:2 10.5\nCC_0 in:1 out:1 2.0e-16\n'
            '*|NET out 8.0e-16\nR_2 out:1 out:2 4.5\n'
        )
        rc = epdk_qa._parse_dspf_rc(sample_dspf)
        self.assertAlmostEqual(rc["total_cap_ff"], 1.3, places=6)
        self.assertAlmostEqual(rc["coupling_cap_ff"], 0.2, places=6)
        self.assertAlmostEqual(rc["total_res_ohm"], 15.0, places=6)
        self.assertEqual(rc["coupling_count"], 1)
        self.assertEqual(rc["res_count"], 2)

        with tempfile.TemporaryDirectory() as tmp:
            mf = Path(tmp) / "m.measure"
            mf.write_text("m_nch = 249.1164u\ntfall_post = 42.311p\nc_mom = 2.1600\n")
            parsed = epdk_qa._parse_alps_measure(mf)
            self.assertAlmostEqual(parsed["m_nch"], 249.1164e-6, places=10)
            self.assertAlmostEqual(parsed["tfall_post"], 42.311e-12, places=16)
            self.assertAlmostEqual(parsed["c_mom"], 2.16, places=6)

        with patch("sys.argv", ["sdk", "help", "qa"]):
            with redirect_stdout(StringIO()) as buf:
                with self.assertRaises(SystemExit) as ctx:
                    cli.main()
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("--empyrean", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
