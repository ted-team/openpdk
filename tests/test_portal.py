from contextlib import redirect_stdout
from io import StringIO
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zlib

from sdk import __main__ as cli
from sdk import capture, display, geom, health, manual, portal
from sdk.spec import load, supply


class PortalAndManualTests(unittest.TestCase):
    def setUp(self):
        self.mini = cli.PDKS / "mini"
        self.spec = load(self.mini / "requests")

    def test_single_source_consistency(self):
        errors, texts = manual.audit(self.mini / "manual", self.spec)
        self.assertEqual(errors, [])
        doc = manual.document(self.mini, self.spec, texts)
        md = manual.render(self.mini, self.spec, texts)
        html = portal.render_html(self.mini, self.spec, texts)

        self.assertEqual(md, (self.mini / "PDK.md").read_text(encoding="utf-8"))
        self.assertEqual(len(doc["sections"]), 11)
        self.assertEqual(doc["sections"][9]["id"], "qa")
        self.assertEqual(doc["sections"][9]["title"], "Quality Assurance (QA) and Measured Results")
        self.assertEqual(doc["sections"][10]["id"], "history")
        self.assertEqual(doc["stats"]["rules"], 44)
        self.assertEqual(doc["stats"]["devices"], 8)

        # Every section title, DRC rule, device, and E2E real screenshot is shared between MD and HTML
        for sec in doc["sections"]:
            self.assertIn(sec["title"], md)
            self.assertIn(sec["title"], html)
        for rule in self.spec["rules"]:
            self.assertIn(f"### {rule}\n", md)
            self.assertIn(f"<h3>{rule}</h3>", html)
        for fn in capture.E2E_ASSETS:
            rel = f"manual/e2e/{fn}"
            self.assertIn(rel, md)
            self.assertIn(rel, html)
            data = (self.mini / rel).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")

        # Interactive widgets & single-source print rules present in HTML
        for needle in (
            'id="global-search"',
            'id="interactive-calc"',
            'id="lightbox"',
            "@media print",
            'data-calc-tab="mos"',
            'data-calc-tab="rpoly"',
            'data-calc-tab="mom"',
        ):
            self.assertIn(needle, html)

    def test_e2e_png_audit_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "mini"
            shutil.copytree(self.mini, copy)
            errors, _ = manual.audit(copy / "manual", self.spec)
            self.assertEqual(errors, [])

            # Corrupted PNG fails audit
            (copy / "manual/e2e/ota5_layout.png").write_bytes(b"not a png")
            errors, _ = manual.audit(copy / "manual", self.spec)
            self.assertTrue(any("ota5_layout.png" in e for e in errors))

            # Missing PNG fails audit
            (copy / "manual/e2e/ring5_waveforms.png").unlink()
            errors, _ = manual.audit(copy / "manual", self.spec)
            self.assertTrue(any("ring5_waveforms.png" in e for e in errors))

    def test_http_server_routes_and_security(self):
        srv = portal.make_server(self.mini, host="127.0.0.1", port=0)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(base + "/") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("text/html", resp.headers["Content-Type"])
                body = resp.read().decode("utf-8")
                self.assertIn("mini Process Design Manual", body)
                self.assertIn("/manual/e2e/ota5_layout.png", body)
                self.assertIn('href="/PDK.pdf"', body)

            with urllib.request.urlopen(base + "/index.html") as resp:
                self.assertEqual(resp.status, 200)

            with urllib.request.urlopen(base + "/api/doc.json") as resp:
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(payload["pdk"], "mini")
                self.assertEqual(payload["stats"]["rules"], 44)

            with urllib.request.urlopen(base + "/manual/display.svg") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("image/svg+xml", resp.headers["Content-Type"])
                self.assertIn(b"<svg", resp.read())

            with urllib.request.urlopen(base + "/manual/e2e/ring5_layout.png") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.read()[:8], b"\x89PNG\r\n\x1a\n")

            with urllib.request.urlopen(base + "/PDK.pdf") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Content-Type"], "application/pdf")
                pdf = resp.read()
                self.assertEqual(pdf[:5], b"%PDF-")
                self.assertGreater(len(pdf), 100_000)

            for bad_path in ("/../README.md", "/..%2FREADME.md", "/no-such-file.png"):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(base + bad_path)
                self.assertEqual(ctx.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_doc_cli_pdf_and_html_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdk = root / "pdks/mini"
            shutil.copytree(self.mini, pdk)
            (pdk / "PDK.pdf").unlink(missing_ok=True)
            out_pdf = root / "exported/custom.pdf"
            out_html = root / "exported/custom.html"

            with patch.object(cli, "PDKS", root / "pdks"):
                with patch(
                    "sys.argv",
                    [
                        "sdk",
                        "doc",
                        "mini",
                        "--pdf",
                        str(out_pdf),
                        "--html",
                        str(out_html),
                        "--json",
                    ],
                ):
                    with redirect_stdout(StringIO()) as buf:
                        cli.main()
            res = json.loads(buf.getvalue())
            self.assertTrue(res["ok"])
            self.assertEqual(Path(res["pdf"]).resolve(), out_pdf.resolve())
            self.assertEqual(Path(res["html"]).resolve(), out_html.resolve())
            self.assertTrue(out_pdf.is_file())
            pdf_bytes = out_pdf.read_bytes()
            self.assertEqual(pdf_bytes[:5], b"%PDF-")
            self.assertGreater(len(pdf_bytes), 100_000)

            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn(pdk.resolve().as_uri() + "/manual/e2e/ota5_layout.png", html_text)

            if shutil.which("pdftotext"):
                txt = subprocess.check_output(
                    ["pdftotext", str(out_pdf), "-"], text=True, timeout=30
                )
                for needle in (
                    "mini Process Design Manual",
                    "M1.ENC.CT",
                    "NTAP_RING",
                    "ota5",
                    "ring5",
                    "Quality Assurance (QA) and Measured Results",
                ):
                    self.assertIn(needle, txt)
                self.assertNotIn("Local Snapshot Stale", txt)

    def test_cli_help_includes_new_commands(self):
        for cmd, expected in (
            ("serve", "--no-browser"),
            ("capture", "--backend"),
            ("ted", "--verify"),
            ("doc", "--pdf"),
        ):
            with patch("sys.argv", ["sdk", "help", cmd]):
                with redirect_stdout(StringIO()) as buf:
                    with self.assertRaises(SystemExit) as ctx:
                        cli.main()
            self.assertEqual(ctx.exception.code, 0)
            self.assertIn(expected, buf.getvalue())

    def test_all_7_pdks_doc_integrity_and_single_source(self):
        expected_nodes = {
            "mini": "180 nm",
            "mock180": "180 nm",
            "mock130": "130 nm",
            "mock90": "90 nm",
            "mock65": "65 nm",
            "mock40": "40 nm",
            "mock28": "28 nm",
        }
        for name, node in expected_nodes.items():
            pdk = cli.PDKS / name
            if not pdk.is_dir():
                continue
            with self.subTest(pdk=name):
                spec = load(pdk / "requests")
                m = geom.metrics(spec)
                errors, texts = manual.audit(pdk / "manual", spec)
                self.assertEqual(errors, [], f"{name} audit errors: {errors}")

                md = manual.render(pdk, spec, texts)
                self.assertEqual(md, (pdk / "PDK.md").read_text(encoding="utf-8"))
                self.assertNotIn("。。", md)
                self.assertNotIn("four negative controls", md.lower())
                self.assertIn(node, texts["overview"])
                self.assertIn(f"{supply(spec):g} V", texts["overview"])
                self.assertIn(f"PO.W = {m['po_w']:g} µm", texts["overview"])
                self.assertIn(f"manufacturing grid of {m['grid']:g} µm", texts["overview"])
                if m["po_w"] < 0.15:
                    self.assertIsNone(re.search(r"180\s*nm", md, re.I))
                if name != "mini":
                    for key, body in texts.items():
                        self.assertIsNone(
                            re.search(r"\bmini\b", body, re.I),
                            f"{name}/{key} leaks mini",
                        )
                    self.assertNotIn("sdk package", texts["usage"])

                html = portal.render_html(pdk, spec, texts)
                expected_pkts = len(display.from_spec(spec, name)["entries"])
                self.assertIn(f"{expected_pkts} display packets", html)
                default_l = geom.parse_um(manual.default_mos_l(spec))
                self.assertIn(
                    f'id="mos-l" type="number" step="{m["grid"]:g}" value="{default_l:g}"',
                    html,
                )
                # AUDIT-016: non-TT corners must show real effective Vt shift, never +0 V
                for cname in ("ff", "ss"):
                    cmeta = manual.metadata("corner", spec["corners"][cname], spec, cname)
                    self.assertNotIn("NMOS +0 V", cmeta)
                    self.assertNotIn("Vth shift +0 V", cmeta)
                    self.assertIn(cmeta, md)
                # AUDIT-016: query MOM catalog uses dynamic mom_fw and includes nlayer
                from sdk import query as qmod

                mom_rows = [
                    info for dev, _, info in qmod.catalog(spec, "model") if dev == "mom"
                ]
                self.assertEqual(len(mom_rows), 1)
                for cvals in mom_rows[0]["corners"].values():
                    self.assertEqual(cvals["mom_fw_um"], m["mom_fw"])
                    self.assertIn("nlayer", cvals["formula"])
                    self.assertIn(f"(l-{m['mom_fw']:g})", cvals["formula"])
                    self.assertEqual(cvals["spice"].get("nlayer"), "nlayer")
                # E2E doc alignment: ring5 uses NTAP/PTAP tap strips (no 4-sided guardring)
                self.assertNotIn("four-sided guardring for ring5", md.lower())
                self.assertIn("top NTAP / bottom PTAP physical substrate tap rails", md)

    def test_manual_audit_regression_guards(self):
        mock28 = cli.PDKS / "mock28"
        if not mock28.is_dir():
            # Standalone mini archive has no mock28 dir: still exercise audit guards on a synthetic 28 nm copy.
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp) / "custom28"
                cli.example.unpack(self.mini, base)
                base_req = base / "requests/00-base.json"
                data = json.loads(base_req.read_text(encoding="utf-8"))
                data["rules"]["PO.W"][-1] = 0.028
                base_req.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                tech_req = base / "requests/60-technology.json"
                tdata = json.loads(tech_req.read_text(encoding="utf-8"))
                tdata["technology"]["grid_um"] = 0.001
                tech_req.write_text(json.dumps(tdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                spec28 = load(base / "requests")
                errors, _ = manual.audit(base / "manual", spec28)
                self.assertTrue(any("180 nm" in e for e in errors))
                self.assertTrue(any("mini" in e for e in errors))
            return
        spec28 = load(mock28 / "requests")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "mock28"
            cli.example.unpack(mock28, base)
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertEqual(errors, [])

            # 1. Sub-180nm node mentioning 180 nm fails audit AND health.static()
            ov = base / "manual/overview.md"
            orig_ov = ov.read_text(encoding="utf-8")
            ov.write_text(orig_ov.replace("28 nm", "180 nm"), encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("180 nm" in e for e in errors))
            with tempfile.TemporaryDirectory() as stage:
                cli.generate(spec28, "mock28", Path(stage))
                rows = health.static(base, spec28, Path(stage))
                self.assertTrue(
                    any(r["status"] == "fail" and "180 nm" in r["detail"] for r in rows)
                )
            ov.write_text(orig_ov, encoding="utf-8")

            # 2. Non-mini PDK mentioning mini in authored passage fails audit
            us = base / "manual/usage.md"
            orig_us = us.read_text(encoding="utf-8")
            us.write_text(orig_us + "\nSee mini example.\n", encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("mini" in e for e in errors))
            us.write_text(orig_us, encoding="utf-8")

            # 3. Double period fails audit
            ov.write_text(orig_ov.replace(".", "..", 1), encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any(".." in e for e in errors))
            ov.write_text(orig_ov, encoding="utf-8")

            # 4. Stale V3 square size fails audit
            v3 = base / "manual/layer/V3.md"
            orig_v3 = v3.read_text(encoding="utf-8")
            v3w = f"{spec28['rules']['V3.W'][-1]:g}"
            v3.write_text(orig_v3.replace(v3w, "0.048"), encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("V3" in e for e in errors))
            v3.write_text(orig_v3, encoding="utf-8")

            # 5. Stale MOS PCell default L=0.2u fails audit
            nch = base / "manual/pcell/nch.md"
            orig_nch = nch.read_text(encoding="utf-8")
            nch.write_text(orig_nch.replace("l=0.028u", "l=0.2u"), encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("pcell/nch.md" in e for e in errors))
            nch.write_text(orig_nch, encoding="utf-8")

            # 6. Stale MOM example capacitance fails audit
            mom_md = base / "manual/model/mom.md"
            orig_mom = mom_md.read_text(encoding="utf-8")
            mom_c1 = f"{3.0 * (4.0 - geom.metrics(spec28)['mom_fw']) * 0.2:g}"
            mom_md.write_text(orig_mom.replace(mom_c1, "2.16"), encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("model/mom.md" in e for e in errors))
            mom_md.write_text(orig_mom, encoding="utf-8")

            # 7. Stale four-controls claim fails audit
            val_md = base / "manual/validation.md"
            orig_val = val_md.read_text(encoding="utf-8")
            val_md.write_text(orig_val + "\nfour negative controls\n", encoding="utf-8")
            errors, _ = manual.audit(base / "manual", spec28)
            self.assertTrue(any("validation.md" in e for e in errors))
            val_md.write_text(orig_val, encoding="utf-8")

    def test_manual_adapt_passage_for_scaled_node(self):
        mock28 = cli.PDKS / "mock28"
        if not mock28.is_dir():
            return
        spec28 = load(mock28 / "requests")
        mini_passages = manual.sections(self.mini / "manual")
        with tempfile.TemporaryDirectory() as tmp:
            pdk = Path(tmp) / "mock28"
            shutil.copytree(mock28 / "manual", pdk / "manual")
            for kind, name, _, _ in manual.inventory(spec28):
                key = manual.asset(kind, name)
                adapted = manual._adapt_passage(
                    kind, name, mini_passages[key], "mock28", spec28
                )
                dest = pdk / "manual" / f"{key}.md"
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(adapted + "\n", encoding="utf-8")
            errors, _ = manual.audit(pdk / "manual", spec28)
            self.assertEqual(errors, [])

    def test_e2e_assets_fail_closed_post_verification(self):
        def make_png_with_text(chunks):
            def chunk(ctype, body):
                crc = zlib.crc32(ctype + body) & 0xFFFFFFFF
                return struct.pack(">I", len(body)) + ctype + body + struct.pack(">I", crc)

            ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
            idat = zlib.compress(b"\x00\x00\x00\x00")
            raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            for k, v in chunks.items():
                raw += chunk(b"tEXt", k.encode("latin1") + b"\x00" + v.encode("latin1"))
            raw += chunk(b"IDAT", idat) + chunk(b"IEND", b"")
            return raw

        with tempfile.TemporaryDirectory() as tmp:
            pdk = Path(tmp) / "demo"
            e2e = pdk / "manual/e2e"
            e2e.mkdir(parents=True)
            plain = make_png_with_text({"Software": "Matplotlib"})
            for fn in capture.E2E_ASSETS:
                (e2e / fn).write_bytes(plain)

            # Without verified post metadata: never claim pre- and post-layout
            groups = {g["id"]: g for g in manual.e2e_assets(pdk)}
            for gid in ("ota5t", "ring5"):
                self.assertFalse(groups[gid]["post_verified"])
                wf_cap = groups[gid]["images"][-1]["caption"]
                self.assertNotIn("pre- and post-layout", wf_cap)
                self.assertIn("pre-layout", wf_cap)

            # Explicit pre_only metadata: still never claim pre- and post-layout
            pre_only = make_png_with_text({"opdk_sim": "pre_only"})
            (e2e / "ota5_waveforms.png").write_bytes(pre_only)
            groups = {g["id"]: g for g in manual.e2e_assets(pdk)}
            self.assertFalse(groups["ota5t"]["post_verified"])

            # Verified pre+post metadata on both ota5 and ring5: enables pre- and post-layout
            pre_post = make_png_with_text({"opdk_sim": "pre+post"})
            (e2e / "ota5_waveforms.png").write_bytes(pre_post)
            (e2e / "ring5_waveforms.png").write_bytes(pre_post)
            groups = {g["id"]: g for g in manual.e2e_assets(pdk)}
            for gid in ("ota5t", "ring5"):
                self.assertTrue(groups[gid]["post_verified"])
                wf_cap = groups[gid]["images"][-1]["caption"]
                self.assertIn("pre- and post-layout", wf_cap)
                self.assertIn("pre- and post-layout", groups[gid]["description"])

    def test_portal_display_packet_count_dynamic(self):
        # Trim M3/V2/M4/V3 from a copy of mini spec -> packet count should drop dynamically from 27 to 19
        spec = json.loads(json.dumps(self.spec))
        drop_layers = {"M3", "V2", "M4", "V3"}
        spec["layers"] = [ly for ly in spec["layers"] if ly not in drop_layers]
        for ly in drop_layers:
            spec["technology"]["display"].pop(ly, None)
            spec["technology"]["routes"].pop(ly, None)
        spec["technology"]["vias"].pop("VIA23", None)
        spec["technology"]["vias"].pop("VIA34", None)
        spec["rules"] = {
            k: v
            for k, v in spec["rules"].items()
            if not (set(v[1 : (3 if v[0] == "disjoint" else -1)]) & drop_layers)
        }
        for req in spec["history"].values():
            if "layers" in req:
                req["layers"] = [ly for ly in req["layers"] if ly not in drop_layers]
            if "rules" in req:
                req["rules"] = {k: v for k, v in req["rules"].items() if k in spec["rules"]}
        expected_pkts = len(display.from_spec(spec, "mini")["entries"])
        self.assertNotEqual(expected_pkts, 27)
        texts = manual.sections(self.mini / "manual")
        svgs = portal.render_qa_svgs(self.mini, spec)
        self.assertEqual(len(svgs), len(manual.QA_VISUALS))
        self.assertNotIn("M3 (V)", svgs["technology.svg"])
        self.assertIn("M1 (V)", svgs["technology.svg"])
        self.assertIn("M2 (H)", svgs["technology.svg"])
        html = portal.render_html(self.mini, spec, texts)
        self.assertIn(f"Display Packet Legend ({expected_pkts} display packets", html)
        self.assertNotIn("Display Packet Legend (27 display packets", html)

    def test_qa_chapter_and_svgs_all_pdks_and_fail_closed(self):
        expected_svgs = [fn for _, fn, _, _ in manual.QA_VISUALS]
        self.assertEqual(len(expected_svgs), 10)
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk = cli.PDKS / name
            if not pdk.is_dir():
                continue
            with self.subTest(pdk=name):
                spec = load(pdk / "requests")
                errors, texts = manual.audit(pdk / "manual", spec)
                self.assertEqual(errors, [])
                doc = manual.document(pdk, spec, texts)
                qa_sec = next(s for s in doc["sections"] if s["id"] == "qa")
                qa_data = qa_sec["qa"]
                self.assertTrue(qa_data["full_suite"])
                self.assertEqual(len(qa_data["domains"]), 8)
                self.assertEqual(len(qa_data["visuals"]), 10)
                self.assertGreater(qa_data["total_cases"], 400)
                md = manual.render(pdk, spec, texts)
                html = portal.render_html(pdk, spec, texts)
                self.assertIn("## 10. Quality Assurance (QA) and Measured Results", md)
                self.assertIn("### QA Verification Architecture and Domain Summary", md)
                self.assertIn("### QA Domain Verification Diagrams", md)
                self.assertIn("### End-to-End Circuit Quantitative Results", md)
                for fn in expected_svgs:
                    rel = f"manual/qa/{fn}"
                    svg_path = pdk / rel
                    self.assertTrue(svg_path.is_file(), f"missing {name}/{rel}")
                    manual.svg_check(svg_path, f"qa/{Path(fn).stem}", None)
                    self.assertIn(rel, md)
                    self.assertIn(rel, html)
                    self.assertNotIn("<!DOCTYPE", svg_path.read_text(encoding="utf-8"))
                if name == "mini":
                    # mini embeds checked-in measured OTA5 verification.json across MD, HTML, and SVG
                    ver = json.loads((pdk / "qa/e2e/ota5t/verification.json").read_text(encoding="utf-8"))
                    tot_ff = f"{ver['pex']['total_ff']:.2f}"
                    tt_gain = f"{ver['pre']['tt']['gain_dB']:.2f}"
                    inp_ff = f"{ver['pex']['nets']['INP']['c_ff']:.3f}"
                    self.assertIsNotNone(qa_data["ota5"])
                    self.assertEqual(qa_data["ota5"]["lvs"], "CORRECT")
                    self.assertEqual(qa_data["ota5"]["controls_passed"], 5)
                    ota_svg = (pdk / "manual/qa/e2e_ota5.svg").read_text(encoding="utf-8")
                    for needle in ("44/44 Clean", "CORRECT", tot_ff, inp_ff, "PASS · small_r"):
                        self.assertIn(needle, ota_svg)
                    for needle in (f"{tot_ff} fF", tt_gain, "44/44", "CORRECT"):
                        self.assertIn(needle, md)
                        self.assertIn(needle, html)
                    self.assertIn("44/44 clean", md)

        # Fail-closed check: missing or corrupted manual/qa/*.svg fails manual.audit() and health.static()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "mini"
            cli.example.unpack(self.mini, copy)
            (copy / "manual/qa/drc.svg").write_text("<svg>broken", encoding="utf-8")
            (copy / "manual/qa/overview.svg").unlink()
            errors, _ = manual.audit(copy / "manual", self.spec)
            self.assertTrue(any("qa/drc.svg" in e for e in errors))
            self.assertTrue(any("qa/overview.svg" in e for e in errors))
            with tempfile.TemporaryDirectory() as stage:
                cli.generate(self.spec, "mini", Path(stage))
                rows = health.static(copy, self.spec, Path(stage))
                qa_rows = [r for r in rows if r["check"] == "manual.qa"]
                self.assertEqual(len(qa_rows), 1)
                self.assertEqual(qa_rows[0]["status"], "fail")
                self.assertIn("qa/overview.svg", qa_rows[0]["detail"])

    def test_portal_calculator_matches_geom_all_nodes(self):
        node_bin = shutil.which("node")
        for name in ("mini", "mock180", "mock130", "mock90", "mock65", "mock40", "mock28"):
            pdk = cli.PDKS / name
            if not pdk.is_dir():
                continue
            spec = load(pdk / "requests")
            m = geom.metrics(spec)
            texts = manual.sections(pdk / "manual")
            html = portal.render_html(pdk, spec, texts)
            opdk_m = re.search(r"const OPDK = (\{.*?\});", html)
            self.assertIsNotNone(opdk_m)
            opdk = json.loads(opdk_m.group(1))
            self.assertEqual(opdk["metrics"]["grid"], m["grid"])
            self.assertEqual(opdk["metrics"]["po_w"], m["po_w"])
            self.assertEqual(opdk["metrics"]["mom_fw"], m["mom_fw"])
            self.assertNotIn("OPDK.resistors.rpoly", html)
            self.assertNotIn("OPDK.capacitors.mom", html)
            if not node_bin:
                continue
            js = f"""
const OPDK = {opdk_m.group(1)};
const m = OPDK.metrics;
const snap = v => Math.round(Math.round(v / m.grid) * m.grid * 1e9) / 1e9;
const ctCount = (span, enc) => Math.max(1, Math.floor((span - 2 * enc + m.ct_s + 1e-9) / m.ct_pitch));
const w = snap(2.0), l = snap(m.po_w), nf = 2, wf = snap(w / nf);
const nct = ctCount(wf, m.od_enc_ct);
const odLen = 2 * m.sd_end + nf * l + (nf - 1) * m.sd_mid;
const nPadX = m.has_implants ? m.np_enc_od : 0;
const nPadY = Math.max(nPadX, m.po_ext_od);
const pPadX = Math.max(m.nw_enc_od, m.has_implants ? m.pp_enc_od : 0);
const pPadY = Math.max(pPadX, m.po_ext_od);
const rdef = OPDK.resistors[Object.keys(OPDK.resistors)[0]];
const rsh = rdef.sheet * OPDK.corner_r.tt;
const r = rsh * 4.0 / 1.0;
const cdef = OPDK.capacitors[Object.keys(OPDK.capacitors)[0]];
const cap3 = 3 * (4 - 1) * (4.0 - m.mom_fw) * cdef.edge_ff_um;
const span = 4 * m.mom_pitch - m.mom_fw;
const height = 4.0 + 3 * m.mom_fw;
console.log(JSON.stringify({{
  wf, nct, odLen,
  nBoxX: odLen + 2 * nPadX, nBoxY: wf + 2 * nPadY,
  pBoxX: odLen + 2 * pPadX, pBoxY: wf + 2 * pPadY,
  r, cap3, span, height
}}));
"""
            got = json.loads(subprocess.check_output([node_bin, "-e", js], text=True))
            n_boxes, _, mos_info = geom.mos_layout(spec, "n", None, 2.0, m["po_w"], 2)
            p_boxes, _, _ = geom.mos_layout(spec, "p", None, 2.0, m["po_w"], 2)
            _, _, mom_info = geom.mom_layout(spec, "MOM", 4.0, 4, 1, 3)
            self.assertAlmostEqual(got["wf"], mos_info["wf"], places=9)
            self.assertEqual(got["nct"], mos_info["nct"])
            self.assertAlmostEqual(got["odLen"], mos_info["od_len"], places=9)
            self.assertAlmostEqual(
                got["nBoxX"],
                max(b[3] for b in n_boxes) - min(b[1] for b in n_boxes),
                places=9,
            )
            self.assertAlmostEqual(
                got["nBoxY"],
                max(b[4] for b in n_boxes) - min(b[2] for b in n_boxes),
                places=9,
            )
            self.assertAlmostEqual(
                got["pBoxX"],
                max(b[3] for b in p_boxes) - min(b[1] for b in p_boxes),
                places=9,
            )
            self.assertAlmostEqual(
                got["pBoxY"],
                max(b[4] for b in p_boxes) - min(b[2] for b in p_boxes),
                places=9,
            )
            self.assertAlmostEqual(got["r"], 400.0, places=9)
            self.assertAlmostEqual(
                got["cap3"],
                9.0 * (4.0 - m["mom_fw"]) * spec["capacitors"]["mom"]["edge_ff_um"],
                places=9,
            )
            self.assertAlmostEqual(got["span"], mom_info["span"], places=9)
            self.assertAlmostEqual(got["height"], mom_info["top_y"], places=9)


if __name__ == "__main__":
    unittest.main()
