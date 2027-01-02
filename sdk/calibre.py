"""Generate foundry-style Calibre SVRF for DRC, physical-tap LVS, and multi-metal xRC."""
from decimal import Decimal
import re

from . import geom
from .technology import resolve
from .connectivity import METALS, VIA_R
from .spec import check, identifier, model


def number(value):
    return format(Decimal(str(value)), "f")


def header(spec, top, extraction, *, embed=False, pex=False):
    tech = spec["technology"]
    check(tech, "Calibre output requires technology")
    rows = ["// Synthetic OpenPDK SVRF. Dimensions in um. Not for fabrication."]
    if not embed:
        rows.extend(
            [
                "LAYOUT SYSTEM GDSII",
                'LAYOUT PATH "layout.gds"',
                f'LAYOUT PRIMARY "{identifier(top)}"',
            ]
        )
    dbu = tech["dbu"]
    if pex:
        # Preserve physical dimensions while resolving sub-grid RC partitions.
        rows += [f"PRECISION {10 * dbu}", f"LAYOUT PRECISION {dbu}", "LAYOUT MAGNIFY AUTO"]
    else:
        rows.append(f"PRECISION {dbu}")
    used = {r[0] for r in tech["display"].values()}
    free = iter(n for n in range(1000, 65536) if n not in used)
    routes = set(tech["routes"])
    for layer in spec["layers"]:
        g, d = tech["display"][layer][:2]
        k = next(free)
        rows.extend([f"LAYER MAP {g} DATATYPE {d} {k}", f"LAYER g_{layer} {k}"])
        if extraction and layer in routes:
            rows.append(f"LAYER MAP {g} TEXTTYPE {d} {k}")
            rows.append(f"LAYER MAP {g} TEXTTYPE 1 {k}")
            rows.append(f"LAYER MAP {g} TEXTTYPE 2 {k}")
    if extraction:
        layers = set(spec["layers"])
        for layer, name in (("PO", "g_PO_text"), ("NW", "g_NW_text")):
            if layer in layers:
                g, d = tech["display"][layer][:2]
                k = next(free)
                for tt in dict.fromkeys((d, 1, 2)):
                    rows.append(f"LAYER MAP {g} TEXTTYPE {tt} {k}")
                rows.append(f"LAYER {name} {k}")
        bt = bulk_text(spec)
        k_sub = next(free)
        for tt in (0, 1, 2):
            rows.append(f"LAYER MAP {bt} TEXTTYPE {tt} {k_sub}")
        rows.append(f"LAYER g_SUB_text {k_sub}")
    return rows


