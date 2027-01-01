"""Mini's bundled five-transistor OTA acceptance case."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from .spec import check, supply

BASE = "qa/e2e/ota5t"
FILES = "README.md build.py cds.lib layout.svg ota5.pex.sp ota5.sp pex.py results.json schematic.svg verification.json verify.py".split()
NATIVE = {
    BASE + "/" + rel
    for rel in (
        "ota5.gds",
        "mini_ota/.oalib",
        "mini_ota/data.dm",
        "mini_ota/ota5/layout/layout.oa",
        "mini_ota/ota5/layout/master.tag",
        "mini_ota/ota5/schematic/sch.oa",
        "mini_ota/ota5/schematic/master.tag",
        "mini_ota/ota5/schematic/data.dm",
    )
}
ROOT = Path(__file__).resolve().parents[1]
DIGEST = "0cf2380237c4c11de896592db37ecf2fb22ca27ee6e08ad66a668f81e1b74e2d"


def templates():
    # The checked-in example itself is the single source for exported kits.
    result = {}
    digest = hashlib.sha256()
    for name in FILES:
        path = ROOT / "pdks/mini" / BASE / name
        check(path.is_file() and path.resolve() == path, "missing OTA input " + name)
        data = path.read_bytes()
        digest.update(name.encode() + b"\0" + data + b"\0")
        result["e2e/ota5t/" + name] = data.decode()
    check(digest.hexdigest() == DIGEST, "stale OTA inputs")
    return result


def run(pdk, work):
    case = pdk / BASE
    output = work / "ota5t"
    cmd = [sys.executable, "-B", str(case / "verify.py"), "--output", str(output)]
    if (case / "mini_ota").is_dir():
        cmd.append("--saved")
    log = work / "ota5t.log"
    print("QA e2e/ota5t", log, flush=True)
    with log.open("w") as f:
        proc = subprocess.run(
            cmd,
            cwd=work,
            env=dict(os.environ, OPENPDK_SDK=str(ROOT)),
            stdout=f,
            stderr=subprocess.STDOUT,
            timeout=1200,
        )
    check(proc.returncode == 0, "OTA5T failed: " + str(log))
    return json.loads((output / "verification.json").read_text())


def checks(add, spec, result):
    def case(name, stimulus, expected, ok):
        add("e2e", "ota5t/" + name, stimulus, expected, ok)

    la = result.get("layout_audit", {})
    la_ok = all(
        la.get(k) is True
        for k in (
            "m3_power_rails",
            "no_guardring_m1_bridge",
            "no_pin_layer_shapes",
            "double_via_clean",
            "pmos_signal_flow",
            "compact_guardring_packing",
        )
    )
    case(
        "drc",
        "OA layout / Stream / Calibre",
        "all rules clean",
        result.get("drc") == {key.upper(): 0 for key in spec["rules"]} and la_ok,
    )
    case("lvs", "SI auLvs / Calibre", "CORRECT", result.get("lvs") == "CORRECT")
    pex = result.get("pex", {})
    nets = pex.get("nets", {})
    case(
        "pex",
        "Calibre xRC",
        "8 nets, matched inputs, ground C within 0.1% of exposed GDS area",
        len(nets) == 8
        and set("INP INN OUT VDD VSS VBIAS".split()) <= nets.keys()
        and math.isclose(nets["INP"]["c_ff"], nets["INN"]["c_ff"], rel_tol=1e-4)
        and pex.get("total_ff", 0) > 0
        and math.isclose(
            pex["total_ff"], pex.get("area_estimate_ff", 0), rel_tol=0.001
        ),
    )
    for c in ("tt", "ss", "ff"):
        if c not in spec["corners"]:
            continue
        pre = result.get("pre", {}).get(c, {})
        post = result.get("post", {}).get(c, {})
        target = spec["benchmarks"][c]
        case(
            c,
            "Spectre pre/post 1 pF, physical body ties",
            "pre vs baseline: gain ±0.5 dB, UGF/Idd ±5%, output ±15 mV. Post: gain delta <1 dB, UGF drop <5%, output shift <100 mV",
            all(
                m.get("gain_dB", 0)
                > (target["gain_dB"] - 1.5 if spec["testbench"] else 30)
                and m.get("unity_MHz", 0) > 1
                and 0.4 < m.get("vout_V", 0) < supply(spec) - 0.2
                and m.get("idd_uA", 0) > 0
                and m.get("dc_gain", 0) > 0
                for m in (pre, post)
            )
            and abs(pre["gain_dB"] - target["gain_dB"]) < 0.5
            and abs(pre["vout_V"] - target["vout_V"]) < 0.015
            and all(abs(pre[k] / target[k] - 1) < 0.05 for k in ("idd_uA", "unity_MHz"))
            and abs(post["gain_dB"] - pre["gain_dB"]) < 1
            and 0.95 < post["unity_MHz"] / pre["unity_MHz"] < 1
            and abs(post["vout_V"] - pre["vout_V"]) < 0.1,
        )
    ctl = result.get("controls", {})
    case(
        "narrow",
        "M1 width 0.5*M1.W",
        "M1.W violation",
        ctl.get("m1_width_rejected") is True,
    )
    case(
        "wrong_w",
        "M1 transistor W +50%",
        "property mismatch",
        ctl.get("mos_width_rejected") is True,
    )
    case(
        "no_tap",
        "delete PTAP OD",
        "missing body tap",
        ctl.get("missing_tap_rejected") is True,
    )
    case(
        "extra_m2",
        "OUT +0.4 um^2 exposed M2",
        "+0.12 fF",
        math.isclose(ctl.get("extra_m2_out_delta_ff", 0), 0.12, abs_tol=0.0005),
    )
    case(
        "small_r",
        "TT R=0.1 mohm",
        "DC output within 1 mV of schematic",
        abs(
            result.get("small_R_tt_vout_V", {}).get("ALL", -1)
            - result.get("pre", {}).get("tt", {}).get("vout_V", 1)
        )
        < 0.001,
    )


def mock_templates(lib, spec):
    """Reuse the project-owned 5T fixture with node-scaled sizing, never mini's measured outputs."""
    from . import geom, ted_pdk

    vdd = supply(spec)
    bench = spec["testbench"]
    bias = bench.get("bias_V", 0.63)
    cm = bench.get("cm_V", 1.05)
    floor = (
        min(v["gain_dB"] for v in spec["benchmarks"].values()) - 1.5 if bench else 30
    )
    p = ted_pdk.ota5_ted_params(spec)
    l_s = geom.format_um(p["ota_l_um"])
    dp_ws = geom.format_um(p["dp_w_um"])
    pm_ws = geom.format_um(p["pm_w_um"])
    tail_ws = geom.format_um(p["tail_w_um"])
    result = {}
    for name, text in templates().items():
        if name.endswith((".json", "README.md", "ota5.pex.sp", "ota5.sp")):
            continue
        text = text.replace("mini", lib).replace("MINI", lib.upper())
        if name.endswith("cds.lib"):
            # Mock PDKs do not bundle a prebuilt <lib>_ota library; avoid a dangling DEFINE.
            text = (
                "DEFINE basic $CDSHOME/tools/dfII/etc/cdslib/basic\n"
                "INCLUDE ../../../oa/cds.lib\n"
            )
        elif name.endswith("schematic.svg"):
            text = (
                text.replace('y="312.983437">8/0.54<', f'y="312.983437">{p["dp_w_um"]:g}/{p["ota_l_um"]:g}<')
                .replace('y="150.983437">6/0.54<', f'y="150.983437">{p["pm_w_um"]:g}/{p["ota_l_um"]:g}<')
                .replace('y="474.983437">6/0.54<', f'y="474.983437">{p["tail_w_um"]:g}/{p["ota_l_um"]:g}<')
            )
        elif name.endswith("verify.py"):
            for before, after in [
                ("a > 30", f"a > {floor:g}"),
                ("dc=1.2", f"dc={vdd:g}"),
                ("dc=0.59", f"dc={bias:g}"),
                ("dc=0.85 mag", f"dc={cm:g} mag"),
                ("start=0.8499 stop=0.8501", f"start={cm-.0001:g} stop={cm+.0001:g}"),
                ("0.4 < v < 1 and", f"0.4 < v < {vdd-.2:g} and"),
            ]:
                check(before in text, "OTA template mismatch " + before)
                text = text.replace(before, after)
        result[name] = text
    result[
        "e2e/ota5t/ota5.sp"
    ] = f"""* {lib}, from SI auLvs
.subckt ota5 inn inp out vbias vdd vss
MM5 net14 vbias vss vss nch W={tail_ws} L={l_s} M=1
MM2 out inn net14 vss nch W={dp_ws} L={l_s} M=1
MM1 net16 inp net14 vss nch W={dp_ws} L={l_s} M=1
MM4 out net16 vdd vdd pch W={pm_ws} L={l_s} M=1
MM3 net16 net16 vdd vdd pch W={pm_ws} L={l_s} M=1
.ENDS
"""
    result[
        "e2e/ota5t/README.md"
    ] = f"""# {lib}_ota / ota5

Run `python3 verify.py` from this directory (supports `--backend auto|ted|oa`). Inside a relocated delivery tree, set `OPENPDK_SDK` to the matching SDK root first. Inspect [schematic.svg](schematic.svg), [layout.svg](layout.svg), and [pin order](ota5.sp). The bundled figures follow the same topology as the reference 5T fixture; live execution regenerates an isolated OA library and GDS scaled to this node.

Transistor sizing (saturated across all corners): `L = {p['ota_l_um']:g} µm`, differential pair `M1`/`M2` `W = {p['dp_w_um']:g} µm` (`{p['dp_nf']*p['dp_m']} × {p['dp_wf_um']:g} µm`), current mirror `M3`/`M4` `W = {p['pm_w_um']:g} µm` (`{2*p['pm_nf']} × {p['pm_wf_um']:g} µm`), tail source `M5` `W = {p['tail_w_um']:g} µm` (`{p['tail_nf']} × {p['tail_wf_um']:g} µm`).

{vdd:g} V supply, {cm:g} V input common-mode, {bias:g} V tail bias, 1 pF load, 27 °C. The gate requires TT, SS, and FF pre/post simulation to satisfy [cases.csv](cases.csv). Inspect `verification.json`, `layout.gds`, `ota5.pex.sp`, and signoff reports in the work directory. Uses physical `NTAP`/`PTAP` substrate contacts and `Vtie`-free xRC extraction with resistive DC paths to physical bulks. Results are for flow regression only and do not represent silicon-calibrated op-amp gain, phase margin, or tapeout signoff.
"""
    return result
