"""Original, deterministic Cadence display resources. Python standard library only."""
import argparse
import colorsys
import hashlib
import json
from pathlib import Path
import re
import tempfile


def diagonal(step, phase=0):
    """One-pixel tracks, wrapping seamlessly across the tile boundary."""
    return tuple(
        "".join("1" if (x - step * y - phase) % 8 == 0 else "0" for x in range(8))
        for y in range(8)
    )


# Pixels in one tile, reused by DRF and SVG.
TILES = {
    "hatch": diagonal(-1, 2),
    "backhatch": diagonal(1, 3),
    "grain": ("1000", "0010", "0100", "0001"),
    "checker": ("10", "01"),
    "solid": ("11", "11"),
    "outline": ("00", "00"),
    "horizontal": ("1111", "0000", "0000", "0000"),
    "vertical": ("1000",) * 4,
    "stripe": ("1000", "0100", "0010", "0001"),
    "reverse": ("0001", "0010", "0100", "1000"),
    "dots": ("1000", "0000", "0010", "0000"),
    "cross": ("10001000", "01000100", "00100010", "01000100") * 2,
}
LINES = {"solid": (1, "11"), "bold": (2, "11"), "dash": (1, "11110000")}
# Separate palettes keep the same layer recognizable on either background.
PALETTE = {
    "active": ("#39e778", "#087e3a", "grain"),
    "poly": ("#ff494e", "#c52836", "stripe"),
    "contact": ("#f3f7ff", "#1a2636", "checker"),
    "well": ("#d0b45e", "#806514", "outline"),
    "DNW": ("#e8b838", "#9a6c00", "outline"),
    "implant": ("#ff9c75", "#ab275c", "dots"),
    "NP": ("#5ce6ff", "#006e8c", "outline"),
    "PP": ("#ff80cf", "#a61c72", "outline"),
    "via": ("#ef76ff", "#932da0", "cross"),
    "RES": ("#cb8cf6", "#8038a3", "outline"),
    "LVT": ("#93cc56", "#486800", "outline"),
    "HVT": ("#ff9366", "#aa3f14", "outline"),
    "MOM": ("#56bbaf", "#006765", "outline"),
    "PNP": ("#ff7b9c", "#a31545", "outline"),
    "NPN": ("#68d8ff", "#00638f", "outline"),
    "BJT": ("#f5a65b", "#9e5400", "outline"),
}
METALS = (
    ("#23ceff", "#0066a8"),
    ("#ffcc32", "#935600"),
    ("#ff60b5", "#ab2067"),
    ("#66f7bf", "#08705e"),
    ("#a98bff", "#623cad"),
    ("#ff8740", "#a23d06"),
)
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,62}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def lpp(token):
    require(isinstance(token, str), "expected layer or layer/purpose")
    pair = token.split("/")
    if len(pair) == 1:
        pair.append("drawing")
    require(
        len(pair) == 2 and all(NAME.fullmatch(n) for n in pair),
        f"invalid layer/purpose {token!r}",
    )
    return tuple(pair)


def generated_color(key, light):
    hue = int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big") / 2**32
    rgb = colorsys.hls_to_rgb(hue, 0.36 if light else 0.71, 0.68)
    return "#" + "".join(f"{round(c*255):02x}" for c in rgb)


