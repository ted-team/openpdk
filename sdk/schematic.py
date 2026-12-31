"""Device symbols, unified CDF with callbacks (Layout XL ready), and Spectre models."""
from . import bjt, geom
from .spec import model

VIEWS = ("symbol", "spectre", "auCdl", "auLvs")


def devices(spec):
    for vt in spec["mos"]:
        for pol in "np":
            yield model(pol, vt), pol
    for name in spec["resistors"]:
        yield name, "r"
    for name in spec["capacitors"]:
        yield name, "c"
    for name, d in spec.get("bjt", {}).items():
        yield name, d["polarity"]


def geometry(kind):
    if kind in ("n", "p"):
        sign = 1 if kind == "n" else -1
        pins = {"D": (0, 4 * sign), "G": (-4, 0), "S": (0, -4 * sign), "B": (4, 0)}
        lines = [
            [(0, 4), (0, 2), (-1, 2)],
            [(0, -4), (0, -2), (-1, -2)],
            [(-1, -2.4), (-1, 2.4)],
            [(-1.6, -2.4), (-1.6, 2.4)],
            [(-4, 0), (-1.6, 0)],
            [(4, 0), (-1, 0)],
        ]
        tip, tail = (0, 1) if sign == 1 else (1, 0)
        lines.append([(tail, 0.52), (tip, 0), (tail, -0.52)])
    elif kind in ("pnp", "npn"):
        if kind == "npn":
            pins = {"C": (0, 4), "B": (-4, 0), "E": (0, -4)}
            arrow = [(-0.85, -1.85), (-0.2, -2.0), (-0.35, -1.35)]
        else:
            pins = {"C": (0, -4), "B": (-4, 0), "E": (0, 4)}
            arrow = [(-0.35, 1.35), (-1.0, 1.2), (-0.85, 1.85)]
        lines = [
            [(-4, 0), (-1.2, 0)],
            [(-1.2, -2.2), (-1.2, 2.2)],
            [(-1.2, 1.0), (0, 2.2), (0, 4)],
            [(-1.2, -1.0), (0, -2.2), (0, -4)],
            arrow,
        ]
    else:
        pins = {"A": (0, 4), "B": (0, -4)}
        if kind == "r":
            lines = [
                [
                    (0, 4),
                    (0, 2.5),
                    (-1, 2),
                    (1, 1),
                    (-1, 0),
                    (1, -1),
                    (-1, -2),
                    (0, -2.5),
                    (0, -4),
                ]
            ]
        else:
            lines = [
                [(0, 4), (0, 0.5)],
                [(-2, 0.5), (2, 0.5)],
                [(0, -4), (0, -0.5)],
                [(-2, -0.5), (2, -0.5)],
            ]
    return pins, lines


def point(x, y):
    return f"{x/16}:{y/16}"


def defaults(kind, spec=None, name=None):
    if kind in ("pnp", "npn"):
        if spec is not None and spec.get("bjt"):
            d = spec["bjt"].get(name) if name else next(
                (v for v in spec["bjt"].values() if v["polarity"] == kind),
                None,
            )
            if d:
                return bjt.default_params(d)
        return [("we", "2u"), ("le", "2u"), ("ea", "4"), ("ep", "8"), ("m", "1")]
    if kind == "c":
        return [
            ("l", "4"),
            ("m", "4"),
            ("botLayer", "2"),
            ("topLayer", "2"),
            ("nlayer", "1"),
        ]
    if kind == "r":
        return [("w", "1u"), ("l", "4u"), ("m", "1")]
    po_def = "0.2u"
    if spec is not None:
        m = geom.metrics(spec)
        if m["po_w"] < 0.15:
            po_def = geom.format_um(m["po_w"])
    return [("w", "1u"), ("wf", "1u"), ("l", po_def), ("nf", "1"), ("m", "1")]


