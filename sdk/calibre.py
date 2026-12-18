"""Generate self-contained SVRF for the SDK planar device and interconnect stack."""
from decimal import Decimal
import re

from .technology import resolve
from .connectivity import METALS, VIA_R
from .spec import check, identifier, model


def number(value):
    return format(Decimal(str(value)), "f")


def header(spec, top, extraction):
    tech = spec["technology"]
    check(tech, "Calibre output requires technology")
    rows = [
        "// Synthetic OpenPDK example. Dimensions in um. Not for fabrication.",
        "LAYOUT SYSTEM GDSII",
        'LAYOUT PATH "layout.gds"',
        f'LAYOUT PRIMARY "{identifier(top)}"',
        f'PRECISION {tech["dbu"]}',
    ]
    # Separate mapped layers prevent other datatypes from entering the deck.
    used = {r[0] for r in tech["display"].values()}
    free = iter(n for n in range(1000, 65536) if n not in used)
    for layer in spec["layers"]:
        g, d = tech["display"][layer][:2]
        k = next(free)
        rows.extend([f"LAYER MAP {g} DATATYPE {d} {k}", f"LAYER g_{layer} {k}"])
        if extraction and layer in (*tech["routes"], "NW"):
            rows.append(f"LAYER MAP {g} TEXTTYPE {d} {k}")
    return rows


def drc(spec, top):
    rows = header(spec, top, False) + [
        'DRC RESULTS DATABASE "drc.results" ASCII',
        'DRC SUMMARY REPORT "drc.summary" REPLACE',
        "DRC MAXIMUM RESULTS ALL",
    ]
    names = set()
    for key, rule in spec["rules"].items():
        check(
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]*", key) and key.upper() not in names,
            f"invalid SVRF rule name {key}",
        )
        names.add(key.upper())
        kind, outer, *args = rule
        limit = number(args[-1])
        if kind == "enclosure":
            # A grown cut must be covered even if the surrounding layer is absent.
            op = f"(SIZE g_{args[0]} BY {limit}) NOT g_{outer}"
        else:
            op = {"width": "INTERNAL", "spacing": "EXTERNAL"}[
                kind
            ] + f" g_{outer} < {limit}"
        rows.append(f"{key} {{ {op} }}")
    return rows


def bulk_text(spec):
    occupied = {v[0] for v in spec["technology"]["display"].values()}
    return next(k for k in range(250, 0, -1) if k not in occupied)


def devices(spec):
    tech = spec["technology"]
    metals = " ".join("g_" + k for k in tech["routes"])
    rows = [
        'LVS POWER NAME "vdd"',
        'LVS GROUND NAME "vss"',
        "LVS RECOGNIZE GATES NONE",
        "LVS REDUCE PARALLEL MOS NO",
        "LVS REDUCE SERIES MOS NO",
        "// Virtual VDD/VSS ties include all shapes with these names. This stack has no tap PCell.",
        f"LAYER bulk_text {bulk_text(spec)}",
        f"TEXT LAYER {metals} g_NW bulk_text",
        f"PORT LAYER TEXT {metals}",
        "ATTACH bulk_text psub",
        'VIRTUAL CONNECT NAME "vdd" "vss"',
        "die = EXTENT",
        "psub = die NOT g_NW",
        "CONNECT psub",
        "CONNECT g_NW",
        "gate = g_OD AND g_PO",
        "sd = g_OD NOT g_PO",
        "nsd = sd NOT g_NW",
        "psd = sd AND g_NW",
    ]
    for v in tech["vias"].values():
        rows.append(f'CONNECT g_{v["bottom"]} g_{v["top"]} BY g_{v["cut"]}')
    poly = "g_PO"
    for r in spec["resistors"].values():
        poly = f'({poly} NOT g_{r["marker"]})'
    rows += [
        f"terminal_po = COPY {poly}"
        if not spec["resistors"]
        else f"terminal_po = {poly[1:-1]}",
        "CONNECT g_M1 nsd psd terminal_po BY g_CT",
    ]
    base = "gate"
    for vt, d in spec["mos"].items():
        if d["marker"]:
            base = f'({base} NOT g_{d["marker"]})'
    for vt, d in spec["mos"].items():
        expr = f'(gate AND g_{d["marker"]})' if d["marker"] else base
        for pol, op, bulk in [("n", "NOT", "psub"), ("p", "AND", "g_NW")]:
            name = model(pol, vt)
            typ = f"M{pol.upper()}({name})"
            rows.extend(
                [
                    f"seed_{name} = {expr} {op} g_NW",
                    f"DEVICE {typ} seed_{name} terminal_po(G) {pol}sd(S) {pol}sd(D) {bulk}(B) (S D)",
                    f"TRACE PROPERTY {typ} W W 0.0001",
                    f"TRACE PROPERTY {typ} L L 0.0001",
                ]
            )
    for name, r in spec["resistors"].items():
        rows.extend(
            [
                f'seed_{name} = g_PO AND g_{r["marker"]}',
                f"DEVICE R({name}) seed_{name} terminal_po(POS) terminal_po(NEG) (POS NEG) [",
                "  PROPERTY W,L",
                f"  W = 0.5*(PERIM_CO(POS,seed_{name})+PERIM_CO(NEG,seed_{name}))",
                f"  L = AREA(seed_{name})/W",
                "]",
                f"TRACE PROPERTY R({name}) W W 0.0001",
                f"TRACE PROPERTY R({name}) L L 0.0001",
            ]
        )
    for name, c in spec["capacitors"].items():
        marker = "g_" + c["marker"]
        # Shrink away both buses and the two outer fingers of the SDK MOM.
        rows.extend(
            [
                "// Single-level MOM: 0.4 um fingers and buses, 0.8 um pitch.",
                f"inner_{name} = SIZE {marker} BY -0.4",
                "// One marker rim keeps the auxiliary layer nonempty at m=2.",
                f"fingers_{name} = (inner_{name} AND g_M2) OR ({marker} NOT (SIZE {marker} BY -0.1))",
                f"DEVICE {name} {marker} g_M2(A) g_M2(B) <fingers_{name}> (A B) [",
                "  PROPERTY NFINGER,L_UM",
                f"  NFINGER = COUNT(fingers_{name})+1",
                f"  L_UM = PERIM({marker})*500000-(NFINGER*0.8-0.4)-1.2",
                "]",
                f"TRACE PROPERTY {name} NFINGER NFINGER 0",
                f"TRACE PROPERTY {name} L_UM L_UM 0.0001",
            ]
        )
    return rows