def style(layer, purpose, theme, routes, via_layers):
    key = layer.upper()
    light = theme == "light"
    match = re.fullmatch(r"(?:M|METAL|MET)_?(\d+)", key)
    if layer in routes or match:
        n = list(routes).index(layer) if layer in routes else max(0, int(match[1]) - 1)
        color = METALS[n][light] if n < len(METALS) else generated_color(key, light)
        # Display hatches identify the stack level, independent of route direction.
        fill = ("hatch", "backhatch")[n % 2]
        role = "metal"
    else:
        if layer in via_layers or re.fullmatch(r"V(?:IA)?_?\d+", key):
            role = "via"
        elif key in ("OD", "ACTIVE", "DIFF", "RX", "AA"):
            role = "active"
        elif key in ("POLY", "PO", "POLY1", "GATE"):
            role = "poly"
        elif key in ("CT", "CO", "CONTACT", "CA", "CONT"):
            role = "contact"
        elif key in ("NW", "PW", "DNW") or "WELL" in key:
            role = "well"
        elif key in ("NIMP", "PIMP", "NP", "PP", "NPLUS", "PPLUS"):
            role = "implant"
        elif key in ("RES", "MOM", "MIM", "PNP", "NPN", "BJT") or key.endswith("VT"):
            role = "marker"
        else:
            role = "other"
        if key in PALETTE and role in ("marker", "implant", "well"):
            color, fill = PALETTE[key][light], PALETTE[key][2]
        elif role in ("other", "marker"):
            color = generated_color(key, light)
            fill = "outline" if role == "marker" else "dots"
        else:
            color = PALETTE[role][light]
            fill = PALETTE[role][2]
    line = "dash" if role in ("marker", "well", "implant") else "solid"
    if purpose == "pin":
        color, fill, line = ("#15172d" if light else "#fffbe3"), "cross", "bold"
    elif purpose in ("label", "text"):
        color, fill, line = ("#131b28" if light else "#ffffff"), "outline", "solid"
    elif purpose != "drawing":
        fill, line = "outline", "dash"
    return dict(role=role, color=color, fill=fill, line=line)


def plan(name, layers, theme="dark", overrides=None, routes=None, via_layers=()):
    require(isinstance(name, str) and NAME.fullmatch(name), "invalid display name")
    require(theme in ("dark", "light"), "unknown theme")
    require(isinstance(layers, list) and layers, "empty layer list")
    if overrides is None:
        overrides = {}
    require(isinstance(overrides, dict), "overrides must map LPP names to styles")
    custom = {lpp(k): v for k, v in overrides.items()}
    require(len(custom) == len(overrides), "duplicate style override")
    seen = set()
    rows = []
    for token in layers:
        layer, purpose = key = lpp(token)
        require(key not in seen, f"duplicate LPP {token}")
        seen.add(key)
        settings = style(layer, purpose, theme, routes or {}, via_layers)
        patch = custom.pop(key, {})
        require(
            isinstance(patch, dict) and patch.keys() <= {"color", "fill", "line"},
            f"invalid override {token}",
        )
        settings.update(patch)
        require(
            all(isinstance(v, str) for v in settings.values())
            and re.fullmatch("#[a-fA-F0-9]{6}", settings["color"])
            and settings["fill"] in TILES
            and settings["line"] in LINES,
            f"invalid display style {token}",
        )
        rows.append(dict(layer=layer, purpose=purpose, **settings))
    require(not custom, f"override for missing LPP {list(custom)}")
    # Length prefixes keep resource names distinct even when inputs contain underscores.
    prefix = f"opdk_{len(name)}_{name}_{theme}"
    for row in rows:
        layer = row["layer"]
        row["packet"] = f'{prefix}_{len(layer)}_{layer}_{row["purpose"]}'
    return dict(name=name, theme=theme, prefix=prefix, entries=rows)


def from_spec(spec, name, theme="dark", overrides=None):
    tech = spec["technology"]
    layers = list(spec["layers"])
    routes = tech.get("routes") or {}
    for layer in ("PO", *routes):
        if layer in spec["layers"]:
            if layer == "PO" and not routes:
                continue
            layers.append(f"{layer}/pin")
            layers.append(f"{layer}/label")
    if not routes and "M1" in layers:
        layers.append("M1/pin")
    styles = {}
    for layer, row in tech.get("display", {}).items():
        if len(row) == 4:
            styles[layer] = dict(color=row[2], fill=row[3])
    require(
        overrides is None or isinstance(overrides, dict), "expected override object"
    )
    seen = set()
    for key, value in (overrides or {}).items():
        layer, purpose = lpp(key)
        target = layer if purpose == "drawing" else key
        require(isinstance(value, dict), "expected a style object")
        require(target not in seen, "duplicate style override")
        seen.add(target)
        styles[target] = {**styles.get(target, {}), **value}
    return plan(
        name,
        layers,
        theme,
        styles,
        tech.get("routes"),
        {v["cut"] for v in tech.get("vias", {}).values()},
    )


