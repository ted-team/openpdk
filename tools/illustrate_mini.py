"""Developer tool. Run from project root with python3 -m tools.illustrate_mini <verified-run-directory> [pdk-dir]"""
from pathlib import Path
from html import escape
import sys
import json
from sdk.spec import load, check
from sdk.query import catalog
from sdk import display, gate, geom

COLORS = {}
INK = "#142f49"
OUTLINE_LAYERS = {"NW", "DNW", "NP", "PP", "RES", "LVT", "HVT", "MOM", "PNP", "NPN"}
LAYER_ORDER = [
    "DNW",
    "NW",
    "NP",
    "PP",
    "OD",
    "PO",
    "M1",
    "CT",
    "V1",
    "M2",
    "V2",
    "M3",
    "V3",
    "M4",
    "RES",
    "LVT",
    "HVT",
    "MOM",
    "PNP",
    "NPN",
]


def text(x, y, s, size=16, color=INK, align="middle"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{align}">{escape(str(s))}</text>'


def rect(x, y, w, h, fill, stroke=INK, dash="", opacity=None):
    op = f' fill-opacity="{opacity}"' if opacity is not None else ""
    return f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{fill}"{op} stroke="{stroke}" stroke-width="1.6" {dash}/>'


def dim(x, y, end, label):
    return (
        f'<path d="M{x:.2f} {y-8:.2f}v16 M{end:.2f} {y-8:.2f}v16 M{x:.2f} {y:.2f}H{end:.2f}'
        f' M{x+5:.2f} {y-4:.2f}l-5 4 5 4 M{end-5:.2f} {y-4:.2f}l5 4 -5 4" fill="none" stroke="{INK}" stroke-width="1.5"/>'
        + text((x + end) / 2, y - 13, label, 15)
    )


def save(folder, name, body, rule=None):
    tag = escape(json.dumps(rule, separators=(",", ":"))) if rule else ""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="800" height="320" viewBox="0 0 800 320" data-id="{name}" data-rule="{tag}">
<title>{name} · {"DRC" if rule else "PCell"}</title>
<rect width="800" height="320" rx="12" fill="#f4f8fc"/>
<g font-family="DejaVu Sans, sans-serif">{body}</g></svg>"""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + ".svg")).write_text(svg + "\n")


def _contrast(layer):
    return "white" if layer in ("RES", "PP", "PO") else INK


def drc(folder, name, r):
    op, layer, *rest = r
    if op == "disjoint":
        other = rest[0]
        body = text(26, 36, name, 23, INK, "start") + text(
            774, 35, f"DISJOINT   {layer} ∩ {other} = ∅", 18, INK, "end"
        )
        for x, ok in [(200, True), (600, False)]:
            color = "#047460" if ok else "#b73237"
            shift = 14 if ok else -24
            body += rect(x - 106, 118, 98, 120, COLORS[layer], INK, opacity="0.55")
            body += text(x - 57, 184, layer, 16, INK)
            body += rect(x - 8 + shift, 118, 98, 120, COLORS[other], INK, opacity="0.55")
            body += text(x + 41 + shift, 184, other, 16, INK)
            body += text(x, 287, "PASS   disjoint" if ok else "FAIL   overlap", 18, color)
        body += '<path d="M400 62V295" stroke="#ccd9e3"/>'
        save(folder, name, body, r)
        return

    limit = r[-1]
    hdr = f"= {limit:g} µm" if op == "exact_width" else f"≥ {limit:g} µm"
    body = text(26, 36, name, 23, INK, "start") + text(
        774, 35, f"{op.upper()}   {hdr}", 18, INK, "end"
    )
    for x, ok in [(200, True), (600, False)]:
        color = "#047460" if ok else "#b73237"
        value = limit if ok else round(limit * 0.75, 6)
        distance = 92 if ok else 69
        a, b = x - distance / 2, x + distance / 2
        if op == "width":
            body += rect(a, 116, distance, 126, COLORS[layer]) + text(
                x, 186, layer, 16, _contrast(layer)
            )
        elif op == "exact_width":
            sz = 92 if ok else 69
            a, b = x - sz / 2, x + sz / 2
            body += rect(a, 178 - sz / 2, sz, sz, COLORS[layer]) + text(
                x, 184, layer, 16, _contrast(layer)
            )
        elif op == "spacing":
            for left in (a - 86, b):
                body += rect(left, 116, 86, 126, COLORS[layer]) + text(
                    left + 43, 186, layer, 16, _contrast(layer)
                )
        elif op == "spacing2":
            other = rest[0]
            body += rect(a - 86, 116, 86, 126, COLORS[layer]) + text(
                a - 43, 186, layer, 16, _contrast(layer)
            )
            body += rect(b, 116, 86, 126, COLORS[other]) + text(
                b + 43, 186, other, 16, _contrast(other)
            )
        elif op == "extension":
            other = rest[0]
            ext = 42 if ok else 24
            a = x - 110
            b = a + ext
            body += rect(b, 134, 150, 90, COLORS[other], INK, opacity="0.85")
            body += rect(a, 154, 195, 50, COLORS[layer], INK, opacity="0.85")
            body += text(b + 108, 185, other, 15, _contrast(other))
            body += text(a + 22, 185, layer, 14, _contrast(layer))
            body += f'<path d="M{b:.2f} 108V154" stroke="{INK}" stroke-dasharray="4 3"/>'
        else:  # enclosure
            other = rest[0]
            distance = 32 if ok else 22
            a = x - 93
            b = a + distance
            body += (
                rect(a, 116, 186, 126, COLORS[layer], INK, opacity="0.7" if layer in OUTLINE_LAYERS else "1")
                + rect(b, 150, 72, 58, COLORS[other])
                + text(b + 36, 185, other, 16, _contrast(other))
                + text(x + 56, 185, layer, 15, INK)
            )
            body += f'<path d="M{b:.2f} 108V150" stroke="{INK}" stroke-dasharray="4 3"/>'
        body += dim(a, 99, b, f"{value:g} µm")
        verdict = (
            ("PASS   = limit" if ok else "FAIL   ≠ limit")
            if op == "exact_width"
            else ("PASS   ≥ limit" if ok else "FAIL   < limit")
        )
        body += text(x, 287, verdict, 18, color)
    body += '<path d="M400 62V295" stroke="#ccd9e3"/>'
    save(folder, name, body, r)


def _read_acceptance_shapes(run, name):
    tsv = run / "acceptance.tsv"
    if not tsv.is_file():
        return None
    target_ref = f"I_{name}_0"
    for line in tsv.read_text().splitlines():
        body = line.split("#", 1)[0]
        header, *shapes = body.split("|")
        parts = header.split()
        if parts[0] == target_ref:
            return [
                (layer, *map(float, coords))
                for layer, *coords in (s.split() for s in shapes)
            ]
    return None


def device(folder, name, info, run, spec):
    ismos = info["family"] == "MOS"
    default_params = next(
        params for _, cname, idx, params in gate.cases(spec) if cname == name and idx == 0
    )
    shapes = _read_acceptance_shapes(run, name)
    if shapes is None:
        shapes = gate.expected_rectangles(spec, name, default_params)
    check(bool(shapes), "missing shapes for " + name)

    xmin = min(a[1] for a in shapes)
    ymin = min(a[2] for a in shapes)
    xmax = max(a[3] for a in shapes)
    ymax = max(a[4] for a in shapes)
    scale = min(400 / max(xmax - xmin, 1e-6), 205 / max(ymax - ymin, 1e-6))
    left = 244 - scale * (xmin + xmax) / 2
    top = 172 + scale * (ymax + ymin) / 2
    body = text(26, 37, name, 23, INK, "start") + text(
        770, 36, "OA PCell  ·  default", 16, INK, "end"
    )
    layers = sorted({row[0] for row in shapes}, key=lambda k: LAYER_ORDER.index(k) if k in LAYER_ORDER else 99)
    ct_thin = info["family"] == "BJT"
    for i, layer in enumerate(layers):
        dashed = layer in OUTLINE_LAYERS
        sw = "0.8" if (ct_thin and layer == "CT") else "1.6"
        for k, x, y, u, v in shapes:
            if k != layer:
                continue
            op = "" if dashed else ' fill-opacity="0.85"'
            dash = 'stroke-dasharray="6 4"' if dashed else ""
            body += (
                f'<rect x="{left + x * scale:.2f}" y="{top - v * scale:.2f}" '
                f'width="{(u - x) * scale:.2f}" height="{(v - y) * scale:.2f}" '
                f'fill="{"none" if dashed else COLORS[k]}"{op} '
                f'stroke="{COLORS[k] if dashed else INK}" stroke-width="{sw}" {dash}/>'
            )
        col = i // 7
        row_i = i % 7
        lx = 520 + col * 115
        ly = 112 + 27 * row_i
        body += rect(lx, ly, 18, 14, "none" if dashed else COLORS[layer], COLORS[layer] if dashed else INK, 'stroke-dasharray="4 2"' if dashed else "") + text(
            lx + 26, ly + 12, layer, 14, INK, "start"
        )
    pins = gate.expected_pins(spec, name, default_params)
    for pname, entries in pins.items():
        x, y, u, v = entries[0]["bbox_um"]
        cx = left + (x + u) / 2 * scale
        cy = top - (y + v) / 2 * scale
        if pname == "B" and info["family"] == "MOS":
            cy = top - v * scale + 16
            cx = left + u * scale - 18
        elif pname == "G":
            cy = top - y * scale + 16
        elif info["family"] == "BJT":
            if pname == "B":
                cx = left + (x + u) / 2 * scale - 28
                cy = top - (y + v) / 2 * scale + 5
            elif pname == "C":
                cx = left + (x + u) / 2 * scale + 28
                cy = top - y * scale + 14
            else:
                cy = cy + 5
            body += (
                f'<rect x="{cx - 10:.2f}" y="{cy - 14:.2f}" width="20" height="18" '
                f'rx="4" fill="#ffffff" fill-opacity="0.94" stroke="{INK}" stroke-width="1.2"/>'
            )
        body += text(cx, cy, pname, 14, INK)
    param_str = "  ".join(f"{k}={v}" for k, v in default_params.items())
    body += text(520, 88, param_str, 15, INK, "start")
    save(folder, name, body)


def main(run, base=Path("pdks/mini")):
    spec = load(base / "requests")
    check(json.loads((run / "manifest.json").read_text()) == spec, "run inputs differ")
    check(
        json.loads((run / "report.json").read_text())["status"] == "PASS",
        "unverified run",
    )
    data = display.from_spec(spec, base.name)
    COLORS.update(
        {r["layer"]: r["color"] for r in data["entries"] if r["purpose"] == "drawing"}
    )
    (base / "manual/display.svg").write_text(display.preview(data))
    for name, r in spec["rules"].items():
        drc(base / "manual/drc", name, r)
    for name, _, info in catalog(spec, "pcell"):
        device(base / "manual/pcell", name, info, run, spec)


if __name__ == "__main__":
    base = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("pdks/mini")
    main(Path(sys.argv[1]), base)
