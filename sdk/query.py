"""Read-only inventory from a request set or a verified manifest."""
import argparse
import json
from pathlib import Path
import sys
from .workspace import state
from .spec import model, load, check

MODULES = {
    "symbol": "Schematic symbols, CDF parameters, and stop views",
    "pcell": "Devices, pins, parameters, and marker layers",
    "model": "Model parameters and process corners",
    "drc": "Rectangle rules, layers, and limits (µm)",
    "lvs": "Test-fixture device recognition and comparison criteria",
    "corner": "Corner scaling multipliers and threshold shifts",
    "layer": "OA layer numbers, GDS mappings, and display styles",
    "tech": "Manufacturing grid, routing constraints, and standard vias",
    "all": "Search across all modules",
}


def parse():
    parser = argparse.ArgumentParser(
        prog="python3 -m sdk",
        description="OpenPDK development and verification CLI",
        epilog="Layered help: query -h -> query pcell -h -> query pcell mini mom",
    )
    from . import display

    sub = parser.add_subparsers(dest="action", required=True)
    display.arguments(sub.add_parser("display", help="Generate DRF, techDisplays, and SVG display legend"))
    suite = sub.add_parser("qa", help="List bundled QA cases, run the full gate, or check current acceptance")
    suite.add_argument("pdk")
    suite.add_argument("--bundle", type=Path, help="Verify a relocated standalone delivery tree and its QA suite first")
    suite.add_argument("--oa-only", action="store_true", help="Explicitly allow an OA-only delivery tree without ted/")
    suite.add_argument("--json", action="store_true")
    actions = suite.add_mutually_exclusive_group()
    actions.add_argument("--list", action="store_true", help="List test plan only without EDA tools")
    actions.add_argument("--run", action="store_true", help="Run the full gate and verify all QA cases")
    actions.add_argument("--empyrean", action="store_true", help="Run Empyrean Aether/ALPS/Argus/RCE QA verification")
    actions.add_argument("--missing", action="store_true", help="Show non-passing items only; fail if missing or stale")
    cal = sub.add_parser("calibre", help="Generate Calibre SVRF decks or verify an OA regression directory")
    cal.add_argument("pdk")
    cal.add_argument(
        "--kind",
        choices=("all", "drc", "lvs", "pex"),
        default="all",
        help="Export a single rule kind (default: all)",
    )
    cal.add_argument("--top", default="TOP", help="Top cell name for GDS and CDL (default: TOP)")
    cal.add_argument("--out", type=Path, help="Output directory (default: under ~/.ted)")
    cal.add_argument(
        "--verify",
        type=Path,
        metavar="RUN",
        help="Run full Calibre verification against out.gds and CDL in an existing SDK run directory",
    )
    cal.add_argument(
        "--verify-mos",
        action="store_true",
        help="Run standalone 6-MOS OA PCell + mapfile strmout -> Calibre LVS/xRC -> Spectre verification",
    )
    for cmd, desc in dict(
        paths="Show local run, build, and verified state directory",
        deliver="Export a standalone Cadence/TED/ePDK/QA delivery tree (optionally compile OA)",
        reproduce="Unpack a compact PDK example independently and byte-compare deliverables and manual",
        init="Initialize a new incremental PDK from the two-transistor SVT baseline",
        add="Import a new ascending-numbered JSON request",
        check="Validate request definitions and rule boundaries",
        build="Generate offline preview artifacts",
        characterize="Run 27 C Spectre curve sweeps across all devices and corners",
        gate="Run the full vlink hardware acceptance gate (PCells, netlists, Calibre, characterization, QA)",
        test="Run batch OA and simulation regression and update verified/LATEST",
        ensure="Import a built-in device request if absent, or skip if present",
    ).items():
        p = sub.add_parser(cmd, help=desc, description=desc)
        p.add_argument("pdk", help="Target PDK name, e.g. mini")
        if cmd in ("reproduce", "deliver"):
            p.add_argument(
                "--oa", action="store_true", help="Compile the OA library with Virtuoso in an isolated directory and verify views"
            )
        if cmd == "add":
            p.add_argument("request", type=Path, help="JSON request file with ascending numeric prefix")
        if cmd == "ensure":
            p.add_argument(
                "device", choices=["mom"], type=str.lower, help="Single/multi-layer stacked MOM capacitor"
            )
            p.add_argument("--test", action="store_true", help="Run full regression whether newly added or already present")
    for action, desc in {
        "audit": "Inspect generated artifacts and manual assets, listing gaps and acceptance evidence",
        "coverage": "Inspect coverage by device, rule, or hardware gate (stale evidence counts as untested)",
        "consistency": "Cross-check device declarations against techfile, models, PCells, and schematic outputs",
    }.items():
        cmd = sub.add_parser(action, help=desc, description=desc)
        cmd.add_argument("pdk", help="Target PDK name")
        cmd.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
        cmd.add_argument("--missing", action="store_true", help="Show failed and untested rows only")
        group = cmd.add_mutually_exclusive_group()
        group.add_argument("--device", help="Exact device name, e.g. nch")
        if action == "coverage":
            group.add_argument("--gate", action="store_true", help="Show hardware gate evidence only")
            group.add_argument("--drc", action="store_true", help="Show DRC docs and boundary probes only")
    pack = sub.add_parser("package", help="Build a reproducible MIT source ZIP per provenance whitelist")
    pack.add_argument("pdk")
    pack.add_argument("destination", type=Path, help="Output ZIP file path")
    install = sub.add_parser("install", help="Verify a trusted source archive and unpack into an empty directory")
    install.add_argument("archive", type=Path)
    install.add_argument("destination", type=Path)
    doc = sub.add_parser("doc", help="Audit manual assets and assemble PDK.md (optionally emit single-source PDF / HTML)")
    doc.add_argument("pdk", help="Target PDK name")
    doc.add_argument("--check", action="store_true", help="Audit prose and figures only without writing")
    doc.add_argument("--json", action="store_true", help="Emit JSON diagnostics")
    doc.add_argument(
        "--pdf",
        nargs="?",
        const=True,
        default=False,
        type=Path,
        metavar="PATH",
        help="Render single-source PDK.pdf via headless Chromium (default: <pdk>/PDK.pdf)",
    )
    doc.add_argument(
        "--html",
        type=Path,
        metavar="PATH",
        help="Export standalone single-source interactive HTML to PATH",
    )
    srv = sub.add_parser("serve", help="Start local web documentation server and open interactive manual & PDF")
    srv.add_argument("pdk", help="Target PDK name, e.g. mini")
    srv.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    srv.add_argument("--port", type=int, default=0, help="Listen port (default: 0 for auto free port)")
    srv.add_argument("--no-browser", action="store_true", help="Serve without opening a browser")
    cap = sub.add_parser("capture", help="Capture real E2E Virtuoso schematic/layout and Spectre waveform screenshots")
    cap.add_argument("pdk", help="Target PDK name, e.g. mini")
    cap.add_argument("--out", type=Path, help="Output directory (default: <pdk>/manual/e2e)")
    cap.add_argument(
        "--backend",
        choices=("auto", "ted", "oa"),
        default="auto",
        help="E2E layout backend: auto (use TED if ted/ & runtime exist, else OA), ted, or oa",
    )
    ted = sub.add_parser("ted", help="Emit TED TPDK directly (skipping adaptation), audit offline, or run live TED verification")
    ted.add_argument("pdk", help="Target PDK name, e.g. mini")
    ted.add_argument("--out", type=Path, help="TED output directory (default: <pdk>/ted)")
    ted.add_argument("--json", action="store_true", help="Emit JSON output")
    ted_act = ted.add_mutually_exclusive_group()
    ted_act.add_argument("--check", action="store_true", help="Run offline structure and SHA-256 digest audit only")
    ted_act.add_argument("--verify", action="store_true", help="Mount live TED runtime and run GDS/DRC/LVS/OA PCell/Spectre checks")
    ep = sub.add_parser("epdk", help="Convert oa/ to Empyrean Aether ePDK, audit offline, or run live Aether/ALPS/Argus verification")
    ep.add_argument("pdk", help="Target PDK name, e.g. mini")
    ep.add_argument("--out", type=Path, help="ePDK output directory (default: <pdk>/epdk)")
    ep.add_argument("--no-compile", action="store_true", help="Emit portable ePDK text sources only (skip OA/PCM compilation)")
    ep.add_argument("--json", action="store_true", help="Emit JSON output")
    ep_act = ep.add_mutually_exclusive_group()
    ep_act.add_argument("--check", action="store_true", help="Run offline structure and SHA-256 digest audit only")
    ep_act.add_argument("--verify", action="store_true", help="Run live Empyrean Aether/PCM/gdsOut/emy2netlist/ALPS/Argus verification")
    q = sub.add_parser("query", help="Read-only module query", description="Choose a module; use `query <module> -h` for options and examples")
    kinds = q.add_subparsers(dest="module", required=True)
    for name, desc in MODULES.items():
        example = dict(drc="M1", corner="tt", layer="M1", tech="VIA12").get(name, "mom")
        k = kinds.add_parser(
            name,
            help=desc,
            description=desc,
            epilog=f"Example: python3 -m sdk query {name} mini {example} --json. Exits 1 on no match, 2 on argument/config error.",
        )
        k.add_argument("pdk", help="PDK name, e.g. mini")
        k.add_argument("term", nargs="?", default="", help="Case-insensitive name or attribute substring; omit to list all")
        k.add_argument("--exact", action="store_true", help="Match exact entry name only")
        k.add_argument("--verified", action="store_true", help="Read the latest passing snapshot instead of workspace")
        k.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
        if name == "model":
            k.add_argument("--corner", type=str.lower, help="Filter to a single corner, e.g. ff")
    argv = sys.argv[1:]
    if argv[:1] == ["help"]:
        argv = argv[1:] + ["-h"]
    if (
        not argv
        or argv in (["query"], ["display"], ["calibre"], ["qa"], ["serve"], ["capture"], ["ted"], ["epdk"])
        or (len(argv) == 2 and argv[0] == "query" and argv[1] in MODULES)
    ):
        argv += ["-h"]
    return parser.parse_args(argv)


