import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from subprocess import CompletedProcess

from sdk import __main__ as cli, health


class HealthTests(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pdk = self.root / "pdks/mini"
        home = patch.dict("os.environ", HOME=str(self.root))
        home.start()
        self.addCleanup(home.stop)
        cli.example.unpack(cli.PDKS / "mini", self.pdk)
        self.spec = cli.load(self.pdk / "requests")
        for k, v in (("ROOT", self.root), ("PDKS", self.pdk.parent)):
            m = patch.object(cli, k, v)
            m.start()
            self.addCleanup(m.stop)

    def query(self, action, *extra, fail=False):
        buf = io.StringIO()
        with patch(
            "sys.argv", ["sdk", action, "mini", "--json", *extra]
        ), redirect_stdout(buf):
            if fail:
                with self.assertRaises(SystemExit) as error:
                    cli.main()
                self.assertEqual(error.exception.code, 1)
            else:
                cli.main()
        return json.loads(buf.getvalue())

    def test_device_and_rule_filters(self):
        result = self.query("coverage", "--device", "mom")
        self.assertEqual(list(result["devices"]), ["mom"])
        self.assertEqual(
            result["devices"]["mom"]["parameters"]["m"]["netlist"], "nfinger"
        )
        self.assertEqual({r["scope"] for r in result["rows"]}, {"mom"})
        rules = self.query("coverage", "--drc", "--missing")
        self.assertEqual(len(rules["rows"]), len(self.spec["rules"]))
        self.assertTrue(all(r["status"] == "untested" for r in rules["rows"]))
        self.assertFalse(self.query("consistency", "--missing")["rows"])

    def test_document_and_version(self):
        old = self.query("audit")
        (self.pdk / "manual/drc/M2.S.svg").unlink()
        current = self.query("audit", "--missing", fail=True)
        self.assertNotEqual(old["revision"], current["revision"])
        self.assertTrue(any("M2.S.svg" in r["detail"] for r in current["rows"]))
        self.assertFalse((cli.state(self.pdk) / "verified").exists())

    def test_stale_or_incomplete_acceptance(self):
        result = self.query("audit")
        rev = result["revision"]
        dest = cli.state(self.pdk) / "verified" / rev
        stage = dest / "generated"
        cli.generate(self.spec, "mini", stage)
        cli.write(stage / "gate.json", health.gate_inputs(self.root, self.pdk))
        cli.write(
            dest / "report.json",
            dict(pdk="mini", revision=rev, status="PASS", preflight={"unit_tests": 1}),
        )
        (dest.parent / "ACCEPTED").write_text(rev)
        self.assertIn("fail", self.query("coverage", "--gate", fail=True)["summary"])
        (stage / "build.il").write_text("")
        self.assertEqual(self.query("audit", fail=True)["evidence"], "corrupted acceptance snapshot")
        (self.pdk / "manual/overview.md").write_text("test")
        self.assertEqual(set(self.query("coverage", "--gate")["summary"]), {"untested"})

    def test_direct_gate_must_pass_units(self):
        pointer = cli.state(self.pdk) / "verified/ACCEPTED"
        pointer.parent.mkdir(parents=True)
        pointer.write_text("old")
        for code, stderr in [(1, "FAILED"), (0, "Ran 0 tests in 0s")]:
            with patch("sys.argv", ["sdk", "gate", "mini"]), patch.object(
                cli.subprocess,
                "run",
                return_value=CompletedProcess([], code, "", stderr),
            ), patch.object(cli, "run") as run:
                with redirect_stderr(io.StringIO()), self.assertRaisesRegex(
                    ValueError, "unit tests"
                ):
                    cli.main()
                run.assert_not_called()
                self.assertEqual(pointer.read_text(), "old")

    def test_custom_pdk_audit_without_benchmarks(self):
        from sdk import manual

        custom = self.root / "pdks/custom"
        cli.example.unpack(cli.PDKS / "mini", custom)
        req = custom / "requests/30-corners.json"
        data = json.loads(req.read_text())
        data.pop("benchmarks", None)
        req.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        spec = cli.load(custom / "requests")
        for kind, name, _, _ in manual.inventory(spec):
            md = custom / "manual" / (manual.asset(kind, name) + ".md")
            if md.is_file():
                md.write_text(
                    manual._adapt_passage(kind, name, md.read_text(), "custom", spec),
                    encoding="utf-8",
                )
        manual.generate_qa_svgs(custom, spec)
        for action, extra in [("audit", ()), ("coverage", ("--device", "nch"))]:
            buf = io.StringIO()
            with patch(
                "sys.argv", ["sdk", action, "custom", "--json", *extra]
            ), redirect_stdout(buf):
                cli.main()
            result = json.loads(buf.getvalue())
            self.assertEqual(result["pdk"], "custom")
            self.assertEqual(result["evidence"], "not accepted")
            if action == "audit":
                (rel,) = [r for r in result["rows"] if r["check"] == "release"]
                self.assertEqual((rel["status"], rel["category"]), ("untested", "gap"))

    def test_unmatched_manual_error_never_swallowed(self):
        with tempfile.TemporaryDirectory() as stage:
            cli.generate(self.spec, "mini", Path(stage))
            with patch.object(
                health.manual,
                "audit",
                return_value=(["PDK.md — unexpected unprefixed failure"], {}),
            ):
                rows = health.static(self.pdk, self.spec, Path(stage))
        catchall = [r for r in rows if r["check"] == "manual.other"]
        self.assertEqual(len(catchall), 1)
        self.assertEqual(catchall[0]["status"], "fail")
        self.assertIn("unexpected unprefixed failure", catchall[0]["detail"])

    def test_gate_inputs_binds_pdf_and_illustrators(self):
        tools_dir = self.root / "tools"
        tools_dir.mkdir(exist_ok=True)
        (tools_dir / "illustrate_mini.py").write_text("# mini\n")
        (tools_dir / "illustrate_symbols.py").write_text("# sym\n")
        (self.pdk / "pdk.json").write_text("{}\n")
        (self.pdk / "PDK.pdf").write_bytes(b"%PDF-1.4\n")
        full = health.gate_inputs(self.root, self.pdk, portable=False)["files"]
        port = health.gate_inputs(self.root, self.pdk, portable=True)["files"]
        for key in ("example/PDK.pdf", "tools/illustrate_mini.py", "tools/illustrate_symbols.py"):
            self.assertIn(key, full)
            self.assertNotIn(key, port)

    def test_runtime_surfaces_ted_verify_status(self):
        devs = health.consistency.definitions(self.spec)
        # 1. No report -> untested gate row
        rows_empty = health.runtime(self.spec, devs, {}, "mini")
        (ted_row,) = [r for r in rows_empty if r["check"] == "ted.verify"]
        self.assertEqual((ted_row["status"], ted_row["category"]), ("untested", "gate"))

        # 2. Report present without ted_verify -> explicit gap
        rows_gap = health.runtime(self.spec, devs, {"pdk": "mini", "preflight": {}}, "mini")
        (ted_row,) = [r for r in rows_gap if r["check"] == "ted.verify"]
        self.assertEqual((ted_row["status"], ted_row["category"]), ("untested", "gap"))

        # 3. Report with failing ted_verify -> fail gate
        rows_fail = health.runtime(
            self.spec,
            devs,
            {"pdk": "mini", "preflight": {"ted_verify": {"ok": False, "checks": {}}}, "artifacts": {}},
            "mini",
        )
        (ted_row,) = [r for r in rows_fail if r["check"] == "ted.verify"]
        self.assertEqual((ted_row["status"], ted_row["category"]), ("fail", "gate"))

        # 4. Report with passing ted_verify and artifact -> pass gate
        rows_pass = health.runtime(
            self.spec,
            devs,
            {
                "pdk": "mini",
                "preflight": {"ted_verify": {"ok": True, "checks": {"ota5": {"ok": True}}}},
                "artifacts": {"ted-verify.json": "abc"},
            },
            "mini",
        )
        (ted_row,) = [r for r in rows_pass if r["check"] == "ted.verify"]
        self.assertEqual((ted_row["status"], ted_row["category"]), ("pass", "gate"))

        # 5. Explicit skipped_no_runtime -> untested gap (never silently passing)
        rows_skip = health.runtime(
            self.spec,
            devs,
            {
                "pdk": "mini",
                "preflight": {"ted_verify": {"status": "skipped_no_runtime", "ok": None}},
                "artifacts": {},
            },
            "mini",
        )
        (ted_row,) = [r for r in rows_skip if r["check"] == "ted.verify"]
        self.assertEqual((ted_row["status"], ted_row["category"]), ("untested", "gap"))
        self.assertIn("local TED runtime not detected", ted_row["detail"])

    def test_runtime_surfaces_epdk_verify_status(self):
        devs = health.consistency.definitions(self.spec)
        # 1. No report -> untested gate row
        rows_empty = health.runtime(self.spec, devs, {}, "mini")
        (ep_row,) = [r for r in rows_empty if r["check"] == "epdk.verify"]
        self.assertEqual((ep_row["status"], ep_row["category"]), ("untested", "gate"))

        # 2. Report present without epdk_verify -> explicit gap
        rows_gap = health.runtime(self.spec, devs, {"pdk": "mini", "preflight": {}}, "mini")
        (ep_row,) = [r for r in rows_gap if r["check"] == "epdk.verify"]
        self.assertEqual((ep_row["status"], ep_row["category"]), ("untested", "gap"))

        # 3. Report with failing epdk_verify -> fail gate
        rows_fail = health.runtime(
            self.spec,
            devs,
            {"pdk": "mini", "preflight": {"epdk_verify": {"ok": False, "checks": {}}}, "artifacts": {}},
            "mini",
        )
        (ep_row,) = [r for r in rows_fail if r["check"] == "epdk.verify"]
        self.assertEqual((ep_row["status"], ep_row["category"]), ("fail", "gate"))

        # 4. Report with passing epdk_verify and artifact -> pass gate
        rows_pass = health.runtime(
            self.spec,
            devs,
            {
                "pdk": "mini",
                "preflight": {"epdk_verify": {"ok": True, "checks": {"rce_pex": {"ok": True}}}},
                "artifacts": {"epdk-verify.json": "abc"},
            },
            "mini",
        )
        (ep_row,) = [r for r in rows_pass if r["check"] == "epdk.verify"]
        self.assertEqual((ep_row["status"], ep_row["category"]), ("pass", "gate"))

        # 5. Explicit skipped_no_runtime -> untested gap
        rows_skip = health.runtime(
            self.spec,
            devs,
            {
                "pdk": "mini",
                "preflight": {"epdk_verify": {"status": "skipped_no_runtime", "ok": None}},
                "artifacts": {},
            },
            "mini",
        )
        (ep_row,) = [r for r in rows_skip if r["check"] == "epdk.verify"]
        self.assertEqual((ep_row["status"], ep_row["category"]), ("untested", "gap"))
        self.assertIn("local Empyrean", ep_row["detail"])
