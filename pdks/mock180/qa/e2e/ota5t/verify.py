"""Use real OA exports with physical taps for electrical and physical verification."""
import argparse
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path

sys.dont_write_bytecode = True
from build import DEFINITION, build, spec  # noqa: E402
from sdk.calibre_check import execute  # noqa: E402
from sdk import spectre  # noqa: E402
import pex  # noqa: E402


def stream(data):
    pins = {}
    for row in Path("pins.txt").read_text().splitlines():
        name, layer, x, y = row.replace("(", "").replace(")", "").split()
        pins[name] = (layer, float(x), float(y))
    spec.check(set(pins) == set("inp inn out vdd vss vbias".split()), "missing pin")
    # raw.gds carries real OA labels exported via mapfile (TEXTTYPE 2); no patching!
    shutil.copyfile("raw.gds", "layout.gds")
    for kind in ("drc", "lvs"):
        file = Path("mock180/oa/Calibre") / kind / ("mock180." + kind)
        Path(file.name).write_text(file.read_text().replace('"TOP"', '"ota5"'))
    shutil.copy("mock180/oa/Calibre/lvs/devices.cdl", ".")
    execute(Path.cwd(), "drc", "-drc", "mock180.drc")
    counts = re.findall(
        r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)",
        Path("drc.summary").read_text(),
    )
    print(counts, flush=True)
    spec.check(
        len(counts) == len(data["rules"]) and not any(int(n) for k, n in counts),
        "see drc.summary",
    )
    log = execute(
        Path.cwd(), "lvs", "-lvs", "-hier", "-spice", "extracted.sp", "mock180.lvs"
    )
    spec.check("LVS completed. CORRECT." in log, "see lvs.report")
    print("LVS CORRECT")
    return dict(drc={k: int(n) for k, n in counts}, lvs="CORRECT")


def source():
    cdl = Path("source.cdl").read_text().split(".SUBCKT ")[1]
    hdr, *lines = cdl.strip().splitlines()
    spec.check(
        hdr.split() == ["ota5", "inn", "inp", "out", "vbias", "vdd", "vss"]
        and len(lines) == 6,
        "unexpected CDL",
    )
    Path("ota5.sp").write_text(
        "* mock180, from SI auLvs\n.subckt " + hdr + "\n" + "\n".join(lines) + "\n"
    )


def simulate(model, pins, tag="", corners=("tt", "ss", "ff")):
    results = {}
    for c in corners:
        key = c + tag
        deck = (
            spectre.header(f"mock180/oa/models/spectre/{c}.scs")
            + f"""include "{model}"
Vdd (vdd 0) vsource dc=1.8
Vb (vbias 0) vsource dc=0.63
Vp (inp 0) vsource dc=1.05 mag=0.5
Vn (inn 0) vsource dc=1.05 mag=0.5 phase=180
Xamp ({pins}) ota5
CL (out 0) capacitor c=1p
save out Vdd:p
bias dc
response ac start=10 stop=1G dec=100
sweep dc dev=Vp param=dc start=1.0499 stop=1.0501 step=.0001
"""
        )
        data = spectre.run(
            key,
            deck,
            {
                "bias.dc": ["out", "Vdd:p"],
                "sweep.dc": ["out"],
                "response.ac": ["freq", "out"],
            },
        )
        v, i = data["bias.dc"][0]
        db = [(math.log10(f), 20 * math.log10(abs(y))) for f, y in data["response.ac"]]
        a = db[0][1]
        u = 10 ** spectre.crossing(db, 0, False)
        (low,), _, (high,) = data["sweep.dc"]
        slope = (high - low) / 0.0002
        spec.check(
            abs(slope / 10 ** (a / 20) - 1) < 0.02, "check input polarity and slope"
        )
        spec.check(0.4 < v < 1.6 and i < 0 and a > 35.669 and u > 1e6, c)
        results[c] = dict(
            dc_gain=slope, vout_V=v, idd_uA=-i * 1e6, gain_dB=a, unity_MHz=u / 1e6
        )
    return results


def sensitivity(pins, pre):
    # Keep every capacitor and reduce selected resistors to 100 microohms.
    original = Path("ota5.pex.sp").read_text().splitlines()
    out = {}
    for case in ("VDD", "ALL"):
        lines = []
        active = False
        for line in original:
            if line.startswith(".subckt "):
                active = case == "ALL" or line.split()[1] == "PM_OTA5%" + case
            if active and re.match(r"^r[0-9]+ ", line):
                line = line.rsplit(" ", 1)[0] + " 0.0001"
            lines.append(line)
        target = f"small_{case}.sp"
        Path(target).write_text("\n".join(lines) + "\n")
        out[case] = simulate(target, pins, "_" + case, ["tt"])["tt"]["vout_V"]
    spec.check(abs(out["ALL"] - pre["tt"]["vout_V"]) < 0.001, "near-zero R DC mismatch")
    return out


def verify(saved, work, output=None, backend="auto"):
    data = spec.load(DEFINITION / "requests")
    if work:
        os.chdir(work)
    else:
        build(saved, output, backend=backend)
    source()
    report = stream(data)
    report["input"] = (
        "existing exports" if work else ("saved OA" if saved else "rebuilt OA")
    )
    if Path("backend.txt").is_file():
        report["layout_backend"] = Path("backend.txt").read_text().strip()
    report["layout_audit"] = pex.layout_audit(Path("layout.gds"), data)
    report["pex"] = pex.extract(Path.cwd(), data)
    pins = pex.post_netlist()
    pre = simulate("ota5.sp", "inn inp out vbias vdd 0")
    post = simulate("ota5.pex.sp", pins, "_post")
    for c, before in pre.items():
        after = post[c]
        spec.check(
            abs(after["gain_dB"] - before["gain_dB"]) < 1
            and 0.95 < after["unity_MHz"] / before["unity_MHz"] < 1
            and abs(after["vout_V"] - before["vout_V"]) < 0.1,
            c + " unexpected post-layout result",
        )
    report.update(pre=pre, post=post, small_R_tt_vout_V=sensitivity(pins, pre))
    report["controls"] = pex.controls(report["pex"], data)
    Path("results.json").write_text(json.dumps(pre, indent=2) + "\n")
    Path("verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASS", Path.cwd() / "verification.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--saved",
        action="store_true",
        help="verify the supplied OA library directly instead of rebuilding it",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "ted", "oa"),
        default="auto",
        help="layout backend: auto (TED if ted/ & runtime present, else OA), ted, or oa",
    )
    parser.add_argument(
        "work",
        nargs="?",
        type=Path,
        help="reuse raw.gds, source.cdl and pins.txt from build.py",
    )
    parser.add_argument("--output", type=Path, help="new isolated working directory")
    args = parser.parse_args()
    if (args.saved or args.output) and args.work:
        parser.error("select one input")
    verify(args.saved, args.work, args.output, backend=args.backend)