def callbacks(spec):
    """SKILL CDF callbacks enforcing DRC minimums, grid snapping, and w/wf/nf/nlayer sync."""
    m = geom.metrics(spec)
    g = m["grid"]
    max_m = max(len(m["metals"]), 2)
    return f"""/* OpenPDK CDF callbacks for Layout XL and schematic parameter synchronization. */
procedure(opdkParseUm(val)
 {geom.skill_parse_um("val")}
)

procedure(opdkSnapGrid(um)
 {geom.skill_snap("um", g)}
)

procedure(opdkFmtUm(um)
 sprintf(nil "%.9gu" opdkSnapGrid(um))
)

procedure(opdkMosCB(changed)
 let((w wf l nf mv)
  when(boundp('cdfgData) && cdfgData
   nf=max(1 fix(round(if(stringp(cdfgData->nf->value) then cdfParseFloatString(cdfgData->nf->value) else float(cdfgData->nf->value)))))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   l=max({m['po_w']:g} opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   if(changed == 'wf then
    wf=max({m['min_wf']:g} opdkSnapGrid(opdkParseUm(cdfgData->wf->value)))
    w=opdkSnapGrid(wf * nf)
   else
    w=max({m['min_wf']:g} * nf opdkSnapGrid(opdkParseUm(cdfgData->w->value)))
    wf=max({m['min_wf']:g} opdkSnapGrid(w / nf))
    w=opdkSnapGrid(wf * nf)
   )
   cdfgData->w->value=opdkFmtUm(w)
   cdfgData->wf->value=opdkFmtUm(wf)
   cdfgData->l->value=opdkFmtUm(l)
   cdfgData->nf->value=sprintf(nil "%d" nf)
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))

procedure(opdkResCB(changed)
 let((w l mv)
  when(boundp('cdfgData) && cdfgData
   w=max({m['min_res_w']:g} opdkSnapGrid(opdkParseUm(cdfgData->w->value)))
   l=max({m['res_w']:g} opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   cdfgData->w->value=opdkFmtUm(w)
   cdfgData->l->value=opdkFmtUm(l)
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))

procedure(opdkMomCB(changed)
 let((lv mv bv tv)
  when(boundp('cdfgData) && cdfgData
   lv=max({m['mom_fw'] + g:g} opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   mv=max(2 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   bv=min({max_m} max(1 fix(round(if(stringp(cdfgData->botLayer->value) then cdfParseFloatString(cdfgData->botLayer->value) else float(cdfgData->botLayer->value))))))
   tv=min({max_m} max(bv fix(round(if(stringp(cdfgData->topLayer->value) then cdfParseFloatString(cdfgData->topLayer->value) else float(cdfgData->topLayer->value))))))
   cdfgData->l->value=sprintf(nil "%.9g" lv)
   cdfgData->m->value=sprintf(nil "%d" mv)
   cdfgData->botLayer->value=sprintf(nil "%d" bv)
   cdfgData->topLayer->value=sprintf(nil "%d" tv)
   cdfgData->nlayer->value=sprintf(nil "%d" tv - bv + 1)
  )
  t
 ))
""" + (
        f"""
procedure(opdkBjtCB(changed)
 let((wev lev mv)
  when(boundp('cdfgData) && cdfgData
   wev=max({bjt.metrics(spec)['min_e']:g} opdkSnapGrid(opdkParseUm(cdfgData->we->value)))
   lev=max({bjt.metrics(spec)['min_e']:g} opdkSnapGrid(opdkParseUm(cdfgData->le->value)))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   cdfgData->we->value=opdkFmtUm(wev)
   cdfgData->le->value=opdkFmtUm(lev)
   cdfgData->ea->value=sprintf(nil "%.9g" wev * lev)
   cdfgData->ep->value=sprintf(nil "%.9g" 2.0 * (wev + lev))
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))
"""
        if spec.get("bjt")
        else ""
    )


