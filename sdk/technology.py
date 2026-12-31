"""Technology source -> Cadence ASCII technology, display, Stream map, vias, and guard-ring MPPs."""
import re
from . import display, geom
from .spec import check, identifier, number


def pin_label_layers(spec):
    tech = spec.get("technology", {})
    routes = list(tech.get("routes", ()))
    if not routes:
        return []
    return [k for k in ("PO", *routes) if k in spec["layers"]]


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
        check(isinstance(row, list) and len(row) in (2, 4), layer + " display")
        g, d = row[:2]
        check(
            all(type(i) is int and 0 <= i <= 65535 for i in (g, d))
            and (g, d) not in seen,
            "duplicate or invalid GDS pair",
        )
        seen.add((g, d))
        if len(row) == 4:
            check(
                isinstance(row[2], str)
                and re.fullmatch("#[0-9a-fA-F]{6}", row[2])
                and isinstance(row[3], str)
                and row[3] in display.TILES,
                layer + " display",
            )

    def size(key, kind, *layers):
        if isinstance(key, str):
            rule = spec["rules"].get(key, [])
            allowed = (kind, "exact_width") if kind == "width" else (kind,)
            check(
                bool(rule) and rule[0] in allowed and rule[1:-1] == list(layers),
                f"wrong rule {key}",
            )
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
            check(w + 2 * enc >= routes[k]["width"] - 1e-9, "via pad too narrow")
            via[side] = enc
        vias[name] = via
    check(routes and vias, "missing routes/vias")
    return routes, vias


def contact_via_specs(spec):
    """Structured specs for front-end & substrate/well tap standardViaDefs."""
    m = geom.metrics(spec)
    cw, cs = m["ct_w"], m["ct_s"]
    od_e, po_e, m1_e = m["od_enc_ct"], m["po_enc_ct"], m["m1_enc_ct"]
    specs = {
        "M1_OD": dict(bottom="OD", cut="CT", top="M1", width=cw, spacing=cs, lower=od_e, upper=m1_e),
        "M1_PO": dict(bottom="PO", cut="CT", top="M1", width=cw, spacing=cs, lower=po_e, upper=m1_e),
    }
    if m["has_implants"]:
        # In Cadence OA standardViaDefs, implant1 encloses layer1 (OD) while implant2 encloses layer2 (M1).
        nw_imp2 = geom.snap(max(m["nw_enc_od"], m["nw_enc_od"] + od_e - m1_e), m["grid"])
        specs["M1_NW"] = dict(
            bottom="OD",
            cut="CT",
            top="M1",
            width=cw,
            spacing=cs,
            lower=od_e,
            upper=m1_e,
            implants=[["NP", m["np_enc_od"]], ["NW", nw_imp2]],
        )
        specs["M1_SUB"] = dict(
            bottom="OD",
            cut="CT",
            top="M1",
            width=cw,
            spacing=cs,
            lower=od_e,
            upper=m1_e,
            implants=[["PP", m["pp_enc_od"]]],
        )
    return specs


def contact_vias(spec):
    """Rule-driven front-end & substrate/well tap standardViaDefs (M1_OD, M1_PO, M1_NW, M1_SUB)."""
    rows = []
    for name, v in contact_via_specs(spec).items():
        extra = "".join(f" {layer} ({enc:g} {enc:g})" for layer, enc in v.get("implants", ()))
        rows.append(
            (
                name,
                f'({name} {v["bottom"]} {v["top"]} ("{v["cut"]}" {v["width"]:g} {v["width"]:g})'
                f' (1 1 ({v["spacing"]:g} {v["spacing"]:g}))'
                f' ({v["lower"]:g} {v["lower"]:g}) ({v["upper"]:g} {v["upper"]:g})'
                f' (0 0) (0 0) (0 0){extra})',
            )
        )
    return rows


