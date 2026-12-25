"""Empyrean PCM Python PCell for rpoly (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_um, snap

GRID = 0.001
MIN_RES_W = 0.07
RES_W = 0.09
RES_HEAD = 0.099
PO_ENC_CT = 0.015
CT_S = 0.07
CT_PITCH = 0.11
CT_W = 0.04
M1_ENC_CT = 0.015
RES_CT_OFF = 0.064
HALF_BAR = 0.035
HALF_CT = 0.02
PO_LAYER = 'PO'
MARKER_LAYER = 'RES'
CT_LAYER = 'CT'
M1_LAYER = 'M1'


def compute_geometry(w='1u', l='4u'):
    wv = snap(parse_um(w), GRID)
    lv = snap(parse_um(l), GRID)
    if wv < MIN_RES_W - 1e-9 or lv < RES_W - 1e-9:
        raise ValueError(f"rpoly invalid w={w!r} l={l!r}")
    res_pad = round(math.ceil(max(0.0, (RES_W - wv) / 2.0) / GRID - 1e-9) * GRID, 9)
    rects = [
        (PO_LAYER, round(-RES_HEAD, 9), 0.0, round(lv + RES_HEAD, 9), wv),
        (MARKER_LAYER, 0.0, round(-res_pad, 9), lv, round(wv + res_pad, 9)),
    ]
    nct = max(1, int(math.floor((wv - 2.0 * PO_ENC_CT + CT_S + 1e-9) / CT_PITCH)))
    span = round(CT_W + (nct - 1) * CT_PITCH, 9)
    y0 = snap((wv - span) / 2.0, GRID)
    if y0 < PO_ENC_CT - 1e-9:
        y0 = PO_ENC_CT
    y_lo = round(min(0.0, y0 - M1_ENC_CT), 9)
    y_hi = round(max(wv, y0 + span + M1_ENC_CT), 9)
    pins = {}
    for pname, xc in (("A", round(-RES_CT_OFF, 9)), ("B", round(lv + RES_CT_OFF, 9))):
        bar = (M1_LAYER, round(xc - HALF_BAR, 9), y_lo, round(xc + HALF_BAR, 9), y_hi)
        rects.append(bar)
        pins[pname] = [bar]
        for j in range(nct):
            yc = round(y0 + j * CT_PITCH, 9)
            rects.append(
                (CT_LAYER, round(xc - HALF_CT, 9), yc, round(xc + HALF_CT, 9), round(yc + CT_W, 9))
            )
    return rects, pins


class rpoly(object):
    paramTable = [
        ["w", "String", '1u', "Width"],
        ["l", "String", '4u', "Length"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("w"),
            design.getParam("l"),
        )
        emit_to_design(design, rects, pins)
