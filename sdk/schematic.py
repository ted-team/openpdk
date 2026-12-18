"""Device symbols use a 1/16 inch schematic grid, shared with the manual."""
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


def defaults(kind):
    return (
        [("l", "4"), ("m", "4")]
        if kind == "c"
        else [("w", "1u"), ("l", "4u" if kind == "r" else "0.2u")]
    )


def symbol_parts(lib, name, kind):
    pins, lines = geometry(kind)
    prefix = dict(n="M", p="M", r="R", c="X")[kind]
    order = " ".join(pins)
    params = defaults(kind)
    il = f"""
 cdf=cdfCreateBaseCellCDF(ddGetObj("{lib}" "{name}"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "{name}" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
"""
    for key, value in params:
        prompt = {
            "w": "Width",
            "l": "Finger length (um)" if kind == "c" else "Length",
            "m": "Finger count",
        }[key]
        il += f' cdfCreateParam(cdf ?name "{key}" ?type "string" ?defValue "{value}" ?prompt "{prompt}" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")\n'
    keys = " ".join(k for k, _ in params)
    netkeys = "l_um nfinger" if kind == "c" else keys
    mapping = "(nil l_um l nfinger m)" if kind == "c" else "nil"
    comp = dict(n="nmos", p="pmos", r="res", c="subcircuit")[kind]
    cdlproc = "ansCdlSubcktCall" if kind == "c" else "ansCdlCompPrim"
    cdlcomp = f'"{name}"' if kind == "c" else comp
    cdlkeys = "L_UM NFINGER" if kind == "c" else "L W"
    cdlmap = "(nil L_UM l NFINGER m)" if kind == "c" else "(nil L l W w)"
    il += f"""
 cdf~>simInfo='(nil
   spectre (nil termOrder ({order}) namePrefix "" componentName "{name}" otherParameters (model) instParameters ({netkeys}) propMapping {mapping})
   auCdl (nil termOrder ({order}) namePrefix "{prefix}" componentName {cdlcomp} modelName "{name}" netlistProcedure {cdlproc} instParameters ({cdlkeys}) propMapping {cdlmap})
   auLvs (nil termOrder ({order}) namePrefix "{prefix}" componentName {comp} modelName "{name}" netlistProcedure ansLvsCompPrim instParameters ({netkeys}) propMapping {mapping}))
 cdf~>paramLabelSet="{keys}"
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


def symbol(lib, name, kind):
    return "".join(symbol_parts(lib, name, kind))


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
        il += symbol(lib, name, kind)
    return il + " close(views)\n" + circuits(spec, lib) + " )\n"


def circuits(spec, lib, target=None):
    il = ""
    for vt in spec["mos"]:
        il += circuit(
            lib,
            "inv_" + vt,
            [
                ("Mn", model("n", vt), -8, dict(w="1u", l="0.2u")),
                ("Mp", model("p", vt), 8, dict(w="2u", l="0.2u")),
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
                lib, f"test_{name}_{length}", name, dict(w="1u", l=f"{length}u"), target
            )
    from .mom import CASES

    for name in spec["capacitors"]:
        for length, count in CASES:
            il += passive(
                lib,
                f"test_{name}_l{length}_m{count}",
                name,
                dict(l=str(length), m=str(count)),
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
    (path / f"{corner}.sp").write_text(mos_deck)
    text = f'simulator lang=spectre\ninclude "{corner}.sp"\n'
    for dev, d in spec["resistors"].items():
        text += f"""subckt {dev} (a b)
parameters w=1u l=4u
Rpoly (a b) resistor r={d['sheet']*c['r']:g}*l/w
ends {dev}
"""
    for dev, d in spec["capacitors"].items():
        text += f"""subckt {dev} (a b)
parameters l_um=4 nfinger=4
Cmom (a b) capacitor c=(nfinger-1)*(l_um-0.4)*{d['edge_ff_um']}e-15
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
