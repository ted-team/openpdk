"""Render the same geometry used by SKILL as SVG manual assets."""
from pathlib import Path
import sys
from sdk.schematic import defaults, devices, geometry
from sdk.spec import load


def render(name, kind, spec):
    pins, lines = geometry(kind)
    pin_label = "D · G · S · B" if kind in "np" else ("C · B · E" if kind in ("pnp", "npn") else "A · B")
    svg = [
        f"""<svg xmlns="http://www.w3.org/2000/svg" width="700" height="300" viewBox="0 0 700 300" data-id="{name}">
<title>{name} · OA symbol</title>
<rect width="700" height="300" rx="12" fill="#f4f8fc"/>
<g font-family="DejaVu Sans, sans-serif" fill="#142f49">
<text x="365" y="92" font-size="26" font-weight="bold">{name}</text>
<text x="365" y="126" font-size="16">{pin_label}</text>
<path d="M365 149h260" stroke="#bacfdf"/>
<text x="365" y="181" font-size="16">CDF defaults</text>"""
    ]
    defs = "   ".join(f"{k}={v}" for k, v in defaults(kind, spec, name=name))
    svg.append(f'<text x="365" y="211" font-size="15">{defs}</text>')
    for line in lines:
        coords = " ".join(f"{175+25*x},{150-25*y}" for x, y in line)
        svg.append(
            f'<polyline points="{coords}" fill="none" stroke="#153754" stroke-width="4" stroke-linejoin="round"/>'
        )
    for key, (x, y) in pins.items():
        svg.append(f'<circle cx="{175+25*x}" cy="{150-25*y}" r="6" fill="#087c80"/>')
        svg.append(
            f'<text x="{175+31*x}" y="{156-31*y}" text-anchor="middle" font-size="18">{key}</text>'
        )
    return "\n".join(svg + ["</g></svg>\n"])


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("pdks/mini")
    spec = load(root / "requests")
    folder = root / "manual/symbol"
    folder.mkdir(parents=True, exist_ok=True)
    for name, kind in devices(spec):
        (folder / (name + ".svg")).write_text(render(name, kind, spec))
