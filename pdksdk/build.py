"""Generate a self-contained set of OA build inputs and corner decks."""
import json
from . import delivery, display, mom, technology, schematic, gate
from .spec import model
from .pins import pin

# Source and drain land on contact cuts. The parent supplies the well,
# body tap and metal, including the separate B connection on M1/pin.
MOS = (
    ' dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))\n'
    + pin("G", 'dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))')
    + pin("S", 'dbCreateRect(v list(3 "drawing") list(0.4:0.4 0.6:0.6))')
    + pin(
        "D", 'dbCreateRect(v list(3 "drawing") list(list(1.4+l 0.4) list(1.6+l 0.6)))'
    )
    + pin("B", 'dbCreateRect(v list(4 "pin") list(list(0.4 w+0.05) list(0.6 w+0.25)))')
)
RES = (
    """
 dbCreateRect(v list(2 "drawing") list(-0.3:0 list(l+0.3 w)))
 foreach(x list(0.0 l)
    dbCreateRect(v list(3 "drawing") list(list(x-0.1 w/2-0.1) list(x+0.1 w/2+0.1))))
"""
    + pin(
        "A",
        'dbCreateRect(v list(4 "drawing") list(list(-0.2 w/2-0.2) list(0.2 w/2+0.2)))',
    )
    + pin(
        "B",
        'dbCreateRect(v list(4 "drawing") list(list(l-0.2 w/2-0.2) list(l+0.2 w/2+0.2)))',
    )
)
ROUTES = """
 foreach(r '((5 (-0.5 2.5) (2.7 5.5))
             (2 (1.0 1.2) (1.2 2.8))
             (3 (1.0 1.9) (1.2 2.1))
             (4 (-1.0 1.8) (1.3 2.2))
             (4 (1.5 0.3) (1.9 3.7))
             (4 (-1.0 0.3) (0.7 0.7))
             (4 (-1.0 3.3) (0.7 3.7)))
   dbCreateRect(cv list(car(r) "drawing") cdr(r)))
"""


def pcell(cell, marker, res=False):
    geom = RES if res else MOS
    if marker:
        end = "l" if res else "2+l"
        geom += f' dbCreateRect(v list({marker} "drawing") list(0:0 list({end} w)))\n'
    return f"""
 pcDefinePCell(list(ddGetObj("{LIB}") "{cell}" "layout")
   ((w 1.0) (l {4.0 if res else 0.2}))
   let((v)
     v=pcCellView
     {geom}
   ))
"""


LIB = "@LIB@"


def fixture(name, instances, routes="", *, fingers=None, target=LIB):
    code = f' cv=dbOpenCellViewByType("{target}" "{name}" "layout" "maskLayout" "w")\n'
    for cell, y, w, gate_length in instances:
        if fingers is None:
            params = f'list("w" "float" {w}) list("l" "float" {gate_length})'
        else:
            mom.dimensions(gate_length, fingers)
            params = f'list("l" "float" {gate_length}) list("m" "int" {fingers})'
        code += f' dbCreateParamInstByMasterName(cv "{LIB}" "{cell}" "layout" nil list(0 {y}) "R0" 1 list({params}))\n'
    return (
        code
        + routes
        + f"""
 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("{target}" "{name}" "layout" "maskLayout" "r")
 port=outfile("{name}.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s setof(shape i~>master~>shapes shape~>purpose=="drawing")
     fprintf(port "%L %L\\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)
"""
    )


def layouts(spec, target=LIB):
    il = ""
    for vt in spec["mos"]:
        n, p = [model(pol, vt) for pol in "np"]
        il += fixture(
            "inv_" + vt, [(n, 0.0, 1.0, 0.2), (p, 3.0, 2.0, 0.2)], ROUTES, target=target
        )
    for name in spec["resistors"]:
        for length in (2, 4):
            il += fixture(
                f"test_{name}_{length}",
                [(name, 0.0, 1.0, float(length))],
                target=target,
            )
    for name in spec["capacitors"]:
        for length, count in mom.CASES:
            il += fixture(
                f"test_{name}_l{length}_m{count}",
                [(name, 0.0, None, float(length))],
                fingers=count,
                target=target,
            )
    return il


