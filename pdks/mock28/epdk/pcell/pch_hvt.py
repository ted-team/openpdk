"""Empyrean PCM Python PCell for pch_hvt (converted from Cadence OA SKILL PCell)."""
import math
try:
    from .common import emit_to_design, parse_int, parse_um, snap
except ImportError:
    from common import emit_to_design, parse_int, parse_um, snap

GRID = 0.001
PO_W = 0.028
MIN_WF = 0.07
SD_END = 0.09
SD_MID = 0.11
PO_EXT_OD = 0.08
OD_ENC_CT = 0.015
CT_S = 0.07
CT_PITCH = 0.11
CT_W = 0.04
M1_ENC_CT = 0.015
CT_END_CENTER = 0.035
HALF_BAR = 0.035
HALF_CT = 0.02
OD_LAYER = 'OD'
PO_LAYER = 'PO'
CT_LAYER = 'CT'
M1_LAYER = 'M1'
ENCLOSURES = [('PP', 0.05, None), ('NW', 0.09, 'B'), ('HVT', 0.05, None)]


def compute_geometry(w='1u', l='0.028u', nf='1'):
    wv = snap(parse_um(w), GRID)
    lv = snap(parse_um(l), GRID)
    nfv = parse_int(nf)
    if nfv < 1 or lv < PO_W - 1e-9:
        raise ValueError(f"MOS invalid l={l!r} nf={nf!r}")
    wf = snap(wv / nfv, GRID)
    if wf < MIN_WF - 1e-9:
        raise ValueError(f"MOS finger width {wf:g} < {MIN_WF:g} um")
    od_len = round(2.0 * SD_END + nfv * lv + (nfv - 1) * SD_MID, 9)
    rects = [(OD_LAYER, 0.0, 0.0, od_len, wf)]
    pins = {"G": [], "S": [], "D": []}

    for i in range(nfv):
        gx = round(SD_END + i * (lv + SD_MID), 9)
        r = (PO_LAYER, gx, round(-PO_EXT_OD, 9), round(gx + lv, 9), round(wf + PO_EXT_OD, 9))
        rects.append(r)
        pins["G"].append(r)

    nct = max(1, int(math.floor((wf - 2.0 * OD_ENC_CT + CT_S + 1e-9) / CT_PITCH)))
    span = round(CT_W + (nct - 1) * CT_PITCH, 9)
    y0 = snap((wf - span) / 2.0, GRID)
    if y0 < OD_ENC_CT - 1e-9:
        y0 = OD_ENC_CT
    y_lo = round(y0 - M1_ENC_CT, 9)
    y_hi = round(y0 + span + M1_ENC_CT, 9)

    for i in range(nfv + 1):
        if i == 0:
            xc = CT_END_CENTER
        elif i == nfv:
            xc = round(od_len - CT_END_CENTER, 9)
        else:
            xc = round(SD_END + i * lv + (i - 1) * SD_MID + SD_MID / 2.0, 9)
        bar = (M1_LAYER, round(xc - HALF_BAR, 9), y_lo, round(xc + HALF_BAR, 9), y_hi)
        rects.append(bar)
        pins["S" if i % 2 == 0 else "D"].append(bar)
        for j in range(nct):
            yc = round(y0 + j * CT_PITCH, 9)
            rects.append(
                (CT_LAYER, round(xc - HALF_CT, 9), yc, round(xc + HALF_CT, 9), round(yc + CT_W, 9))
            )

    for layer, enc, pin_name in ENCLOSURES:
        r = (layer, round(-enc, 9), round(-enc, 9), round(od_len + enc, 9), round(wf + enc, 9))
        rects.append(r)
        if pin_name:
            pins[pin_name] = [r]

    return rects, pins


class pch_hvt(object):
    paramTable = [
        ["w", "String", '1u', "Total Width"],
        ["l", "String", '0.028u', "Length"],
        ["nf", "String", '1', "Fingers"],
    ]

    def pcellEval(self, design):
        rects, pins = compute_geometry(
            design.getParam("w"),
            design.getParam("l"),
            design.getParam("nf"),
        )
        emit_to_design(design, rects, pins)