def symbol_parts(lib, name, kind, spec=None):
    pins, lines = geometry(kind)
    prefix = dict(n="M", p="M", r="R", c="X", pnp="Q", npn="Q")[kind]
    order = " ".join(pins)
    params = defaults(kind, spec, name=name)
    cb_fn = {
        "n": "opdkMosCB",
        "p": "opdkMosCB",
        "r": "opdkResCB",
        "c": "opdkMomCB",
        "pnp": "opdkBjtCB",
        "npn": "opdkBjtCB",
    }[kind]
    il = f"""
 cdf=cdfCreateBaseCellCDF(ddGetObj("{lib}" "{name}"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "{name}" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
"""
    prompts = {
        "w": "Total Width" if kind in "np" else "Width",
        "wf": "Finger Width",
        "l": "Finger length (um)" if kind == "c" else "Length",
        "nf": "Fingers",
        "m": "Finger count" if kind == "c" else "Multiplier",
        "botLayer": "Bottom Metal (1-4)",
        "topLayer": "Top Metal (1-4)",
        "nlayer": "Layer Count",
        "we": "Emitter Width",
        "le": "Emitter Length",
        "ea": "Emitter Area (um^2)",
        "ep": "Emitter Perimeter (um)",
    }
    for key, value in params:
        readonly = key in ("nlayer", "ea", "ep")
        editable = '"nil"' if readonly else '"t"'
        cb_clause = "" if readonly else f' ?callback "{cb_fn}(\'{key})"'
        il += (
            f' cdfCreateParam(cdf ?name "{key}" ?type "string" ?defValue "{value}"'
            f' ?prompt "{prompts[key]}" ?editable {editable} ?parseAsNumber "yes"'
            f' ?parseAsCEL "yes" ?storeDefault "yes"{cb_clause})\n'
        )
    if kind in "np":
        label_keys = "w l nf"
        netkeys = "w l nf m"
        mapping = "nil"
        cdlkeys = "L W M"
        cdlmap = "(nil L l W w M m)"
    elif kind == "r":
        label_keys = "w l m"
        netkeys = "w l m"
        mapping = "nil"
        cdlkeys = "L W M"
        cdlmap = "(nil L l W w M m)"
    elif kind in ("pnp", "npn"):
        label_keys = "we le m"
        netkeys = "we le m"
        mapping = "nil"
        cdlkeys = "EA M"
        cdlmap = "(nil EA ea M m)"
    else:
        label_keys = "l m nlayer"
        netkeys = "l_um nfinger nlayer"
        mapping = "(nil l_um l nfinger m)"
        cdlkeys = "L_UM NFINGER NLAYER"
        cdlmap = "(nil L_UM l NFINGER m NLAYER nlayer)"
    comp = dict(n="nmos", p="pmos", r="res", c="subcircuit", pnp="bjt", npn="bjt")[kind]
    is_subckt_cdl = kind == "c"
    cdlproc = "ansCdlSubcktCall" if is_subckt_cdl else "ansCdlCompPrim"
    cdlcomp = f'"{name}"' if is_subckt_cdl else comp
    cdlprefix = "X" if is_subckt_cdl else prefix
    il += f"""
 cdf~>simInfo='(nil
   spectre (nil termOrder ({order}) namePrefix "" componentName "{name}" otherParameters (model) instParameters ({netkeys}) propMapping {mapping})
   auCdl (nil termOrder ({order}) namePrefix "{cdlprefix}" componentName {cdlcomp} modelName "{name}" netlistProcedure {cdlproc} instParameters ({cdlkeys}) propMapping {cdlmap})
   auLvs (nil termOrder ({order}) namePrefix "{cdlprefix}" componentName {cdlcomp} modelName "{name}" netlistProcedure {cdlproc} instParameters ({cdlkeys}) propMapping {cdlmap}))
 cdf~>paramLabelSet="{label_keys}"
 cdfSaveCDF(cdf)
"""
    cdf = il
    il = f""" foreach(view '("symbol" "spectre" "auCdl" "auLvs")
   cv=dbOpenCellViewByType("{lib}" "{name}" view "schematicSymbol" "w")
   dbReplaceProp(cv "instNamePrefix" "string" "{prefix}")
"""
    for pts in lines:
        il += (
            '   dbCreateLine(cv list("device" "drawing") list('
            + " ".join(point(*p) for p in pts)
            + "))\n"
        )
    for key, (x, y) in pins.items():
        il += f"""
   net=dbMakeNet(cv "{key}")
   dbCreateTerm(net "{key}" "inputOutput")
   fig=dbCreateRect(cv list("pin" "drawing") list({point(x-.08,y-.08)} {point(x+.08,y+.08)}))
   dbCreatePin(net fig)
   dbCreateLabel(cv list("annotate" "drawing") {point(x+.3,y+.3)} "{key}" "lowerLeft" "R0" "roman" 0.025)
"""
    il += f"""
   dbCreateLabel(cv list("device" "drawing") 0.084:0.18 "{name}" "lowerLeft" "R0" "roman" 0.035)
   foreach(pair '(("cdsName()" 0.12) ("cdsParam(1)" -0.12) ("cdsParam(2)" -0.18))
     label=dbCreateLabel(cv list("annotate" "drawing") list(0.084 cadr(pair)) car(pair) "lowerLeft" "R0" "roman" 0.03125)
     label~>labelType="ILLabel")
   dbSave(cv)
   dbClose(cv)
   cv=dbOpenCellViewByType("{lib}" "{name}" view "" "r")
   fprintf(views "%s %s" "{name}" view)
   foreach(term cv~>terminals
      unless(term~>pins error("missing pin"))
      fprintf(views " %s" term~>name))
   fprintf(views "\\n")
   dbClose(cv))
"""
    return cdf, il


