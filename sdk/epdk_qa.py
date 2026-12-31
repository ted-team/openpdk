"""Live Empyrean Aether / ALPS / Argus / RCExplorer (RCE) QA verification suite."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from . import bjt, build, calibre_check, consistency, epdk, geom, qa, technology
from .spec import check, model, supply

REQUIRED_TOOLS = (
    "aetherTclsh",
    "gdsOut",
    "emy2netlist",
    "alps",
    "argus",
    "pvdb2oa",
    "empExtract",
)

_SI_VAL_RE = re.compile(
    r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?[0-9]+)?)(a|f|p|n|u|m|k|meg|g)?$",
    re.I,
)
_SI_MULT = {
    "": 1.0,
    "a": 1e-18,
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "meg": 1e6,
    "g": 1e9,
}


def find_runtime() -> dict[str, str] | None:
    """Return paths to all required Empyrean tools if available, else None."""
    tools = epdk.find_aether_tools()
    if all(t in tools for t in REQUIRED_TOOLS):
        return {t: tools[t] for t in REQUIRED_TOOLS}
    return None


def _parse_spice_num(token: str) -> float:
    m = _SI_VAL_RE.fullmatch(token.strip())
    check(m is not None, f"cannot parse ALPS numeric token {token!r}")
    return float(m.group(1)) * _SI_MULT[(m.group(2) or "").lower()]


def _parse_alps_measure(path: Path) -> dict[str, float]:
    check(path.is_file(), f"missing ALPS measure file: {path}")
    out = {}
    for m in re.finditer(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\S+)\s*$", path.read_text(encoding="utf-8"), re.M):
        key, val = m.group(1).lower(), m.group(2)
        if _SI_VAL_RE.fullmatch(val):
            out[key] = _parse_spice_num(val)
    return out


def _build_inverter_gds(spec: dict, vt: str, cell_name: str, out_gds: Path, db, *, m2_spur: bool = False):
    """Build a DRC/LVS-clean physical-bulk CMOS inverter GDS from SDK geometry."""
    dbu = spec["technology"]["dbu"]
    inv = build.inverter_geometry(spec, vt)
    marker = spec["mos"][vt]["marker"]
    ly = db.Layout()
    ly.dbu = 1.0 / dbu
    tc = ly.create_cell(cell_name)

    def add_boxes(boxes, ox=0.0, oy=0.0):
        for lay, x1, y1, x2, y2 in boxes:
            g, dt = spec["technology"]["display"][lay][:2]
            tc.shapes(ly.layer(g, dt)).insert(
                db.Box(
                    round((x1 + ox) * dbu),
                    round((y1 + oy) * dbu),
                    round((x2 + ox) * dbu),
                    round((y2 + oy) * dbu),
                )
            )

    mn_p, mp_p = inv["mn_p"], inv["mp_p"]
    nboxes, _, _ = geom.mos_layout(spec, "n", marker, mn_p["w"], mn_p["l"], mn_p["nf"])
    pboxes, _, _ = geom.mos_layout(spec, "p", marker, mp_p["w"], mp_p["l"], mp_p["nf"])
    add_boxes(nboxes, 0.0, 0.0)
    add_boxes(pboxes, 0.0, inv["y_p"])
    add_boxes(inv["routes"], 0.0, 0.0)
    for name, lay, lx, ly_u in inv["labels"]:
        if m2_spur and name == "out":
            continue
        g = spec["technology"]["display"][lay][0]
        tc.shapes(ly.layer(g, 2)).insert(
            db.Text(name, db.Trans(round(lx * dbu), round(ly_u * dbu)))
        )

    if m2_spur:
        via = next(
            v
            for v in technology.resolve(spec)[1].values()
            if (v["bottom"], v["top"]) == ("M1", "M2")
        )
        ox, oy = inv["labels"][1][2], inv["labels"][1][3]
        hv = via["width"] / 2.0
        m2_h = max(geom.rule_val(spec, "M2.W", 0.28) / 2.0, hv + via["upper"])
        v1_l = ly.layer(*spec["technology"]["display"]["V1"][:2])
        m2_g, m2_d = spec["technology"]["display"]["M2"][:2]
        m2_l = ly.layer(m2_g, m2_d)
        m2_lbl = ly.layer(m2_g, 2)
        tc.shapes(v1_l).insert(
            db.Box(
                round((ox - hv) * dbu),
                round((oy - hv) * dbu),
                round((ox + hv) * dbu),
                round((oy + hv) * dbu),
            )
        )
        tc.shapes(m2_l).insert(
            db.Box(
                round((ox - m2_h) * dbu),
                round((oy - m2_h) * dbu),
                round((ox + 2.4 + m2_h) * dbu),
                round((oy + m2_h) * dbu),
            )
        )
        tc.shapes(m2_lbl).insert(
            db.Text("out", db.Trans(round((ox + 2.2) * dbu), round(oy * dbu)))
        )

    ly.write(str(out_gds))
    nmod = model("n", vt)
    pmod = model("p", vt)
    cdl = (
        f"* {cell_name} CDL\n"
        f".SUBCKT {cell_name} in out vdd vss\n"
        f"Mn out in vss vss {nmod} W={mn_p['w']} L={mn_p['l']}\n"
        f"Mp out in vdd vdd {pmod} W={mp_p['w']} L={mp_p['l']}\n"
        f".ENDS {cell_name}\n"
    )
    return inv, cdl


def _run_argus_drc(tools: dict, folder: Path, drc_src: str, top_cell: str) -> dict[str, int]:
    (folder / "run.drc").write_text(
        drc_src.replace('top_cell "TOP"', f'top_cell "{top_cell}"'),
        encoding="utf-8",
    )
    p = subprocess.run(
        [tools["argus"], "-drc", "run.drc"],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=90,
    )
    dsum = (folder / "drc.sum").read_text(encoding="utf-8") if (folder / "drc.sum").is_file() else ""
    check(p.returncode == 0 and bool(dsum), f"Argus DRC failed in {folder}:\n{p.stdout[-1200:]}\n{p.stderr[-400:]}")
    return {
        m.group(1).upper(): int(m.group(2))
        for m in re.finditer(r"RULE NAME\s+(\S+)\s+-+\s+Result Count\s*=\s*(\d+)", dsum)
    }


def _run_argus_lvs(
    tools: dict,
    folder: Path,
    lvs_src: str,
    top_cell: str,
    *,
    rcpvdb: bool = False,
) -> tuple[bool, str]:
    deck = lvs_src.replace('top_cell "TOP"', f'top_cell "{top_cell}"')
    if rcpvdb:
        deck += '\nlvs_db ( "pvdb" DEVICE_PIN OUTPUT_HASH_FILE )\n'
    (folder / "run.lvs").write_text(deck, encoding="utf-8")
    cmd = [tools["argus"], "-lvs"] + (["-rcpvdb"] if rcpvdb else []) + ["run.lvs"]
    p = subprocess.run(cmd, cwd=folder, capture_output=True, text=True, timeout=90)
    lrep = (folder / "lvs.rep").read_text(encoding="utf-8") if (folder / "lvs.rep").is_file() else ""
    check(p.returncode == 0 and bool(lrep), f"Argus LVS failed in {folder}:\n{p.stdout[-1200:]}\n{p.stderr[-400:]}")
    passed = "PASS" in lrep and "1V1" in lrep and "FAIL" not in lrep
    return passed, lrep


def _parse_dspf_rc(dspf_text: str) -> dict:
    """Parse RCExplorer DSPF net capacitances (fF), coupling caps (fF), and resistors (ohm)."""
    check('*|PROGRAM "RCExplorer"' in dspf_text, "DSPF missing RCExplorer header")
    net_caps = {}
    for m in re.finditer(r"^\*\|NET\s+(\S+)\s+([0-9.eE+-]+)", dspf_text, re.M):
        net_caps[m.group(1)] = float(m.group(2)) * 1e15
    r_vals = [
        float(m.group(1))
        for m in re.finditer(r"^R_\d+\s+\S+\s+\S+\s+([0-9.eE+-]+)", dspf_text, re.M)
    ]
    cc_vals = [
        float(m.group(1)) * 1e15
        for m in re.finditer(r"^CC_\d+\s+\S+\s+\S+\s+([0-9.eE+-]+)", dspf_text, re.M)
    ]
    return {
        "nets_ff": net_caps,
        "total_cap_ff": sum(net_caps.values()),
        "coupling_cap_ff": sum(cc_vals),
        "coupling_count": len(cc_vals),
        "total_res_ohm": sum(r_vals),
        "res_count": len(r_vals),
    }


def _run_rce_extract(
    tools: dict,
    folder: Path,
    kit: Path,
    lib: str,
    lvs_src: str,
    top_cell: str,
) -> tuple[Path, dict]:
    """Run Argus LVS (-rcpvdb) -> pvdb2oa -> RCExplorer empExtract and parse DSPF."""
    passed, lrep = _run_argus_lvs(tools, folder, lvs_src, top_cell, rcpvdb=True)
    check(passed, f"Argus LVS before RCE failed for {top_cell}:\n{lrep[:1200]}")

    oa_lib = f"{top_cell}_oaLib"
    p_oa = subprocess.run(
        [
            tools["pvdb2oa"],
            "-pvdb",
            "pvdb",
            "-l",
            oa_lib,
            "-nl",
            "-termshape",
            "-lic",
            "RCE_DBC",
            "-lvs",
        ],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=90,
    )
    check(
        p_oa.returncode == 0 and (folder / oa_lib).is_dir(),
        f"pvdb2oa failed for {top_cell}:\n{p_oa.stdout[-1200:]}\n{p_oa.stderr[-400:]}",
    )

    dspf_path = folder / f"{top_cell}.dspf"
    rce_dir = kit / "RCE"
    rce_cmd = (
        f"# RCExplorer QA Extraction for {top_cell}\n"
        f"TOP_CELL : {top_cell}\n"
        f"OALIB : {oa_lib}\n"
        f"VIEW : layout\n"
        f"NAME_FROM_SCHEMATIC : true\n"
        f"SOURCE_NAME_TYPE : all\n"
        f"LAYER_MAP : {rce_dir / (lib + '.map')}\n"
        f"TABLE : {rce_dir / (lib + '.table')}\n"
        f"NETLIST_FORMAT : dspf\n"
        f"NETLIST_FILE : {dspf_path.name}\n"
        f"NETLIST_SUBCKT : true\n"
        f"NETLIST_GROUND_NODE_NAME : 0\n"
        f"RCMODE : RC\n"
        f"COUPLING_TO_GROUND : false\n"
        f"TARGET_NETS : *\n"
        f"SKIP_POWER_NETS : false\n"
        f"HANDLING_BULK_LAYERS : true\n"
        f"THREAD_CNT : 4\n"
    )
    (folder / "rce.cmd").write_text(rce_cmd, encoding="utf-8")
    p_rce = subprocess.run(
        [tools["empExtract"], "rce.cmd"],
        cwd=folder,
        capture_output=True,
        text=True,
        timeout=180,
    )
    check(
        p_rce.returncode == 0 and dspf_path.is_file() and dspf_path.stat().st_size > 200,
        f"empExtract failed for {top_cell}:\n{p_rce.stdout[-1500:]}\n{p_rce.stderr[-400:]}",
    )
    return dspf_path, _parse_dspf_rc(dspf_path.read_text(encoding="utf-8"))


def run(
    pdk: Path,
    spec: dict,
    lib: str | None = None,
    *,
    epdk_dir: Path | None = None,
    work: Path | None = None,
) -> dict:
    """Execute full Empyrean Aether / ALPS / Argus / RCE QA suite against a PDK."""
    import klayout.db as kdb

    pdk = Path(pdk).resolve()
    lib = lib or pdk.name
    ep_root = Path(epdk_dir).resolve() if epdk_dir else (pdk / "epdk")
    oa_root = pdk / "oa"

    errs = epdk.audit(
        ep_root, oa_dir=oa_root if oa_root.is_dir() else None, require_compiled=True
    )
    check(not errs, "ePDK offline audit failed: " + "; ".join(errs))

    tools = find_runtime()
    check(
        tools is not None,
        "missing Empyrean tools on PATH; required: " + ", ".join(REQUIRED_TOOLS),
    )

    mf = json.loads((ep_root / "epdk.json").read_text(encoding="utf-8"))
    devices = mf["devices"]
    grid_um = float(mf["grid_um"])
    dbu = int(mf["dbu"])
    m = geom.metrics(spec)
    defs = consistency.definitions(spec)

    own_work = work is None
    base = Path(work) if work else Path(tempfile.mkdtemp(prefix=f"epdk-qa-{lib}-"))
    base.mkdir(parents=True, exist_ok=True)
    checks: dict[str, dict] = {}
    try:
        # Relocate ePDK WITHOUT pcell/ source to prove standalone .pcpcell_<lib>.zip evaluation!
        kit = base / "kit"
        kit.mkdir()
        for sub in (lib, "tcl", "models", "Argus", "RCE", "stream", "TF"):
            if (ep_root / sub).is_dir():
                shutil.copytree(ep_root / sub, kit / sub)
        for fn in ("lib.defs", "display.drf", "techfile.tf"):
            shutil.copyfile(ep_root / fn, kit / fn)

        # ------------------------------------------------------------------
        # 1. Aether: Tech + Standalone PCM PCells + Tcl Callbacks + Netlisting
        # ------------------------------------------------------------------
        aether_dir = base / "aether"
        aether_dir.mkdir()
        (aether_dir / "worklib").mkdir()
        (aether_dir / "lib.defs").write_text(
            f"INCLUDE {kit / 'lib.defs'}\n", encoding="utf-8"
        )

        mos_l_s = geom.format_um(m["po_w"])
        mos_w_s = geom.format_um(geom.snap(max(2.0, 2.0 * m["min_wf"]), grid_um))
        r_w_s = geom.format_um(geom.snap(max(1.0, m["min_res_w"]), grid_um))
        r_l_s = geom.format_um(geom.snap(max(4.0, m["res_w"] * 4.0), grid_um))

        lay_cases = []
        tcl_lines = [
            f"set tech [techOpenTechLib -lib {lib}]",
            'puts "QA_GRID=[techGetMfgGrid -tech $tech]"',
            'puts "QA_VIAS=[techGetAllViaNames -tech $tech]"',
            'puts "QA_GR=[techGetAllGuardRing -tech $tech]"',
            f"dbCreateLib -lib worklib -path ./worklib -attachTechLib {lib}",
        ]
        for dev in devices:
            dinfo = defs[dev]
            if dinfo["kind"] == "r":
                params = [("w", r_w_s), ("l", r_l_s)]
                golden_boxes, _, _ = geom.rpoly_layout(spec, dinfo["model"]["marker"], r_w_s, r_l_s)
            elif dinfo["kind"] == "c":
                params = [("l", "4"), ("m", "5"), ("botLayer", "1"), ("topLayer", "3")]
                golden_boxes, _, _ = geom.mom_layout(spec, dinfo["model"]["marker"], "4", 5, 1, 3)
            elif dinfo["kind"] in ("pnp", "npn"):
                w_b = geom.format_um(float(dinfo["model"]["default_w"]) * 2.0)
                l_b = geom.format_um(float(dinfo["model"]["default_l"]))
                params = [("we", w_b), ("le", l_b)]
                golden_boxes, _, _ = bjt.layout(spec, dev, w_b, l_b)
            else:
                params = [("w", mos_w_s), ("l", mos_l_s), ("nf", "2")]
                golden_boxes, _, _ = geom.mos_layout(
                    spec, dinfo["kind"], dinfo["model"]["marker"], mos_w_s, mos_l_s, 2
                )
            lay_cases.append((dev, params, golden_boxes))
            pstr = " ".join(f"{k} {v}" for k, v in params)
            tcl_lines.extend(
                [
                    f"set cv [dbOpenCV -lib worklib -cell lay_{dev} -view layout -viewType layout -mode w]",
                    f"dbCrtInst -cv $cv -lib {lib} -cell {dev} -view layout -inst I0 -point {{0 0}} -orient R0 -params {{{pstr}}}",
                    "dbSaveCV -cv $cv",
                    "dbCloseCV -cv $cv",
                ]
            )

        tcl_lines.extend(
            [
                "set scv [dbOpenCV -lib worklib -cell qa_sch -view schematic -viewType schematic -mode w]",
                f"set mn [dbCrtInst -cv $scv -lib {lib} -cell nch -view symbol -inst Mn -point {{0 0}} -orient R0]",
                f"dbSetInstParam -inst $mn -paramName w -value {mos_w_s} -evalCallback 1",
                "dbSetInstParam -inst $mn -paramName nf -value 2 -evalCallback 1",
                "dbSetInstParam -inst $mn -paramName l -value 0.001u -evalCallback 1",
                'puts "CB_MOS_WF=[cdfGet -paramId [dbGetInstParam -inst $mn -param wf] -attr value]"',
                'puts "CB_MOS_L=[cdfGet -paramId [dbGetInstParam -inst $mn -param l] -attr value]"',
                f"set mp [dbCrtInst -cv $scv -lib {lib} -cell pch -view symbol -inst Mp -point {{0 1}} -orient R0]",
                f"dbSetInstParam -inst $mp -paramName w -value {mos_w_s} -evalCallback 1",
                f"set r1 [dbCrtInst -cv $scv -lib {lib} -cell rpoly -view symbol -inst R1 -point {{2 0.5}} -orient R0]",
                "dbSetInstParam -inst $r1 -paramName w -value 0.001u -evalCallback 1",
                'puts "CB_RES_W=[cdfGet -paramId [dbGetInstParam -inst $r1 -param w] -attr value]"',
                f"set c1 [dbCrtInst -cv $scv -lib {lib} -cell mom -view symbol -inst C1 -point {{3 0.5}} -orient R0]",
                "dbSetInstParam -inst $c1 -paramName botLayer -value 1 -evalCallback 1",
                "dbSetInstParam -inst $c1 -paramName topLayer -value 3 -evalCallback 1",
                'puts "CB_MOM_NL=[cdfGet -paramId [dbGetInstParam -inst $c1 -param nlayer] -attr value]"',
                "dbCrtSchWire -cv $scv -point {{-0.25 0} {-0.5 0} {-0.5 1} {-0.25 1}}",
                "dbCrtSchWire -cv $scv -point {{0 0.25} {0 0.75}}",
                "dbCrtSchWire -cv $scv -point {{0 0.5} {2 0.5} {2 0.75}}",
                "dbCrtSchWire -cv $scv -point {{2 0.25} {2 0} {3 0} {3 0.25}}",
                "dbCrtSchWire -cv $scv -point {{3 0.75} {3 1} {0 1.5}}",
                "dbCrtSchWire -cv $scv -point {{0 -0.25} {0 -0.5} {0.25 -0.5} {0.25 0}}",
                "dbCrtSchWire -cv $scv -point {{0 1.25} {0 1.5} {0.25 1.5} {0.25 1}}",
                "dbCrtSchPin -cv $scv -name in -point {-0.5 0.5} -direction input",
                "dbCrtSchPin -cv $scv -name out -point {2 0.5} -direction output",
                "dbCrtSchPin -cv $scv -name vdd -point {0 1.5} -direction inputOutput",
                "dbCrtSchPin -cv $scv -name vss -point {0 -0.5} -direction inputOutput",
                "dbCheckAndSaveDesign -cv $scv",
                "dbCloseCV -cv $scv",
                'puts "AETHER_QA_OK"',
                "exit",
            ]
        )
        (aether_dir / "qa.tcl").write_text("\n".join(tcl_lines) + "\n", encoding="utf-8")
        pt = subprocess.run(
            [tools["aetherTclsh"], "qa.tcl"],
            cwd=aether_dir,
            capture_output=True,
            text=True,
            timeout=120,
        )
        tout = pt.stdout + "\n" + pt.stderr
        check(pt.returncode == 0 and "AETHER_QA_OK" in tout, f"aetherTclsh QA failed:\n{tout[-2000:]}")

        # 1a. Tech verification
        m_g = re.search(r"QA_GRID=([0-9.eE+-]+)", tout)
        m_v = re.search(r"QA_VIAS=(.*)", tout)
        m_gr = re.search(r"QA_GR=(.*)", tout)
        vias_found = m_v.group(1).strip().split() if m_v else []
        gr_found = m_gr.group(1).strip().split() if m_gr else []
        want_vias = set(technology.contact_via_specs(spec)) | set(technology.resolve(spec)[1])
        check(
            m_g
            and math.isclose(float(m_g.group(1)), grid_um, rel_tol=1e-6)
            and want_vias <= set(vias_found)
            and {"NTAP_RING", "PTAP_RING"} <= set(gr_found),
            f"Aether tech check failed: grid={m_g and m_g.group(1)} vias={vias_found} gr={gr_found}",
        )
        checks["aether_tech"] = {
            "ok": True,
            "grid_um": float(m_g.group(1)),
            "vias": vias_found,
            "guardrings": gr_found,
        }

        # 1b. Tcl callback verification
        m_wf = re.search(r"CB_MOS_WF=(\S+)", tout)
        m_ml = re.search(r"CB_MOS_L=(\S+)", tout)
        m_rw = re.search(r"CB_RES_W=(\S+)", tout)
        m_nl = re.search(r"CB_MOM_NL=(\S+)", tout)
        check(
            m_wf
            and math.isclose(geom.parse_um(m_wf.group(1)), geom.parse_um(mos_w_s) / 2.0, rel_tol=1e-5)
            and m_ml
            and math.isclose(geom.parse_um(m_ml.group(1)), m["po_w"], rel_tol=1e-5)
            and m_rw
            and math.isclose(geom.parse_um(m_rw.group(1)), m["min_res_w"], rel_tol=1e-5)
            and m_nl
            and m_nl.group(1) == "3",
            f"Tcl callbacks failed: wf={m_wf and m_wf.group(1)} l={m_ml and m_ml.group(1)} "
            f"rw={m_rw and m_rw.group(1)} nl={m_nl and m_nl.group(1)}",
        )
        checks["aether_callbacks"] = {
            "ok": True,
            "mos_wf": m_wf.group(1),
            "mos_clamped_l": m_ml.group(1),
            "res_clamped_w": m_rw.group(1),
            "mom_nlayer": m_nl.group(1),
        }

        # 1c. Standalone .pcpcell_<lib>.zip PCells via gdsOut + KLayout exact match vs sdk/geom.py
        lmap_by_name = {
            lay: tuple(spec["technology"]["display"][lay][:2]) for lay in spec["layers"]
        }
        pcell_counts = {}
        for dev, _, golden_boxes in lay_cases:
            gds_file = aether_dir / f"lay_{dev}.gds"
            gp = subprocess.run(
                [
                    tools["gdsOut"],
                    "-lib",
                    "worklib",
                    "-cell",
                    f"lay_{dev}",
                    "-view",
                    "layout",
                    "-gds",
                    str(gds_file),
                    "-layerMap",
                    str(kit / lib / f"{lib}.layermap"),
                    "-libDefFile",
                    str(aether_dir / "lib.defs"),
                ],
                cwd=aether_dir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            check(gp.returncode == 0 and gds_file.is_file(), f"gdsOut failed for {dev}:\n{gp.stdout}\n{gp.stderr}")
            ly = kdb.Layout()
            ly.read(str(gds_file))
            top = ly.top_cell()
            got = []
            for li in ly.layer_indices():
                info = ly.get_info(li)
                it = top.begin_shapes_rec(li)
                while not it.at_end():
                    b = it.shape().bbox().transformed(it.trans())
                    got.append(
                        (
                            info.layer,
                            info.datatype,
                            round(b.left * ly.dbu, 6),
                            round(b.bottom * ly.dbu, 6),
                            round(b.right * ly.dbu, 6),
                            round(b.top * ly.dbu, 6),
                        )
                    )
                    it.next()
            want = sorted(
                (
                    lmap_by_name[lay][0],
                    lmap_by_name[lay][1],
                    round(x1, 6),
                    round(y1, 6),
                    round(x2, 6),
                    round(y2, 6),
                )
                for lay, x1, y1, x2, y2 in golden_boxes
            )
            check(sorted(got) == want, f"Aether PCM PCell GDS mismatch vs sdk/geom.py for {dev}")
            pcell_counts[dev] = len(got)
        checks["aether_pcells"] = {
            "ok": True,
            "standalone_pcpcell_zip": True,
            "devices": pcell_counts,
        }

        # 1d. Schematic netlisting (Spectre, HSPICE, CDL) via emy2netlist
        nl_info = {}
        for fmt, vl, needles in (
            ("spectre", "spectre schematic", ["nch", "pch", "rpoly", "mom", "nf=2", "nlayer=3"]),
            ("hspice", "hspiceD schematic", ["nch", "pch", "rpoly", "mom", "nf=2", "nlayer=3"]),
            ("cdl", "auCdl schematic", ["nch", "pch", "rpoly", "mom", "NLAYER=3"]),
        ):
            out_nl = aether_dir / f"qa_sch.{fmt}"
            np = subprocess.run(
                [
                    tools["emy2netlist"],
                    "worklib",
                    "qa_sch",
                    "schematic",
                    "-t",
                    fmt,
                    "-vl",
                    vl,
                    "-o",
                    str(out_nl),
                ],
                cwd=aether_dir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            check(np.returncode == 0 and out_nl.is_file(), f"emy2netlist -t {fmt} failed:\n{np.stdout}\n{np.stderr}")
            txt = out_nl.read_text(encoding="utf-8")
            for tok in needles:
                check(tok in txt, f"emy2netlist -t {fmt} missing {tok!r}")
            nl_info[fmt] = len(txt)
        checks["aether_netlist"] = {"ok": True, "formats": nl_info}

        # ------------------------------------------------------------------
        # 2. ALPS: All-Corner Quantitative Device Anchors (HSPICE & Spectre)
        # ------------------------------------------------------------------
        alps_dir = base / "alps"
        alps_dir.mkdir()
        vdd = supply(spec)
        po_w = m["po_w"]
        alps_measured: dict[str, dict] = {"hspice": {}, "spectre": {}}

        for mode in ("hspice", "spectre"):
            for cname, cparams in spec["corners"].items():
                if mode == "hspice":
                    deck_name = f"hsp_{cname}.sp"
                    lines = [
                        f"* ALPS HSPICE QA ({lib} {cname})",
                        f'.lib "{kit / "models/hspice" / (lib + ".lib")}" {cname}',
                        ".temp 27",
                    ]
                    for name, dev in defs.items():
                        k = dev["kind"]
                        node = f"v_{name}"
                        if k == "n":
                            lines.append(f"V_{name} {node} 0 dc {vdd:g}")
                            lines.append(f"M_{name} {node} {node} 0 0 {name} w=1u l={po_w:g}u nf=1 m=1")
                            lines.append(f".meas dc m_{name} find par('-i(V_{name})') at=27")
                        elif k == "p":
                            lines.append(f"V_{name} {node} 0 dc {-vdd:g}")
                            lines.append(f"M_{name} {node} {node} 0 0 {name} w=1u l={po_w:g}u nf=1 m=1")
                            lines.append(f".meas dc m_{name} find par('-i(V_{name})') at=27")
                        elif k == "r":
                            lines.append(f"V_{name} {node} 0 dc 1")
                            lines.append(f"X_{name} {node} 0 {name} w=1u l=4u m=1")
                            lines.append(f".meas dc m_{name} find par('1/(-i(V_{name}))') at=27")
                        elif k in ("pnp", "npn"):
                            sign = 1.0 if k == "npn" else -1.0
                            dw = geom.format_um(float(dev["model"]["default_w"]))
                            dl = geom.format_um(float(dev["model"]["default_l"]))
                            lines.append(f"Vc_{name} vc_{name} 0 dc {sign * bjt.VCE_ANCHOR:g}")
                            lines.append(f"Vb_{name} vb_{name} 0 dc {sign * bjt.VBE_ANCHOR:g}")
                            lines.append(f"X_{name} vc_{name} vb_{name} 0 {name} we={dw} le={dl} m=1")
                            lines.append(f".meas dc m_{name} find par('-i(Vc_{name})') at=27")
                        else:
                            lines.append(f"V_{name} {node} 0 dc 0 ac 1")
                            lines.append(f"X_{name} {node} 0 {name} l_um=4 nfinger=4 nlayer=1")
                            lines.append(
                                f".meas ac m_{name} find par('-ii(V_{name})*1e15/(2*3.141592653589793*1e6)') at=1e6"
                            )
                    lines += [".dc temp 27 28 1", ".ac lin 2 1meg 2meg", ".end"]
                else:
                    deck_name = f"scs_{cname}.scs"
                    lines = [
                        "simulator lang=spectre",
                        f'include "{kit / "models/spectre/toplevel.scs"}" section={cname}',
                        "simulatorOptions options temp=27 tnom=27",
                    ]
                    meas_lines = ["simulator lang=spice", ".dc temp 27 28 1", ".ac lin 2 1meg 2meg"]
                    for name, dev in defs.items():
                        k = dev["kind"]
                        node = f"v_{name}"
                        if k == "n":
                            lines.append(f"V_{name} ({node} 0) vsource dc={vdd:g}")
                            lines.append(f"M_{name} ({node} {node} 0 0) {name} w=1u l={po_w:g}u nf=1 m=1")
                            meas_lines.append(f".meas dc m_{name} find par('-i(V_{name})') at=27")
                        elif k == "p":
                            lines.append(f"V_{name} ({node} 0) vsource dc={-vdd:g}")
                            lines.append(f"M_{name} ({node} {node} 0 0) {name} w=1u l={po_w:g}u nf=1 m=1")
                            meas_lines.append(f".meas dc m_{name} find par('-i(V_{name})') at=27")
                        elif k == "r":
                            lines.append(f"V_{name} ({node} 0) vsource dc=1")
                            lines.append(f"X_{name} ({node} 0) {name} w=1u l=4u m=1")
                            meas_lines.append(f".meas dc m_{name} find par('1/(-i(V_{name}))') at=27")
                        elif k in ("pnp", "npn"):
                            sign = 1.0 if k == "npn" else -1.0
                            dw = geom.format_um(float(dev["model"]["default_w"]))
                            dl = geom.format_um(float(dev["model"]["default_l"]))
                            lines.append(f"Vc_{name} (vc_{name} 0) vsource dc={sign * bjt.VCE_ANCHOR:g}")
                            lines.append(f"Vb_{name} (vb_{name} 0) vsource dc={sign * bjt.VBE_ANCHOR:g}")
                            lines.append(f"Q_{name} (vc_{name} vb_{name} 0) {name} we={dw} le={dl} m=1")
                            meas_lines.append(f".meas dc m_{name} find par('-i(Vc_{name})') at=27")
                        else:
                            lines.append(f"V_{name} ({node} 0) vsource dc=0 mag=1")
                            lines.append(f"X_{name} ({node} 0) {name} l_um=4 nfinger=4 nlayer=1")
                            meas_lines.append(
                                f".meas ac m_{name} find par('-ii(V_{name})*1e15/(2*3.141592653589793*1e6)') at=1e6"
                            )
                    lines.extend(meas_lines)

                (alps_dir / deck_name).write_text("\n".join(lines) + "\n", encoding="utf-8")
                ap = subprocess.run(
                    [tools["alps"], deck_name, "-log", f"alps_{mode}_{cname}.log"],
                    cwd=alps_dir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                aout = ap.stdout + "\n" + ap.stderr
                check(
                    ap.returncode == 0 and "0 error(s)" in aout,
                    f"ALPS {mode} ({cname}) failed:\n{aout[-1500:]}",
                )
                meas = _parse_alps_measure(alps_dir / f"{deck_name}.sim" / f"{deck_name}.measure")
                c_res = {}
                for name, dev in defs.items():
                    unit, expected = qa.reference(dev, cparams, spec, corner_name=cname)
                    actual = meas.get(f"m_{name.lower()}")
                    rtol = 1e-2 if dev["kind"] in ("pnp", "npn") else 1e-4
                    check(
                        actual is not None
                        and math.isfinite(actual)
                        and math.isclose(actual, expected, rel_tol=rtol, abs_tol=3e-12),
                        f"ALPS {mode} {name}/{cname}: {actual} != {expected} {unit}",
                    )
                    c_res[name] = {"expected": expected, "actual": actual, "unit": unit}
                alps_measured[mode][cname] = c_res

            # Cross-corner & Vt ordering checks
            cm = alps_measured[mode]
            if {"tt", "ff", "ss"} <= set(cm):
                n_ff, n_tt, n_ss = (cm[c]["nch"]["actual"] for c in ("ff", "tt", "ss"))
                p_ff, p_tt, p_ss = (abs(cm[c]["pch"]["actual"]) for c in ("ff", "tt", "ss"))
                check(n_ff > n_tt > n_ss and p_ff > p_tt > p_ss, f"ALPS {mode} FF/TT/SS order failed")
                if "sf" in cm:
                    check(
                        math.isclose(cm["sf"]["nch"]["actual"], n_ss, rel_tol=1e-4)
                        and math.isclose(abs(cm["sf"]["pch"]["actual"]), p_ff, rel_tol=1e-4),
                        f"ALPS {mode} SF skew mismatch",
                    )
                if "fs" in cm:
                    check(
                        math.isclose(cm["fs"]["nch"]["actual"], n_ff, rel_tol=1e-4)
                        and math.isclose(abs(cm["fs"]["pch"]["actual"]), p_ss, rel_tol=1e-4),
                        f"ALPS {mode} FS skew mismatch",
                    )
            if {"nch_lvt", "nch", "nch_hvt"} <= set(cm["tt"]):
                check(
                    cm["tt"]["nch_lvt"]["actual"] > cm["tt"]["nch"]["actual"] > cm["tt"]["nch_hvt"]["actual"]
                    and abs(cm["tt"]["pch_lvt"]["actual"]) > abs(cm["tt"]["pch"]["actual"]) > abs(cm["tt"]["pch_hvt"]["actual"]),
                    f"ALPS {mode} LVT/SVT/HVT order failed",
                )

        checks["alps_models"] = {
            "ok": True,
            "modes": ["hspice", "spectre"],
            "corners": list(spec["corners"]),
            "devices": len(defs),
            "corners_order": True,
        }

        # 2b. ALPS 5-stage CMOS ring oscillator benchmark verification (when benchmarks present)
        if spec.get("benchmarks"):
            ring_dir = alps_dir / "ring5"
            ring_dir.mkdir()
            tb = spec["testbench"]
            rl = tb.get("ring_l_um", 0.2)
            rwn = tb.get("ring_wn_um", 1.0)
            rwp = tb.get("ring_wp_um", 2.0)
            half_vdd = round(vdd / 2.0, 6)
            ring_freqs = {}
            for cname in ("tt", "ss", "ff"):
                for load_ff in (5, 20):
                    rfile = ring_dir / f"ring5_{cname}_{load_ff}.sp"
                    rfile.write_text(
                        f"* ALPS Ring5 {cname} {load_ff}fF\n"
                        f'.lib "{kit / "models/hspice" / (lib + ".lib")}" {cname}\n'
                        f".temp 27\n"
                        f"Vdd vdd 0 {vdd:g}\n"
                        f".subckt inv a y rail\n"
                        f"Mn y a 0 0 nch w={rwn:g}u l={rl:g}u nf=1 m=1\n"
                        f"Mp y a rail rail pch w={rwp:g}u l={rl:g}u nf=1 m=1\n"
                        f"Cl y 0 {load_ff}f\n"
                        f".ends inv\n"
                        f"X0 x4 x0 vdd inv\nX1 x0 x1 vdd inv\nX2 x1 x2 vdd inv\n"
                        f"X3 x2 x3 vdd inv\nX4 x3 x4 vdd inv\n"
                        f".ic v(x0)=0 v(x1)={vdd:g} v(x2)=0 v(x3)={vdd:g} v(x4)=0\n"
                        f".tran 2p 32n\n"
                        f".meas tran t1 when v(x0)={half_vdd:g} rise=4\n"
                        f".meas tran t2 when v(x0)={half_vdd:g} rise=12\n"
                        f".meas tran freq_ghz param='8e-9/(t2-t1)'\n"
                        f".end\n",
                        encoding="utf-8",
                    )
                    rp = subprocess.run(
                        [tools["alps"], rfile.name, "-log", f"ring5_{cname}_{load_ff}.log"],
                        cwd=ring_dir,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )
                    check(
                        rp.returncode == 0 and "0 error(s)" in (rp.stdout + rp.stderr),
                        f"ALPS ring5 {cname}/{load_ff}fF failed:\n{(rp.stdout + rp.stderr)[-1200:]}",
                    )
                    rmeas = _parse_alps_measure(ring_dir / f"{rfile.name}.sim" / f"{rfile.name}.measure")
                    f_ghz = rmeas.get("freq_ghz")
                    target_ghz = float(spec["benchmarks"][cname][f"f{load_ff}"])
                    check(
                        f_ghz is not None
                        and math.isclose(f_ghz, target_ghz, rel_tol=0.05),
                        f"ALPS ring5 {cname}_{load_ff}: {f_ghz} GHz != target {target_ghz} GHz (±5%)",
                    )
                    ring_freqs[f"{cname}_{load_ff}"] = round(f_ghz, 4)
            check(
                ring_freqs["ff_5"] > ring_freqs["tt_5"] > ring_freqs["ss_5"]
                and ring_freqs["ff_20"] > ring_freqs["tt_20"] > ring_freqs["ss_20"]
                and all(ring_freqs[f"{c}_5"] > ring_freqs[f"{c}_20"] for c in ("ff", "tt", "ss")),
                f"ALPS ring5 ordering failed: {ring_freqs}",
            )
            checks["alps_ring5"] = {"ok": True, "freq_GHz": ring_freqs}

        # ------------------------------------------------------------------
        # 3. Argus DRC: 44-Rule 3-Point Boundary Probes + Integrity Controls
        # ------------------------------------------------------------------
        argus_dir = base / "argus"
        argus_dir.mkdir()
        drc_src = (kit / "Argus" / "DRC" / f"{lib}.drc").read_text(encoding="utf-8")
        lvs_src = (kit / "Argus" / "LVS" / f"{lib}.lvs").read_text(encoding="utf-8")
        empty_sp = (
            (kit / "Argus" / "LVS" / "empty_subckt.sp").read_text(encoding="utf-8")
            if (kit / "Argus" / "LVS" / "empty_subckt.sp").is_file()
            else ""
        )

        drc_bounds = {}
        for phase, delta in (("below", -1), ("equal", 0), ("above", 1)):
            pdir = argus_dir / f"drc_{phase}"
            pdir.mkdir()
            calibre_check.panels(spec, kdb, delta).write(str(pdir / "layout.gds"))
            res = _run_argus_drc(tools, pdir, drc_src, "TOP")
            check(
                set(res) == {k.upper() for k in spec["rules"]}
                and all(
                    (res[k.upper()] > 0) == calibre_check.expected_violation(rule, delta)
                    for k, rule in spec["rules"].items()
                ),
                f"Argus DRC boundary mismatch ({phase}): {res}",
            )
            drc_bounds[phase] = len(res)

        # Foundry-integrity negative DRC controls
        def run_drc_boxes(tag: str, boxes: list) -> dict[str, int]:
            cdir = argus_dir / tag
            cdir.mkdir()
            lay = kdb.Layout()
            lay.dbu = 1.0 / dbu
            tc = lay.create_cell("TOP")
            for k, x0, y0, x1, y1 in boxes:
                tc.shapes(lay.layer(*spec["technology"]["display"][k][:2])).insert(
                    kdb.DBox(x0, y0, x1, y1)
                )
            lay.write(str(cdir / "layout.gds"))
            return _run_argus_drc(tools, cdir, drc_src, "TOP")

        gw = max(m["po_w"], 0.2)
        sd = geom.snap(max(m["od_ext_po"] + 0.2, 0.6), grid_um)
        pe = geom.snap(max(m["po_ext_od"] + 0.2, 0.5), grid_um)
        od_h = max(m["od_w"], 1.0)
        imp_pad = geom.snap(max(m["np_enc_od"] + 0.1, geom.rule_val(spec, "NP.W", 0.44) / 2.0), grid_um)
        with_np = lambda x0, y0, x1, y1: [("NP", x0 - imp_pad, y0 - imp_pad, x1 + imp_pad, y1 + imp_pad)] if m["has_implants"] else []

        neg_drc = {}
        for tag, po_y0, po_y1 in (("neg_zero_po_both", 0.0, od_h), ("neg_zero_po_one", 0.0, od_h + pe)):
            r = run_drc_boxes(tag, [("OD", -sd, 0.0, gw + sd, od_h), ("PO", 0.0, po_y0, gw, po_y1)] + with_np(-sd, 0.0, gw + sd, od_h))
            check(r.get("PO.EXT.OD", 0) > 0 and r.get("OD.EXT.PO", 0) == 0, f"Argus DRC missed {tag}: {r}")
            neg_drc[tag] = r["PO.EXT.OD"]
        r = run_drc_boxes("neg_zero_od_one", [("OD", -sd, 0.0, gw, od_h), ("PO", 0.0, -pe, gw, od_h + pe)] + with_np(-sd, 0.0, gw, od_h))
        check(r.get("OD.EXT.PO", 0) > 0 and r.get("PO.EXT.OD", 0) == 0, f"Argus DRC missed zero OD ext: {r}")
        neg_drc["neg_zero_od_one"] = r["OD.EXT.PO"]

        cw = m["ct_w"]
        wide_g = geom.snap(max(gw, cw + 2 * m["po_enc_ct"] + 0.1), grid_um)
        cx0, cy0 = geom.snap((wide_g - cw) / 2.0, grid_um), geom.snap((od_h - cw) / 2.0, grid_um)
        m1p = m["m1_enc_ct"] + 0.05
        r = run_drc_boxes(
            "neg_ct_on_gate",
            [("OD", -sd, 0.0, wide_g + sd, od_h), ("PO", 0.0, -pe, wide_g, od_h + pe), ("CT", cx0, cy0, cx0 + cw, cy0 + cw), ("M1", cx0 - m1p, cy0 - m1p, cx0 + cw + m1p, cy0 + cw + m1p)] + with_np(-sd, 0.0, wide_g + sd, od_h),
        )
        check(r.get("PO.S.CT", 0) > 0, f"Argus DRC missed CT on gate: {r}")
        neg_drc["neg_ct_on_gate"] = r["PO.S.CT"]

        m1pf = max(m["m1_enc_ct"] + 0.1, m["m1_w"] / 2.0)
        r = run_drc_boxes("neg_float_ct", [("CT", 0.0, 0.0, cw, cw), ("M1", -m1pf, -m1pf, cw + m1pf, cw + m1pf)])
        check(r.get("OD.ENC.CT", 0) > 0, f"Argus DRC missed floating CT: {r}")
        neg_drc["neg_float_ct"] = r["OD.ENC.CT"]

        r = run_drc_boxes("neg_lvt_hvt", [("LVT", 0.0, 0.0, 1.0, 1.0), ("HVT", 0.5, 0.0, 1.5, 1.0)])
        check(r.get("NP.DISJOINT.PP", 0) > 0, f"Argus DRC missed LVT/HVT overlap: {r}")
        neg_drc["neg_lvt_hvt"] = r["NP.DISJOINT.PP"]

        r = run_drc_boxes("neg_unimp_od", [("OD", 0.0, 0.0, 1.0, 1.0)])
        check(r.get("NP.ENC.OD", 0) > 0, f"Argus DRC missed unimplanted OD: {r}")
        neg_drc["neg_unimp_od"] = r["NP.ENC.OD"]

        # ------------------------------------------------------------------
        # 4. Argus DRC+LVS on Full Circuits + Physical-Bulk / Via Negative Controls
        # ------------------------------------------------------------------
        lvs_passed = []
        lvs_rejected = []
        clean_circuits = []

        # 4a. Inverters for all Vt flavors (svt, lvt, hvt)
        inv_dirs = {}
        for vt in spec["mos"]:
            cname = f"inv_{vt}"
            cdir = argus_dir / cname
            cdir.mkdir()
            inv_info, cdl = _build_inverter_gds(spec, vt, cname, cdir / "layout.gds", kdb)
            (cdir / "source.cdl").write_text(cdl, encoding="utf-8")
            dres = _run_argus_drc(tools, cdir, drc_src, cname)
            check(all(v == 0 for v in dres.values()), f"Argus DRC failed on {cname}: {dres}")
            clean_circuits.append(cname)
            ok_lvs, lrep = _run_argus_lvs(tools, cdir, lvs_src, cname)
            check(ok_lvs, f"Argus LVS failed on {cname}:\n{lrep[:1200]}")
            lvs_passed.append(cname)
            inv_dirs[vt] = (cdir, inv_info, cdl)

        # 4b. PCM rpoly & 3-layer stacked MOM (from gdsOut!)
        for cname, gds_in, top_name, labels, cdl_body in (
            (
                "rpoly",
                aether_dir / "lay_rpoly.gds",
                "lay_rpoly",
                [
                    ("a", "M1", -m["res_ct_off"], geom.parse_um(r_w_s) / 2.0),
                    ("b", "M1", geom.parse_um(r_l_s) + m["res_ct_off"], geom.parse_um(r_w_s) / 2.0),
                ],
                f".SUBCKT lay_rpoly a b\nRR1 a b $[rpoly] $W={r_w_s} $L={r_l_s} M=1\n.ENDS lay_rpoly\n",
            ),
            (
                "mom3",
                aether_dir / "lay_mom.gds",
                "lay_mom",
                [
                    ("a", "M1", m["mom_fw"] / 2.0, m["mom_fw"] / 2.0),
                    ("b", "M1", m["mom_fw"] / 2.0, 4.0 + m["mom_pitch"] + m["mom_fw"] / 2.0),
                ],
                f"{empty_sp}\n.SUBCKT lay_mom a b\nXC1 a b / mom L_UM=4 NFINGER=5 NLAYER=3\n.ENDS lay_mom\n",
            ),
        ):
            cdir = argus_dir / cname
            cdir.mkdir()
            ly = kdb.Layout()
            ly.read(str(gds_in))
            tc = ly.top_cell()
            tc.flatten(True)
            for txt, lay, lx, ly_u in labels:
                g_num = lmap_by_name[lay][0]
                tc.shapes(ly.layer(g_num, 2)).insert(
                    kdb.Text(txt, kdb.Trans(round(lx * dbu), round(ly_u * dbu)))
                )
            ly.write(str(cdir / "layout.gds"))
            (cdir / "source.cdl").write_text(cdl_body, encoding="utf-8")
            dres = _run_argus_drc(tools, cdir, drc_src, top_name)
            check(all(v == 0 for v in dres.values()), f"Argus DRC failed on {cname}: {dres}")
            clean_circuits.append(cname)
            ok_lvs, lrep = _run_argus_lvs(tools, cdir, lvs_src, top_name)
            check(ok_lvs, f"Argus LVS failed on {cname}:\n{lrep[:1200]}")
            lvs_passed.append(cname)

        # 4c. Negative LVS controls: wrong W, missing PTAP physical bulk tap, missing MOM vias
        svt_dir, svt_inv, svt_cdl = inv_dirs["svt"]
        # Wrong W
        bad_w_dir = argus_dir / "inv_svt_badw"
        bad_w_dir.mkdir()
        shutil.copyfile(svt_dir / "layout.gds", bad_w_dir / "layout.gds")
        bad_cdl, nsub = re.subn(r"\bW=\S+", "W=7u", svt_cdl, count=1)
        check(nsub == 1, "failed to mutate inv_svt W")
        (bad_w_dir / "source.cdl").write_text(bad_cdl, encoding="utf-8")
        ok_bad, _ = _run_argus_lvs(tools, bad_w_dir, lvs_src, "inv_svt")
        check(not ok_bad, "Argus LVS failed to reject wrong MOS W")
        lvs_rejected.append("inv_svt_badw")

        # Deleted PTAP OD (missing physical bulk tap!)
        notap_dir = argus_dir / "inv_svt_notap"
        notap_dir.mkdir()
        ly = kdb.Layout()
        ly.read(str(svt_dir / "layout.gds"))
        tc = ly.cell("inv_svt")
        od_l = ly.layer(*spec["technology"]["display"]["OD"][:2])
        for sh in list(tc.shapes(od_l).each()):
            if sh.is_box() and sh.box.bottom * ly.dbu < -0.1:
                sh.delete()
        ly.write(str(notap_dir / "layout.gds"))
        (notap_dir / "source.cdl").write_text(svt_cdl, encoding="utf-8")
        ok_nt, _ = _run_argus_lvs(tools, notap_dir, lvs_src, "inv_svt")
        check(not ok_nt, "Argus LVS failed to reject missing PTAP bulk tap")
        lvs_rejected.append("inv_svt_notap")

        # Deleted V1/V2 vias in 3-layer stacked MOM
        novia_dir = argus_dir / "mom3_novia"
        novia_dir.mkdir()
        ly = kdb.Layout()
        ly.read(str(argus_dir / "mom3" / "layout.gds"))
        tc = ly.top_cell()
        for vk in ("V1", "V2", "V3"):
            if vk in spec["layers"]:
                tc.shapes(ly.layer(*spec["technology"]["display"][vk][:2])).clear()
        ly.write(str(novia_dir / "layout.gds"))
        shutil.copyfile(argus_dir / "mom3" / "source.cdl", novia_dir / "source.cdl")
        ok_nv, _ = _run_argus_lvs(tools, novia_dir, lvs_src, "lay_mom")
        check(not ok_nv, "Argus LVS failed to reject deleted MOM bus vias")
        lvs_rejected.append("mom3_novia")

        checks["argus_drc"] = {
            "ok": True,
            "boundaries": drc_bounds,
            "negative_controls": neg_drc,
            "clean_circuits": clean_circuits,
        }
        checks["argus_lvs"] = {
            "ok": True,
            "passed": lvs_passed,
            "rejected": lvs_rejected,
        }

        # ------------------------------------------------------------------
        # 5. RCExplorer (RCE): Argus -rcpvdb -> pvdb2oa -> empExtract DSPF + RC Delta
        # ------------------------------------------------------------------
        rce_dir = base / "rce"
        rce_dir.mkdir()

        plain_dir = rce_dir / "inv_plain"
        plain_dir.mkdir()
        shutil.copyfile(svt_dir / "layout.gds", plain_dir / "layout.gds")
        (plain_dir / "source.cdl").write_text(svt_cdl, encoding="utf-8")
        plain_dspf, plain_rc = _run_rce_extract(tools, plain_dir, kit, lib, lvs_src, "inv_svt")
        check(
            plain_rc["total_cap_ff"] > 0
            and plain_rc["total_res_ohm"] > 0
            and plain_rc["coupling_count"] > 0
            and {"in", "out", "vdd", "vss"} <= set(plain_rc["nets_ff"]),
            f"RCE plain inv_svt extraction incomplete: {plain_rc}",
        )

        spur_dir = rce_dir / "inv_via_spur"
        spur_dir.mkdir()
        _, spur_cdl = _build_inverter_gds(
            spec, "svt", "inv_svt", spur_dir / "layout.gds", kdb, m2_spur=True
        )
        (spur_dir / "source.cdl").write_text(spur_cdl, encoding="utf-8")
        _, spur_rc = _run_rce_extract(tools, spur_dir, kit, lib, lvs_src, "inv_svt")
        check(
            spur_rc["total_cap_ff"] > plain_rc["total_cap_ff"]
            and spur_rc["total_res_ohm"] > plain_rc["total_res_ohm"],
            f"RCE V1/M2 spur did not increase RC: plain={plain_rc} spur={spur_rc}",
        )
        checks["rce_pex"] = {
            "ok": True,
            "plain": {
                "total_cap_ff": round(plain_rc["total_cap_ff"], 4),
                "coupling_cap_ff": round(plain_rc["coupling_cap_ff"], 4),
                "total_res_ohm": round(plain_rc["total_res_ohm"], 4),
            },
            "via_spur": {
                "total_cap_ff": round(spur_rc["total_cap_ff"], 4),
                "coupling_cap_ff": round(spur_rc["coupling_cap_ff"], 4),
                "total_res_ohm": round(spur_rc["total_res_ohm"], 4),
            },
        }

        # ------------------------------------------------------------------
        # 6. ALPS Post-Layout Simulation on RCE DSPF (Pre vs Post across FF/TT/SS)
        # ------------------------------------------------------------------
        post_dir = rce_dir / "post_alps"
        post_dir.mkdir()
        shutil.copyfile(plain_dspf, post_dir / "inv_svt.dspf")
        mn_p, mp_p = svt_inv["mn_p"], svt_inv["mp_p"]
        half_vdd = round(vdd / 2.0, 6)
        post_corners = [c for c in ("tt", "ff", "ss") if c in spec["corners"]]
        delays = {}
        for cname in post_corners:
            sp_file = post_dir / f"inv_post_{cname}.sp"
            sp_file.write_text(
                f"* ALPS Pre vs RCE Post-Layout Inverter Delay ({lib} {cname})\n"
                f'.lib "{kit / "models/hspice" / (lib + ".lib")}" {cname}\n'
                f'.include "inv_svt.dspf"\n'
                f".temp 27\n"
                f".subckt inv_pre in out vdd vss\n"
                f"Mn out in vss vss nch w={mn_p['w']} l={mn_p['l']} nf={mn_p['nf']} m=1\n"
                f"Mp out in vdd vdd pch w={mp_p['w']} l={mp_p['l']} nf={mp_p['nf']} m=1\n"
                f".ends inv_pre\n"
                f"Vdd vdd 0 {vdd:g}\n"
                f"Vin in 0 pulse(0 {vdd:g} 100p 20p 20p 2n 4n)\n"
                f"Xpre in out_pre vdd 0 inv_pre\n"
                f"Cpre out_pre 0 5f\n"
                f"Xpost in out_post vdd 0 inv_svt\n"
                f"Cpost out_post 0 5f\n"
                f".tran 1p 4n\n"
                f".meas tran tfall_pre  trig v(in) val={half_vdd:g} rise=1 targ v(out_pre)  val={half_vdd:g} fall=1\n"
                f".meas tran trise_pre  trig v(in) val={half_vdd:g} fall=1 targ v(out_pre)  val={half_vdd:g} rise=1\n"
                f".meas tran tfall_post trig v(in) val={half_vdd:g} rise=1 targ v(out_post) val={half_vdd:g} fall=1\n"
                f".meas tran trise_post trig v(in) val={half_vdd:g} fall=1 targ v(out_post) val={half_vdd:g} rise=1\n"
                f".end\n",
                encoding="utf-8",
            )
            pp = subprocess.run(
                [tools["alps"], sp_file.name, "-log", f"post_{cname}.log"],
                cwd=post_dir,
                capture_output=True,
                text=True,
                timeout=60,
            )
            check(
                pp.returncode == 0 and "0 error(s)" in (pp.stdout + pp.stderr),
                f"ALPS post-layout {cname} failed:\n{(pp.stdout + pp.stderr)[-1200:]}",
            )
            pm = _parse_alps_measure(post_dir / f"{sp_file.name}.sim" / f"{sp_file.name}.measure")
            check(
                pm["tfall_post"] > pm["tfall_pre"] > 0
                and pm["trise_post"] > pm["trise_pre"] > 0,
                f"ALPS RCE post-layout did not slow down ({cname}): {pm}",
            )
            delays[cname] = {
                "tfall_pre_ps": round(pm["tfall_pre"] * 1e12, 3),
                "tfall_post_ps": round(pm["tfall_post"] * 1e12, 3),
                "trise_pre_ps": round(pm["trise_pre"] * 1e12, 3),
                "trise_post_ps": round(pm["trise_post"] * 1e12, 3),
            }
        if {"ff", "tt", "ss"} <= set(delays):
            check(
                delays["ff"]["tfall_post_ps"] < delays["tt"]["tfall_post_ps"] < delays["ss"]["tfall_post_ps"]
                and delays["ff"]["trise_post_ps"] < delays["tt"]["trise_post_ps"] < delays["ss"]["trise_post_ps"],
                f"ALPS RCE post-layout corner delay ordering failed: {delays}",
            )
        checks["rce_post_alps"] = {"ok": True, "delays": delays}

        return {
            "lib": lib,
            "ok": True,
            "status": "PASS",
            "tools": sorted(tools),
            "checks": checks,
        }
    finally:
        if own_work:
            shutil.rmtree(base, ignore_errors=True)
