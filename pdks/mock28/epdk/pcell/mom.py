"""Empyrean PCM Python PCell for mom (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_int, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_int, parse_um, snap

GRID = 0.001
FW = 0.1
PITCH = 0.2
METALS = ['M1', 'M2', 'M3', 'M4']
MARKER_LAYER = 'MOM'
VIAS = {1: ('V1', 0.05, 0.07, 0.12, 0.015, 0.025), 2: ('V2', 0.05, 0.07, 0.12, 0.015, 0.025), 3: ('V3', 0.06, 0.08, 0.14, 0.02, 0.02)}


def compute_geometry(l='4', m='4', botLayer='2', topLayer='2'):
    lv = snap(parse_um(l), GRID)
    mv = parse_int(m)
    bv = parse_int(botLayer)
    tv = parse_int(topLayer)
    if mv < 2 or lv <= FW + 1e-9 or bv < 1 or bv > tv or tv > len(METALS):
        raise ValueError(
            f"MOM invalid dimensions l={l!r} m={m!r} bot={botLayer!r} top={topLayer!r}"
        )
    span = round(PITCH * mv - FW, 9)
    top_y = round(lv + 3.0 * FW, 9)
    bus_b_lo = round(lv + PITCH, 9)
    rects = []
    pins = {"A": [], "B": []}
    for ml in range(bv, tv + 1):
        mname = METALS[ml - 1]
        bus_a = (mname, 0.0, 0.0, span, FW)
        bus_b = (mname, 0.0, bus_b_lo, span, top_y)
        rects.append(bus_a)
        rects.append(bus_b)
        if ml == bv:
            pins["A"].append(bus_a)
            pins["B"].append(bus_b)
        for i in range(mv):
            x = round(PITCH * i, 9)
            y = FW if i % 2 == 0 else PITCH
            rects.append((mname, x, y, round(x + FW, 9), round(y + lv, 9)))
        if ml < tv and ml in VIAS:
            vlayer, vw, vs, vpitch, venc, vy_off = VIAS[ml]
            nv = max(1, int(math.floor((span - 2.0 * venc + vs + 1e-9) / vpitch)))
            vspan = round(vw + (nv - 1) * vpitch, 9)
            vx0 = snap((span - vspan) / 2.0, GRID)
            if vx0 < venc - 1e-9:
                vx0 = venc
            for ybase in (0.0, bus_b_lo):
                vy1 = round(ybase + vy_off, 9)
                vy2 = round(vy1 + vw, 9)
                for j in range(nv):
                    vx1 = round(vx0 + j * vpitch, 9)
                    rects.append((vlayer, vx1, vy1, round(vx1 + vw, 9), vy2))
    rects.append((MARKER_LAYER, 0.0, 0.0, span, top_y))
    return rects, pins


class mom(object):
    paramTable = [
        ["l", "String", '4', "Finger length (um)"],
        ["m", "String", '4', "Finger count"],
        ["botLayer", "String", '2', "Bottom Metal (1-4)"],
        ["topLayer", "String", '2', "Top Metal (1-4)"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("l"),
            design.getParam("m"),
            design.getParam("botLayer"),
            design.getParam("topLayer"),
        )
        emit_to_design(design, rects, pins)