def symbol(lib, name, kind, spec=None):
    return "".join(symbol_parts(lib, name, kind, spec))


def circuit(lib, cell, instances, ports, wires, *, target=None, x_positions=None):
    target = target or lib
    il = f' cv=dbOpenCellViewByType("{target}" "{cell}" "schematic" "schematic" "w")\n'
    for ref, dev, y, params in instances:
        il += f' inst=dbCreateInstByMasterName(cv "{lib}" "{dev}" "symbol" "{ref}" {point((x_positions or {}).get(ref,0),y)} "R0")\n'
        for key, value in params.items():
            il += f' dbReplaceProp(inst "{key}" "string" "{value}")\n'
    for pin, direction, x, y in ports:
        master = {"input": "ipin", "output": "opin", "inputOutput": "iopin"}[direction]
        orient = "R180" if x > 0 and master == "iopin" else "R0"
        il += f' schCreatePin(cv dbOpenCellViewByType("basic" "{master}" "symbol" "" "r") "{pin}" "{direction}" nil {point(x,y)} "{orient}")\n'
    for wire in wires:
        il += (
            ' schCreateWire(cv "draw" "full" list('
            + " ".join(point(*p) for p in wire)
            + ") 0.0625 0.0625 0.0)\n"
        )
    il += f"""
 schCheck(cv)
 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("{target}" "{cell}" "schematic" "" "r")
 port=outfile("{cell}.oa")
 foreach(i cv~>instances
   when(i~>libName=="{lib}"
     fprintf(port "%s %s" i~>name i~>cellName)
     foreach(it i~>instTerms fprintf(port " %s=%s" it~>term~>name it~>net~>name))
     foreach(prop i~>prop fprintf(port " %s=%L" prop~>name prop~>value))
     fprintf(port "\\n")))
 close(port)
 dbClose(cv)
"""
    return il


def generate(spec, lib):
    il = ' let((cdf views net fig label inst)\n views=outfile("views.txt")\n'
    for name, kind in devices(spec):
        il += symbol(lib, name, kind, spec)
    return il + " close(views)\n" + circuits(spec, lib) + " )\n"


def inverter_params(vt, spec):
    """Use nf=2 on inv_lvt to exercise multi-finger LVS parallel-MOS reduction."""
    nf = "2" if vt == "lvt" else "1"
    l_str = "0.2u"
    mn_wf = "0.5u" if nf == "2" else "1u"
    mp_wf = "1u" if nf == "2" else "2u"
    return (
        dict(w="1u", wf=mn_wf, l=l_str, nf=nf, m="1"),
        dict(w="2u", wf=mp_wf, l=l_str, nf=nf, m="1"),
    )