def catalog(spec, kind, corner=None):
    if kind == "layer" and spec.get("technology"):
        from .display import from_spec

        styles = {
            r["layer"]: r
            for r in from_spec(spec, "query")["entries"]
            if r["purpose"] == "drawing"
        }
    for src, req in spec["history"].items():
        if kind == "symbol" and req.get("schematic"):
            from .schematic import devices, defaults, geometry, VIEWS

            for name, family in devices(spec):
                yield name, src, dict(
                    ports=list(geometry(family)[0]),
                    views=VIEWS,
                    cdf=dict(defaults(family, spec, name=name)),
                    model=name,
                )
        if kind == "layer":
            for layer in req.get("layers", []):
                info = dict(number=spec["layers"].index(layer) + 1)
                if spec.get("technology"):
                    gds, datatype = spec["technology"]["display"][layer][:2]
                    color, fill = styles[layer]["color"], styles[layer]["fill"]
                    info.update(
                        mapping_request=next(
                            f
                            for f, r in spec["history"].items()
                            if layer in r.get("technology", {}).get("display", {})
                        ),
                        purpose="drawing",
                        gds=gds,
                        datatype=datatype,
                        color=color,
                        fill=fill,
                    )
                yield layer, src, info
        if kind == "tech" and req.get("technology"):
            from .technology import resolve

            t = spec["technology"]
            change = req["technology"]
            if "grid_um" in change:
                yield "grid", src, dict(grid_um=t["grid_um"], dbu=t["dbu"])
            routes, vias = resolve(spec)
            for k in change.get("routes", {}):
                v = routes[k]
                yield k, src, dict(type="route", unit="um", **v)
            for k in change.get("vias", {}):
                v = vias[k]
                yield k, src, dict(type="via", unit="um", **v)
        if kind == "corner":
            for key, c in req.get("corners", {}).items():
                yield key, src, c
        if kind == "drc":
            for key, r in req.get("rules", {}).items():
                if r[0] == "disjoint":
                    yield key, src, dict(operator=r[0], layers=r[1:], min_um=None)
                else:
                    yield key, src, dict(operator=r[0], layers=r[1:-1], min_um=r[-1])
        if kind not in ("model", "lvs", "pcell"):
            continue
        for group, family, ports, recognition in [
            ("mos", "MOS", "D G S B", "OD x PO with NP/PP implants and NW polarity, Vt markers, CT/M1 connectivity, physical body taps (M1_NW/M1_SUB), and parallel multi-finger reduction"),
            ("resistors", "resistor", "A B", "PO width, RES marker with CT clearance, multi-contact end arrays, separated M1 terminals, comparing W and L"),
            (
                "capacitors",
                "MOM capacitor",
                "A B",
                "Single/multi-layer M1-M4 dual buses and interdigitated fingers, bus via arrays across stacked layers, MOM marker coverage, comparing finger length l, total fingers m, and stack count nlayer",
            ),
            (
                "bjt",
                "BJT",
                "C B E",
                "Concentric emitter/base/collector active rings with NP/PP implants, NW/DNW well isolation, BJT recognition marker (PNP/NPN), physical M1 terminals, extracted as native Q bipolar devices comparing emitter area A ($EA) with parallel bipolar reduction",
            ),
        ]:
            for key, d in req.get(group, {}).items():
                for name in (
                    [model(pol, key) for pol in "np"] if group == "mos" else [key]
                ):
                    item = dict(family=family, marker=d["marker"])
                    if kind == "pcell":
                        if group == "capacitors":
                            item.update(
                                ports=ports,
                                params_um=["l"],
                                params_int=["m", "botLayer", "topLayer"],
                                parameters={
                                    "l": "Physical finger length from inner bus edge to tip (µm), > finger width, default 4",
                                    "m": "Total fingers across both terminals, integer >= 2, default 4",
                                    "botLayer": "Bottom metal layer index (1..4), default 2",
                                    "topLayer": "Top metal layer index (botLayer..4), default 2",
                                },
                            )
                        elif group == "bjt":
                            item.update(
                                ports=ports,
                                params_um=["we", "le"],
                                polarity=d["polarity"],
                                well=d.get("well") or "NW",
                                parameters={
                                    "we": f"Emitter OD width (µm), >= {d['min_w']:g}, default {d['default_w']:g}",
                                    "le": f"Emitter OD length (µm), >= {d['min_w']:g}, default {d['default_l']:g}",
                                },
                            )
                        elif group == "mos":
                            item.update(ports=ports, params_um=["w", "l"], params_int=["nf"])
                        else:
                            item.update(ports=ports, params_um=["w", "l"])
                    elif kind == "lvs":
                        item.update(recognition=recognition, scope="fixture")
                    else:
                        values = {}
                        noise = spec.get("noise") or None
                        for cname, c in spec["corners"].items():
                            if corner and corner != cname:
                                continue
                            if group == "mos":
                                from .spec import mos_values

                                values[cname] = mos_values(name[0], d, c, noise)
                            elif group == "resistors":
                                row_r = dict(rsh_ohm=d["sheet"] * c["r"])
                                if noise and noise.get("resistor_thermal"):
                                    row_r["isnoisy"] = True
                                values[cname] = row_r
                            elif group == "bjt":
                                from . import bjt

                                cp = bjt.corner_params(d, cname, c)
                                pt = bjt.dc_point(d, cname, c)
                                row_b = dict(
                                    polarity=d["polarity"],
                                    level=1,
                                    is_A=cp["is"],
                                    bf=cp["bf"],
                                    vaf_V=cp["vaf"],
                                    ikf_A=cp["ikf"],
                                    rb_ohm=cp["rb"],
                                    re_ohm=cp["re"],
                                    rc_ohm=cp["rc"],
                                    ic_anchor_uA=round(pt["ic_A"] * 1e6, 4),
                                    beta_anchor=round(pt["beta"], 3),
                                )
                                if noise:
                                    row_b["kf"] = cp.get("kf", 1e-15 if d["polarity"] == "pnp" else 5e-16)
                                    row_b["af"] = cp.get("af", 1.0)
                                values[cname] = row_b
                            else:
                                from . import geom

                                fw = geom.metrics(spec)["mom_fw"]
                                values[cname] = dict(
                                    edge_ff_um=d["edge_ff_um"],
                                    mom_fw_um=fw,
                                    formula=f"C_fF = nlayer * (m-1) * (l-{fw:g}) * edge_ff_um",
                                    spice={"l": "l_um", "m": "nfinger", "nlayer": "nlayer"},
                                )
                        item.update(corners=values)
                        if spec.get("montecarlo"):
                            mc = spec["montecarlo"]
                            if group == "mos":
                                pol = name[0]
                                item["montecarlo"] = dict(
                                    process_dvth_V=mc["process"][f"dvth_{pol}_V"],
                                    process_du0_rel=mc["process"][f"du0_{pol}_rel"],
                                    mismatch_avt_mV_um=mc["mismatch"][f"avt_{pol}_mV_um"],
                                    mismatch_abeta_pct_um=mc["mismatch"][f"abeta_{pol}_pct_um"],
                                )
                            elif group == "resistors":
                                item["montecarlo"] = dict(
                                    process_dr_rel=mc["process"]["dr_rel"],
                                    mismatch_ar_pct_um=mc["mismatch"]["ar_pct_um"],
                                )
                            elif group == "bjt":
                                item["montecarlo"] = dict(
                                    process_dis_rel=mc["process"].get("dis_bjt_rel", 0.04),
                                    mismatch_avbe_mV_um=mc["mismatch"].get("avbe_mV_um", 1.5),
                                )
                            else:
                                item["montecarlo"] = dict(
                                    process_dc_rel=mc["process"]["dc_rel"],
                                    mismatch_ac_pct_um=mc["mismatch"]["ac_pct_um"],
                                )
                    yield name, src, item


