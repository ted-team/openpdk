"""Build ota5 from mock130 OA primitives in an isolated Cadence design library."""
import sys
import os
import shutil
import tempfile
import subprocess
from pathlib import Path

sys.dont_write_bytecode = True
PDK = Path(__file__).resolve().parents[3]
ROOT = Path(os.environ.get("OPENPDK_SDK", PDK.parent.parent)).resolve()
if not (ROOT / "pdksdk/__main__.py").is_file():
    raise SystemExit("Set OPENPDK_SDK to the matching SDK checkout")
sys.path.insert(0, str(ROOT))
from pdksdk import schematic, netlist, spec, workspace, example  # noqa: E402

DEFINITION = ROOT / "pdks/mock130"
LIB = "mock130_ota"
CELL = "ota5"
DEV = [
    ("M1", "nch", -14, 0, 2, 0, 4, "R0"),
    ("M2", "nch", 14, 0, 2, 8.4, 4, "MY"),
    ("M3", "pch", -14, 18, 4, 0, 9, "R0"),
    ("M4", "pch", 14, 18, 4, 8.4, 9, "MY"),
    ("M5", "nch", 0, -18, 2, 3, 0, "R0"),
]
PORTS = [
    ("inp", "input", -26, 0, -1, 7),
    ("inn", "input", 26, 0, 9.4, 7),
    ("vbias", "input", -26, -18, 9.4, -0.7),
    ("out", "output", 26, 9, 9.4, 5),
    ("vdd", "inputOutput", -26, 26, -1, 14),
    ("vss", "inputOutput", -26, -26, -1, -1.6),
]


def circuit():
    wires = [
        [(-26, 0), (-18, 0)],
        [(26, 0), (18, 0)],
        [(-26, -18), (-4, -18)],
        [(-18, 18), (-21, 18), (-21, 9), (-14, 9)],
        [(-14, 9), (0, 9), (0, 18), (10, 18)],
        [(14, 9), (26, 9)],
        [(0, -14), (0, -9)],
        [(0, -22), (0, -26)],
        [(4, -18), (6, -18), (6, -26)],
    ]
    for x in (-14, 14):
        wires.extend(
            [
                [(x, 4), (x, 9)],
                [(x, 9), (x, 14)],
                [(x, 22), (x, 26)],
                [(x + 4, 18), (x + 6, 18), (x + 6, 26)],
                [(x, -4), (x, -9), (0, -9)],
            ]
        )
    for s in (-1, 1):
        wires.append([(10 * s, 0), (8 * s, 0), (8 * s, -26)])
    for y, xs in [(26, [-26, -14, -8, 14, 20]), (-26, [-26, -8, 0, 6, 8])]:
        wires.extend([[(a, y), (b, y)] for a, b in zip(xs, xs[1:])])
    code = schematic.circuit(
        "mock130",
        CELL,
        [(r, m, y, dict(w=f"{w}u", l="0.4u")) for r, m, x, y, w, *_ in DEV],
        [p[:4] for p in PORTS],
        wires,
        target=LIB,
        x_positions={r: x for r, m, x, *_ in DEV},
    )
    code = code.replace(
        '"inn" "input" nil 1.625:0.0 "R0"', '"inn" "input" nil 1.625:0.0 "R180"'
    )
    return "\n".join(
        line.replace('"R0"', '"MY"') if '"M2"' in line else line
        for line in code.splitlines()
    )


def layout():
    code = ['cv=dbOpenCellViewByType("mock130_ota" "ota5" "layout" "maskLayout" "w")']
    for r, m, _, _, w, x, y, o in DEV:
        code.append(
            f'dbCreateParamInstByMasterName(cv "mock130" "{m}" "layout" "{r}" {x}:{y} "{o}" 1 list(list("w" "float" {w}.0) list("l" "float" 0.4)))'
        )

    def rect(layer, a, b, c, d):
        code.append(
            f'dbCreateRect(cv list("{layer}" "drawing") list({a:g}:{b:g} {c:g}:{d:g}))'
        )

    def bar(x, y, u, v, layer="M1", h=0.2):
        rect(layer, min(x, u) - h, min(y, v) - h, max(x, u) + h, max(y, v) + h)

    def contact(x, y, lo, hi):
        rect("PO", x - 0.2, lo, x + 0.2, hi)
        bar(x, y, x, y, "CT", 0.1)
        bar(x, y, x, y)

    rect("NW", -0.4, 8.65, 8.8, 13.45)
    for s in (-1, 1):
        a, g, d, e, z = [4.2 + s * i for i in (3.7, 3, 2.3, 4.8, 5.2)]
        bar(a, 9.5, a, 14)
        bar(d, 4.5, d, 9.5)
        bar(a, 3, a, 4.5)
        bar(a, 6.15, e, 6.15)
        bar(e, 6.15, e, -1.6)
        contact(g, 7, 6, 7.3)
        bar(g, 7, z, 7)
        contact(g, 8, 7.7, 9)
        bar(g, 8, g, 8, "V1", 0.1)
    bar(1.2, 8, 7.2, 8, "M2")
    bar(1.2, 8, 1.9, 8)
    bar(6.5, 5, 6.5, 5, "V1", 0.1)
    bar(6.5, 5, 9.4, 5, "M2")
    bar(0.5, 3, 7.9, 3)
    bar(4.9, 0.5, 4.9, 3)
    bar(3.5, -1.6, 3.5, 2.15)
    contact(4.2, -0.7, -1, 0)
    bar(4.2, -0.7, 8.1, -0.7)
    bar(8.1, -0.7, 8.1, -0.7, "V1", 0.1)
    bar(8.1, -0.7, 9.4, -0.7, "M2")
    for y in (-1.6, 14):
        bar(-1, y, 9.4, y, "M1", 0.3)
    for name, d, _, _, x, y in PORTS:
        layer = "M2" if name in ("out", "vbias") else "M1"
        code.extend(
            [
                f'net=dbMakeNet(cv "{name}")',
                f'dbCreateTerm(net "{name}" "{d}")',
                f'fig=dbCreateRect(cv list("{layer}" "pin") list({x-.2:g}:{y-.2:g} {x+.2:g}:{y+.2:g}))',
                "dbCreatePin(net fig)",
                f'dbCreateLabel(cv list("{layer}" "label") {x:g}:{y:g} "{name}" "centerCenter" "R0" "roman" 0.16)',
            ]
        )
    return "\n".join(code)


