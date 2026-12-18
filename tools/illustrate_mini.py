"""Developer tool. Run from project root with python3 -m tools.illustrate_mini <verified-run-directory>"""
from pathlib import Path
from html import escape
import sys
import json
from pdksdk.spec import load, check
from pdksdk.query import catalog

COLORS = {}
INK = "#142f49"


def text(x, y, s, size=16, color=INK, align="middle"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{align}">{escape(str(s))}</text>'


def rect(x, y, w, h, fill, stroke=INK, dash=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{stroke}" stroke-width="1.6" {dash}/>'


def dim(x, y, end, label):
    return (
        f'<path d="M{x} {y-8}v16 M{end} {y-8}v16 M{x} {y}H{end} M{x+5} {y-4}l-5 4 5 4 M{end-5} {y-4}l5 4 -5 4" fill="none" stroke="{INK}" stroke-width="1.5"/>'
        + text((x + end) / 2, y - 13, label, 15)
    )


def save(folder, name, body, rule=None):
    tag = escape(json.dumps(rule, separators=(",", ":"))) if rule else ""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="800" height="320" viewBox="0 0 800 320" data-id="{name}" data-rule="{tag}">
<title>{name} · {"DRC" if rule else "PCell"}</title>
<rect width="800" height="320" rx="12" fill="#f4f8fc"/>
<g font-family="DejaVu Sans, sans-serif">{body}</g></svg>"""
    (folder / (name + ".svg")).write_text(svg + "\n")


def drc(folder, name, r):
    op, layer, *rest = r
    limit = r[-1]
    body = text(26, 36, name, 23, INK, "start") + text(
        774, 35, f"{op.upper()}   ≥ {limit:g} µm", 18, INK, "end"
    )
    for x, ok in [(200, True), (600, False)]:
        color = "#047460" if ok else "#b73237"
        value = limit if ok else limit * 0.75
        distance = 92 if ok else 69
        a, b = x - distance / 2, x + distance / 2
        if op == "width":
            body += rect(a, 116, distance, 126, COLORS[layer]) + text(
                x, 186, layer, 16, "white" if layer == "RES" else INK
            )
        elif op == "spacing":
            for left in (a - 86, b):
                body += rect(left, 116, 86, 126, COLORS[layer]) + text(
                    left + 43, 186, layer
                )
        else:
            distance = 30 if ok else 22.5
            a = x - 93
            b = a + distance
            body += (
                rect(a, 116, 186, 126, COLORS[layer])
                + rect(b, 150, 72, 58, COLORS[rest[0]])
                + text(b + 36, 185, rest[0], 16, INK)
                + text(x + 51, 185, layer)
            )
            body += f'<path d="M{b} 108V150" stroke="{INK}" stroke-dasharray="4 3"/>'
        body += dim(a, 99, b, f"{value:g} µm")
        body += text(x, 287, "PASS   ≥ limit" if ok else "FAIL   < limit", 18, color)
    body += '<path d="M400 62V295" stroke="#ccd9e3"/>'
    save(folder, name, body, r)


def device(folder, name, info, run, spec):
    ismos = info["family"] == "MOS"
    cell = "test_mom_l4_m4" if name == "mom" else "test_rpoly_4"
    if ismos:
        cell = "inv_" + (name.split("_")[1] if "_" in name else "svt")
    shapes = []
    for line in (run / (cell + ".txt")).read_text().splitlines():
        num, coords = line.split(maxsplit=1)
        layer = spec["layers"][int(num) - 1]
        x, y, u, v = map(float, coords.replace("(", " ").replace(")", " ").split())
        if ismos:
            shift = 3 if name.startswith("p") else 0
            if (
                layer in ("M1", "NW")
                or not (-0.31 <= y - shift < 2.1)
                or (y == 1.2 and v == 2.8)
                or (layer == "CT" and y == 1.9)
            ):
                continue
            y -= shift
            v -= shift
        shapes.append((layer, x, y, u, v))
    marker = info["marker"]
    check(
        len(shapes) == (4 + bool(marker) if ismos else 7 if name == "mom" else 6), cell
    )
    xmin = min(a[1] for a in shapes)
    ymin = min(a[2] for a in shapes)
    xmax = max(a[3] for a in shapes)
    ymax = max(a[4] for a in shapes)
    scale = min(400 / (xmax - xmin), 205 / (ymax - ymin))
    left = 244 - scale * (xmin + xmax) / 2
    top = 172 + scale * (ymax + ymin) / 2
    body = text(26, 37, name, 23, INK, "start") + text(
        770, 36, "OA    /    " + cell, 16, INK, "end"
    )
    order = ["OD", "PO", "M1", "CT", "M2", "RES", "LVT", "HVT", "MOM"]
    layers = sorted({row[0] for row in shapes}, key=order.index)
    for i, layer in enumerate(layers):
        for k, x, y, u, v in shapes:
            if k != layer:
                continue
            dashed = k == marker
            body += rect(
                left + x * scale,
                top - v * scale,
                (u - x) * scale,
                (v - y) * scale,
                "none" if dashed else COLORS[k],
                COLORS[k] if dashed else INK,
                'stroke-dasharray="6 4"' if dashed else "",
            )
        body += rect(524, 146 + 32 * i, 19, 15, COLORS[layer]) + text(
            557, 160 + 32 * i, layer, 16, INK, "start"
        )
    note = "l = 4 µm    m = 4" if name == "mom" else "w = 1 µm    l = 4 µm"
    if ismos:
        note = f"w = {2 if shift else 1} µm    l = 0.2 µm"
        body += (
            text(left + 0.5 * scale, top - 0.5 * scale - 17, "S")
            + text(left + 1.7 * scale, top - 0.5 * scale - 17, "D")
            + text(left + 1.1 * scale, top + 0.3 * scale + 19, "G")
        )
    elif name == "mom":
        body += text(244, top + 20, "A") + text(244, top - 5.2 * scale - 7, "B")
    else:
        body += dim(left, top - scale - 11, left + 4 * scale, "4 µm")
        body += text(left, top + 23, "A") + text(left + 4 * scale, top + 23, "B")
    body += text(523, 99, note, 18, INK, "start")
    save(folder, name, body)


def main(run):
    base = Path("pdks/mini")
    spec = load(base / "requests")
    check(json.loads((run / "manifest.json").read_text()) == spec, "run inputs differ")
    check(
        json.loads((run / "report.json").read_text())["status"] == "PASS",
        "unverified run",
    )
    from pdksdk import display

    data = display.from_spec(spec, "mini")
    COLORS.update(
        {r["layer"]: r["color"] for r in data["entries"] if r["purpose"] == "drawing"}
    )
    (base / "manual/display.svg").write_text(display.preview(data))
    for name, r in spec["rules"].items():
        drc(base / "manual/drc", name, r)
    for name, _, info in catalog(spec, "pcell"):
        device(base / "manual/pcell", name, info, run, spec)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
