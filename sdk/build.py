"""Generate rule-driven OA PCells, physical-tap test layouts, CDF callbacks, and corner decks."""
import json
from . import bjt, delivery, display, geom, mom, technology, schematic, gate
from .spec import model, mos_card

LIB = "@LIB@"


def _mos_pcell(cell, pol, marker, spec, layers):
    """Emit self-contained multi-finger, multi-CT MOS PCell (string or float w/l/nf)."""
    m = geom.metrics(spec)
    g = m["grid"]
    imp_code = ""
    if m["has_implants"]:
        imp_num = layers["PP" if pol == "p" else "NP"]
        enc = m["pp_enc_od"] if pol == "p" else m["np_enc_od"]
        imp_code = f'     dbCreateRect(v list({imp_num} "drawing") list(list(-{enc:g} -{enc:g}) list(odLen+{enc:g} wf+{enc:g})))\n'
    nw_code = ""
    if pol == "p":
        nw_enc = m["nw_enc_od"]
        nw_code = (
            f'     let((net fig)\n'
            f'       net=dbMakeNet(v "B")\n'
            f'       dbCreateTerm(net "B" "inputOutput")\n'
            f'       fig=dbCreateRect(v list({layers["NW"]} "drawing") list(list(-{nw_enc:g} -{nw_enc:g}) list(odLen+{nw_enc:g} wf+{nw_enc:g})))\n'
            f'       dbCreatePin(net fig))\n'
        )
    mk_code = ""
    if marker:
        mk_enc = m["imp_enc"] if m["has_implants"] else 0.0
        mk_code = f'     dbCreateRect(v list({marker} "drawing") list(list(-{mk_enc:g} -{mk_enc:g}) list(odLen+{mk_enc:g} wf+{mk_enc:g})))\n'
    po_def = geom.format_um(m["po_w"]) if m["po_w"] < 0.15 else "0.2u"
    return f"""
 pcDefinePCell(list(ddGetObj("{LIB}") "{cell}" "layout")
   ((w "1u") (l "{po_def}") (nf "1"))
   let((v wv lv nfv wf odLen nct span y0 yLo yHi gx xc i j fig netG netS netD)
     wv={geom.skill_parse_um("w")}
     lv={geom.skill_parse_um("l")}
     nfv=fix(round(if(stringp(nf) then cdfParseFloatString(nf) else float(nf))))
     wv={geom.skill_snap("wv", g)}
     lv={geom.skill_snap("lv", g)}
     unless(nfv>=1 && lv>={m['po_w']:g}-1e-9
       error("MOS invalid l=%L nf=%L" l nf))
     wf={geom.skill_snap("wv / nfv", g)}
     unless(wf>={m['min_wf']:g}-1e-9
       error("MOS finger width %g < %g um" wf {m['min_wf']:g}))
     v=pcCellView
     odLen=2*{m['sd_end']:g} + nfv*lv + (nfv-1)*{m['sd_mid']:g}
     dbCreateRect(v list({layers['OD']} "drawing") list(0:0 list(odLen wf)))
     netG=dbMakeNet(v "G")
     dbCreateTerm(netG "G" "inputOutput")
     for(i 0 nfv-1
       gx={m['sd_end']:g} + i*(lv + {m['sd_mid']:g})
       fig=dbCreateRect(v list({layers['PO']} "drawing") list(list(gx -{m['po_ext_od']:g}) list(gx+lv wf+{m['po_ext_od']:g})))
       dbCreatePin(netG fig))
     nct=max(1 floor((wf - {2*m['od_enc_ct']:g} + {m['ct_s']:g} + 1e-9) / {m['ct_pitch']:g}))
     span={m['ct_w']:g} + (nct - 1)*{m['ct_pitch']:g}
     y0={geom.skill_snap("(wf - span) / 2.0", g)}
     when(y0 < {m['od_enc_ct']:g} - 1e-9 y0={m['od_enc_ct']:g})
     yLo=y0 - {m['m1_enc_ct']:g}
     yHi=y0 + span + {m['m1_enc_ct']:g}
     netS=dbMakeNet(v "S")
     dbCreateTerm(netS "S" "inputOutput")
     netD=dbMakeNet(v "D")
     dbCreateTerm(netD "D" "inputOutput")
     for(i 0 nfv
       xc=cond(
         (i==0 {m['ct_end_center']:g})
         (i==nfv odLen - {m['ct_end_center']:g})
         (t {m['sd_end']:g} + i*lv + (i-1)*{m['sd_mid']:g} + {m['sd_mid']/2.0:g}))
       fig=dbCreateRect(v list({layers['M1']} "drawing") list(list(xc-{m['bar_w']/2.0:g} yLo) list(xc+{m['bar_w']/2.0:g} yHi)))
       dbCreatePin(if(evenp(i) then netS else netD) fig)
       for(j 0 nct-1
         dbCreateRect(v list({layers['CT']} "drawing") list(list(xc-{m['ct_w']/2.0:g} y0+j*{m['ct_pitch']:g}) list(xc+{m['ct_w']/2.0:g} y0+j*{m['ct_pitch']:g}+{m['ct_w']:g})))))
{imp_code}{nw_code}{mk_code}   ))
"""