def extraction(spec, top, pex):
    rows = header(spec, top, True)
    if pex:
        rows.append('MASK SVDB DIRECTORY "svdb" XRC')
    else:
        extra = ' "devices.cdl"' if spec["capacitors"] else ""
        rows.extend(
            [
                "SOURCE SYSTEM SPICE",
                f'SOURCE PATH "source.cdl"{extra}',
                f'SOURCE PRIMARY "{top}"',
                'LVS REPORT "lvs.report"',
                'MASK SVDB DIRECTORY "svdb" QUERY',
            ]
        )
    rows += devices(spec)
    if pex:
        tech = spec["technology"]
        rows.extend(
            [
                'PEX NETLIST "pex.sp" HSPICE LAYOUTNAMES GROUND "VSS"',
                'PEX REPORT "pex.report" LAYOUTNAMES',
                "CAPACITANCE ORDER " + " ".join("g_" + m for m in tech["routes"]),
                "// Sheet resistance in ohms/square, intrinsic area capacitance in pF/um^2.",
            ]
        )
        for m in tech["routes"]:
            check(m in METALS, f"missing xRC coefficients for {m}")
            r, c = METALS[m]
            rows.extend(
                [
                    f"RESISTANCE SHEET g_{m} [{number(r)} 0]",
                    f"CAPACITANCE INTRINSIC g_{m} [{number(Decimal(str(c))/1000)} 0]",
                ]
            )
        for v in resolve(spec)[1].values():
            # xRC takes ohm*um^2 for an area-scaled cut resistance.
            coeff = Decimal(str(VIA_R)) * Decimal(str(v["width"])) ** 2
            rows.append(
                f'RESISTANCE CONNECTION VIANAME g_{v["cut"]} [{number(coeff)} 0]'
            )
    return rows


def render(spec, lib, top="TOP", kind="all"):
    identifier(lib)
    result = {}
    for key, folder in [("drc", "drc"), ("lvs", "lvs"), ("pex", "rcx")]:
        if kind not in ("all", key):
            continue
        rows = drc(spec, top) if key == "drc" else extraction(spec, top, key == "pex")
        result[f"Calibre/{folder}/{lib}.{key}"] = "\n".join(rows) + "\n"
        if key == "lvs" and spec["capacitors"]:
            result[
                "Calibre/lvs/devices.cdl"
            ] = "* Primitive pin order for auCdl MOM instances\n" + "".join(
                f".SUBCKT {n} A B\n.ENDS {n}\n" for n in spec["capacitors"]
            )
    check(result, "unknown Calibre deck")
    return result


def emit(path, spec, lib, top="TOP", kind="all"):
    for key, text in render(spec, lib, top, kind).items():
        dest = path / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)
