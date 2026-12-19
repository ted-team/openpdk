"""Cross-library 1:2 current mirror using multi-finger MOS and physical PTAP substrate tie."""
from pathlib import Path
from . import geom, netlist, schematic, rules
from .spec import check, supply

CELL = "mirror12"


def geometry(spec):
    """Derive DRC-clean 1:2 mirror layout (Mref w=1u nf=1, Mout w=2u nf=2, physical PTAP)."""
    m = geom.metrics(spec)
    g = m["grid"]
    _, _, info_ref = geom.mos_layout(spec, "n", None, 1.0, 0.2, 1)
    _, _, info_out = geom.mos_layout(spec, "n", None, 2.0, 0.2, 2)
    x_ref = 0.0
    # Keep NP regions cleanly separated/merged and OD spaced >= OD.S
    x_out = geom.snap(info_ref["od_len"] + max(m["od_s"] + 0.6, 2 * m["imp_enc"] + 0.5), g)
    bar_h = m["bar_w"] / 2.0
    ct_h = m["ct_w"] / 2.0
    # Gate contact bus above both transistors (y = gate_y), bridged by M2 common gate bus
    po_pad = geom.snap(max(m["po_w"], m["ct_w"] + 2 * m["po_enc_ct"]), g)
    gate_y = geom.snap(1.0 + m["po_ext_od"] + 0.50, g)
    # Physical PTAP bar below both transistors (disjoint PP from NMOS NP!)
    tap_h = m["min_wf"]
    y_tap_hi = geom.snap(min(-m["od_s"], -(m["np_enc_od"] + m["pp_enc_od"] + 0.04)), g)
    y_tap_lo = geom.snap(y_tap_hi - tap_h, g)
    y_tap_c = geom.snap((y_tap_lo + y_tap_hi) / 2.0, g)

    # Gate X coordinates
    gx_ref = round(x_ref + m["sd_end"], 9)
    gx_out0 = round(x_out + m["sd_end"], 9)
    gx_out1 = round(x_out + m["sd_end"] + 0.2 + m["sd_mid"], 9)

    v1_w = geom.rule_val(spec, "V1.W", 0.24)
    v1_h = v1_w / 2.0
    m2_enc = geom.rule_val(spec, "M2.ENC.V1", 0.06)
    m2_h = geom.snap(max(geom.rule_val(spec, "M2.W", 0.28), v1_w + 2 * m2_enc) / 2.0, g)
    m1_v_enc = geom.rule_val(spec, "M1.ENC.V1", 0.06)
    m1_pad_h = geom.snap(max(bar_h, v1_h + m1_v_enc), g)

    # Gate contact centers (aligned to Mref gate and Mout gate 0, with PO bridge to Mout gate 1)
    gct_ref_x = round(gx_ref + 0.1, 9)
    gct_out_x = round(gx_out0 + 0.1, 9)

    # S/D M1 center X positions
    ref_s_x = round(x_ref + info_ref["xs"][0], 9)
    ref_d_x = round(x_ref + info_ref["xs"][1], 9)
    out_s0_x = round(x_out + info_out["xs"][0], 9)
    out_d_x = round(x_out + info_out["xs"][1], 9)
    out_s1_x = round(x_out + info_out["xs"][2], 9)

    tap_x1 = 0.0
    tap_x2 = round(x_out + info_out["od_len"], 9)
    tap_cts = geom.contact_array(tap_x2 - tap_x1, m["ct_w"], m["ct_s"], m["od_enc_ct"], g)

    r = {"OD": [], "PO": [], "CT": [], "M1": [], "V1": [], "M2": [], "PP": []}
    # Physical PTAP bar (VSS)
    r["OD"].append((tap_x1, y_tap_lo, tap_x2, y_tap_hi))
    if m["has_implants"]:
        r["PP"].append((round(tap_x1 - m["pp_enc_od"], 9), round(y_tap_lo - m["pp_enc_od"], 9), round(tap_x2 + m["pp_enc_od"], 9), round(y_tap_hi + m["pp_enc_od"], 9)))
    r["M1"].append((tap_x1, y_tap_lo, tap_x2, y_tap_hi))
    for tx1, tx2 in tap_cts:
        r["CT"].append((tx1, round(y_tap_c - ct_h, 9), tx2, round(y_tap_c + ct_h, 9)))
    # Connect all sources (Mref S, Mout S0 & S1) down to PTAP VSS rail
    for xs in (ref_s_x, out_s0_x, out_s1_x):
        r["M1"].append((round(xs - bar_h, 9), y_tap_hi, round(xs + bar_h, 9), info_ref["y_bar_lo"]))

    # Gate poly extensions up to gate_y + contact pads
    r["PO"].append((gx_ref, round(1.0 + m["po_ext_od"], 9), round(gx_ref + 0.2, 9), round(gate_y + po_pad / 2, 9)))
    r["PO"].append((round(gct_ref_x - po_pad / 2, 9), round(gate_y - po_pad / 2, 9), round(gct_ref_x + po_pad / 2, 9), round(gate_y + po_pad / 2, 9)))
    for gx in (gx_out0, gx_out1):
        r["PO"].append((gx, round(1.0 + m["po_ext_od"], 9), round(gx + 0.2, 9), round(gate_y + po_pad / 2, 9)))
    r["PO"].append((round(gct_out_x - po_pad / 2, 9), round(gate_y - po_pad / 2, 9), round(gx_out1 + 0.2, 9), round(gate_y + po_pad / 2, 9)))

    # Gate CTs, M1 landing pads, V1 vias, and M2 common gate bus
    for gcx in (gct_ref_x, gct_out_x):
        r["CT"].append((round(gcx - ct_h, 9), round(gate_y - ct_h, 9), round(gcx + ct_h, 9), round(gate_y + ct_h, 9)))
        r["M1"].append((round(gcx - m1_pad_h, 9), round(gate_y - m1_pad_h, 9), round(gcx + m1_pad_h, 9), round(gate_y + m1_pad_h, 9)))
        r["V1"].append((round(gcx - v1_h, 9), round(gate_y - v1_h, 9), round(gcx + v1_h, 9), round(gate_y + v1_h, 9)))
    r["M2"].append((round(gct_ref_x - m2_h, 9), round(gate_y - m2_h, 9), round(gct_out_x + m2_h, 9), round(gate_y + m2_h, 9)))

    # Diode-connect Mref drain to Mref gate M1 pad (ref net)
    r["M1"].append((round(ref_d_x - bar_h, 9), info_ref["y_bar_hi"], round(ref_d_x + bar_h, 9), round(gate_y + m1_pad_h, 9)))
    r["M1"].append((round(gct_ref_x - m1_pad_h, 9), round(gate_y - m1_pad_h, 9), round(ref_d_x + bar_h, 9), round(gate_y + m1_pad_h, 9)))

    # Mout drain output stub to the right (below gate_y, clear of Mout S1 M1? Route UP via M2 or put probe on Mout drain M1!)
    # Mout center drain is at out_d_x (between S0 and S1), so route Mout drain up? No, M2 gate bus crosses above Mout at gate_y!
    # So extend Mout drain M1 downward? No, VSS is below; keep OUT probe directly on Mout drain M1 at y=0.5 (completely clear)!
    ports = {
        "vss": ("M1", round(tap_x2 / 2.0, 9), y_tap_c),
        "ref": ("M2", round((gct_ref_x + gct_out_x) / 2.0, 9), gate_y),
        "out": ("M1", out_d_x, 0.5),
    }
    return dict(
        x_ref=x_ref,
        x_out=x_out,
        routes=r,
        ports=ports,
        gct_ref_x=gct_ref_x,
        gct_out_x=gct_out_x,
        gate_y=gate_y,
        y_tap_c=y_tap_c,
        ref_d_x=ref_d_x,
        out_d_x=out_d_x,
        out_s0_x=out_s0_x,
        out_s1_x=out_s1_x,
    )


