"""Technology source -> Cadence ASCII technology, display and Stream files."""
import re
from .spec import check, identifier, number


def resolve(spec):
    t = spec["technology"]
    check(
        set(t) == {"dbu", "grid_um", "display", "routes", "vias"},
        "incomplete technology",
    )
    dbu = t["dbu"]
    grid = number(t["grid_um"])
    check(
        type(dbu) is int and dbu > 0 and grid > 0 and float(grid * dbu).is_integer(),
        "invalid DBU/grid",
    )
    seen = set()
    check(
        set(t["display"]) == set(spec["layers"]),
        "technology mapping must cover all layers",
    )
    for layer, row in t["display"].items():
        g, d, color, pattern = row
        check(
            all(type(i) is int and 0 <= i <= 65535 for i in (g, d))
            and (g, d) not in seen,
            "duplicate or invalid GDS pair",
        )
        seen.add((g, d))
        check(
            re.fullmatch("#[0-9a-fA-F]{6}", color)
            and pattern in ["stripe", "solid", "outline"],
            layer + " display",
        )

    def size(key, kind, *layers):
        if isinstance(key, str):
            rule = spec["rules"].get(key, [])
            check(rule[:-1] == [kind, *layers], f"wrong rule {key}")
            key = rule[-1]
        x = number(key)
        check(x > 0 and abs(x / grid - round(x / grid)) < 1e-8, "off-grid dimension")
        return x

    routes = {}
    for k, d in t["routes"].items():
        check(
            k in spec["layers"] and d["direction"] in ("horizontal", "vertical"),
            f"route {k}",
        )
        routes[k] = dict(
            direction=d["direction"],
            width=size(k + ".W", "width", k),
            spacing=size(d["spacing"], "spacing", k),
        )
    vias = {}
    for name, d in t["vias"].items():
        identifier(name)
        a, c, b = d["bottom"], d["cut"], d["top"]
        check(
            a in routes
            and b in routes
            and list(routes).index(b) == list(routes).index(a) + 1
            and c not in routes
            and c in spec["layers"],
            "invalid via stack",
        )
        w = size(c + ".W", "width", c)
        check(abs(w / (2 * grid) - round(w / (2 * grid))) < 1e-8, "via center off grid")
        via = dict(d, width=w, spacing=size(c + ".S", "spacing", c))
        for side, k in [("lower", a), ("upper", b)]:
            enc = size(k + ".ENC." + c, "enclosure", k, c)
            check(w + 2 * enc >= routes[k]["width"], "via pad too narrow")
            via[side] = enc
        vias[name] = via
    check(routes and vias, "missing routes/vias")
    return routes, vias


def emit(spec, path, tf):
    t = spec["technology"]
    routes, vias = resolve(spec)
    colors, packets, mapping, displays = [], [], [], []
    for k in spec["layers"]:
        g, d, color, pattern = t["display"][k]
        rgb = " ".join(str(x) for x in bytes.fromhex(color[1:]))
        packet = "opdk_" + k
        fill = {"stripe": "opdkStripe", "solid": "solid", "outline": "opdkEmpty"}[
            pattern
        ]
        colors.append(f"(display {packet} {rgb})")
        packets.append(f"(display {packet} {fill} solid {packet} {packet})")
        displays.append(f"({k} drawing {packet} t t t t t)")
        mapping.append(f"{k} drawing {g} {d}")

    # Body access marker stays in OA. Stream only fabricable drawing shapes.
    displays.append("(M1 pin opdk_M1 t t t t t)")

    def section(name, rows):
        return name + "(\n  " + "\n  ".join(rows) + "\n)\n"

    drf = "drDefineDisplay( (display) )\n" + section("drDefineColor", colors)
    drf += "drDefineStipple( (display opdkEmpty ((0 0)(0 0))) (display opdkStripe ((1 0 0 0)(0 1 0 0)(0 0 1 0)(0 0 0 1))) )\n"
    drf += section("drDefinePacket", packets)
    (path / "display.drf").write_text(drf)
    (path / "layermap").write_text("\n".join(mapping) + "\n")
    tf = (
        f"""controls(
 viewTypeUnits( (maskLayout "micron" {t['dbu']}) )
 mfgGridResolution( ({t['grid_um']}) )
)
"""
        + tf
        + section("techDisplays", displays)
        + ")\n"
    )
    funcs = [f'({k} "metal" {2*i+1})' for i, k in enumerate(routes)]
    defs = []
    for name, v in vias.items():
        a, b, c = v["bottom"], v["top"], v["cut"]
        w, s, x, y = v["width"], v["spacing"], v["lower"], v["upper"]
        funcs.append(f'({c} "cut" {2*list(routes).index(a)+2})')
        defs.append(
            f'({name} {a} {b} ("{c}" {w} {w}) (1 1 ({s} {s})) ({x} {x}) ({y} {y}) (0 0) (0 0) (0 0))'
        )
    tf += (
        "layerRules(\n"
        + section("functions", funcs)
        + section(
            "routingDirections",
            [f'("{k}" "{r["direction"]}")' for k, r in routes.items()],
        )
        + ")\n"
    )
    tf += "viaDefs(\n" + section("standardViaDefs", defs) + ")\n"
    spacing = [
        f'(minWidth "{k}" {r["width"]}) (minSpacing "{k}" {r["spacing"]})'
        for k, r in routes.items()
    ]
    tf += 'constraintGroups(\n ("foundry" nil\n' + section("spacings", spacing) + ")\n"
    tf += f""" ("virtuosoDefaultSetup" nil
  interconnect( (validLayers ({" ".join(routes)})) (validVias ({" ".join(vias)})) )
 )
)
"""
    return tf


def placements(spec):
    from .mom import CASES

    names = ["inv_" + k for k in spec["mos"]]
    names += [f"test_{k}_{length}" for k in spec["resistors"] for length in (2, 4)]
    names += [
        f"test_{k}_l{length}_m{count}"
        for k in spec["capacitors"]
        for length, count in CASES
    ]
    return [(cell, i * 20) for i, cell in enumerate(names, 1)]


def top(spec, lib):
    code = (
        f' cv=dbOpenCellViewByType("{lib}" "stream_check" "layout" "maskLayout" "w")\n'
    )
    for cell, x in placements(spec):
        code += (
            f' dbCreateInstByMasterName(cv "{lib}" "{cell}" "layout" nil {x}:0 "R0")\n'
        )
    for i, name in enumerate(spec["technology"]["vias"]):
        code += f' dbCreateVia(cv techFindViaDefByName(tf "{name}") 0:{10*i} "R0")\n'
    return code + " dbSave(cv)\n dbClose(cv)\n"