def generate(spec, lib, path, *, kit=False):
    path.mkdir(parents=True, exist_ok=True)
    if not kit:
        (path / "manifest.json").write_text(
            json.dumps(spec, indent=2, ensure_ascii=False) + "\n"
        )
    layers = {name: i for i, name in enumerate(spec["layers"], 1)}
    tf = "layerDefinitions(\n techLayers(\n"
    tf += "".join(f"  ( {k} {i} {k} )\n" for k, i in layers.items())
    tf += (
        ")\n techLayerPurposePriorities(\n"
        + "".join(f"  ( {k} drawing )\n" for k in layers)
        + "  ( M1 pin )\n"
        + ")\n"
    )
    if spec["technology"]:
        tf = technology.emit(spec, path, tf, lib)
    else:
        tf += ")\n"
    (path / "tech.tf").write_text(tf)
    il = f"""procedure(buildPDK()
 let((cv port tf)
 tf=techOpenTechFile("{LIB}" "techfile" "w")
 tcLoadTechFile(tf "tech.tf" "w")
 techSaveTechFile(tf)
"""
    if spec["technology"]:
        il += ' drLoadDrf("display.drf" nil)\n'
        il += display.skill_check(display.from_spec(spec, lib))

    def layout(name, code):
        if kit:
            return delivery.skill(path, "pcell", name, code.replace(LIB, lib))
        return code

    for vt, d in spec["mos"].items():
        n, p = [model(pol, vt) for pol in "np"]
        for cell in (n, p):
            il += layout(cell, pcell(cell, layers.get(d["marker"])))
        if kit:
            continue
        (path / f"inv_{vt}.inc").write_text(
            f"Mn out in 0 0 {n} W=1u L=0.2u\nMp out in vdd vdd {p} W=2u L=0.2u\n"
        )
    for name, d in spec["resistors"].items():
        il += layout(name, pcell(name, layers[d["marker"]], True))
    for name, d in spec["capacitors"].items():
        il += layout(name, mom.pcell(LIB, name, layers["M2"], layers[d["marker"]]))
    if not kit:
        il += layouts(spec)
    if spec["technology"] and not kit:
        il += technology.top(spec, lib)
    if spec["schematic"]:
        il += delivery.views(path, spec, lib) if kit else schematic.generate(spec, lib)
    if spec["schematic"] and not kit:
        schematic.scripts(path, spec, lib)
        from . import mirror

        (path / "mirror.il").write_text(mirror.generate(lib))
        (path / "acceptance.il").write_text(gate.generate(spec, lib))
        (path / "primitives.inc").write_text(
            "* No external CDL macros. Primitive properties are in the OA CDF.\n"
        )
    if not kit:
        (path / "driver.il").write_text('load("build.il")\nexit()\n')
    il += ' t))\nwhen(errset(buildPDK() t) printf("BUILD_OK\\n"))\n'
    if kit:
        il = il.replace('"tech.tf"', '"techfile"')
    (path / ("skill/build.il" if kit else "build.il")).write_text(il.replace(LIB, lib))
    for corner, c in spec["corners"].items():
        deck = "* Synthetic test models only\n"
        for vt, d in spec["mos"].items():
            for pol, sign, kp in [("n", 1, 100), ("p", -1, 50)]:
                vto = sign * (d["vto"] + c["dv"])
                deck += f".model {model(pol,vt)} {pol}mos level=1 vto={vto:g} kp={kp*c['kp']:g}u lambda=0.02\n"
        if spec["schematic"]:
            schematic.models(path, spec, corner, c, deck)
        for name, d in spec["resistors"].items():
            deck += f".model {name} R rsh={d['sheet']*c['r']:g}\n"
        for name, d in spec["capacitors"].items():
            deck += f".subckt {name} a b params: l_um=4 nfinger=4\nCmom a b {{(nfinger-1)*(l_um-0.4)*{d['edge_ff_um']}e-15}}\n.ends {name}\n"
        (path / f"{corner}.model").write_text(deck)
    if kit:
        delivery.finish(path, spec, lib)