def _rpoly_pcell(cell, marker, spec, layers):
    """Emit multi-CT rpoly PCell with RES marker strictly spaced away from contacts."""
    m = geom.metrics(spec)
    g = m["grid"]
    return f"""
 pcDefinePCell(list(ddGetObj("{LIB}") "{cell}" "layout")
   ((w "1u") (l "4u"))
   let((v wv lv nct span y0 yLo yHi resPad j fig net xc)
     wv={geom.skill_parse_um("w")}
     lv={geom.skill_parse_um("l")}
     wv={geom.skill_snap("wv", g)}
     lv={geom.skill_snap("lv", g)}
     unless(wv>={m['min_res_w']:g}-1e-9 && lv>={m['res_w']:g}-1e-9
       error("rpoly invalid w=%L l=%L" w l))
     v=pcCellView
     dbCreateRect(v list({layers['PO']} "drawing") list(list(-{m['res_head']:g} 0.0) list(lv+{m['res_head']:g} wv)))
     resPad=ceiling(max(0.0 ({m['res_w']:g} - wv) / 2.0) / {g:g} - 1e-9) * {g:g}
     dbCreateRect(v list({marker} "drawing") list(list(0.0 -resPad) list(lv wv+resPad)))
     nct=max(1 floor((wv - {2*m['po_enc_ct']:g} + {m['ct_s']:g} + 1e-9) / {m['ct_pitch']:g}))
     span={m['ct_w']:g} + (nct - 1)*{m['ct_pitch']:g}
     y0={geom.skill_snap("(wv - span) / 2.0", g)}
     when(y0 < {m['po_enc_ct']:g} - 1e-9 y0={m['po_enc_ct']:g})
     yLo=min(0.0 y0 - {m['m1_enc_ct']:g})
     yHi=max(wv y0 + span + {m['m1_enc_ct']:g})
     foreach(term list(list("A" -{m['res_ct_off']:g}) list("B" lv+{m['res_ct_off']:g}))
       xc=cadr(term)
       net=dbMakeNet(v car(term))
       dbCreateTerm(net car(term) "inputOutput")
       fig=dbCreateRect(v list({layers['M1']} "drawing") list(list(xc-{m['bar_w']/2.0:g} yLo) list(xc+{m['bar_w']/2.0:g} yHi)))
       dbCreatePin(net fig)
       for(j 0 nct-1
         dbCreateRect(v list({layers['CT']} "drawing") list(list(xc-{m['ct_w']/2.0:g} y0+j*{m['ct_pitch']:g}) list(xc+{m['ct_w']/2.0:g} y0+j*{m['ct_pitch']:g}+{m['ct_w']:g})))))
   ))
"""


