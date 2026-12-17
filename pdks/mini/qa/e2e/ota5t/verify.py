"""Use real OA exports for electrical and physical verification."""
import json
import re
import argparse
import sys

import shutil
import os
from pathlib import Path
import klayout.db as db

sys.dont_write_bytecode = True
from build import build, netlist, spec  # noqa: E402
from pdksdk.calibre_check import execute  # noqa: E402
import pex  # noqa: E402


def stream():
    g = db.Layout()
    g.read("raw.gds")
    top = g.cell("ota5")
    pins = {}
    for row in Path("pins.txt").read_text().splitlines():
        name, layer, x, y = row.replace("(", "").replace(")", "").split()
        pins[name] = ({"M1": 10, "M2": 12}[layer], float(x), float(y))
    spec.check(set(pins) == set("inp inn out vdd vss vbias".split()), "missing pin")
    # Use the mini deck's explicit well/substrate annotation convention.
    for name, (layer, x, y) in list(pins.items()) + [
        ("vdd", (5, 4, 10)),
        ("vss", (250, 4, 4)),
    ]:
        top.shapes(g.layer(layer, 0)).insert(db.DText(name, x, y))
    g.write("layout.gds")
    for kind in ("drc", "lvs"):
        file = Path("mini/Calibre") / kind / ("mini." + kind)
        Path(file.name).write_text(file.read_text().replace('"TOP"', '"ota5"'))
    shutil.copy("mini/Calibre/lvs/devices.cdl", ".")
    execute(Path.cwd(), "drc", "-drc", "mini.drc")
    counts = re.findall(
        r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)",
        Path("drc.summary").read_text(),
    )
    print(counts, flush=True)
    spec.check(
        len(counts) == 14 and not any(int(n) for k, n in counts), "see drc.summary"
    )
    log = execute(
        Path.cwd(), "lvs", "-lvs", "-hier", "-spice", "extracted.sp", "mini.lvs"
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
        "* mini, from SI auLvs\n.subckt " + hdr + "\n" + "\n".join(lines) + "\n"
    )


def simulate(model, pins, tag="", corners=("tt", "ss", "ff")):
    results = {}
    for c in corners:
        key = c + tag
        deck = f"""mini five transistor OTA
.include mini/models/ngspice/{c}.model
.include {model}
Vdd vdd 0 1.2
Vb vbias 0 0.55
Vp inp 0 0.8 AC 0.5
Vn inn 0 0.8 AC 0.5 180
Xamp {pins} ota5
CL out 0 1p
.temp 27
.control
op
print v(out) i(vdd)
ac dec 100 1 1g
meas ac gain find vdb(out) at=10
meas ac unity when vdb(out)=0 fall=1
dc Vp 0.7998 0.8002 0.00001
meas dc low find v(out) at=0.7999
meas dc high find v(out) at=0.8001
quit
.endc
.end
"""
        Path(key + ".cir").write_text(deck)
        netlist.execute(["ngspice", "-b", key + ".cir"], key + ".log")
        log = Path(key + ".log").read_text()

        spec.check(
            not re.search(r"error:|singular matrix|failed!", log, re.I),
            key + " simulation error",
        )

        def val(k):
            return float(
                re.search(r"(?im)^" + re.escape(k) + r"\s*=\s*([.e+\d-]+)", log)[1]
            )

        v, i, a, u = map(val, ["v(out)", "i(vdd)", "gain", "unity"])
        slope = (val("high") - val("low")) / 0.0002
        spec.check(
            abs(slope / 10 ** (a / 20) - 1) < 0.02, "check input polarity and slope"
        )
        spec.check(0.4 < v < 1 and i < 0 and a > 30 and u > 1e6, c)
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


def verify(saved, work, output=None):
    if work:
        os.chdir(work)
    else:
        build(saved, output)
    source()
    report = stream()
    report["input"] = (
        "existing exports" if work else ("saved OA" if saved else "rebuilt OA")
    )
    report["pex"] = pex.extract(Path.cwd())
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
    report["controls"] = pex.controls(report["pex"])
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
        "work",
        nargs="?",
        type=Path,
        help="reuse raw.gds, source.cdl and pins.txt from build.py",
    )
    parser.add_argument("--output", type=Path, help="new isolated working directory")
    args = parser.parse_args()
    if (args.saved or args.output) and args.work:
        parser.error("select one input")
    verify(args.saved, args.work, args.output)
