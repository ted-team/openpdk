"""Device symbols, unified CDF with callbacks (Layout XL ready), and Spectre models."""
from . import geom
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


def defaults(kind, spec=None):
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
"""


def symbol_parts(lib, name, kind, spec=None):
    pins, lines = geometry(kind)
    prefix = dict(n="M", p="M", r="R", c="X")[kind]
    order = " ".join(pins)
    params = defaults(kind, spec)
    cb_fn = {"n": "opdkMosCB", "p": "opdkMosCB", "r": "opdkResCB", "c": "opdkMomCB"}[kind]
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
    }
    for key, value in params:
        editable = '"nil"' if key == "nlayer" else '"t"'
        cb_clause = "" if key == "nlayer" else f' ?callback "{cb_fn}(\'{key})"'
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
    else:
        label_keys = "l m nlayer"
        netkeys = "l_um nfinger nlayer"
        mapping = "(nil l_um l nfinger m)"
        cdlkeys = "L_UM NFINGER NLAYER"
        cdlmap = "(nil L_UM l NFINGER m NLAYER nlayer)"
    comp = dict(n="nmos", p="pmos", r="res", c="subcircuit")[kind]
    cdlproc = "ansCdlSubcktCall" if kind == "c" else "ansCdlCompPrim"
    cdlcomp = f'"{name}"' if kind == "c" else comp
    il += f"""
 cdf~>simInfo='(nil
   spectre (nil termOrder ({order}) namePrefix "" componentName "{name}" otherParameters (model) instParameters ({netkeys}) propMapping {mapping})
   auCdl (nil termOrder ({order}) namePrefix "{prefix}" componentName {cdlcomp} modelName "{name}" netlistProcedure {cdlproc} instParameters ({cdlkeys}) propMapping {cdlmap})
   auLvs (nil termOrder ({order}) namePrefix "{prefix}" componentName {cdlcomp} modelName "{name}" netlistProcedure {cdlproc} instParameters ({cdlkeys}) propMapping {cdlmap}))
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
    return il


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
    (path / f"{corner}.sp").write_text(mos_deck)
    text = f'simulator lang=spectre\ninclude "{corner}.sp"\n'
    for dev, d in spec["resistors"].items():
        text += f"""subckt {dev} (a b)
parameters w=1u l=4u
Rpoly (a b) resistor r=({d['sheet']*c['r']:g}*l/w)
ends {dev}
"""
    for dev, d in spec["capacitors"].items():
        text += f"""subckt {dev} (a b)
parameters l_um=4 nfinger=4 nlayer=1
Cmom (a b) capacitor c=nlayer*(nfinger-1)*(l_um-{m['mom_fw']:g})*{d['edge_ff_um']}e-15
ends {dev}
"""
    (path / f"{corner}.scs").write_text(text)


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
