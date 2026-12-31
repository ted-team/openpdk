"""Empyrean PCM Python PCell for npn (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_um, snap

POLARITY = 'npn'
GRID = 0.005
MIN_E = 0.5
RING_W = 0.1
B_OUT = 0.21
C_OUT = 0.54
MK_OUT = 0.66
OD_ENC_CT = 0.02
CT_S = 0.09
CT_PITCH = 0.15
CT_W = 0.06
EM_M1_ENC = 0.02
E_ENC = 0.05
B_ENC = 0.05
B_IMP_W = 0.2
C_ENC = 0.05
C_IMP_W = 0.2
NW_OUT = 0.66
NW_RW = 0.34
DNW_OUT = 0.54
OD_LAYER = 'OD'
CT_LAYER = 'CT'
M1_LAYER = 'M1'
E_IMP_LAYER = 'NP'
B_IMP_LAYER = 'PP'
C_IMP_LAYER = 'NP'
NW_LAYER = 'NW'
DNW_LAYER = 'DNW'
MARKER_LAYER = 'NPN'


def _ring_rects(layer, x0, y0, x1, y1, w):
    return [
        (layer, round(x0, 9), round(y0, 9), round(x1, 9), round(y0 + w, 9)),
        (layer, round(x0, 9), round(y1 - w, 9), round(x1, 9), round(y1, 9)),
        (layer, round(x0, 9), round(y0 + w, 9), round(x0 + w, 9), round(y1 - w, 9)),
        (layer, round(x1 - w, 9), round(y0 + w, 9), round(x1, 9), round(y1 - w, 9)),
    ]


def _contact_array(span, size, spacing, enc):
    pitch = size + spacing
    count = max(1, int(math.floor((span - 2.0 * enc + spacing + 1e-9) / pitch)))
    total = size + (count - 1) * pitch
    start = snap((span - total) / 2.0, GRID)
    if start < enc - 1e-9:
        start = snap(enc, GRID)
    return [(round(start + i * pitch, 9), round(start + i * pitch + size, 9)) for i in range(count)]


def _ring_contacts(x0, y0, x1, y1):
    half_ct = CT_W / 2.0
    half_r = RING_W / 2.0
    xs = _contact_array(round(x1 - x0, 9), CT_W, CT_S, OD_ENC_CT)
    y_bot = round(y0 + half_r, 9)
    y_top = round(y1 - half_r, 9)
    out = []
    for cx1, cx2 in xs:
        rx1, rx2 = round(x0 + cx1, 9), round(x0 + cx2, 9)
        out.append((CT_LAYER, rx1, round(y_bot - half_ct, 9), rx2, round(y_bot + half_ct, 9)))
        out.append((CT_LAYER, rx1, round(y_top - half_ct, 9), rx2, round(y_top + half_ct, 9)))
    y_lo = round(y_bot + half_ct + CT_S, 9)
    y_hi = round(y_top - half_ct - CT_S, 9)
    vspan = round(y_hi - y_lo, 9)
    if vspan >= CT_W - 1e-9:
        ys = _contact_array(vspan, CT_W, CT_S, 0.0)
        xl = round(x0 + half_r, 9)
        xr = round(x1 - half_r, 9)
        for cy1, cy2 in ys:
            ry1, ry2 = round(y_lo + cy1, 9), round(y_lo + cy2, 9)
            out.append((CT_LAYER, round(xl - half_ct, 9), ry1, round(xl + half_ct, 9), ry2))
            out.append((CT_LAYER, round(xr - half_ct, 9), ry1, round(xr + half_ct, 9), ry2))
    return out


def compute_geometry(we='2u', le='2u'):
    wev = snap(parse_um(we), GRID)
    lev = snap(parse_um(le), GRID)
    if wev < MIN_E - 1e-9 or lev < MIN_E - 1e-9:
        raise ValueError(f"BJT invalid we={we!r} le={le!r} (min={MIN_E:g} um)")
    rects = [(OD_LAYER, 0.0, 0.0, wev, lev)]
    pins = {"C": [], "B": [], "E": []}

    exs = _contact_array(wev, CT_W, CT_S, OD_ENC_CT)
    eys = _contact_array(lev, CT_W, CT_S, OD_ENC_CT)
    for x1, x2 in exs:
        for y1, y2 in eys:
            rects.append((CT_LAYER, x1, y1, x2, y2))
    em_m1 = (
        M1_LAYER,
        round(exs[0][0] - EM_M1_ENC, 9),
        round(eys[0][0] - EM_M1_ENC, 9),
        round(exs[-1][1] + EM_M1_ENC, 9),
        round(eys[-1][1] + EM_M1_ENC, 9),
    )
    rects.append(em_m1)
    pins["E"].append(em_m1)
    rects.append((E_IMP_LAYER, round(-E_ENC, 9), round(-E_ENC, 9), round(wev + E_ENC, 9), round(lev + E_ENC, 9)))

    for pname, ro, imp_l, imp_e, imp_w in (
        ("B", B_OUT, B_IMP_LAYER, B_ENC, B_IMP_W),
        ("C", C_OUT, C_IMP_LAYER, C_ENC, C_IMP_W),
    ):
        rx0, ry0 = round(-ro, 9), round(-ro, 9)
        rx1, ry1 = round(wev + ro, 9), round(lev + ro, 9)
        rects.extend(_ring_rects(OD_LAYER, rx0, ry0, rx1, ry1, RING_W))
        m1s = _ring_rects(M1_LAYER, rx0, ry0, rx1, ry1, RING_W)
        rects.extend(m1s)
        pins[pname].extend(m1s)
        rects.extend(_ring_contacts(rx0, ry0, rx1, ry1))
        rects.extend(
            _ring_rects(
                imp_l,
                round(rx0 - imp_e, 9),
                round(ry0 - imp_e, 9),
                round(rx1 + imp_e, 9),
                round(ry1 + imp_e, 9),
                imp_w,
            )
        )

    if POLARITY == "pnp":
        rects.append((NW_LAYER, round(-NW_OUT, 9), round(-NW_OUT, 9), round(wev + NW_OUT, 9), round(lev + NW_OUT, 9)))
    else:
        rects.extend(
            _ring_rects(
                NW_LAYER,
                round(-NW_OUT, 9),
                round(-NW_OUT, 9),
                round(wev + NW_OUT, 9),
                round(lev + NW_OUT, 9),
                NW_RW,
            )
        )
        rects.append((DNW_LAYER, round(-DNW_OUT, 9), round(-DNW_OUT, 9), round(wev + DNW_OUT, 9), round(lev + DNW_OUT, 9)))
    rects.append((MARKER_LAYER, round(-MK_OUT, 9), round(-MK_OUT, 9), round(wev + MK_OUT, 9), round(lev + MK_OUT, 9)))
    return rects, pins


class npn(object):
    paramTable = [
        ["we", "String", '2u', "Emitter Width"],
        ["le", "String", '2u', "Emitter Length"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("we"),
            design.getParam("le"),
        )
        emit_to_design(design, rects, pins)