def circuits(spec, lib, target=None):
    il = ""
    for vt in spec["mos"]:
        mn_p, mp_p = inverter_params(vt, spec)
        il += circuit(
            lib,
            "inv_" + vt,
            [
                ("Mn", model("n", vt), -8, mn_p),
                ("Mp", model("p", vt), 8, mp_p),
            ],
            [
                ("in", "input", -12, 0),
                ("out", "output", 12, 0),
                ("vdd", "inputOutput", -8, 16),
                ("vss", "inputOutput", -8, -16),
            ],
            [
                [(-12, 0), (-8, 0)],
                [(-8, 0), (-8, 8), (-4, 8)],
                [(-8, 0), (-8, -8), (-4, -8)],
                [(0, 4), (0, 0)],
                [(0, 0), (0, -4)],
                [(0, 0), (12, 0)],
            ]
            + [
                w
                for s in (1, -1)
                for w in [
                    [(-8, 16 * s), (0, 16 * s)],
                    [(0, 16 * s), (0, 12 * s)],
                    [(0, 16 * s), (6, 16 * s), (6, 8 * s), (4, 8 * s)],
                ]
            ],
            target=target,
        )
    for name in spec["resistors"]:
        for length in (2, 4):
            il += passive(
                lib,
                f"test_{name}_{length}",
                name,
                dict(w="1u", l=f"{length}u", m="1"),
                target,
            )
    from .mom import cases_for

    for name in spec["capacitors"]:
        for length, count, bot, top in cases_for(spec):
            suffix = f"_b{bot}t{top}" if (bot, top) != (2, 2) else ""
            il += passive(
                lib,
                f"test_{name}_l{length}_m{count}{suffix}",
                name,
                dict(
                    l=str(length),
                    m=str(count),
                    botLayer=str(bot),
                    topLayer=str(top),
                    nlayer=str(top - bot + 1),
                ),
                target,
            )
    for name, d in spec.get("bjt", {}).items():
        for we, le in bjt.cases_for(spec, name):
            ea = round(we * le, 9)
            ep = round(2.0 * (we + le), 9)
            il += bjt_circuit(
                lib,
                f"test_{name}_{we:g}x{le:g}",
                name,
                d["polarity"],
                dict(
                    we=geom.format_um(we),
                    le=geom.format_um(le),
                    ea=f"{ea:g}",
                    ep=f"{ep:g}",
                    m="1",
                ),
                target,
            )
    return il


def bjt_circuit(lib, cell, name, pol, params, target=None):
    top_port, bot_port = ("c", "e") if pol == "npn" else ("e", "c")
    return circuit(
        lib,
        cell,
        [("DUT", name, 0, params)],
        [
            (top_port, "inputOutput", 6, 6),
            ("b", "inputOutput", -6, 0),
            (bot_port, "inputOutput", 6, -6),
        ],
        [
            [(6, 6), (0, 6), (0, 4)],
            [(-6, 0), (-4, 0)],
            [(6, -6), (0, -6), (0, -4)],
        ],
        target=target,
    )


def passive(lib, cell, name, params, target=None):
    return circuit(
        lib,
        cell,
        [("DUT", name, 0, params)],
        [("a", "inputOutput", -6, 6), ("b", "inputOutput", -6, -6)],
        [[(-6, 6), (0, 6), (0, 4)], [(-6, -6), (0, -6), (0, -4)]],
        target=target,
    )


def models(path, spec, corner, c, mos_deck):
    m = geom.metrics(spec)
    noisy_r = " isnoisy=yes" if spec.get("noise", {}).get("resistor_thermal") else ""
    (path / f"{corner}.sp").write_text(mos_deck)
    text = f'simulator lang=spectre\ninclude "{corner}.sp"\n'
    for dev, d in spec["resistors"].items():
        text += f"""subckt {dev} (a b)
parameters w=1u l=4u
Rpoly (a b) resistor r=({d['sheet']*c['r']:g}*l/w){noisy_r}
ends {dev}
"""
    for dev, d in spec["capacitors"].items():
        text += f"""subckt {dev} (a b)
parameters l_um=4 nfinger=4 nlayer=1
Cmom (a b) capacitor c=nlayer*(nfinger-1)*(l_um-{m['mom_fw']:g})*{d['edge_ff_um']}e-15
ends {dev}
"""
    for dev, d in spec.get("bjt", {}).items():
        def_w = geom.format_um(float(d["default_w"]))
        def_l = geom.format_um(float(d["default_l"]))
        ref_a = bjt.ref_area_um2(d) * 1e-12
        text += f"""subckt {dev} (c b e)
parameters we={def_w} le={def_l}
Q0 (c b e) {dev}_core area=((we*le)/{ref_a:g})
ends {dev}
"""
    (path / f"{corner}.scs").write_text(text)