def routes(spec=None):
    if spec is None:
        from .spec import load
        spec = load(Path(__file__).resolve().parents[1] / "pdks/mini/requests")
    return geometry(spec)["routes"]


def generate(spec, lib):
    target = lib + "_design"
    geo = geometry(spec)
    circuit = schematic.circuit(
        lib,
        CELL,
        [
            ("Mref", "nch", 0, dict(w="1u", wf="1u", l="0.2u", nf="1", m="1")),
            ("Mout", "nch", 0, dict(w="2u", wf="1u", l="0.2u", nf="2", m="1")),
        ],
        [
            ("ref", "inputOutput", -10, 8),
            ("out", "inputOutput", 24, 8),
            ("vss", "inputOutput", -10, -8),
        ],
        [
            [(-10, 8), (-6, 8)],
            [(-6, 8), (0, 8)],
            [(0, 8), (18, 8)],
            [(-6, 8), (-6, 0), (-4, 0)],
            [(0, 4), (0, 8)],
            [(18, 8), (18, 0), (20, 0)],
            [(24, 4), (24, 8)],
            [(-10, -8), (0, -8)],
            [(0, -8), (6, -8)],
            [(6, -8), (24, -8)],
            [(24, -8), (30, -8)],
        ]
        + [
            line
            for x in (0, 24)
            for line in [[(x, -4), (x, -8)], [(x + 4, 0), (x + 6, 0), (x + 6, -8)]]
        ],
        target=target,
        x_positions={"Mout": 24},
    )
    code = f"""procedure(buildMirror()
 let((cv inst port)
 techBindTechFile(ddGetObj("{target}") "{lib}")
 {circuit}
 cv=dbOpenCellViewByType("{target}" "{CELL}" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "{lib}" "nch" "layout" "Mref" {geo['x_ref']:g}:0 "R0" 1 list(list("w" "string" "1u") list("l" "string" "0.2u") list("nf" "string" "1")))
 dbCreateParamInstByMasterName(cv "{lib}" "nch" "layout" "Mout" {geo['x_out']:g}:0 "R0" 1 list(list("w" "string" "2u") list("l" "string" "0.2u") list("nf" "string" "2")))
"""
    for layer, rects in geo["routes"].items():
        if layer not in spec["layers"]:
            continue
        for a, b, c, d in rects:
            code += f' dbCreateRect(cv list("{layer}" "drawing") list({a:g}:{b:g} {c:g}:{d:g}))\n'
    for pname, (layer, px, py) in geo["ports"].items():
        code += f' dbCreateLabel(cv list("{layer}" "label") {px:g}:{py:g} "{pname}" "centerCenter" "R0" "roman" 0.12)\n'
    return (
        code
        + f""" dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("{target}" "{CELL}" "layout" "" "r")
 port=outfile("mirror.txt")
 foreach(s setof(sh cv~>shapes sh~>purpose=="drawing") fprintf(port "route %s %L\\n" s~>layerName s~>bBox))
 foreach(i cv~>instances
    fprintf(port "inst %s %s %s" i~>name i~>libName i~>cellName)
    foreach(p i~>master~>parameters~>value fprintf(port " %s=%L" p~>name p~>value))
    fprintf(port "\\n")
    foreach(s i~>master~>shapes
      when(s~>purpose=="drawing" fprintf(port "shape %s %L\\n" s~>layerName dbTransformBBox(s~>bBox i~>transform))))
    foreach(t1 i~>master~>terminals
      foreach(p t1~>pins fprintf(port "pin %s %s %L\\n" t1~>name p~>fig~>layerName dbTransformBBox(p~>fig~>bBox i~>transform)))))
 close(port)
 dbClose(cv)
 t))
when(errset(buildMirror() t) printf("MIRROR_OK\\n"))
exit()
"""
    )