def inverter_geometry(spec, vt):
    """Compute DRC-clean inverter layout geometry with real M1_SUB and M1_NW body taps."""
    m = geom.metrics(spec)
    g = m["grid"]
    mn_p, mp_p = schematic.inverter_params(vt, spec)
    nf = int(mn_p["nf"])
    l_um = geom.parse_um(mn_p["l"])
    w_n = geom.parse_um(mn_p["w"])
    w_p = geom.parse_um(mp_p["w"])
    wf_n = geom.snap(w_n / nf, g)
    wf_p = geom.snap(w_p / nf, g)
    _, _, info_n = geom.mos_layout(spec, "n", None, w_n, l_um, nf)
    _, _, info_p = geom.mos_layout(spec, "p", None, w_p, l_um, nf)
    od_len = info_n["od_len"]
    xs = info_n["xs"]
    bar_h = m["bar_w"] / 2.0
    # Vertical placement: NMOS at y=0..wf_n, gate contact bus in channel between NMOS & PMOS.
    # Need NMOS OD top (wf_n) to PMOS NW bottom (y_p - nw_enc) >= NW.S.OD, AND
    # NMOS NP top (wf_n + imp_enc) disjoint from PMOS PP bottom (y_p - imp_enc), AND
    # room for gate poly bridge + gate CT + M1 input pad clear of NMOS & PMOS M1 bars!
    po_pad_w = geom.snap(max(m["po_w"], m["ct_w"] + 2 * m["po_enc_ct"]), g)
    in_y = geom.snap(wf_n + m["m1_s"] + bar_h + max(m["po_ext_od"], 0.25), g)
    y_p = geom.snap(
        max(
            wf_n + m["nw_s_od"] + m["nw_enc_od"],
            wf_n + 2 * m["imp_enc"] + 0.2,
            in_y + bar_h + m["m1_s"] + 0.1,
        ),
        g,
    )
    # Place PTAP below NMOS and NTAP above PMOS (disjoint implants, merged NW on top).
    tap_h = m["min_wf"]
    # PTAP PP top = y_ptap_hi + pp_enc <= -np_enc (disjoint from NMOS NP!)
    y_ptap_hi = geom.snap(min(-m["od_s"], -(m["np_enc_od"] + m["pp_enc_od"] + 0.04)), g)
    y_ptap_lo = geom.snap(y_ptap_hi - tap_h, g)
    # NTAP NP bottom = y_ntap_lo - np_enc >= y_p + wf_p + pp_enc (disjoint from PMOS PP!)
    # AND NTAP NW bottom = y_ntap_lo - nw_enc <= y_p + wf_p + nw_enc (merges cleanly with PMOS NW!)
    y_ntap_lo = geom.snap(y_p + wf_p + m["pp_enc_od"] + m["np_enc_od"] + 0.04, g)
    y_ntap_hi = geom.snap(y_ntap_lo + tap_h, g)

    # Gate poly bridges + left gate contact pad (clear of OD & S/D M1)
    gx_list = [round(m["sd_end"] + i * (l_um + m["sd_mid"]), 9) for i in range(nf)]
    x_gct = geom.snap(-m["po_s_ct"] - m["ct_w"] / 2.0 - max(0.30, m["bar_w"]), g)
    routes = []
    # Vertical PO connecting each NMOS gate to PMOS gate
    for gx in gx_list:
        routes.append(("PO", gx, round(wf_n + m["po_ext_od"], 9), round(gx + l_um, 9), round(y_p - m["po_ext_od"], 9)))
    # Horizontal PO bus connecting all gates to left gate contact pad
    po_y1 = geom.snap(in_y - po_pad_w / 2.0, g)
    po_y2 = geom.snap(po_y1 + po_pad_w, g)
    po_x1 = geom.snap(x_gct - m["ct_w"] / 2.0 - m["po_enc_ct"], g)
    routes.append(("PO", po_x1, po_y1, round(gx_list[-1] + l_um, 9), po_y2))
    # Gate CT + M1 input pad extending left
    ct_h = m["ct_w"] / 2.0
    routes.append(("CT", round(x_gct - ct_h, 9), round(in_y - ct_h, 9), round(x_gct + ct_h, 9), round(in_y + ct_h, 9)))
    in_x1 = geom.snap(x_gct - bar_h - 0.30, g)
    in_x2 = geom.snap(x_gct + bar_h, g)
    routes.append(("M1", in_x1, round(in_y - bar_h, 9), in_x2, round(in_y + bar_h, 9)))

    # Drain M1 vertical bar(s) connecting NMOS drain(s) to PMOS drain(s) + output stub right
    out_x2 = geom.snap(od_len + 0.50, g)
    drain_xs = [xs[i] for i in range(len(xs)) if i % 2 == 1]
    for xd in drain_xs:
        routes.append(
            ("M1", round(xd - bar_h, 9), info_n["y_bar_hi"], round(xd + bar_h, 9), round(y_p + info_p["y_bar_lo"], 9))
        )
    # Horizontal M1 output bus joining all drains and extending right
    routes.append(("M1", round(drain_xs[0] - bar_h, 9), round(in_y - bar_h, 9), out_x2, round(in_y + bar_h, 9)))

    # Physical PTAP bar (VSS) and NTAP bar (VDD) + source connections
    tap_x1, tap_x2 = 0.0, od_len
    tap_cts = geom.contact_array(tap_x2 - tap_x1, m["ct_w"], m["ct_s"], m["od_enc_ct"], g)
    src_xs = [xs[i] for i in range(len(xs)) if i % 2 == 0]
    # PTAP (VSS)
    routes.append(("OD", tap_x1, y_ptap_lo, tap_x2, y_ptap_hi))
    if m["has_implants"]:
        routes.append(("PP", round(tap_x1 - m["pp_enc_od"], 9), round(y_ptap_lo - m["pp_enc_od"], 9), round(tap_x2 + m["pp_enc_od"], 9), round(y_ptap_hi + m["pp_enc_od"], 9)))
    routes.append(("M1", tap_x1, y_ptap_lo, tap_x2, y_ptap_hi))
    yc_p = geom.snap((y_ptap_lo + y_ptap_hi) / 2.0, g)
    for tx1, tx2 in tap_cts:
        routes.append(("CT", tx1, round(yc_p - ct_h, 9), tx2, round(yc_p + ct_h, 9)))
    for xsrc in src_xs:
        routes.append(("M1", round(xsrc - bar_h, 9), y_ptap_hi, round(xsrc + bar_h, 9), info_n["y_bar_lo"]))

    # NTAP (VDD)
    routes.append(("OD", tap_x1, y_ntap_lo, tap_x2, y_ntap_hi))
    if m["has_implants"]:
        routes.append(("NP", round(tap_x1 - m["np_enc_od"], 9), round(y_ntap_lo - m["np_enc_od"], 9), round(tap_x2 + m["np_enc_od"], 9), round(y_ntap_hi + m["np_enc_od"], 9)))
    routes.append(("NW", round(tap_x1 - m["nw_enc_od"], 9), round(y_ntap_lo - m["nw_enc_od"], 9), round(tap_x2 + m["nw_enc_od"], 9), round(y_ntap_hi + m["nw_enc_od"], 9)))
    routes.append(("M1", tap_x1, y_ntap_lo, tap_x2, y_ntap_hi))
    yc_n = geom.snap((y_ntap_lo + y_ntap_hi) / 2.0, g)
    for tx1, tx2 in tap_cts:
        routes.append(("CT", tx1, round(yc_n - ct_h, 9), tx2, round(yc_n + ct_h, 9)))
    for xsrc in src_xs:
        routes.append(("M1", round(xsrc - bar_h, 9), round(y_p + info_p["y_bar_hi"], 9), round(xsrc + bar_h, 9), y_ntap_lo))

    labels = [
        ("in", "M1", round((in_x1 + in_x2) / 2.0, 9), in_y),
        ("out", "M1", round(out_x2 - 0.15, 9), in_y),
        ("vss", "M1", round(od_len / 2.0, 9), yc_p),
        ("vdd", "M1", round(od_len / 2.0, 9), yc_n),
    ]
    return dict(
        mn_p=mn_p,
        mp_p=mp_p,
        y_p=y_p,
        od_len=od_len,
        routes=routes,
        labels=labels,
        in_y=in_y,
        yc_p=yc_p,
        yc_n=yc_n,
    )