def section(name, rows):
    return name + "(\n  " + "\n  ".join(rows) + "\n)\n"


def render(data):
    prefix = data["prefix"]
    colors, packets, bindings = [], [], []
    tiles, lines = {}, {}
    for row in data["entries"]:
        packet, fill, line = row["packet"], row["fill"], row["line"]
        rgb = " ".join(map(str, bytes.fromhex(row["color"][1:])))
        colors.append(f"(display {packet} {rgb})")
        pattern = " ".join("(" + " ".join(bits) + ")" for bits in TILES[fill])
        tiles[fill] = f"(display {prefix}_fill_{fill} ({pattern}))"
        width, bits = LINES[line]
        lines[line] = f'(display {prefix}_line_{line} {width} ({" ".join(bits)}))'
        packets.append(
            f"(display {packet} {prefix}_fill_{fill} {prefix}_line_{line} {packet} {packet})"
        )
        bindings.append(f'({row["layer"]} {row["purpose"]} {packet} t t t t t)')
    drf = (
        "drDefineDisplay( (display) )\n"
        + section("drDefineColor", colors)
        + section("drDefineStipple", tiles.values())
        + section("drDefineLineStyle", lines.values())
        + section("drDefinePacket", packets)
    )
    return drf, section("techDisplays", bindings)


def skill_check(data):
    checks = []
    for r in data["entries"]:
        packet = r["packet"]
        fill = data["prefix"] + "_fill_" + r["fill"]
        line = data["prefix"] + "_line_" + r["line"]
        checks.append(
            f' let((pkt) pkt=drGetPacket("display" "{packet}") unless(pkt && nth(2 pkt)=="{fill}" && nth(3 pkt)=="{line}" && nth(4 pkt)=="{packet}" && nth(5 pkt)=="{packet}" error("Invalid packet {packet}")))\n'
        )
    return "".join(checks)


def preview(data):
    light = data["theme"] == "light"
    bg, fg, muted = (
        ("#f7f9fc", "#15253b", "#415476")
        if light
        else ("#090c12", "#f2f6fc", "#a7bbd4")
    )
    rows = data["entries"]
    width = max(
        840,
        520 + 10 * max(len(r["layer"]) + len(r["purpose"]) for r in rows),
        260 + 16 * len(data["name"]),
    )
    height = 100 + 44 * len(rows)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<title>{data["name"]} display</title><rect width="100%" height="100%" fill="{bg}"/>',
        f'<g font-family="monospace" fill="{fg}" font-size="15"><text x="24" y="36" font-size="23">{data["name"]} / {data["theme"]}</text>',
        f'<text x="{width-24}" text-anchor="end" y="36">{len(rows)} LPP</text>',
    ]
    for x, label in [
        (24, "SWATCH"),
        (150, "LAYER / PURPOSE"),
        (width - 386, "COLOR"),
        (width - 261, "FILL"),
        (width - 111, "LINE"),
    ]:
        out.append(f'<text x="{x}" y="73" font-size="13" fill="{muted}">{label}</text>')
    for i, r in enumerate(rows):
        y = 86 + i * 44
        color = r["color"]
        tile = TILES[r["fill"]]
        pixels = "".join(
            f'<rect x="{2*x}" y="{2*j}" width="2" height="2" fill="{color}"/>'
            for j, bits in enumerate(tile)
            for x, b in enumerate(bits)
            if b == "1"
        )
        line = r["line"]
        dash = 'stroke-dasharray="8 8"' if line == "dash" else ""
        out.append(
            f'<pattern id="p{i}" patternUnits="userSpaceOnUse" width="{len(tile[0])*2}" height="{len(tile)*2}">{pixels}</pattern>'
            f'<rect x="24" y="{y+3}" width="104" height="28" fill="url(#p{i})" stroke="{color}" stroke-width="{LINES[line][0]}" {dash}/>'
        )
        for x, txt in [
            (150, r["layer"] + " / " + r["purpose"]),
            (width - 386, color),
            (width - 261, r["fill"]),
            (width - 111, line),
        ]:
            out.append(f'<text x="{x}" y="{y+23}">{txt}</text>')
    return "\n".join(out + ["</g></svg>", ""])