def read_layout(spec, lib):
    geo = geometry(spec)
    shapes = {layer: [] for layer in spec["layers"]}
    wires = {layer: [] for layer in spec["layers"]}
    devices = {}
    pin_rects = {}
    for line in Path("mirror.txt").read_text().splitlines():
        tag, *fields = line.replace("(", " ").replace(")", " ").split()
        if tag == "inst":
            name, source, model, *params = fields
            check(source == lib and name not in devices, "mirror library")
            parsed = {}
            for p in params:
                k, v = p.split("=", 1)
                v = v.strip('"')
                parsed[k] = int(v) if k == "nf" else geom.parse_um(v)
            devices[name] = dict(model=model, params=parsed, pins={})
            pin_rects[name] = {}
            continue
        layer = fields[-5]
        rect = tuple(map(float, fields[-4:]))
        if tag == "pin":
            pin = fields[0]
            pin_rects[name].setdefault(pin, []).append((layer, rect))
        else:
            shapes[layer].append(rect)
            if tag == "route" or layer == "M1":
                wires[layer].append(rect)
    rules.drc(spec, shapes)
    # Map instance physical pins (M1 for S/D, gate CT -> M1 for G, physical PTAP -> M1 for B)
    ptap_od = [r for r in wires["OD"] if r[3] < 0]
    check(ptap_od, "mirror missing physical PTAP")
    ptap_ct = [c for c in wires["CT"] if any(c[0] >= o[0] and c[2] <= o[2] and c[1] >= o[1] and c[3] <= o[3] for o in ptap_od)]
    check(ptap_ct, "mirror missing PTAP contacts")
    tap_probe = ("M1", (ptap_ct[0][0] + ptap_ct[0][2]) / 2.0, (ptap_ct[0][1] + ptap_ct[0][3]) / 2.0)

    for name, d in devices.items():
        for pin in ("S", "D"):
            entries = pin_rects[name][pin]
            check(all(l == "M1" for l, _ in entries), f"mirror {name}.{pin} layer")
            _, rect = entries[0]
            d["pins"][pin] = ("M1", (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)
        # Gate pin on PO -> locate gate contact on connected PO extension
        g_entries = pin_rects[name]["G"]
        check(all(l == "PO" for l, _ in g_entries), f"mirror {name}.G layer")
        gx_set = {(r[0], r[2]) for _, r in g_entries}
        ext_pos = [p for p in wires["PO"] if (p[0], p[2]) in gx_set]
        check(ext_pos, f"mirror {name}.G missing PO extension")
        g_cts = [
            c for c in wires["CT"]
            if c[1] > 1.0 and any(abs((c[0] + c[2]) / 2.0 - (p[0] + p[2]) / 2.0) < 0.2 for p in ext_pos)
        ]
        check(g_cts, f"mirror {name}.G missing gate CT")
        c = g_cts[0]
        d["pins"]["G"] = ("M1", (c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0)
        # Bulk connected physically via PTAP
        d["pins"]["B"] = tap_probe
    return {k: wires[k] for k in ("M1", "M2", "V1")}, devices


def sweep(corner, stage, devices, rc="", vdd=1.2):
    prefix = f"mirror_{corner}_{stage}"
    from . import spectre

    deck = "* MOS mirror and optional interconnect\n" + rc + "\n"
    for name, d in devices.items():
        nets = " ".join(d["pins"][pin] for pin in "DGSB")
        nf = d["params"].get("nf", 1)
        deck += (
            f'{name} {nets} {d["model"]} w={d["params"]["w"]}u l={d["params"]["l"]}u nf={nf}\n'
        )
    Path(prefix + ".sp").write_text(deck)
    tb = (
        spectre.header(corner + ".scs")
        + f"""include "{prefix}.sp"
Vss (vss 0) vsource dc=0
Iref (0 ref) isource dc=10u
Vout (out 0) vsource dc=0
save Vout:p ref
sweep dc dev=Vout param=dc start=0.05 stop={vdd} step=0.05
"""
    )
    points = spectre.run(prefix, tb, {"sweep.dc": ["dc", "Vout:p", "ref"]})["sweep.dc"]
    check(len(points) == round(vdd / 0.05), "mirror sweep length")
    ratios = [-p[1] / 1e-5 for p in points]
    nearest = min(range(len(points)), key=lambda i: abs(points[i][0] - points[i][2]))
    check(
        abs(ratios[nearest] - 2) < 0.06
        and all(0 < r < 4 for r in ratios)
        and all(a <= b for a, b in zip(ratios, ratios[1:])),
        "BSIM4 current mirror",
    )
    return dict(
        **({"ratio_at_1V": ratios[19]} if vdd >= 1 else {"ratio_at_vdd": ratios[-1]}),
        matched_ratio=ratios[nearest],
        matched_V=points[nearest][0],
        ratios=ratios,
    )


def faults(spec, layout, devices, expected):
    from . import connectivity
    from copy import deepcopy

    geo = geometry(spec)
    ports = geo["ports"]
    wrong = deepcopy(devices)
    wrong["Mout"]["pins"]["B"] = wrong["Mout"]["pins"]["D"]
    short_bar = (geo["out_s0_x"], 0.3, geo["out_d_x"], 0.7)
    detected = []
    for name, metal, instances in [
        ("gate_open", dict(layout, V1=[]), devices),
        ("body_error", layout, wrong),
        ("short", dict(layout, M1=layout["M1"] + [short_bar]), devices),
    ]:
        try:
            connectivity.compare(
                connectivity.extract(metal, instances, ports), expected
            )
        except ValueError as exc:
            check(any(key in str(exc) for key in ("open", "short", "LVS")), str(exc))
            detected.append(name)
        else:
            raise ValueError("mirror missed " + name)
    return detected


def run(spec, lib):
    from . import connectivity

    geo = geometry(spec)
    ports = geo["ports"]
    target = lib + "_design"
    Path(target).mkdir()
    with Path("cds.lib").open("a") as f:
        f.write(f"DEFINE {target} ./{target}\n")
    netlist.execute(
        [
            "virtuoso",
            "-nograph",
            "-nocdsinit",
            "-replay",
            "mirror.il",
            "-log",
            "mirror.log",
        ],
        "mirror.console",
    )
    log = Path("mirror.log").read_text()
    check("MIRROR_OK" in log and "*Error*" not in log, "cross-library mirror OA")
    rows = netlist.read_oa(CELL, spec)
    Path("si.env").write_text(
        netlist.SI.format(lib=target, cell=CELL, view="auCdl", filename="mirror.cdl")
    )
    netlist.execute(["si", "-batch", "-command", "netlist"], "mirror.cdl.log")
    netlist.verify_deck(Path("mirror.cdl").read_text(), rows, True)
    expected = {
        name: dict(
            model=dev,
            params={
                "w": geom.parse_um(params["w"]),
                "l": geom.parse_um(params["l"]),
                "nf": int(params["nf"]),
            },
            pins=dict(zip("DGSB", nets)),
        )
        for name, (dev, nets, params) in rows.items()
    }
    layout, devices = read_layout(spec, lib)
    actual = connectivity.extract(layout, devices, ports)
    connectivity.compare(actual, expected)
    rc = connectivity.pex(layout, devices, ports)
    data = {}
    for corner in spec["corners"]:
        data[corner] = dict(
            pre=sweep(corner, "pre", actual, vdd=supply(spec)),
            post=sweep(corner, "post", rc["devices"], rc["spice"], supply(spec)),
        )
    return dict(
        library=target,
        devices=actual,
        corners=data,
        pex=rc,
        detected=faults(spec, layout, devices, expected),
    )
