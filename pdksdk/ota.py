"""Mini's bundled five-transistor OTA acceptance case."""
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from .spec import check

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
DIGEST = "92964c1e605ab9b10e026cc7391967d62ae2965b16c2c68535efc90a3372dbaa"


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

    case(
        "drc",
        "OA layout / Stream / Calibre",
        "all rules clean",
        result.get("drc") == {key.upper(): 0 for key in spec["rules"]},
    )
    case("lvs", "SI auLvs / Calibre", "CORRECT", result.get("lvs") == "CORRECT")
    pex = result.get("pex", {})
    nets = pex.get("nets", {})
    case(
        "pex",
        "Calibre xRC",
        "8 nets, matched inputs, C within 0.1% of GDS",
        len(nets) == 8
        and set("INP INN OUT VDD VSS VBIAS".split()) <= nets.keys()
        and nets["INP"] == nets["INN"]
        and pex.get("total_ff", 0) > 0
        and math.isclose(
            pex["total_ff"], pex.get("area_estimate_ff", 0), rel_tol=0.001
        ),
    )
    for c in spec["corners"]:
        pre = result.get("pre", {}).get(c, {})
        post = result.get("post", {}).get(c, {})
        case(
            c,
            "ngspice pre/post 1 pF, virtual body ties",
            "gain delta <1 dB, UGF drop <5%, output shift <100 mV",
            all(
                m.get("gain_dB", 0) > 30
                and m.get("unity_MHz", 0) > 1
                and 0.4 < m.get("vout_V", 0) < 1
                and m.get("idd_uA", 0) > 0
                and m.get("dc_gain", 0) > 0
                for m in (pre, post)
            )
            and abs(post["gain_dB"] - pre["gain_dB"]) < 1
            and 0.95 < post["unity_MHz"] / pre["unity_MHz"] < 1
            and abs(post["vout_V"] - pre["vout_V"]) < 0.1,
        )
    ctl = result.get("controls", {})
    case(
        "narrow",
        "M1 width 0.2 um",
        "M1.W violation",
        ctl.get("m1_width_rejected") is True,
    )
    case(
        "wrong_w",
        "M1 transistor W=3 um",
        "property mismatch",
        ctl.get("mos_width_rejected") is True,
    )
    case(
        "extra_m2",
        "OUT +1 um M2",
        "+0.12 fF",
        math.isclose(ctl.get("extra_m2_out_delta_ff", 0), 0.12, abs_tol=0.0001),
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