def emit(spec, path, tf, lib):
    t = spec["technology"]
    routes, vias = resolve(spec)
    drf, bindings = display.render(display.from_spec(spec, lib))
    mapping = []
    pl_layers = set(pin_label_layers(spec))
    for k in spec["layers"]:
        g, d = t["display"][k][:2]
        mapping.append(f"{k} drawing {g} {d}")
        if k in pl_layers:
            mapping.append(f"{k} pin {g} 1")
            mapping.append(f"{k} label {g} 2")
    section = display.section
    (path / "display.drf").write_text(drf)
    (path / "layermap").write_text("\n".join(mapping) + "\n")
    tf = (
        f"""controls(
 viewTypeUnits( (maskLayout "micron" {t['dbu']}) )
 mfgGridResolution( ({t['grid_um']}) )
)
"""
        + tf
        + bindings
        + ")\n"
    )
    funcs = ['(OD "ndiff" 1)', '(PO "poly" 2)', '(CT "cut" 3)']
    for i, k in enumerate(routes):
        funcs.append(f'({k} "metal" {4 + 2 * i})')
    defs = []
    valid_vias = []
    for name, expr in contact_vias(spec):
        defs.append(expr)
        valid_vias.append(name)
    for name, v in vias.items():
        a, b, c = v["bottom"], v["top"], v["cut"]
        w, s, x, y = v["width"], v["spacing"], v["lower"], v["upper"]
        funcs.append(f'({c} "cut" {5 + 2 * list(routes).index(a)})')
        defs.append(
            f'({name} {a} {b} ("{c}" {w:g} {w:g}) (1 1 ({s:g} {s:g})) ({x:g} {x:g}) ({y:g} {y:g}) (0 0) (0 0) (0 0))'
        )
        valid_vias.append(name)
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
        f'(minWidth "{k}" {r["width"]:g}) (minSpacing "{k}" {r["spacing"]:g})'
        for k, r in routes.items()
    ]
    tf += 'constraintGroups(\n ("foundry" nil\n' + section("spacings", spacing) + ")\n"
    tf += f""" ("virtuosoDefaultSetup" nil
  interconnect( (validLayers ({" ".join(routes)})) (validVias ({" ".join(valid_vias)})) )
 )
)
"""
    m = geom.metrics(spec)
    if m["has_implants"]:
        ring_w = m["min_wf"]
        cw, cs, od_e = m["ct_w"], m["ct_s"], m["od_enc_ct"]
        np_e, pp_e, nw_e = m["np_enc_od"], m["pp_enc_od"], m["nw_enc_od"]
        tf += f"""devices(
 multipartPathTemplates(
  (NTAP_RING
   (("M1" "drawing") {ring_w:g} t)
   nil
   ((("OD" "drawing") 0.0 t) (("NP" "drawing") -{np_e:g} t) (("NW" "drawing") -{nw_e:g} t))
   ((("CT" "drawing") {cw:g} {cw:g} t 0.0 "center" {cs:g} {od_e:g} {od_e:g} "distribute"))
  )
  (PTAP_RING
   (("M1" "drawing") {ring_w:g} t)
   nil
   ((("OD" "drawing") 0.0 t) (("PP" "drawing") -{pp_e:g} t))
   ((("CT" "drawing") {cw:g} {cw:g} t 0.0 "center" {cs:g} {od_e:g} {od_e:g} "distribute"))
  )
 )
)
"""
    return tf


def placements(spec):
    from . import bjt
    from .mom import cases_for

    names = ["inv_" + k for k in spec["mos"]]
    names += [f"test_{k}_{length}" for k in spec["resistors"] for length in (2, 4)]
    names += [
        f"test_{k}_l{length}_m{count}" + (f"_b{b}t{t}" if (b, t) != (2, 2) else "")
        for k in spec["capacitors"]
        for length, count, b, t in cases_for(spec)
    ]
    names += [
        f"test_{k}_{we:g}x{le:g}"
        for k in spec.get("bjt", {})
        for we, le in bjt.cases_for(spec, k)
    ]
    return [(cell, i * 25) for i, cell in enumerate(names, 1)]


def top(spec, lib):
    code = (
        f' cv=dbOpenCellViewByType("{lib}" "stream_check" "layout" "maskLayout" "w")\n'
    )
    for cell, x in placements(spec):
        code += (
            f' dbCreateInstByMasterName(cv "{lib}" "{cell}" "layout" nil {x}:0 "R0")\n'
        )
    # Place every standard via well separated from test circuits and from each other.
    m = geom.metrics(spec)
    vnames = [name for name, _ in contact_vias(spec)] + list(spec["technology"]["vias"])
    for i, name in enumerate(vnames):
        code += f' dbCreateVia(cv techFindViaDefByName(tf "{name}") {i * 6}:-8 "R0")\n'
        if name == "M1_OD" and m["has_implants"]:
            h = round(m["ct_w"] / 2.0 + m["od_enc_ct"] + m["np_enc_od"], 9)
            cx, cy = i * 6.0, -8.0
            code += (
                f' dbCreateRect(cv list("NP" "drawing") '
                f'list({round(cx - h, 9):g}:{round(cy - h, 9):g} '
                f'{round(cx + h, 9):g}:{round(cy + h, 9):g}))\n'
            )
    return code + " dbSave(cv)\n dbClose(cv)\n"
