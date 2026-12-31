"""Netlist the saved schematics through OCEAN and the SI CDL engine."""
from pathlib import Path
import math
import subprocess
import re
import shlex
from . import bjt, geom
from .schematic import defaults, devices, geometry, VIEWS
from .spec import check, supply
from .technology import placements

SI = """simLibName = "{lib}"
simCellName = "{cell}"
simViewName = "schematic"
simSimulator = "auCdl"
simNotIncremental = t
simReNetlistAll = t
simViewList = '("{view}" "schematic")
simStopList = '("{view}")
simNetlistHier = t
hnlNetlistFileName = "{filename}"
preserveBang = t
checkIncluded = nil
ansCdlSubcktCall = "X"
incFILE = ""
setEQUIV = ""
diodeModel = ""
capacitorModel = ""
checkVAL = nil
checkSCALE = nil
ansCdlPrintPinInfo = t
scale = "1.0"
ansCdlSimNetlistHier = t
resistorModel = ""
shortRES = nil
checkRES = t
checkCAP = t
checkDIO = t
checkAREA = nil
checkPERI = nil
checkMAP = nil
mapFile = ""
cdlShowParameter = nil
cdlUseElementAsSubckt = nil
pinMAP = nil
simCheckTermMismatchAction = "error"
simNetlistAll = t
"""


def execute(args, log):
    with open(log, "w") as f:
        subprocess.run(
            args, stdout=f, stderr=subprocess.STDOUT, check=True, timeout=240
        )
    text = Path(log).read_text()
    check("*Error*" not in text and "ERROR (" not in text, log + " netlisting failed")


def validate_views(spec, path=Path("views.txt")):
    rows = {}
    for line in path.read_text().splitlines():
        name, view, *pins = line.split()
        rows[name, view] = sorted(pins)
    expected = {
        (name, v): sorted(geometry(kind)[0])
        for name, kind in devices(spec)
        for v in VIEWS
    }
    check(rows == expected, "symbol/stop-view pin mismatch")
    return len(rows)


def read_oa(cell, spec):
    """Get device, ordered nets and parameters from reopened OA instance terminals."""
    kinds = dict(devices(spec))
    rows = {}
    for line in Path(cell + ".oa").read_text().splitlines():
        ref, dev, *fields = shlex.split(line)
        props = dict(x.split("=", 1) for x in fields if "=" in x)
        kind = kinds[dev]
        pins = geometry(kind)[0]
        nets = [props[k] for k in pins]
        def_map = dict(defaults(kind, spec, name=dev))
        params = {k: props.get(k, v) for k, v in def_map.items()}
        check(ref not in rows, "duplicate instance")
        rows[ref] = (dev, nets, params)
    return rows


def inverter(rows):
    check(set(rows) == {"Mn", "Mp"}, "inverter devices")
    lines = []
    for ref, (dev, nets, p) in sorted(rows.items()):
        nodes = " ".join("0" if x == "vss" else x for x in nets)
        extra = f" nf={p['nf']} m={p['m']}" if "nf" in p else ""
        lines.append(f"{ref} {nodes} {dev} W={p['w']} L={p['l']}{extra}")
    return "\n".join(lines)


def verify_deck(text, rows, cdl):
    lines = [
        s.split()
        for s in text.splitlines()
        if s.strip() and not s.lstrip().startswith(("*", ".", "//"))
    ]
    check(len(lines) == len(rows), "unexpected device count")
    for ref, (dev, nets, params) in rows.items():
        is_mos = len(nets) == 4
        is_bjt = len(nets) == 3
        is_cap = "nlayer" in params or "botLayer" in params or (not is_mos and not is_bjt and "w" not in params)
        prefix = ("M" if is_mos else "Q" if is_bjt else "X" if is_cap else "R") if cdl else ""
        (line,) = [v for v in lines if v[0] == prefix + ref]
        terms = " ".join(line[1:]).translate(str.maketrans("", "", "()[]$/")).split()
        check(
            terms[: len(nets) + 1] == nets + [dev],
            f"{ref} terminal order/model: {line}",
        )
        values = {
            k.lower(): v for k, v in (x.split("=", 1) for x in terms[len(nets) + 1 :])
        }
        if is_cap:
            expected = dict(
                l_um=params["l"],
                nfinger=params["m"],
                nlayer=params.get("nlayer", "1"),
            )
        elif is_bjt:
            if cdl:
                expected = {k: params[k] for k in ("ea", "m") if k in params}
            else:
                expected = {k: params[k] for k in ("we", "le", "m") if k in params}
        elif is_mos:
            if cdl:
                expected = {k: params[k] for k in ("l", "w", "m") if k in params}
            else:
                expected = {k: params[k] for k in ("w", "l", "nf", "m") if k in params}
        else:
            expected = {k: params[k] for k in ("w", "l", "m") if k in params}
        check(values == expected, f"{ref} parameters {values} != {expected}")


