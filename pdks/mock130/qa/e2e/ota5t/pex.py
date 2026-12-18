"""Check mock130 xRC on the OTA and adapt its virtual body ties for Spectre."""
from pathlib import Path
import math
import re
import shutil
import klayout.db as db

from pdksdk.calibre_check import execute
from pdksdk.connectivity import METALS, VIA_R
from pdksdk.spec import check


def extract(folder):
    rules = Path("mock130/Calibre/rcx/mock130.pex").read_text()
    (folder / "mock130.pex").write_text(rules.replace('"TOP"', '"ota5"'))
    for step in ("phdb", "pdb", "fmt"):
        execute(
            folder,
            step,
            "-xrc",
            "-" + step,
            *(() if step == "phdb" else ("-rc",)),
            "mock130.pex",
        )
    raw = (folder / "pex.sp.pex").read_text()
    nets = {}
    for name, body in re.findall(
        r"^\.subckt PM_OTA5%(\S+)(.*?)^\.ends", raw, re.M | re.S | re.I
    ):
        caps = [
            float(x)
            for x in re.findall(
                r"^c\d+\s+\S+\s+VSS\s+([\d.eE+-]+)f$", body, re.M | re.I
            )
        ]
        resist = [
            float(x)
            for x in re.findall(r"^r\d+\s+\S+\s+\S+\s+([\d.eE+-]+)$", body, re.M | re.I)
        ]
        check(
            caps and resist and min(caps + resist) > 0 and name not in nets,
            "invalid RC " + name,
        )
        nets[name] = dict(
            c_ff=sum(caps),
            r_sum_ohm=sum(resist),
            capacitors=len(caps),
            resistors=len(resist),
        )
    check(
        len(nets) == 8 and set("INN INP OUT VSS VDD VBIAS".split()) <= nets.keys(),
        "missing RC nets",
    )
    for n in ("INP", "INN"):
        check(
            math.isclose(
                nets[n]["r_sum_ohm"], 2.2 / 0.4 * METALS["M1"][0], rel_tol=0.001
            )
            and math.isclose(
                nets[n]["c_ff"], 2.6 * 0.4 * METALS["M1"][1], rel_tol=0.001
            ),
            n + " RC mismatch",
        )
    g = db.Layout()
    g.read(str(folder / "layout.gds"))

    def area(layer):
        return (
            db.Region(g.cell("ota5").begin_shapes_rec(g.layer(layer, 0)))
            .merged()
            .area()
            * g.dbu**2
        )

    expected = area(10) * METALS["M1"][1] + area(12) * METALS["M2"][1]
    total = sum(n["c_ff"] for n in nets.values())
    check(math.isclose(total, expected, rel_tol=0.001), f"C {total} != {expected} fF")
    # OUT has two M1 branches and one M2 branch connected by a single V1.
    rout = (0.5 + 4.5) / 0.4 * METALS["M1"][0] + 2.9 / 0.4 * METALS["M2"][0] + VIA_R
    check(math.isclose(nets["OUT"]["r_sum_ohm"], rout, rel_tol=0.001), "OUT resistance")
    return dict(nets=nets, total_ff=total, area_estimate_ff=expected)


def post_netlist():
    top = Path("pex.sp").read_text()
    rc = Path("pex.sp.pex").read_text()
    calls = Path("pex.sp.OTA5.pxi").read_text()
    pins = re.search(r"^\.subckt OTA5 +(.*)$", top, re.M)[1].split()
    check(
        len(pins) == 6 and set(pins) == set("VSS VDD OUT VBIAS INP INN".split()),
        "xRC pin order",
    )
    mos = [s.split() for s in top.splitlines() if re.match(r"^M\d+ ", s)]
    check(len(mos) == 5 and sum(m[5] == "NCH" for m in mos) == 3, "xRC device count")
    # No physical well taps in mock130. Only tie isolated body-only terminals.
    ties = []
    for model, rail in [("NCH", "VSS"), ("PCH", "VDD")]:
        (body,) = {m[4] for m in mos if m[5] == model}
        (call,) = [
            s.split()
            for s in calls.splitlines()
            if s.startswith("x_PM_OTA5%" + rail + " ")
        ]
        block = (
            rc.split(".subckt PM_OTA5%" + rail + " ")[1].split(".ends")[0].splitlines()
        )
        check(
            body in call[1:-1]
            and body.endswith("_b")
            and all(body not in m[1:4] for m in mos),
            "bulk mapping",
        )
        pin = block[0].split()[call.index(body) - 1]
        check(
            all(pin not in row.split()[1:3] for row in block[1:] if row.strip()),
            "check existing body connection",
        )
        ties.append(f"Vtie_{rail} {body} {rail} 0")

    def data(text):
        return "\n".join(
            s for s in text.splitlines() if s.strip() and not s.startswith("*")
        )

    deck = (
        data(top)
        .replace('.include "pex.sp.pex"', data(rc))
        .replace('.include "pex.sp.OTA5.pxi"', data(calls) + "\n" + "\n".join(ties))
    )
    check(
        ".include" not in deck and len(re.findall("^x_PM_", deck, re.M)) == 8,
        "incomplete xRC netlist",
    )
    Path("ota5.pex.sp").write_text(
        "* OTA5 mock130 xRC with explicit virtual body ties Vtie_VSS and Vtie_VDD\n"
        + deck
        + "\n"
    )
    return " ".join("0" if n == "VSS" else n.lower() for n in pins)


def controls(base):
    """Inject isolated faults in copies only. Keep the nominal database intact."""
    for case in ("narrow", "wrong_w", "extra_m2"):
        folder = Path(case)
        folder.mkdir(exist_ok=True)
        for name in ("layout.gds", "source.cdl", "devices.cdl", "mock130.drc", "mock130.lvs"):
            shutil.copy(name, folder)

    def add(case, layer, box):
        g = db.Layout()
        dest = Path(case) / "layout.gds"
        g.read(str(dest))
        g.cell("ota5").shapes(g.layer(layer, 0)).insert(db.DBox(*box))
        g.write(str(dest))

    add("narrow", 10, (-1.1, 7.1, -0.9, 7.7))
    execute(Path("narrow"), "drc", "-drc", "mock130.drc")
    check(
        re.search(
            r"RULECHECK\s+M1\.W\s+.*TOTAL Result Count\s*=\s*[1-9]",
            Path("narrow/drc.summary").read_text(),
        ),
        "missed M1 width fault",
    )
    path = Path("wrong_w/source.cdl")
    modified, n = re.subn(r"^(MM1 .*?W=)2u", r"\g<1>3u", path.read_text(), flags=re.M)
    check(n == 1, "missing M1")
    path.write_text(modified)
    log = execute(
        path.parent, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", "mock130.lvs"
    )
    check(
        "LVS completed. INCORRECT." in log
        and "Property errors" in Path("wrong_w/lvs.report").read_text(),
        "missed width mismatch",
    )
    add("extra_m2", 12, (9.5, 4.8, 10.6, 5.2))
    changed = extract(Path("extra_m2"))
    delta = changed["nets"]["OUT"]["c_ff"] - base["nets"]["OUT"]["c_ff"]
    check(
        math.isclose(delta, 0.4 * METALS["M2"][1], abs_tol=0.0001),
        "M2 capacitance sensitivity",
    )
    return dict(
        m1_width_rejected=True, mos_width_rejected=True, extra_m2_out_delta_ff=delta
    )