def _skill_rects(rects, layers):
    lines = []
    for layer, a, b, c, d in rects:
        lines.append(f' dbCreateRect(cv list({layers[layer]} "drawing") list({a:g}:{b:g} {c:g}:{d:g}))')
    return "\n".join(lines) + "\n"


def _skill_labels(labels, spec):
    if not spec.get("technology"):
        return ""
    lines = []
    for text, layer, x, y in labels:
        lines.append(
            f' dbCreateLabel(cv list("{layer}" "label") {x:g}:{y:g} "{text}" "centerCenter" "R0" "roman" 0.12)'
        )
    return "\n".join(lines) + "\n"


def fixture(name, instances, routes_code="", labels_code="", *, target=LIB):
    code = f' cv=dbOpenCellViewByType("{target}" "{name}" "layout" "maskLayout" "w")\n'
    for cell, y, params in instances:
        plist = " ".join(f'list("{k}" "string" "{v}")' for k, v in params.items())
        code += f' dbCreateParamInstByMasterName(cv "{LIB}" "{cell}" "layout" nil list(0 {y:g}) "R0" 1 list({plist}))\n'
    return (
        code
        + routes_code
        + labels_code
        + f""" dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("{target}" "{name}" "layout" "maskLayout" "r")
 port=outfile("{name}.txt")
 foreach(s setof(shape cv~>shapes shape~>purpose=="drawing")
   fprintf(port "%L %L\\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s setof(shape i~>master~>shapes shape~>purpose=="drawing")
     fprintf(port "%L %L\\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)
"""
    )


