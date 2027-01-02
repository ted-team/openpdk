"""Static inventory and evidence from the exact accepted revision."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile

from . import consistency, delivery, epdk, manual, ota, technology, ted_pdk
from .build import generate
from .workspace import state
from .rules import boundaries
from .spec import check, local_mock


def gate_inputs(root, pdk, *, portable=False):
    hashes = {
        "delivery/" + key: hashlib.sha256(file.read_bytes()).hexdigest()
        for key, file in delivery.inventory(pdk).items()
    }
    if not portable:
        for rel in sorted(ota.NATIVE):
            if (pdk / rel).is_file():
                hashes["oa/" + rel] = hashlib.sha256(
                    (pdk / rel).read_bytes()
                ).hexdigest()
        library = delivery.oa_dir(pdk) / pdk.name
        for pattern in ("tech.db", ".oalib", "*/data.dm", "*/*/*.oa", "*/*/master.tag"):
            for f in library.glob(pattern):
                hashes["oa/" + f.relative_to(library).as_posix()] = hashlib.sha256(
                    f.read_bytes()
                ).hexdigest()
        epdk_lib = delivery.epdk_dir(pdk) / pdk.name
        if epdk_lib.is_dir():
            for pattern in (
                "tech.db",
                ".oalib",
                f".pcpcell_{pdk.name}.zip",
                "*/data.dm",
                "*/*/*.oa",
                "*/*/master.tag",
            ):
                for f in epdk_lib.glob(pattern):
                    hashes["epdk/" + f.relative_to(epdk_lib).as_posix()] = (
                        hashlib.sha256(f.read_bytes()).hexdigest()
                    )
        rce_tbl = delivery.epdk_dir(pdk) / "RCE" / f"{pdk.name}.table"
        if rce_tbl.is_file():
            hashes[f"epdk/RCE/{pdk.name}.table"] = hashlib.sha256(
                rce_tbl.read_bytes()
            ).hexdigest()
        if (pdk / "pdk.json").exists() and (pdk / "PDK.pdf").is_file():
            hashes["example/PDK.pdf"] = hashlib.sha256(
                (pdk / "PDK.pdf").read_bytes()
            ).hexdigest()
        for tool_name in ("illustrate_mini.py", "illustrate_symbols.py"):
            tool_file = root / "tools" / tool_name
            if tool_file.is_file():
                hashes["tools/" + tool_name] = hashlib.sha256(
                    tool_file.read_bytes()
                ).hexdigest()
    for label, folder, pattern in (
        ("license", root, "LICENSE"),
        ("origin", pdk, "provenance.json"),
        ("example", pdk, "pdk.json"),
        ("example", pdk, "README.md"),
        ("example", pdk, "PDK.md"),
        ("tests", root / "tests", "test*.py"),
        ("manual", pdk / "manual", "**/*"),
        ("tools", root / "tools", "accept-pdk.sh"),
        ("tools", root / "tools", "oa2epdk.py"),
    ):
        if pattern == "PDK.md" and not (pdk / "pdk.json").exists():
            continue
        for f in sorted(folder.glob(pattern)):
            if f.is_file():
                hashes[label + "/" + f.relative_to(folder).as_posix()] = hashlib.sha256(
                    f.read_bytes()
                ).hexdigest()
    return dict(mode="vlink", pdk=pdk.name, files=hashes)


def row(scope, key, status, detail, category):
    return dict(scope=scope, check=key, status=status, detail=detail, category=category)


def static(pdk, spec, folder):
    rows = [
        dict(r, category="static") for r in consistency.inspect(spec, pdk.name, folder)
    ]
    errors, _ = manual.audit(pdk / "manual", spec)
    matched = set()
    for kind, name, _, _ in manual.inventory(spec):
        key = manual.asset(kind, name)
        problems = [e for e in errors if e.startswith((key + ".md ", key + ".svg "))]
        matched.update(problems)
        scope = (
            "@rule/" + name
            if kind == "drc"
            else name
            if kind in ("pcell", "symbol", "model", "lvs")
            else "@docs/" + key
        )
        rows.append(
            row(
                scope,
                "manual." + kind,
                "fail" if problems else "pass",
                "; ".join(problems) or key,
                "manual",
            )
        )
    if manual.e2e_expected(pdk):
        problems = [e for e in errors if e.startswith("e2e/")]
        matched.update(problems)
        rows.append(
            row(
                "@docs/e2e",
                "manual.e2e",
                "fail" if problems else "pass",
                "; ".join(problems) or f"e2e ({len(manual.e2e_expected(pdk))} captures)",
                "manual",
            )
        )
    if manual.qa_expected(spec):
        problems = [e for e in errors if e.startswith("qa/")]
        matched.update(problems)
        rows.append(
            row(
                "@docs/qa",
                "manual.qa",
                "fail" if problems else "pass",
                "; ".join(problems) or f"qa ({len(manual.qa_expected(spec))} QA diagrams)",
                "manual",
            )
        )
    unmatched = [e for e in errors if e not in matched]
    if unmatched:
        rows.append(
            row(
                "@docs/other",
                "manual.other",
                "fail",
                "; ".join(unmatched),
                "manual",
            )
        )
    if spec["technology"] and spec["schematic"] and (
        delivery.ted_dir(pdk).is_dir() or (pdk / "pdk.json").is_file()
    ):
        ted_errs = ted_pdk.audit(delivery.ted_dir(pdk), spec, pdk.name)
        rows.append(
            row(
                "@ted/tpdk",
                "ted.audit",
                "fail" if ted_errs else "pass",
                "; ".join(ted_errs) or "tpdk.json and complete TED TPDK tree",
                "static",
            )
        )
    if spec["technology"] and spec["schematic"] and (
        delivery.epdk_dir(pdk).is_dir() or (pdk / "pdk.json").is_file()
    ):
        oa_root = delivery.oa_dir(pdk)
        epdk_errs = epdk.audit(
            delivery.epdk_dir(pdk), oa_dir=oa_root if oa_root.is_dir() else None
        )
        rows.append(
            row(
                "@epdk/aether",
                "epdk.audit",
                "fail" if epdk_errs else "pass",
                "; ".join(epdk_errs)
                or "epdk.json and complete Empyrean Aether ePDK tree",
                "static",
            )
        )
    return rows


def evidence(pdk, revision, digest):
    base = state(pdk) / "verified"
    pointer = base / "ACCEPTED"
    if not pointer.exists():
        return {}, "not accepted"
    if pointer.read_text().strip() != revision:
        return {}, "revision mismatch; re-run acceptance gate"
    release = base / revision
    try:
        report = json.loads((release / "report.json").read_text())
        if (
            report["status"] == "PASS"
            and report["revision"] == revision
            and report["pdk"] == pdk.name
            and digest(release / "generated") == revision
            and report["preflight"]["unit_tests"] > 0
        ):
            for path, sha in report.get("artifacts", {}).items():
                file = release / path
                check(
                    file.resolve().is_relative_to(release.resolve())
                    and hashlib.sha256(file.read_bytes()).hexdigest() == sha,
                    "artifact modified",
                )
            return report, "matched"
    except (ValueError, OSError, KeyError, TypeError):
        pass
    return {}, "corrupted acceptance snapshot"


def runtime(spec, devices, report, lib=None):
    rows = []
    pdk_name = lib or report.get("pdk", "mini")

    def observed(scope, key, ok, detail):
        status = "untested" if not report else "pass" if ok else "fail"
        rows.append(row(scope, key, status, detail, "gate"))

    if spec.get("noise"):
        nres = report.get("preflight", {}).get("spectre", {}).get("_noise", {})
        noise_ok = bool(nres) and all(
            isinstance(nres.get(k), dict) and nres[k].get("ok") is True
            for k in ("nch", "pch", *(["rpoly"] if "rpoly" in spec["resistors"] else []))
        )
        observed(
            "@pdk",
            "model.noise",
            noise_ok,
            "BSIM4 flicker/thermal noise and resistor Johnson noise Spectre verification",
        )
    if spec.get("montecarlo"):
        mcres = report.get("preflight", {}).get("spectre", {}).get("_mc", {})
        mc_ok = bool(mcres) and all(
            mcres.get(k) is True
            for k in ("nominal_ok", "process_ok", "mismatch_ok", "pelgrom_ok")
        )
        observed(
            "@pdk",
            "model.mc",
            mc_ok,
            "Spectre Monte Carlo nominal parity, global process spread, local mismatch, and Pelgrom area scaling",
        )
    if spec["technology"] and spec["schematic"]:
        from . import qa

        cases = qa.manifest(spec, pdk_name, report)
        observed(
            "@pdk",
            "qa",
            report.get("qa_cases") == len(cases)
            and "qa-results.json" in report.get("artifacts", {})
            and all(v["status"] == "pass" for v in cases.values()),
            "per-case QA plan and measured evidence",
        )
    v = report.get("vlink", {})
    native = report.get("schematic", {})
    for name in devices:
        pair = [v.get("instances", {}).get(f"I_{name}_{i}", {}) for i in (0, 1)]
        observed(
            name,
            "oa.layout",
            all(i.get("cell") == name and i.get("geometry_um") for i in pair)
            and v.get("instance_stages") == ["acceptance", "edited", "restored"],
            "default and modified geometry, edit, and restore",
        )
        observed(
            name,
            "layout.pin",
            all(
                set(i.get("pins", {})) == set(devices[name]["layout_terminals"])
                for i in pair
            ),
            "OA physical layout pins and terminals (PMOS with NW bulk; NMOS via external PTAP)",
        )
        curves = report.get("characterization", {}).get(name, {})
        observed(
            name,
            "characterization",
            set(curves) == set(spec["corners"])
            and all(
                point.get("points", 0) > 0
                and point.get("csv")
                and point.get("svg")
                and all(
                    f in report.get("artifacts", {})
                    for f in point["csv"] + point["svg"]
                )
                for point in curves.values()
            ),
            "27 C per-corner curves, derivatives, and regression anchors"
            if "bsim4" in spec["corners"]["tt"]
            else "27 C per-corner curves vs analytical formula",
        )
        cells = [k for k, devs in v.get("devices_by_cell", {}).items() if name in devs]
        observed(
            name,
            "oa.netlist",
            bool(cells)
            and all(
                {"cdl", "json"} <= set(v.get("schematic_exports", {}).get(k, []))
                for k in cells
            ),
            "vlink JSON/CDL vs OA connectivity comparison",
        )
        observed(
            name,
            "native.tt",
            bool(cells) and all(native.get("tt", {}).get(k) for k in cells),
            "OCEAN, SI, and Spectre TT circuit verification",
        )

        def measured(cell, corner):
            if cell.startswith("inv_"):
                timing = report.get("delay", {}).get(cell[4:], {}).get(corner, {})
                return {
                    "pre_ps",
                    "post_ps",
                    "rise_pre_ps",
                    "rise_post_ps",
                } <= timing.keys()
            if devices[name]["kind"] in ("pnp", "npn"):
                return report.get("ic_uA", {}).get(cell, {}).get(corner, 0) > 0
            metric = (
                "resistance_ohm" if devices[name]["kind"] == "r" else "capacitance_ff"
            )
            return report.get(metric, {}).get(cell, {}).get(corner, 0) > 0

        for corner in spec["corners"]:
            observed(
                name,
                "fixture." + corner,
                bool(cells) and all(measured(cell, corner) for cell in cells),
                "Spectre fixed-fixture electrical regression",
            )
    if spec["technology"] and spec["schematic"]:
        for cell, _ in technology.placements(spec):
            observed(
                "@circuit/" + cell,
                "exports",
                v.get("devices_by_cell", {}).get(cell)
                and native.get("tt", {}).get(cell)
                and {"json", "cdl"}
                <= set(v.get("schematic_exports", {}).get(cell, [])),
                "schematic exports and native electrical verification",
            )
        for layer in spec["layers"]:
            count = v.get("gds", {}).get(layer, 0)
            observed(
                "@layer/" + layer,
                "gds",
                count > 0
                and report.get("gds", {}).get("rectangles", {}).get(layer) == count,
                "GDS round-trip and per-layer vlink check",
            )
    for key, expected in boundaries(spec).items():
        observed(
            "@rule/" + key,
            "boundary",
            report.get("rules", {}).get(key) == expected,
            "rule boundary probes (below, equal, above)",
        )
    cal = report.get("calibre", {})
    mos_names = [f"{pol}ch" + ("" if vt == "svt" else f"_{vt}") for vt in spec["mos"] for pol in ("n", "p")]
    standalone_mos = cal.get("standalone_mos", {})
    observed(
        "@pdk",
        "calibre.drc",
        cal.get("drc")
        == dict.fromkeys(("below", "equal", "above", "stream"), len(spec["rules"])),
        "Calibre boundary probes and full Stream layout",
    )
    observed(
        "@pdk",
        "calibre.lvs",
        cal.get("lvs") == [cell for cell, _ in technology.placements(spec)]
        and len(cal.get("rejected", []))
        == 1 + len(spec["resistors"]) + len(spec["capacitors"]) + len(spec.get("bjt", {}))
        and (
            cal.get("tap_rejected") is True
            if "NP" in spec["layers"] and "PP" in spec["layers"]
            else True
        )
        and all(
            standalone_mos.get(d, {}).get("lvs_ok") is True
            and standalone_mos.get(d, {}).get("ports") == [4, 4]
            for d in mos_names
        ),
        "Calibre physical-bulk LVS, standalone 4-port MOS PCells, parallel multi-finger merge, and parameter/missing-tap controls",
    )
    observed(
        "@pdk",
        "calibre.pex",
        all(
            cal.get(case, {}).get(k, 0) > 0
            for case in ("pex", "pex_via")
            for k in ("cap_ff", "res_ohm")
        )
        and all(
            standalone_mos.get(d, {}).get("pex_ok") is True
            and standalone_mos.get(d, {}).get("spectre_ok") is True
            for d in mos_names
        ),
        "Calibre 3-stage xRC, RC delta, and standalone 4-port MOS post-layout Spectre verification",
    )
    graph = report.get("connectivity", {})
    mirror = report.get("mirror", {})
    observed(
        "@pdk",
        "lvs",
        graph.get("lvs") == "PASS"
        and set(mirror.get("detected", [])) == {"short", "body_error", "gate_open"}
        and set(mirror.get("devices", {})) == {"Mref", "Mout"},
        "cross-library current mirror, named-instance connectivity, and open/short/bulk controls",
    )
    observed(
        "@pdk",
        "pex",
        all(
            graph.get(k, 0) > 0 and mirror.get("pex", {}).get(k, 0) > 0
            for k in ("r_ohm", "cg_ff", "cc_ff")
        )
        and all(
            set(mirror.get("corners", {}).get(c, {})) == {"pre", "post"}
            for c in spec["corners"]
        ),
        "M1/V1/M2 segmented RC, coupling benchmark, and current mirror pre/post simulation",
    )
    if spec["technology"] and spec["schematic"]:
        ted_v = report.get("preflight", {}).get("ted_verify")
        if not report:
            observed(
                "@ted/tpdk",
                "ted.verify",
                False,
                "TED runtime hardware verification (GDS/DRC/LVS/OA PCell/Spectre)",
            )
        elif (
            ted_v is not None
            and not (isinstance(ted_v, dict) and ted_v.get("status") == "skipped_no_runtime")
        ):
            ted_ok = (
                isinstance(ted_v, dict)
                and ted_v.get("ok") is True
                and "ted-verify.json" in report.get("artifacts", {})
                and bool(ted_v.get("checks"))
                and all(
                    isinstance(v, dict) and v.get("ok") is True
                    for v in ted_v["checks"].values()
                )
            )
            observed(
                "@ted/tpdk",
                "ted.verify",
                ted_ok,
                "TED runtime hardware verification (GDS/DRC/LVS/OA PCell/Spectre)",
            )
        else:
            rows.append(
                row(
                    "@ted/tpdk",
                    "ted.verify",
                    "untested",
                    "local TED runtime not detected during gate; TED hardware verification skipped",
                    "gap",
                )
            )
        epdk_v = report.get("preflight", {}).get("epdk_verify")
        if not report:
            observed(
                "@epdk/aether",
                "epdk.verify",
                False,
                "Empyrean Aether / ALPS / Argus / RCExplorer (RCE) hardware verification",
            )
        elif (
            epdk_v is not None
            and not (isinstance(epdk_v, dict) and epdk_v.get("status") == "skipped_no_runtime")
        ):
            epdk_ok = (
                isinstance(epdk_v, dict)
                and epdk_v.get("ok") is True
                and "epdk-verify.json" in report.get("artifacts", {})
                and bool(epdk_v.get("checks"))
                and all(
                    isinstance(v, dict) and v.get("ok") is True
                    for v in epdk_v["checks"].values()
                )
            )
            observed(
                "@epdk/aether",
                "epdk.verify",
                epdk_ok,
                "Empyrean Aether / ALPS / Argus / RCExplorer (RCE) hardware verification",
            )
        else:
            rows.append(
                row(
                    "@epdk/aether",
                    "epdk.verify",
                    "untested",
                    "local Empyrean Aether/ALPS/Argus/RCE runtime not detected during gate; ePDK verification skipped",
                    "gap",
                )
            )
    release = report.get("preflight", {}).get("distribution", {})
    if local_mock(pdk_name):
        preflight = report.get("preflight", {})
        observed(
            "@pdk",
            "release",
            preflight.get("license") == "MIT" and preflight.get("local_rebuild"),
            "MIT provenance manifest, definition digest, and standalone rebuild",
        )
    elif release or pdk_name == "mini":
        observed(
            "@pdk",
            "release",
            release.get("license") == "MIT"
            and release.get("rebuilt")
            and release.get("sha256") == report.get("artifacts", {}).get("source.zip"),
            "mini source whitelist, MIT source ZIP, and isolated directory rebuild",
        )
    else:
        rows.append(row("@pdk", "release", "untested", "no distribution provenance declared for this PDK", "gap"))
    return rows


def command(pdk, spec, args, root, digest, write):
    devices = consistency.definitions(spec)
    if args.device:
        check(args.device in devices, "unknown device " + args.device)
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        generate(spec, pdk.name, stage)
        rows = static(pdk, spec, stage)
        write(stage / "gate.json", gate_inputs(root, pdk))
        revision = digest(stage)
        report, state = evidence(pdk, revision, digest)
    if args.action == "consistency":
        rows = [r for r in rows if r["category"] == "static"]
    else:
        rows.extend(runtime(spec, devices, report, pdk.name))
        if state == "corrupted acceptance snapshot":
            rows.append(row("@pdk", "snapshot", "fail", state, "gate"))
    if args.device:
        rows = [r for r in rows if r["scope"] == args.device]
        devices = {args.device: devices[args.device]}
    elif getattr(args, "gate", False):
        rows = [r for r in rows if r["category"] == "gate"]
    elif getattr(args, "drc", False):
        rows = [r for r in rows if r["scope"].startswith("@rule/")]
    counts = Counter(r["status"] for r in rows)
    if args.missing:
        rows = [r for r in rows if r["status"] in ("fail", "untested")]
    if args.json:
        print(
            json.dumps(
                dict(
                    pdk=pdk.name,
                    revision=revision,
                    evidence=state,
                    summary=counts,
                    devices=devices,
                    rows=rows,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(
            pdk.name,
            revision[:12],
            state,
            " ".join(f"{k}={v}" for k, v in sorted(counts.items())),
        )
        for r in rows:
            print("{status:8} {scope:26} {check:21} {detail}".format(**r))
    if counts["fail"]:
        raise SystemExit(1)