def query(pdk, args):
    revision = None
    if args.verified:
        base = state(pdk) / "verified"
        revision = (base / "LATEST").read_text().strip()
        spec = json.loads((base / revision / "generated/manifest.json").read_text())
    else:
        spec = load(pdk / "requests")
    corner = getattr(args, "corner", None)
    check(not corner or corner in spec["corners"], "unknown corner")
    check(not args.exact or args.term, "--exact requires a name")
    matches = []
    term = args.term.casefold()
    for kind in MODULES:
        if kind == "all" or args.module not in ("all", kind):
            continue
        for name, src, info in catalog(spec, kind, corner):
            record = dict(module=kind, name=name, request=src, **info)
            if (
                not term
                or term == name.casefold()
                or (
                    not args.exact
                    and term.replace(" ", "")
                    in json.dumps([name, info], ensure_ascii=False)
                    .casefold()
                    .replace(" ", "")
                )
            ):
                matches.append(record)
    if args.json:
        print(
            json.dumps(
                dict(pdk=pdk.name, revision=revision, matches=matches),
                ensure_ascii=False,
            )
        )
    else:
        print(pdk.name, revision or "workspace", len(matches), "matches")
        for item in matches:
            print(
                item.pop("module"),
                item.pop("name"),
                json.dumps(item, ensure_ascii=False),
            )
        if not matches:
            print("No matches found. Try `query all` across modules, or `ensure -h` to see built-in additions.")
    if not matches:
        raise SystemExit(1)