def layouts(spec, target=LIB):
    layers = {name: i for i, name in enumerate(spec["layers"], 1)}
    m = geom.metrics(spec)
    il = ""
    for vt in spec["mos"]:
        n, p = [model(pol, vt) for pol in "np"]
        inv = inverter_geometry(spec, vt)
        mn_inst = {k: inv["mn_p"][k] for k in ("w", "l", "nf")}
        mp_inst = {k: inv["mp_p"][k] for k in ("w", "l", "nf")}
        il += fixture(
            "inv_" + vt,
            [(n, 0.0, mn_inst), (p, inv["y_p"], mp_inst)],
            _skill_rects(inv["routes"], layers),
            _skill_labels(inv["labels"], spec),
            target=target,
        )
    for name in spec["resistors"]:
        for length in (2, 4):
            r_labels = [
                ("a", "M1", round(-m["res_ct_off"], 9), 0.5),
                ("b", "M1", round(length + m["res_ct_off"], 9), 0.5),
            ]
            il += fixture(
                f"test_{name}_{length}",
                [(name, 0.0, dict(w="1u", l=f"{length}u"))],
                "",
                _skill_labels(r_labels, spec),
                target=target,
            )
    for name in spec["capacitors"]:
        for length, count, bot, top in mom.cases_for(spec):
            suffix = f"_b{bot}t{top}" if (bot, top) != (2, 2) else ""
            lbl_layer = f"M{bot}"
            c_labels = [
                ("a", lbl_layer, round(m["mom_fw"] / 2.0, 9), round(m["mom_fw"] / 2.0, 9)),
                ("b", lbl_layer, round(m["mom_fw"] / 2.0, 9), round(length + m["mom_pitch"] + m["mom_fw"] / 2.0, 9)),
            ]
            il += fixture(
                f"test_{name}_l{length}_m{count}{suffix}",
                [(name, 0.0, dict(l=str(length), m=str(count), botLayer=str(bot), topLayer=str(top)))],
                "",
                _skill_labels(c_labels, spec),
                target=target,
            )
    for name in spec.get("bjt", {}):
        for we, le in bjt.cases_for(spec, name):
            _, _, binfo = bjt.layout(spec, name, we, le)
            b_labels = [
                ("c", "M1", binfo["label_c"][0], binfo["label_c"][1]),
                ("b", "M1", binfo["label_b"][0], binfo["label_b"][1]),
                ("e", "M1", binfo["label_e"][0], binfo["label_e"][1]),
            ]
            il += fixture(
                f"test_{name}_{we:g}x{le:g}",
                [(name, 0.0, dict(we=geom.format_um(we), le=geom.format_um(le)))],
                "",
                _skill_labels(b_labels, spec),
                target=target,
            )
    return il