def mc_models(path, spec):
    """Emit Spectre Monte Carlo process + Pelgrom mismatch decks (mc.sp and mc.scs)."""
    from .spec import mos_card

    mc = spec["montecarlo"]
    proc, mis = mc["process"], mc["mismatch"]
    tt = spec["corners"]["tt"]
    noise = spec.get("noise") or None
    m = geom.metrics(spec)
    noisy_r = " isnoisy=yes" if spec.get("noise", {}).get("resistor_thermal") else ""

    sp = "* Synthetic Monte Carlo core BSIM4 models (TT nominal)\n"
    for vt, d in spec["mos"].items():
        for pol in "np":
            sp += mos_card(model(pol, vt) + "_mc_core", pol, d, tt, noise) + "\n"
    for bname, bd in spec.get("bjt", {}).items():
        sp += bjt.spice_card(bname + "_mc_core", bd, "tt", tt, noise) + "\n"
    (path / "mc.sp").write_text(sp)

    has_bjt = bool(spec.get("bjt"))
    bjt_proc_decl = " mc_dis_bjt_g=0" if has_bjt else ""
    bjt_mis_decl = " mc_dis_bjt_m=0" if has_bjt else ""
    bjt_proc_line = (
        [f"    vary mc_dis_bjt_g dist=gauss std={proc.get('dis_bjt_rel', 0.04):g}"]
        if has_bjt
        else []
    )
    bjt_mis_line = ["    vary mc_dis_bjt_m dist=gauss std=1"] if has_bjt else []
    lines = [
        "simulator lang=spectre",
        'include "mc.sp"',
        (
            "parameters mc_dvth_n_g=0 mc_dvth_p_g=0 mc_du0_n_g=0 mc_du0_p_g=0 "
            f"mc_dr_g=0 mc_dc_g=0{bjt_proc_decl} "
            "mc_dvth_n_m=0 mc_dvth_p_m=0 mc_du0_n_m=0 mc_du0_p_m=0 "
            f"mc_dr_m=0 mc_dc_m=0{bjt_mis_decl}"
        ),
        "statistics {",
        "  process {",
        f"    vary mc_dvth_n_g dist=gauss std={proc['dvth_n_V']:g}",
        f"    vary mc_dvth_p_g dist=gauss std={proc['dvth_p_V']:g}",
        f"    vary mc_du0_n_g  dist=gauss std={proc['du0_n_rel']:g}",
        f"    vary mc_du0_p_g  dist=gauss std={proc['du0_p_rel']:g}",
        f"    vary mc_dr_g     dist=gauss std={proc['dr_rel']:g}",
        f"    vary mc_dc_g     dist=gauss std={proc['dc_rel']:g}",
        *bjt_proc_line,
        "  }",
        "  mismatch {",
        "    vary mc_dvth_n_m dist=gauss std=1",
        "    vary mc_dvth_p_m dist=gauss std=1",
        "    vary mc_du0_n_m  dist=gauss std=1",
        "    vary mc_du0_p_m  dist=gauss std=1",
        "    vary mc_dr_m     dist=gauss std=1",
        "    vary mc_dc_m     dist=gauss std=1",
        *bjt_mis_line,
        "  }",
        "}",
    ]
    po_def = geom.format_um(m["po_w"]) if m["po_w"] < 0.15 else "0.2u"
    for vt in spec["mos"]:
        for pol in "np":
            name = model(pol, vt)
            avt_v = mis[f"avt_{pol}_mV_um"] * 1e-3
            abeta = mis[f"abeta_{pol}_pct_um"] * 1e-2
            lines.extend(
                [
                    f"inline subckt {name} (d g s b)",
                    f"parameters w=1u l={po_def} nf=1",
                    "parameters area_um2=max(w*l*1e12, 1e-4)",
                    (
                        f"{name} (d g s b) {name}_mc_core w=w l=l nf=nf "
                        f"delvto=(mc_dvth_{pol}_g + ({avt_v:g}/sqrt(area_um2))*mc_dvth_{pol}_m) "
                        f"mulu0=max(0.2, 1 + mc_du0_{pol}_g + ({abeta:g}/sqrt(area_um2))*mc_du0_{pol}_m)"
                    ),
                    f"ends {name}",
                ]
            )
    ar = mis["ar_pct_um"] * 1e-2
    for dev, d in spec["resistors"].items():
        rsh = d["sheet"] * tt["r"]
        lines.extend(
            [
                f"subckt {dev} (a b)",
                "parameters w=1u l=4u",
                "parameters area_um2=max(w*l*1e12, 1e-4)",
                (
                    f"Rpoly (a b) resistor "
                    f"r=max(1, ({rsh:g}*l/w)*(1 + mc_dr_g + ({ar:g}/sqrt(area_um2))*mc_dr_m)){noisy_r}"
                ),
                f"ends {dev}",
            ]
        )
    ac = mis["ac_pct_um"] * 1e-2
    for dev, d in spec["capacitors"].items():
        lines.extend(
            [
                f"subckt {dev} (a b)",
                "parameters l_um=4 nfinger=4 nlayer=1",
                "parameters area_eff=max(nlayer*(nfinger-1)*l_um, 1e-4)",
                (
                    f"Cmom (a b) capacitor "
                    f"c=max(1e-18, nlayer*(nfinger-1)*(l_um-{m['mom_fw']:g})*{d['edge_ff_um']}e-15"
                    f"*(1 + mc_dc_g + ({ac:g}/sqrt(area_eff))*mc_dc_m))"
                ),
                f"ends {dev}",
            ]
        )
    if has_bjt:
        # Convert Pelgrom Avbe (mV*um) to relative Is/area mismatch at 27 C (Vt = 25.865 mV)
        avbe_rel = round(mis.get("avbe_mV_um", 1.5) / 25.865, 6)
        for dev, d in spec["bjt"].items():
            def_w = geom.format_um(float(d["default_w"]))
            def_l = geom.format_um(float(d["default_l"]))
            ref_a = bjt.ref_area_um2(d) * 1e-12
            lines.extend(
                [
                    f"subckt {dev} (c b e)",
                    f"parameters we={def_w} le={def_l}",
                    "parameters area_um2=max(we*le*1e12, 1e-4)",
                    (
                        f"Q0 (c b e) {dev}_mc_core "
                        f"area=max(1e-4, ((we*le)/{ref_a:g})"
                        f"*(1 + mc_dis_bjt_g + ({avbe_rel:g}/sqrt(area_um2))*mc_dis_bjt_m))"
                    ),
                    f"ends {dev}",
                ]
            )
    (path / "mc.scs").write_text("\n".join(lines) + "\n")


def toplevel_scs(spec, lib):
    """Build multi-corner (and optional Monte Carlo) Spectre library wrapper."""
    lines = [f"// OpenPDK Spectre multi-corner library for {lib}", f"library {lib}"]
    for cname in spec["corners"]:
        lines.extend(
            [
                f"section {cname}",
                f'include "{cname}.scs"',
                f"endsection {cname}",
            ]
        )
    if spec.get("montecarlo"):
        lines.extend(
            [
                "section mc",
                'include "mc.scs"',
                "endsection mc",
            ]
        )
    lines.append(f"endlibrary {lib}")
    return "\n".join(lines) + "\n"


def scripts(path, spec, lib):
    from .technology import placements

    cells = " ".join(f'"{k}"' for k, _ in placements(spec))
    (path / "netlist.ocn").write_text(
        f"""
envSetVal("asimenv.startup" "projectDir" 'string strcat(getWorkingDir() "/simulation"))
foreach(cell '({cells})
 simulator('spectre)
 design("{lib}" cell "schematic")
 resultsDir("./results")
 printf("NETLIST %L\\n" createNetlist(?recreateAll t))
)
exit()
"""
    )