def native_test(cell, netlist, rows, spec):
    stage = "native_" + cell
    mos = cell.startswith("inv_")
    is_bjt = (not mos) and ("DUT" in rows) and (rows["DUT"][0] in spec.get("bjt", {}))
    tb = f"""simulator lang=spectre
include "tt.scs"
include "{netlist}"
"""
    if mos:
        vdd = supply(spec)
        tb += f"""Vdd (vdd 0) vsource dc={vdd}
Vss (vss 0) vsource dc=0
Vin (in 0) vsource dc=0
save out
sweep dc dev=Vin param=dc start=0 stop={vdd} step={vdd}
"""
    elif is_bjt:
        dev, nets, p = rows["DUT"]
        d = spec["bjt"][dev]
        sign = 1.0 if d["polarity"] == "npn" else -1.0
        tb += f"""Vc (c 0) vsource dc={sign * bjt.VCE_ANCHOR:g}
Vb (b 0) vsource dc={sign * bjt.VBE_ANCHOR:g}
Ve (e 0) vsource dc=0
save Vc:p Vb:p
bias dc
"""
    else:
        tb += """V1 (a 0) vsource dc=1 mag=1
V0 (b 0) vsource dc=0
save V1:p
test ac start=1M stop=2M lin=2
"""
    Path(stage + ".scs").write_text(tb)
    execute(
        ["spectre", stage + ".scs", "-format", "psfascii", "-raw", stage + ".raw"],
        stage + ".console",
    )
    raw = Path(stage + ".raw")
    if mos:
        high, low = map(
            float,
            re.findall(r'^"out" ([-+.0-9eE]+)$', (raw / "sweep.dc").read_text(), re.M),
        )
        check(high > 0.9 * vdd and low < 0.1 * vdd, stage + " inversion")
        return dict(high_V=high, low_V=low)
    if is_bjt:
        dev, nets, p = rows["DUT"]
        check(nets == ["c", "b", "e"], "BJT ports")
        d = spec["bjt"][dev]
        sign = 1.0 if d["polarity"] == "npn" else -1.0
        dc_txt = (raw / "bias.dc").read_text()
        ic = -sign * float(re.search(r'^"Vc:p" "I" (\S+)', dc_txt, re.M)[1])
        ib = -sign * float(re.search(r'^"Vb:p" "I" (\S+)', dc_txt, re.M)[1])
        area = (geom.parse_um(p["we"]) * geom.parse_um(p["le"])) / bjt.ref_area_um2(d)
        mult = int(p.get("m", "1"))
        target = bjt.dc_point(d, "tt", spec["corners"]["tt"], bjt.VBE_ANCHOR, bjt.VCE_ANCHOR, area=area, mult=mult)
        check(
            ic > 0 and ib > 0 and math.isclose(ic, target["ic_A"], rel_tol=1e-2),
            f"{stage} BJT electrical mismatch: ic={ic:g} != {target['ic_A']:g}",
        )
        return dict(ic_uA=ic * 1e6, beta=ic / ib)
    dev, nets, p = rows["DUT"]
    check(nets == ["a", "b"], "passive ports")
    i, j = map(
        float,
        re.search(
            r'^"V1:p" \((\S+) (\S+)\)', (raw / "test.ac").read_text(), re.M
        ).groups(),
    )
    if dev in spec["capacitors"]:
        m = geom.metrics(spec)
        value = -j / (2 * math.pi * 1e6) * 1e15
        nlayer = int(p.get("nlayer", "1"))
        expected = (
            nlayer
            * (int(p["m"]) - 1)
            * (float(p["l"]) - m["mom_fw"])
            * spec["capacitors"][dev]["edge_ff_um"]
        )
        field = "capacitance_ff"
    else:
        value = -1 / i
        mult = int(p.get("m", "1"))
        expected = (
            geom.parse_um(p["l"])
            / geom.parse_um(p["w"])
            * spec["resistors"][dev]["sheet"]
            * spec["corners"]["tt"]["r"]
            / mult
        )
        field = "resistance_ohm"
    check(math.isclose(value, expected, rel_tol=1e-5), stage + " electrical mismatch")
    return {field: value}


def run(spec, lib):
    count = validate_views(spec)
    execute(
        ["ocean", "-nograph", "-restore", "netlist.ocn", "-log", "ocean.log"],
        "ocean.console",
    )
    result = {}
    for cell, _ in placements(spec):
        rows = read_oa(cell, spec)
        net = Path("simulation") / cell / "spectre/schematic/netlist/netlist"
        scs = Path(cell + ".scs")
        scs.write_text(net.read_text())
        verify_deck(scs.read_text(), rows, False)
        for view, ext in [("auCdl", "cdl"), ("auLvs", "lvs")]:
            filename = cell + "." + ext
            Path("si.env").write_text(
                SI.format(lib=lib, cell=cell, view=view, filename=filename)
            )
            execute(["si", "-batch", "-command", "netlist"], filename + ".log")
            verify_deck(Path(filename).read_text(), rows, True)
        if cell.startswith("inv_"):
            Path(cell + ".from_oa.inc").write_text(inverter(rows) + "\n")
        result[cell] = native_test(cell, scs, rows, spec)
    return dict(
        views=count, engine="OCEAN Spectre + SI auCdl (auCdl/auLvs stops)", tt=result
    )