def generate(spec, lib, path, *, kit=False):
    path.mkdir(parents=True, exist_ok=True)
    out = delivery.oa_dir(path) if kit else path
    out.mkdir(parents=True, exist_ok=True)
    if not kit:
        (out / "manifest.json").write_text(
            json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
        )
    layers = {name: i for i, name in enumerate(spec["layers"], 1)}
    pl_layers = technology.pin_label_layers(spec) if spec["technology"] else []
    tf = "layerDefinitions(\n techLayers(\n"
    tf += "".join(f"  ( {k} {i} {k} )\n" for k, i in layers.items())
    tf += (
        ")\n techLayerPurposePriorities(\n"
        + "".join(f"  ( {k} drawing )\n" for k in layers)
        + "".join(f"  ( {k} pin )\n  ( {k} label )\n" for k in pl_layers)
        + ("  ( M1 pin )\n" if not pl_layers and "M1" in layers else "")
        + ")\n"
    )
    if spec["technology"]:
        tf = technology.emit(spec, out, tf, lib)
    else:
        tf += ")\n"
    (out / "tech.tf").write_text(tf)
    cb_code = schematic.callbacks(spec)
    if kit:
        cb_path = out / "skill/callbacks.il"
        cb_path.parent.mkdir(parents=True, exist_ok=True)
        cb_path.write_text(cb_code)
    else:
        (out / "callbacks.il").write_text(cb_code)
    il = f"""procedure(buildPDK()
 let((cv port tf)
 tf=techOpenTechFile("{LIB}" "techfile" "w")
 tcLoadTechFile(tf "tech.tf" "w")
 techSaveTechFile(tf)
"""
    if not kit:
        il += ' unless(load("callbacks.il") error("Failed to load callbacks.il"))\n'
    else:
        il += ' unless(load("skill/callbacks.il") error("Failed to load skill/callbacks.il"))\n'
    if spec["technology"]:
        il += ' drLoadDrf("display.drf" nil)\n'
        il += display.skill_check(display.from_spec(spec, lib))

    def layout_emit(name, code):
        if kit:
            return delivery.skill(out, "pcell", name, code.replace(LIB, lib))
        return code

    for vt, d in spec["mos"].items():
        for pol in "np":
            cell = model(pol, vt)
            il += layout_emit(cell, _mos_pcell(cell, pol, layers.get(d["marker"]), spec, layers))
        if kit:
            continue
        mn_p, mp_p = schematic.inverter_params(vt, spec)
        n, p = [model(pol, vt) for pol in "np"]
        (out / f"inv_{vt}.inc").write_text(
            f"Mn out in 0 0 {n} W={mn_p['w']} L={mn_p['l']} nf={mn_p['nf']} m={mn_p['m']}\n"
            f"Mp out in vdd vdd {p} W={mp_p['w']} L={mp_p['l']} nf={mp_p['nf']} m={mp_p['m']}\n"
        )
    for name, d in spec["resistors"].items():
        il += layout_emit(name, _rpoly_pcell(name, layers[d["marker"]], spec, layers))
    for name in spec["capacitors"]:
        il += layout_emit(name, mom.pcell(LIB, name, spec, layers))
    for name in spec.get("bjt", {}):
        il += layout_emit(name, bjt.pcell(LIB, name, spec, layers))
    if not kit:
        il += layouts(spec)
    if spec["technology"] and not kit:
        il += technology.top(spec, lib)
    if spec["schematic"]:
        il += delivery.views(out, spec, lib) if kit else schematic.generate(spec, lib)
    if spec["schematic"] and not kit:
        schematic.scripts(out, spec, lib)
        from . import mirror

        (out / "mirror.il").write_text(mirror.generate(spec, lib))
        (out / "acceptance.il").write_text(gate.generate(spec, lib))
        (out / "primitives.inc").write_text(
            "* No external CDL macros. Primitive properties are in the OA CDF.\n"
        )
    if not kit:
        (out / "driver.il").write_text('load("build.il")\nexit()\n')
    il += ' t))\nwhen(errset(buildPDK() t) printf("BUILD_OK\\n"))\n'
    if kit:
        il = il.replace('"tech.tf"', '"techfile"')
    (out / ("skill/build.il" if kit else "build.il")).write_text(il.replace(LIB, lib))
    noise = spec.get("noise") or None
    for corner, c in spec["corners"].items():
        deck = "* Synthetic test models only\n"
        for vt, d in spec["mos"].items():
            for pol in "np":
                deck += mos_card(model(pol, vt), pol, d, c, noise) + "\n"
        for bname, bd in spec.get("bjt", {}).items():
            deck += bjt.spice_card(bname + "_core", bd, corner, c, noise) + "\n"
        schematic.models(out, spec, corner, c, deck)
    if spec.get("montecarlo"):
        schematic.mc_models(out, spec)
    (out / "toplevel.scs").write_text(schematic.toplevel_scs(spec, lib))
    if kit:
        delivery.finish(path, spec, lib)