def drc(spec, top, *, embed=False):
    layers = set(spec["layers"])
    tech = spec["technology"]
    rows = header(spec, top, False, embed=embed)
    if not embed:
        rows.extend(
            [
                'DRC RESULTS DATABASE "drc.results" ASCII',
                'DRC SUMMARY REPORT "drc.summary" REPLACE',
                "DRC MAXIMUM RESULTS ALL",
            ]
        )
    eps = number(Decimal(1) / Decimal(tech["dbu"]))
    helpers = []
    if {"OD", "PO"} <= layers:
        helpers.extend(
            [
                "gate = g_OD AND g_PO",
                "po_not_od = g_PO NOT g_OD",
                "od_not_po = g_OD NOT g_PO",
                f"po_od_coinc = EXPAND EDGE (COINCIDENT INSIDE EDGE g_PO g_OD) INSIDE BY {eps} EXTEND BY {eps}",
            ]
        )
    if {"CT", "OD"} <= layers:
        helpers.append("ct_od = g_CT INTERACT g_OD")
    if {"CT", "PO"} <= layers:
        helpers.append("ct_po = g_CT INTERACT g_PO")
    if {"OD", "NW"} <= layers:
        helpers.append("od_in_nw = g_OD AND g_NW")
        helpers.append("od_out_nw = g_OD NOT g_NW")
    if {"OD", "NP"} <= layers:
        helpers.append("od_in_np = g_OD AND g_NP")
    if {"OD", "PP"} <= layers:
        helpers.append("od_in_pp = g_OD AND g_PP")
    rows.extend(helpers)
    vt_markers = [d["marker"] for d in spec["mos"].values() if d["marker"]]
    names = set()
    for key, rule in spec["rules"].items():
        check(
            re.fullmatch(r"[A-Za-z][A-Za-z0-9_.]*", key) and key.upper() not in names,
            f"invalid SVRF rule name {key}",
        )
        names.add(key.upper())
        kind, outer, *args = rule
        if kind == "disjoint":
            op = f"g_{outer} AND g_{args[0]}"
            if {outer, args[0]} == {"NP", "PP"} and len(vt_markers) >= 2:
                terms = [f"({op})"]
                for i, mk1 in enumerate(vt_markers):
                    for mk2 in vt_markers[i + 1 :]:
                        terms.append(f"(g_{mk1} AND g_{mk2})")
                cur = terms[0]
                for term in terms[1:]:
                    cur = f"{cur} OR {term}" if cur is terms[0] else f"({cur}) OR {term}"
                op = cur
        else:
            limit = number(args[-1])
            if kind == "width":
                op = f"INTERNAL g_{outer} < {limit}"
            elif kind == "exact_width":
                op = f"NOT RECTANGLE g_{outer} == {limit} BY == {limit}"
            elif kind == "spacing":
                op = f"EXTERNAL g_{outer} < {limit}"
            elif kind == "spacing2":
                other = args[0]
                if outer == "PO" and other == "CT" and "OD" in layers:
                    op = f"(EXTERNAL g_PO ct_od < {limit} ABUT < 90 SINGULAR REGION) OR (ct_od AND g_PO)"
                elif outer == "NW" and other == "OD":
                    op = f"EXTERNAL g_NW od_out_nw < {limit}"
                elif outer == "OD" and other == "PO":
                    op = f"EXTERNAL g_OD g_PO < {limit} ABUT < 90 SINGULAR"
                else:
                    op = f"EXTERNAL g_{outer} g_{other} < {limit}"
            elif kind == "enclosure":
                inner = args[0]
                if outer == "OD" and inner == "CT":
                    base_enc = f"(SIZE ct_od BY {limit}) NOT g_OD"
                    op = (
                        f"({base_enc}) OR (g_CT NOT (g_OD OR g_PO))"
                        if "PO" in layers
                        else base_enc
                    )
                elif outer == "PO" and inner == "CT":
                    op = f"(SIZE ct_po BY {limit}) NOT g_PO"
                elif outer == "NW" and inner == "OD":
                    op = f"(SIZE od_in_nw BY {limit}) NOT g_NW"
                elif outer == "NP" and inner == "OD":
                    base_enc = f"(SIZE od_in_np BY {limit}) NOT g_NP"
                    op = (
                        f"({base_enc}) OR (g_OD NOT (g_NP OR g_PP))"
                        if "PP" in layers
                        else base_enc
                    )
                elif outer == "PP" and inner == "OD":
                    op = f"(SIZE od_in_pp BY {limit}) NOT g_PP"
                else:
                    op = f"(SIZE g_{inner} BY {limit}) NOT g_{outer}"
            elif kind == "extension":
                inner = args[0]
                if outer == "PO" and inner == "OD":
                    op = (
                        f"(ENC gate g_PO < {limit} OPPOSITE REGION) OR "
                        "(po_od_coinc NOT INTERACT po_not_od)"
                    )
                elif outer == "OD" and inner == "PO":
                    op = (
                        f"(ENC gate g_OD < {limit} OPPOSITE REGION) OR "
                        "(po_od_coinc NOT INTERACT od_not_po)"
                    )
                else:
                    coinc = (
                        f"EXPAND EDGE (COINCIDENT INSIDE EDGE g_{outer} g_{inner}) "
                        f"INSIDE BY {eps} EXTEND BY {eps}"
                    )
                    op = (
                        f"(ENC (g_{outer} AND g_{inner}) g_{outer} < {limit} OPPOSITE REGION) OR "
                        f"(({coinc}) NOT INTERACT (g_{outer} NOT g_{inner}))"
                    )
            else:
                raise ValueError(f"unsupported rule kind {kind}")
        rows.append(f"{key} {{ {op} }}")
    return rows


def bulk_text(spec):
    occupied = {v[0] for v in spec["technology"]["display"].values()}
    return next(k for k in range(250, 0, -1) if k not in occupied)


