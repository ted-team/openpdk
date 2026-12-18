"""Cross-library 1:2 mirror. Read geometry and connectivity back from OA."""
from pathlib import Path
from . import netlist, schematic, rules
from .spec import check, supply

CELL = "mirror12"
PORTS = {"vss": ("M1", 0.5, -0.6), "ref": ("M2", 1.1, 3.1), "out": ("M1", 5.7, 0.5)}


def routes():
    # Gate contact on the extension of PO, with a V1 to the common gate bus.
    return {
        "PO": [(x + 1, w, x + 1.2, 3.4) for x, w in [(0, 1), (4, 2)]],
        "CT": [(x + 1, 3, x + 1.2, 3.2) for x in (0, 4)],
        "M1": [
            (0.3, -0.8, 4.7, -0.4),
            (0.3, -0.8, 0.7, 1.35),
            (4.3, -0.8, 4.7, 2.35),
            (1.5, 0.3, 1.9, 3.3),
            (0.9, 2.9, 1.9, 3.3),
            (4.9, 2.9, 5.3, 3.3),
            (5.5, 0.3, 5.9, 0.7),
        ],
        "V1": [(x + 1, 3, x + 1.2, 3.2) for x in (0, 4)],
        "M2": [(0.9, 2.9, 5.3, 3.3)],
    }


def generate(lib):
    target = lib + "_design"
    circuit = schematic.circuit(
        lib,
        CELL,
        [
            ("Mref", "nch", 0, dict(w="1u", l="0.2u")),
            ("Mout", "nch", 0, dict(w="2u", l="0.2u")),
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
"""
    for x, w, name in [(0, 1, "Mref"), (4, 2, "Mout")]:
        code += f' dbCreateParamInstByMasterName(cv "{lib}" "nch" "layout" "{name}" {x}:0 "R0" 1 list(list("w" "float" {w}.0) list("l" "float" 0.2)))\n'
    for layer, rects in routes().items():
        for a, b, c, d in rects:
            code += f' dbCreateRect(cv list("{layer}" "drawing") list({a:g}:{b:g} {c:g}:{d:g}))\n'
    return (
        code
        + f"""
 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("{target}" "{CELL}" "layout" "" "r")
 port=outfile("mirror.txt")
 foreach(s cv~>shapes fprintf(port "route %s %L\\n" s~>layerName s~>bBox))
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
    shapes = {layer: [] for layer in spec["layers"]}
    wires = {layer: [] for layer in routes()}
    devices = {}
    for line in Path("mirror.txt").read_text().splitlines():
        tag, *fields = line.replace("(", " ").replace(")", " ").split()
        if tag == "inst":
            name, source, model, *params = fields
            check(source == lib and name not in devices, "mirror library")
            devices[name] = dict(
                model=model,
                params={k: float(v) for k, v in (p.split("=") for p in params)},
                pins={},
            )
            continue
        layer = fields[-5]
        rect = tuple(map(float, fields[-4:]))
        if tag == "pin":
            pin = fields[0]
            x, y, u, v = rect
            check(layer == dict(G="PO", S="CT", D="CT", B="M1")[pin], "pin layer")
            if pin == "G":
                (ext,) = [
                    p
                    for p in wires["PO"]
                    if p[0] == x and p[2] == u and p[1] < v and p[3] >= v
                ]
                (rect,) = [
                    p
                    for p in wires["CT"]
                    if p[0] >= ext[0]
                    and p[2] <= ext[2]
                    and p[1] >= ext[1]
                    and p[3] <= ext[3]
                ]
                x, y, u, v = rect
            devices[name]["pins"][pin] = ("M1", (x + u) / 2, (y + v) / 2)
        else:
            shapes[layer].append(rect)
            if tag == "route":
                wires[layer].append(rect)
    rules.drc(spec, shapes)
    return {k: wires[k] for k in ("M1", "M2", "V1")}, devices


def sweep(corner, stage, devices, rc="", vdd=1.2):
    prefix = f"mirror_{corner}_{stage}"
    from . import spectre

    deck = "* MOS mirror and optional interconnect\n" + rc + "\n"
    for name, d in devices.items():
        nets = " ".join(d["pins"][pin] for pin in "DGSB")
        deck += (
            f'{name} {nets} {d["model"]} w={d["params"]["w"]}u l={d["params"]["l"]}u\n'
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
    # With finite output conductance, assess matching at equal drain bias.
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


def faults(layout, devices, expected):
    from . import connectivity
    from copy import deepcopy

    wrong = deepcopy(devices)
    wrong["Mout"]["pins"]["B"] = wrong["Mout"]["pins"]["D"]
    detected = []
    for name, metal, instances in [
        ("gate_open", dict(layout, V1=[]), devices),
        ("body_error", layout, wrong),
        ("short", dict(layout, M1=layout["M1"] + [(4.3, 0.3, 5.9, 0.7)]), devices),
    ]:
        try:
            connectivity.compare(
                connectivity.extract(metal, instances, PORTS), expected
            )
        except ValueError as exc:
            check(any(key in str(exc) for key in ("open", "short", "LVS")), str(exc))
            detected.append(name)
        else:
            raise ValueError("mirror missed " + name)
    return detected


def run(spec, lib):
    from . import connectivity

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
            params={k: float(v.rstrip("u")) for k, v in params.items()},
            pins=dict(zip("DGSB", nets)),
        )
        for name, (dev, nets, params) in rows.items()
    }
    layout, devices = read_layout(spec, lib)
    actual = connectivity.extract(layout, devices, PORTS)
    connectivity.compare(actual, expected)
    rc = connectivity.pex(layout, devices, PORTS)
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
        detected=faults(layout, devices, expected),
    )