def generate(saved=False):
    if saved:
        init = 'cv=dbOpenCellViewByType("mock130_ota" "ota5" "schematic" "" "r")\n'
        # Reuse only the schematic reader. Fail closed if the SDK template changes.
        _, marker, reader = circuit().partition(init.strip())
        spec.check(marker and "dbSave(" not in reader, "unexpected schematic template")
        init += reader
    else:
        init = (
            'techBindTechFile(ddGetObj("mock130_ota") "mock130")\n'
            + circuit()
            + "\n"
            + layout()
            + "\n dbSave(cv)\n dbClose(cv)"
        )
    return f"""procedure(buildOTA()
 let((cv inst port net fig)
 {init}
 cv=dbOpenCellViewByType("mock130_ota" "ota5" "layout" "" "r")
 unless(length(cv~>instances)==5 && length(cv~>terminals)==6 error("bad layout"))
 port=outfile("pins.txt")
 foreach(term cv~>terminals
   fig=car(car(term~>pins)~>figs)
   fprintf(port "%s %s %L\\n" term~>name fig~>layerName centerBox(fig~>bBox)))
 close(port)
 dbClose(cv)
 printf("OTA_SAVED\\n")
 ))
buildOTA()
exit()
"""


def build(saved=False, work=None):
    data = spec.load(DEFINITION / "requests")
    if work is None:
        work = Path(
            tempfile.mkdtemp(prefix="ota5-", dir=workspace.location(DEFINITION, "runs"))
        )
    else:
        work = work.resolve()
        work.mkdir(parents=True, exist_ok=False)
    print(work, flush=True)
    os.chdir(work)
    shutil.copytree(PDK, work / "mock130", ignore=shutil.ignore_patterns("qa"))
    if not (PDK / "mock130/tech.db").exists():
        example.oa(work / "mock130", data)
    # The SI batch executable has no display resource manager.
    init = Path("mock130/mock130/libInit.il")
    init.write_text("when(isCallable('drLoadDrf)\n" + init.read_text() + ")\n")
    if saved:
        shutil.copytree(Path(__file__).resolve().parent / LIB, work / LIB)
    else:
        Path(LIB).mkdir()
    root = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
    Path("cds.lib").write_text(
        f"DEFINE basic {root}/tools/dfII/etc/cdslib/basic\nINCLUDE ./mock130/cds.lib\nDEFINE {LIB} ./{LIB}\n"
    )
    Path("build.il").write_text(generate(saved))
    netlist.execute(
        ["virtuoso", "-nocdsinit", "-nograph", "-replay", "build.il", "-log", "oa.log"],
        "console.log",
    )
    spec.check(
        r"\o OTA_SAVED" in Path("oa.log").read_text()
        and "*Error*" not in Path("oa.log").read_text(),
        "OA failed",
    )
    print(netlist.read_oa(CELL, data), flush=True)
    Path("si.env").write_text(
        netlist.SI.format(lib=LIB, cell=CELL, view="auLvs", filename="source.cdl")
    )
    netlist.execute(["si", "-batch", "-command", "netlist"], "si.log")
    netlist.execute(
        [
            "strmout",
            "-library",
            LIB,
            "-view",
            "layout",
            "-topCell",
            CELL,
            "-strmFile",
            "raw.gds",
            "-flattenPcells",
            "-flattenVias",
            "-layerMap",
            "mock130/mapfile",
            "-logFile",
            "stream.log",
        ],
        "stream.console",
    )
    return work


if __name__ == "__main__":
    build()