def devices(spec):
    tech = spec["technology"]
    layers = set(spec["layers"])
    m = geom.metrics(spec)
    routes = list(tech["routes"])
    text_layers = ["g_" + k for k in routes]
    if "PO" in layers:
        text_layers.append("g_PO_text")
    if "NW" in layers:
        text_layers.append("g_NW_text")
    text_layers.append("g_SUB_text")
    text_spec = " ".join(text_layers)
    has_dnw = "DNW" in layers
    has_bjt = bool(spec.get("bjt"))
    psub_expr = "die NOT g_DNW" if has_dnw else ("COPY die" if has_bjt else "die NOT g_NW")
    rows = [
        'LVS POWER NAME "vdd" "_vdd_"',
        'LVS GROUND NAME "vss" "_vss_"',
        "LVS RECOGNIZE GATES NONE",
        "LVS REDUCE PARALLEL MOS YES",
        "LVS REDUCE SERIES MOS NO",
        f"TEXT LAYER {text_spec}",
        f"PORT LAYER TEXT {text_spec}",
        "die = EXTENT",
        f"psub = {psub_expr}",
        "gate = g_OD AND g_PO",
        "sd = g_OD NOT g_PO",
    ]
    if has_dnw:
        rows.append("pwell_iso = g_DNW NOT g_NW")
    if m["has_implants"]:
        rows.extend(
            [
                "// True implant-based source/drain and physical well/substrate taps (no VIRTUAL CONNECT).",
                "nsd = (sd AND g_NP) NOT g_NW",
                "psd = (sd AND g_PP) AND g_NW",
                "ntap = (sd AND g_NP) AND g_NW",
                "ptap = ((sd AND g_PP) NOT g_NW) NOT g_DNW" if has_dnw else "ptap = (sd AND g_PP) NOT g_NW",
            ]
        )
        if has_dnw:
            rows.append("ptap_iso = ((sd AND g_PP) NOT g_NW) AND g_DNW")
    else:
        rows.extend(
            [
                "nsd = sd NOT g_NW",
                "psd = sd AND g_NW",
            ]
        )
    for v in tech["vias"].values():
        rows.append(f'CONNECT g_{v["bottom"]} g_{v["top"]} BY g_{v["cut"]}')
    poly = "g_PO"
    for r in spec["resistors"].values():
        poly = f'({poly} NOT g_{r["marker"]})'
    rows.append(
        f"terminal_po = COPY {poly}"
        if not spec["resistors"]
        else f"terminal_po = {poly[1:-1]}"
    )
    if m["has_implants"]:
        ct_targets = "nsd psd ntap ptap ptap_iso terminal_po" if has_dnw else "nsd psd ntap ptap terminal_po"
        rows.extend(
            [
                f"CONNECT g_M1 {ct_targets} BY g_CT",
                "SCONNECT ntap g_NW",
                "SCONNECT ptap psub",
            ]
        )
        if has_dnw:
            rows.extend(
                [
                    "SCONNECT ptap_iso pwell_iso",
                    "SCONNECT g_NW g_DNW",
                ]
            )
    else:
        rows.extend(
            [
                "CONNECT g_M1 nsd psd terminal_po BY g_CT",
                "CONNECT psub",
                "CONNECT g_NW",
            ]
        )
    rows.append(
        f"// Attach gate poly (PO), N-well (NW), and P-substrate (GDS {bulk_text(spec)}) port text."
    )
    if "PO" in layers:
        rows.append("ATTACH g_PO_text terminal_po")
    if "NW" in layers:
        rows.append("ATTACH g_NW_text g_NW")
    rows.append("ATTACH g_SUB_text psub")
    vt_markers = [d["marker"] for d in spec["mos"].values() if d["marker"]]
    base = "gate"
    for mk in vt_markers:
        base = f"({base} NOT g_{mk})"
    for vt, d in spec["mos"].items():
        if d["marker"]:
            expr = f"(gate AND g_{d['marker']})"
            for other_mk in vt_markers:
                if other_mk != d["marker"]:
                    expr = f"({expr} NOT g_{other_mk})"
        else:
            expr = base
        for pol, imp, op, bulk in [
            ("n", "g_NP", "NOT", "psub"),
            ("p", "g_PP", "AND", "g_NW"),
        ]:
            name = model(pol, vt)
            typ = f"M{pol.upper()}({name})"
            seed_expr = f"({expr} AND {imp}) {op} g_NW" if m["has_implants"] else f"{expr} {op} g_NW"
            rows.extend(
                [
                    f"seed_{name} = {seed_expr}",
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
    fw = m["mom_fw"]
    pitch = m["mom_pitch"]
    dbu = tech["dbu"]
    rim_um = max(1, round(fw * dbu / 4)) / dbu
    fw_s = number(fw)
    pitch_s = number(pitch)
    rim_s = number(rim_um)
    three_fw_s = number(round(3 * fw, 6))
    for name, c in spec["capacitors"].items():
        marker = "g_" + c["marker"]
        mlayers = [k for k in routes if k.startswith("M")]
        rows.extend(
            [
                f"// Per-layer MOM ({fw_s} um fingers/buses, {pitch_s} um pitch); parallel layers reduce only via real vias.",
                f"inner_{name} = SIZE {marker} BY -{fw_s}",
                f"rim_{name} = {marker} NOT (SIZE {marker} BY -{rim_s})",
            ]
        )
        for k in mlayers:
            rows.extend(
                [
                    f"{name}_{k} = g_{k} AND {marker}",
                    f"{name}_gap_{k} = rim_{name} NOT {name}_{k}",
                    f"{name}_bad_{k} = NOT RECTANGLE {name}_gap_{k} == {rim_s} BY == {fw_s}",
                    f"seed_{name}_{k} = ({marker} INTERACT {name}_{k} == 2) NOT INTERACT {name}_bad_{k}",
                    f"fingers_{name}_{k} = (inner_{name} AND {name}_{k}) OR rim_{name}",
                    f"DEVICE {name} seed_{name}_{k} g_{k}(A) g_{k}(B) <fingers_{name}_{k}> (A B) [",
                    "  PROPERTY NFINGER,L_UM,NLAYER",
                    f"  NFINGER = COUNT(fingers_{name}_{k})+1",
                    f"  L_UM = PERIM(seed_{name}_{k})*500000-(NFINGER*{pitch_s}-{fw_s})-{three_fw_s}",
                    "  NLAYER = 1",
                    "]",
                ]
            )
        rows.extend(
            [
                f"LVS REDUCE {name} PARALLEL [",
                "  TOLERANCE NFINGER 0 L_UM 0.0001",
                "  EFFECTIVE NFINGER, L_UM, NLAYER",
                "  NFINGER = MIN(NFINGER)",
                "  L_UM = MIN(L_UM)",
                "  NLAYER = SUM(NLAYER)",
                "]",
                f"TRACE PROPERTY {name} NFINGER NFINGER 0",
                f"TRACE PROPERTY {name} L_UM L_UM 0.0001",
                f"TRACE PROPERTY {name} NLAYER NLAYER 0",
            ]
        )
    if spec.get("bjt"):
        rows.append("LVS REDUCE PARALLEL BIPOLAR YES")
    for name, bd in spec.get("bjt", {}).items():
        mk = "g_" + bd["marker"]
        if bd["polarity"] == "pnp":
            seed_expr = f"(psd AND {mk}) NOT g_DNW" if has_dnw else f"psd AND {mk}"
            c_lay, b_lay, e_lay = "psub", "g_NW", "psd"
        else:
            seed_expr = f"(nsd AND pwell_iso) AND {mk}"
            c_lay, b_lay, e_lay = "g_DNW", "pwell_iso", "nsd"
        rows.extend(
            [
                f"seed_{name} = {seed_expr}",
                f"DEVICE Q({name}) seed_{name} {c_lay}(C) {b_lay}(B) {e_lay}(E) [",
                "  PROPERTY A",
                f"  A = AREA(seed_{name})*1.0e12",
                "]",
                f"TRACE PROPERTY Q({name}) A A 0.001",
            ]
        )
    return rows


def extraction(spec, top, pex, *, embed=False):
    rows = header(spec, top, True, embed=embed, pex=pex)
    if not embed:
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
                    "LVS FILTER UNUSED OPTION AB",
                ]
            )
    rows += devices(spec)
    if pex:
        tech = spec["technology"]
        if not embed:
            rows.extend(
                [
                    'PEX NETLIST "pex.sp" HSPICE LAYOUTNAMES GROUND "VSS"',
                    'PEX REPORT "pex.report" LAYOUTNAMES',
                ]
            )
        rows.extend(
            [
                "PEX REDUCE MINCAP REMOVE NO",
                "CAPACITANCE ORDER " + " ".join("g_" + m for m in tech["routes"]),
                "// Sheet resistance in ohms/square, intrinsic area capacitance in pF/um^2.",
            ]
        )
        # Match the synthetic coupling coefficients in sdk.connectivity.
        # NEARBODY uses pF * facing length / gap, with a 5 um search radius.
        for i, m in enumerate(tech["routes"]):
            check(m in METALS, f"missing xRC coefficients for {m}")
            r, c = METALS[m]
            rows.extend(
                [
                    f"RESISTANCE SHEET g_{m} [{number(r)} 0]",
                    f"CAPACITANCE INTRINSIC g_{m} [{number(Decimal(str(c))/1000)} 0]",
                ]
            )
            rows.append(f"CAPACITANCE NEARBODY g_{m} [0.00005 5]")
            for lower in list(tech["routes"])[:i]:
                # Plate density in pF/um^2. Intervening metal screens lower layers.
                rows.append(f"CAPACITANCE CROSSOVER g_{m} g_{lower} [0.0001 0 0]")
            for name in spec["capacitors"]:
                # Only a recognized MOM owns the coupling between its fingers.
                rows.append(f"PEX IGNORE CAPACITANCE DEVICE g_{m} seed_{name}_{m}")
        for v in resolve(spec)[1].values():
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
            result["Calibre/lvs/devices.cdl"] = (
                "* Primitive pin order for auCdl MOM instances\n"
                + "".join(f".SUBCKT {n} A B\n.ENDS {n}\n" for n in spec["capacitors"])
            )
    check(result, "unknown Calibre deck")
    return result


def emit(path, spec, lib, top="TOP", kind="all"):
    for key, text in render(spec, lib, top, kind).items():
        dest = path / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)