def write(data, folder):
    drf, bindings = render(data)
    files = {
        "display.drf": drf,
        "techDisplays.tf": bindings,
        "preview.svg": preview(data),
        "display.json": json.dumps(data, indent=2) + "\n",
    }
    folder.mkdir(parents=True, exist_ok=True)
    for key in files:
        target = folder / key
        require(
            not target.is_symlink()
            and (not target.exists() or target.read_text() == files[key]),
            f"refusing to overwrite {target}",
        )
    for key, text in files.items():
        if not (folder / key).exists():
            (folder / key).write_text(text)


def arguments(parser, *, standalone=False):
    if standalone:
        parser.set_defaults(pdk=None)
    else:
        parser.add_argument("pdk", nargs="?", help="SDK PDK name, or use --layers / --layermap")
    group = parser.add_mutually_exclusive_group(required=standalone)
    group.add_argument(
        "--layers", nargs="+", metavar="LAYER[/PURPOSE]", help="ordered layers (default purpose: drawing)"
    )
    group.add_argument("--layermap", type=Path, help="4-column text map: layer, purpose, GDS layer, datatype")
    parser.add_argument("--name", help="display resource namespace")
    parser.add_argument("--theme", choices=["dark", "light"], default="dark")
    parser.add_argument(
        "--overrides", type=Path, help="partial style override JSON keyed by layer/purpose (color, fill, line)"
    )
    parser.add_argument("--out", type=Path, help="output directory (default: fresh folder under ~/.ted/openpdk)")


def command(args, pdks=None):
    require(
        bool(args.pdk) != bool(args.layers or args.layermap),
        "choose exactly one PDK, --layers or --layermap",
    )
    name = args.name or args.pdk or "custom"
    overrides = json.loads(args.overrides.read_text()) if args.overrides else {}
    require(isinstance(overrides, dict), "expected JSON object")
    if args.pdk:
        require(pdks is not None, "use python3 -m sdk display for a registered PDK")
        from .spec import identifier, load
        from .workspace import location

        pdk = pdks / identifier(args.pdk)
        data = from_spec(load(pdk / "requests"), name, args.theme, overrides)
    else:
        layers = args.layers
        if args.layermap:
            layers = []
            for index, line in enumerate(args.layermap.read_text().splitlines(), 1):
                fields = line.partition("#")[0].partition(";")[0].split()
                if fields:
                    require(
                        len(fields) == 4
                        and all(
                            re.fullmatch("[0-9]{1,5}", x) and int(x) <= 65535
                            for x in fields[2:]
                        ),
                        f"bad layermap line {index}",
                    )
                    layers.append("/".join(fields[:2]))
        data = plan(name, layers, args.theme, overrides)
    folder = args.out
    if folder is None:
        parent = (
            location(pdk, "display")
            if args.pdk
            else Path.home() / ".ted/openpdk/display"
        )
        parent.mkdir(parents=True, exist_ok=True)
        folder = Path(tempfile.mkdtemp(prefix=name + "-", dir=parent))
    write(data, folder)
    print(folder.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate an original display from --layers or --layermap"
    )
    arguments(parser, standalone=True)
    try:
        command(parser.parse_args())
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
