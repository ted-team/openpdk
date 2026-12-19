"""Build ota5 from mock130 primitives with TED primary backend and high-craft Virtuoso OA fallback."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
PDK = Path(__file__).resolve().parents[3]
ROOT = Path(os.environ.get("OPENPDK_SDK", PDK.parent.parent)).resolve()
if not (ROOT / "sdk/__main__.py").is_file():
    raise SystemExit("Set OPENPDK_SDK to the matching SDK checkout")
sys.path.insert(0, str(ROOT))
from sdk import example, geom, netlist, schematic, spec, ted_pdk, workspace  # noqa: E402

DEFINITION = ROOT / "pdks/mock130"
LIB = "mock130_ota"
CELL = "ota5"


def devices(data):
    p = ted_pdk.ota5_ted_params(data)
    dp_w = p["dp_w_um"]
    pm_w = p["pm_w_um"]
    tail_w = p["tail_w_um"]
    return [
        ("M1", "nch", -14, 0, dp_w),
        ("M2", "nch", 14, 0, dp_w),
        ("M3", "pch", -14, 18, pm_w),
        ("M4", "pch", 14, 18, pm_w),
        ("M5", "nch", 0, -18, tail_w),
    ]


def sch_ports():
    return [
        ("inp", "input", -26, 0),
        ("inn", "input", 26, 0),
        ("vbias", "input", -26, -18),
        ("out", "output", 26, 9),
        ("vdd", "inputOutput", -26, 26),
        ("vss", "inputOutput", -26, -26),
    ]


def circuit(data):
    dev = devices(data)
    pts = sch_ports()
    wires = [
        [(-26, 0), (-18, 0)],
        [(26, 0), (18, 0)],
        [(-26, -18), (-4, -18)],
        # Offset diode-connected M3 gate strap (y=11) from mirror gate wire to M4 (y=9)
        # so every junction is a clean <=3-way T-junction (0 Virtuoso schematic ERC warnings).
        [(-18, 18), (-21, 18), (-21, 11), (-14, 11)],
        [(-14, 9), (0, 9), (0, 18), (10, 18)],
        [(14, 9), (26, 9)],
        [(0, -14), (0, -9)],
        [(0, -22), (0, -26)],
        [(4, -18), (6, -18), (6, -26)],
        [(-14, 4), (-14, 9)],
        [(-14, 9), (-14, 11)],
        [(-14, 11), (-14, 14)],
        [(14, 4), (14, 9)],
        [(14, 9), (14, 14)],
    ]
    for x in (-14, 14):
        wires.extend(
            [
                [(x, 22), (x, 26)],
                [(x + 4, 18), (x + 6, 18), (x + 6, 26)],
                [(x, -4), (x, -9), (0, -9)],
            ]
        )
    for s in (-1, 1):
        wires.append([(10 * s, 0), (8 * s, 0), (8 * s, -26)])
    for y, xs in [(26, [-26, -14, -8, 14, 20]), (-26, [-26, -8, 0, 6, 8])]:
        wires.extend([[(a, y), (b, y)] for a, b in zip(xs, xs[1:])])
    p = ted_pdk.ota5_ted_params(data)
    l_str = geom.format_um(p["ota_l_um"])
    code = schematic.circuit(
        "mock130",
        CELL,
        [
            (
                r,
                m,
                y,
                dict(
                    w=geom.format_um(w),
                    wf=geom.format_um(w),
                    l=l_str,
                    nf="1",
                    m="1",
                ),
            )
            for r, m, x, y, w in dev
        ],
        pts,
        wires,
        target=LIB,
        x_positions={r: x for r, m, x, *_ in dev},
    )
    code = code.replace(
        " schCheck(cv)",
        ' erc=schCheck(cv)\n unless(erc == \'(0 0) error("schematic ERC failed: %L" erc))',
    )
    code = code.replace(
        '"inn" "input" nil 1.625:0.0 "R0"', '"inn" "input" nil 1.625:0.0 "R180"'
    )
    return "\n".join(
        line.replace('"R0"', '"MY"') if '"M2"' in line else line
        for line in code.splitlines()
    )


def layout_oa(data):
    """High-craft Virtuoso OA fallback layout:
    - Top: shared-diffusion common-centroid ABBA PMOS current mirror + outer dummies + closed M1 NTAP/NW guardring
    - Mid: 2D common-centroid AB/BA shared-tail-diffusion NMOS diff pair + separate-OD outer dummies + symmetric M2/M3 cross + closed M1 PTAP guardring
    - Bot: shared-diffusion 4-finger NMOS tail source + outer dummies + closed M1 PTAP guardring
    """
    m = geom.metrics(data)
    ota_p = ted_pdk.ota5_ted_params(data)
    g = m["grid"]
    sn = lambda v: geom.snap(v, g)

    L = ota_p["ota_l_um"]
    wf_dp = ota_p["dp_wf_um"]
    n_dp = ota_p["dp_nf"] * ota_p["dp_m"]
    spec.check(n_dp >= 4 and n_dp % 4 == 0, f"unsupported OA diff-pair fingers/row: {n_dp}")
    dp_half = n_dp // 2
    wf_p = ota_p["pm_wf_um"]
    pm_nf = ota_p["pm_nf"]
    spec.check(pm_nf >= 2 and pm_nf % 2 == 0, f"unsupported OA pm_nf: {pm_nf}")
    pm_act_nf = 4 * pm_nf
    wf_tail = ota_p["tail_wf_um"]
    tail_nf = ota_p["tail_nf"]
    spec.check(tail_nf >= 2 and tail_nf % 2 == 0, f"unsupported OA tail_nf: {tail_nf}")

    ct_w, ct_s = m["ct_w"], m["ct_s"]
    ct_h = sn(ct_w / 2.0)
    od_enc_ct = m["od_enc_ct"]
    po_enc_ct = m["po_enc_ct"]
    po_s_ct = m["po_s_ct"]
    po_ext_od = m["po_ext_od"]
    po_s = m["po_s"]
    po_s_od = geom.rule_val(data, "OD.S.PO", 0.1)
    od_s = m["od_s"]
    m1_w, m1_s = m["m1_w"], m["m1_s"]
    m1_enc_ct = m["m1_enc_ct"]
    bar_w = m["bar_w"]
    bar_h = sn(bar_w / 2.0)

    v1_w = geom.rule_val(data, "V1.W", 0.24)
    v1_s = geom.rule_val(data, "V1.S", 0.24)
    m1_enc_v1 = geom.rule_val(data, "M1.ENC.V1", 0.06)
    m2_enc_v1 = geom.rule_val(data, "M2.ENC.V1", 0.06)
    m2_w = geom.rule_val(data, "M2.W", 0.28)
    m2_s = geom.rule_val(data, "M2.S", 0.28)
    v2_w = geom.rule_val(data, "V2.W", 0.24)
    v2_s = geom.rule_val(data, "V2.S", 0.24)
    m2_enc_v2 = geom.rule_val(data, "M2.ENC.V2", 0.06)
    m3_enc_v2 = geom.rule_val(data, "M3.ENC.V2", 0.06)
    m3_w = geom.rule_val(data, "M3.W", 0.28)
    m3_s = geom.rule_val(data, "M3.S", 0.28)

    np_e = m["np_enc_od"]
    pp_e = m["pp_enc_od"]
    nw_e = m["nw_enc_od"]
    imp_clr = sn(np_e + pp_e + g)

    m1_pad_h = sn(max(bar_h, v1_w / 2.0 + m1_enc_v1, ct_h + m1_enc_ct))
    m2_pad_h = sn(max(m2_w / 2.0, v1_w / 2.0 + m2_enc_v1, v2_w / 2.0 + m2_enc_v2))
    m3_pad_h = sn(max(m3_w / 2.0, v2_w / 2.0 + m3_enc_v2))
    po_pad_h = sn(max(m["po_w"] / 2.0, ct_h + po_enc_ct))

    # Double-via half-extents along array axis
    v1_pitch = sn(v1_w + v1_s)
    v1_d_m1 = sn(v1_pitch / 2.0 + v1_w / 2.0 + m1_enc_v1)
    v1_d_m2 = sn(v1_pitch / 2.0 + v1_w / 2.0 + m2_enc_v1)
    v2_pitch = sn(v2_w + v2_s)
    v2_d_m2 = sn(v2_pitch / 2.0 + v2_w / 2.0 + m2_enc_v2)
    v2_d_m3 = sn(v2_pitch / 2.0 + v2_w / 2.0 + m3_enc_v2)

    m2_pitch = sn(2.0 * m2_pad_h + m2_s + 2 * g)
    m3_pitch = sn(2.0 * m3_pad_h + m3_s + 2 * g)
    m3_via_pitch = sn(2.0 * v2_d_m3 + m3_s + 2 * g)
    sd_end = m["sd_end"]
    sd_mid = m["sd_mid"]
    g_pitch = sn(L + sd_mid)

    code = [f'cv=dbOpenCellViewByType("{LIB}" "{CELL}" "layout" "maskLayout" "w")']

    def rect(layer, a, b, c, d):
        a, b, c, d = round(a, 9), round(b, 9), round(c, 9), round(d, 9)
        code.append(
            f'dbCreateRect(cv list("{layer}" "drawing") list({a:g}:{b:g} {c:g}:{d:g}))'
        )

    def hbar(layer, x1, x2, yc, hh):
        rect(layer, min(x1, x2), yc - hh, max(x1, x2), yc + hh)

    def vbar(layer, xc, y1, y2, hw):
        rect(layer, xc - hw, min(y1, y2), xc + hw, max(y1, y2))

    def via12(xc, yc, horiz=True, count=2):
        if count == 1:
            rect("V1", xc - v1_w / 2.0, yc - v1_w / 2.0, xc + v1_w / 2.0, yc + v1_w / 2.0)
            rect("M1", xc - m1_pad_h, yc - m1_pad_h, xc + m1_pad_h, yc + m1_pad_h)
            rect("M2", xc - m2_pad_h, yc - m2_pad_h, xc + m2_pad_h, yc + m2_pad_h)
            return
        off = sn(v1_pitch / 2.0)
        if horiz:
            for dx in (-off, off):
                rect("V1", xc + dx - v1_w / 2.0, yc - v1_w / 2.0, xc + dx + v1_w / 2.0, yc + v1_w / 2.0)
            rect("M1", xc - v1_d_m1, yc - m1_pad_h, xc + v1_d_m1, yc + m1_pad_h)
            rect("M2", xc - v1_d_m2, yc - m2_pad_h, xc + v1_d_m2, yc + m2_pad_h)
        else:
            for dy in (-off, off):
                rect("V1", xc - v1_w / 2.0, yc + dy - v1_w / 2.0, xc + v1_w / 2.0, yc + dy + v1_w / 2.0)
            rect("M1", xc - m1_pad_h, yc - v1_d_m1, xc + m1_pad_h, yc + v1_d_m1)
            rect("M2", xc - m2_pad_h, yc - v1_d_m2, xc + m2_pad_h, yc + v1_d_m2)

    def via23(xc, yc, horiz=True, count=2):
        if count == 1:
            rect("V2", xc - v2_w / 2.0, yc - v2_w / 2.0, xc + v2_w / 2.0, yc + v2_w / 2.0)
            rect("M2", xc - m2_pad_h, yc - m2_pad_h, xc + m2_pad_h, yc + m2_pad_h)
            rect("M3", xc - m3_pad_h, yc - m3_pad_h, xc + m3_pad_h, yc + m3_pad_h)
            return
        off = sn(v2_pitch / 2.0)
        if horiz:
            for dx in (-off, off):
                rect("V2", xc + dx - v2_w / 2.0, yc - v2_w / 2.0, xc + dx + v2_w / 2.0, yc + v2_w / 2.0)
            rect("M2", xc - v2_d_m2, yc - m2_pad_h, xc + v2_d_m2, yc + m2_pad_h)
            rect("M3", xc - v2_d_m3, yc - m3_pad_h, xc + v2_d_m3, yc + m3_pad_h)
        else:
            for dy in (-off, off):
                rect("V2", xc - v2_w / 2.0, yc + dy - v2_w / 2.0, xc + v2_w / 2.0, yc + dy + v2_w / 2.0)
            rect("M2", xc - m2_pad_h, yc - v2_d_m2, xc + m2_pad_h, yc + v2_d_m2)
            rect("M3", xc - m3_pad_h, yc - v2_d_m3, xc + m3_pad_h, yc + v2_d_m3)

    def poly_ct(xc, yc):
        rect("PO", xc - po_pad_h, yc - po_pad_h, xc + po_pad_h, yc + po_pad_h)
        rect("CT", xc - ct_h, yc - ct_h, xc + ct_h, yc + ct_h)
        rect("M1", xc - m1_pad_h, yc - m1_pad_h, xc + m1_pad_h, yc + m1_pad_h)

    def mos_strip(xc, y_od, wf, nf, is_p):
        od_len = sn(2.0 * sd_end + nf * L + (nf - 1) * sd_mid)
        x0 = sn(xc - od_len / 2.0)
        rect("OD", x0, y_od, x0 + od_len, y_od + wf)
        imp = "PP" if is_p else "NP"
        ie = pp_e if is_p else np_e
        if m["has_implants"]:
            rect(imp, x0 - ie, y_od - ie, x0 + od_len + ie, y_od + wf + ie)
        gates = []
        for k in range(nf):
            gx1 = sn(x0 + sd_end + k * g_pitch)
            gx2 = sn(gx1 + L)
            rect("PO", gx1, y_od - po_ext_od, gx2, y_od + wf + po_ext_od)
            gates.append((gx1, gx2, sn((gx1 + gx2) / 2.0)))
        cts = geom.contact_array(wf, ct_w, ct_s, od_enc_ct, g)
        y_m1_lo = sn(y_od + cts[0][0] - m1_enc_ct)
        y_m1_hi = sn(y_od + cts[-1][1] + m1_enc_ct)
        slots = []
        for i in range(nf + 1):
            if i == 0:
                sx = sn(x0 + od_enc_ct + ct_h)
            elif i == nf:
                sx = sn(x0 + od_len - od_enc_ct - ct_h)
            else:
                sx = sn(x0 + sd_end + i * L + (i - 1) * sd_mid + sd_mid / 2.0)
            rect("M1", sx - bar_h, y_m1_lo, sx + bar_h, y_m1_hi)
            for cy1, cy2 in cts:
                rect("CT", sx - ct_h, y_od + cy1, sx + ct_h, y_od + cy2)
            slots.append(sx)
        return dict(
            x0=x0, x1=sn(x0 + od_len), y0=y_od, y1=sn(y_od + wf),
            y_m1_lo=y_m1_lo, y_m1_hi=y_m1_hi, gates=gates, slots=slots,
        )

    # Standard 2-row-CT analog guardring width (snapped to 2*grid so rw/2 is exact on grid)
    rw_gr = sn(max(m["min_wf"], 2.0 * ct_w + ct_s + 2.0 * max(od_enc_ct, m1_enc_ct)))
    if round(rw_gr / g) % 2:
        rw_gr = sn(rw_gr + g)

    def guardring(x_in_l, y_in_b, x_in_r, y_in_t, is_p):
        rw = rw_gr
        x_gl, x_gr = sn(x_in_l - rw), sn(x_in_r + rw)
        y_gb, y_gt = sn(y_in_b - rw), sn(y_in_t + rw)
        # 4 overlapping OD strips forming closed ring
        rect("OD", x_gl, y_gb, x_gr, y_in_b)
        rect("OD", x_gl, y_in_t, x_gr, y_gt)
        rect("OD", x_gl, y_gb, x_in_l, y_gt)
        rect("OD", x_in_r, y_gb, x_gr, y_gt)
        # Closed implant ring (NP for NTAP, PP for PTAP)
        if m["has_implants"]:
            imp = "NP" if is_p else "PP"
            ie = np_e if is_p else pp_e
            rect(imp, x_gl - ie, y_gb - ie, x_gr + ie, y_in_b + ie)
            rect(imp, x_gl - ie, y_in_t - ie, x_gr + ie, y_gt + ie)
            rect(imp, x_gl - ie, y_gb - ie, x_in_l + ie, y_gt + ie)
            rect(imp, x_in_r - ie, y_gb - ie, x_gr + ie, y_gt + ie)
        # Single continuous N-well covering entire PMOS block + NTAP ring
        if is_p:
            rect("NW", x_gl - nw_e, y_gb - nw_e, x_gr + nw_e, y_gt + nw_e)
        # Standard closed M1 ring (NO M2!) matching 2-row OD guardring width
        m1_hw = sn(max(rw / 2.0, bar_h))
        yc_b, yc_t = sn(y_gb + rw / 2.0), sn(y_gt - rw / 2.0)
        xc_l, xc_r = sn(x_gl + rw / 2.0), sn(x_gr - rw / 2.0)
        hbar("M1", x_gl, x_gr, yc_b, m1_hw)
        hbar("M1", x_gl, x_gr, yc_t, m1_hw)
        vbar("M1", xc_l, y_gb, y_gt, m1_hw)
        vbar("M1", xc_r, y_gb, y_gt, m1_hw)
        # Dense 2-row CT arrays along all 4 sides (corner-safe!)
        ct_rows = geom.contact_array(rw, ct_w, ct_s, max(od_enc_ct, m1_enc_ct), g)
        h_cts = geom.contact_array(sn(x_gr - x_gl), ct_w, ct_s, max(od_enc_ct, m1_enc_ct), g)
        for dx1, dx2 in h_cts:
            for ry1, ry2 in ct_rows:
                rect("CT", x_gl + dx1, y_gb + ry1, x_gl + dx2, y_gb + ry2)
                rect("CT", x_gl + dx1, y_in_t + ry1, x_gl + dx2, y_in_t + ry2)
        v_margin = sn(rw + ct_s)
        v_span = sn((y_gt - y_gb) - 2.0 * v_margin)
        if v_span >= ct_w:
            v_cts = geom.contact_array(v_span, ct_w, ct_s, 0.0, g)
            for dy1, dy2 in v_cts:
                for rx1, rx2 in ct_rows:
                    rect("CT", x_gl + rx1, y_gb + v_margin + dy1, x_gl + rx2, y_gb + v_margin + dy2)
                    rect("CT", x_in_r + rx1, y_gb + v_margin + dy1, x_in_r + rx2, y_gb + v_margin + dy2)
        return dict(x_gl=x_gl, x_gr=x_gr, y_gb=y_gb, y_gt=y_gt, xc_l=xc_l, xc_r=xc_r, yc_b=yc_b, yc_t=yc_t, rw=rw)

    # =========================================================================
    # Horizontal frame (all 3 blocks centered on X = 0 for exact symmetry)
    # =========================================================================
    # Top PMOS mirror has (4*pm_nf + 2) shared-diffusion fingers (D|M4a|M3a|M3b|M4b|D)
    pm_len = sn(2.0 * sd_end + (pm_act_nf + 2) * L + (pm_act_nf + 1) * sd_mid)
    # Bottom tail source has (tail_nf + 2) shared-diffusion fingers (D|M5|D)
    tail_len = sn(2.0 * sd_end + (tail_nf + 2) * L + (tail_nf + 1) * sd_mid)
    # Diff pair has n_dp active fingers/row + 2 separate-OD outer dummies
    dp_act_len = sn(2.0 * sd_end + n_dp * L + (n_dp - 1) * sd_mid)
    dum_len = sn(2.0 * sd_end + L)
    x_g_est = sn((dp_half / 2.0) * g_pitch)
    x_g_out_est = sn(x_g_est + m3_via_pitch)
    x_trunk_min = sn(x_g_out_est + m3_via_pitch)
    dp_dum_gap = sn(
        max(
            od_s,
            2.0 * np_e + g,
            2.0 * m1_s,
            (x_trunk_min - dp_act_len / 2.0) + v2_d_m3 + 0.3,
            2.0 * v2_d_m3 + m3_s + 2.0 * m1_s,
        )
    )
    dp_total_half = sn(dp_act_len / 2.0 + dp_dum_gap + dum_len)
    # Side M3 trunks for n1 (left) and OUT (right) run cleanly outside dp active OD and x_g_out
    x_trunk = sn(max(dp_act_len / 2.0 + dp_dum_gap * 0.5, x_trunk_min))
    # Inner horizontal clearance inside all 3 guard rings (matched width for rectangular compactness!)
    gr_pad_x = sn(max(imp_clr + g, od_s + g, m1_s + bar_w))
    x_in_half = sn(max(pm_len / 2.0, tail_len / 2.0, dp_total_half) + gr_pad_x)
    x_outer = sn(x_in_half + rw_gr)
    # Full-height symmetric Left M3 VDD rail & Right M3 VSS rail (generous power-bus width)
    rail_hw = sn(max(2.0 * m3_w, v2_d_m3, v1_d_m1))
    rail_clr = sn(max(2.0 * m3_s, 2.0 * m2_s, 2.0 * m1_s))
    x_vdd = sn(-(x_outer + rail_clr + rail_hw))
    x_vss = sn(+(x_outer + rail_clr + rail_hw))

    # =========================================================================
    # Vertical stack (Bottom -> Middle -> Top, tightly DRC-packed, zero dead space)
    # =========================================================================
    g_ct_off = sn(
        max(
            po_ext_od + po_pad_h + g,
            po_s_od + po_pad_h + g,
            od_enc_ct + po_s_ct + po_pad_h,
            m1_s + m1_pad_h + g,
        )
    )
    gr_pad_y = sn(max(imp_clr + g, po_ext_od + po_s_od + g, m1_s + m1_pad_h))
    # Exact mock130mum DRC-legal gap between PTAP<->PTAP (tail<->dp) and PTAP<->NTAP+NW (dp<->pm)
    blk_gap_nn = sn(max(od_s, m1_s) + g)
    blk_gap_np = sn(max(nw_e + m["nw_s_od"], np_e + pp_e + g, od_s, m1_s))

    # --- BLOCK 3 (Bottom): Tail Current Source M5 (nf=tail_nf, wf=wf_tail) + Outer Dummies ---
    y_t_in_b = 0.0
    y_t_g_dum = sn(y_t_in_b + m1_s + po_pad_h + m1_pad_h)
    y_t_od = sn(y_t_g_dum + g_ct_off)
    t_strip = mos_strip(0.0, y_t_od, wf_tail, tail_nf + 2, is_p=False)
    # M5 gate bar (gates 1..tail_nf) above OD + VBIAS M2 port
    y_t_g = sn(t_strip["y1"] + g_ct_off)
    y_t_tail_m2 = sn(y_t_g + m2_pitch)
    y_t_in_t = sn(y_t_tail_m2 + max(m2_pad_h + m1_s, gr_pad_y))
    gr_tail = guardring(-x_in_half, y_t_in_b, x_in_half, y_t_in_t, is_p=False)

    # Tail source VSS straps (0, odd active source slots, last) straight down to bottom PTAP guardring
    t_vss_slots = [0, *range(1, tail_nf + 2, 2), tail_nf + 2]
    t_tail_slots = list(range(2, tail_nf + 1, 2))
    for idx in t_vss_slots:
        vbar("M1", t_strip["slots"][idx], gr_tail["yc_b"], t_strip["y_m1_hi"], bar_h)
    # Outer dummy gates (0 and tail_nf+1) tied down to bottom PTAP guardring (S==D==G==B==VSS)
    for gk, sa, sb in ((0, 0, 1), (tail_nf + 1, tail_nf + 1, tail_nf + 2)):
        gx1, gx2, gxc = t_strip["gates"][gk]
        rect("PO", gx1, y_t_g_dum, gx2, y_t_od)
        poly_ct(gxc, y_t_g_dum)
        rect("M1", t_strip["slots"][sa] - bar_h, gr_tail["yc_b"], t_strip["slots"][sb] + bar_h, y_t_g_dum + m1_pad_h)
    # M5 gates (1..tail_nf) joined by horizontal PO bar at y_t_g -> center CT -> V1 -> M2 VBIAS
    rect("PO", t_strip["gates"][1][0], y_t_g - po_pad_h, t_strip["gates"][tail_nf][1], y_t_g + po_pad_h)
    for gk in range(1, tail_nf + 1):
        gx1, gx2, _ = t_strip["gates"][gk]
        rect("PO", gx1, t_strip["y1"], gx2, y_t_g)
    # Place VBIAS contact centered at X=0 -> double V1 to M2 (label placed directly on existing M2)
    poly_ct(0.0, y_t_g)
    via12(0.0, y_t_g, horiz=True, count=2)
    # M5 drains (even slots 2..tail_nf -> tail) extended up on M1 -> double V1 -> M2 bus at y_t_tail_m2
    for idx in t_tail_slots:
        sx = t_strip["slots"][idx]
        vbar("M1", sx, t_strip["y_m1_lo"], y_t_tail_m2, bar_h)
        via12(sx, y_t_tail_m2, horiz=True, count=2)
    hbar("M2", t_strip["slots"][t_tail_slots[0]], t_strip["slots"][t_tail_slots[-1]], y_t_tail_m2, m2_pad_h)

    # --- BLOCK 2 (Middle): 2D Common-Centroid Diff Pair (M1, M2) ---
    y_dp_in_b = sn(gr_tail["y_gt"] + blk_gap_nn + rw_gr)
    # Bottom routing lanes below bottom active row: n1 M2 bus + OUT M2 bus
    y_dp_b_bus1 = sn(y_dp_in_b + max(gr_pad_y, m2_pad_h + m1_s))  # OUT bottom bus
    y_dp_b_bus2 = sn(y_dp_b_bus1 + m2_pitch)                      # n1 bottom bus
    y_dp_bot_od = sn(
        max(
            y_dp_b_bus2 + max(m2_pad_h + po_ext_od + m1_s, gr_pad_y, 2.0 * m2_pad_h + m2_s - wf_dp / 2.0 + g),
            y_dp_in_b + g_ct_off + m1_pad_h + m1_s + g,
        )
    )
    dp_bot = mos_strip(0.0, y_dp_bot_od, wf_dp, n_dp, is_p=False)

    # Central symmetric channel between bottom row and top row (ONLY INP & INN + tail!)
    dp_ch_step = sn(max(m2_pitch, (2.0 * po_pad_h + po_s + 2.0 * g) / 3.0))
    y_dp_gb = sn(
        max(
            dp_bot["y1"] + g_ct_off,
            dp_bot["y0"] + wf_dp / 2.0 + 2.0 * m2_pad_h + m2_s + g,
        )
    )
    y_ch_lo = sn(y_dp_gb + dp_ch_step)       # INP horizontal cross track
    y_ch_hi = sn(y_ch_lo + dp_ch_step)       # INN horizontal cross track
    y_dp_gt = sn(y_ch_hi + dp_ch_step)
    y_dp_top_od = sn(
        max(
            y_dp_gt + g_ct_off,
            y_dp_gt + 2.0 * m2_pad_h + m2_s - wf_dp / 2.0 + g,
        )
    )
    dp_top = mos_strip(0.0, y_dp_top_od, wf_dp, n_dp, is_p=False)

    # Top routing lanes above top active row: n1 M2 bus + OUT M2 bus
    y_dp_t_bus1 = sn(
        max(
            dp_top["y1"] + max(po_ext_od + m2_pad_h + m1_s, gr_pad_y),
            dp_top["y0"] + wf_dp / 2.0 + 2.0 * m2_pad_h + m2_s + g,
        )
    )  # n1 top bus
    y_dp_t_bus2 = sn(y_dp_t_bus1 + m2_pitch)  # OUT top bus
    y_dp_in_t = sn(
        max(
            y_dp_t_bus2 + max(m2_pad_h + m1_s, gr_pad_y),
            dp_top["y1"] + g_ct_off + m1_pad_h + m1_s + g,
        )
    )
    gr_dp = guardring(-x_in_half, y_dp_in_b, x_in_half, y_dp_in_t, is_p=False)

    # Separate-OD outer dummy NMOS flanking BOTH diff-pair rows (S==D==G==B==VSS)
    x_dum_c = sn(dp_act_len / 2.0 + dp_dum_gap + dum_len / 2.0)
    for row_y in (y_dp_bot_od, y_dp_top_od):
        for side, sgn in (("L", -1.0), ("R", 1.0)):
            ds = mos_strip(sgn * x_dum_c, row_y, wf_dp, 1, is_p=False)
            gx1, gx2, gxc = ds["gates"][0]
            y_dg = sn(row_y - g_ct_off) if row_y == y_dp_bot_od else sn(row_y + wf_dp + g_ct_off)
            rect("PO", gx1, min(row_y, y_dg), gx2, max(row_y + wf_dp, y_dg))
            poly_ct(gxc, y_dg)
            # Short dummy S, D, and G directly to left/right edge of PTAP guardring on M1
            x_gr_edge = gr_dp["xc_l"] if sgn < 0 else gr_dp["xc_r"]
            hbar("M1", x_gr_edge, ds["slots"][0 if sgn > 0 else 1], sn(row_y + wf_dp / 2.0), bar_h)
            hbar("M1", x_gr_edge, gxc, y_dg, m1_pad_h)

    # Shared tail node: connect outer + center tail slots vertically across channel (0, dp_half, n_dp)
    # and tie ALL even tail slots on BOTH dp_bot and dp_top via horizontal M2 tail bars -> center M3 down to M5!
    dp_tail_slots = list(range(0, n_dp + 1, 2))
    for idx in (0, dp_half, n_dp):
        sx = dp_bot["slots"][idx]
        vbar("M1", sx, dp_bot["y_m1_lo"], dp_top["y_m1_hi"], bar_h)
    y_dp_tail_m2 = sn(y_dp_bot_od + wf_dp / 2.0)
    y_dp_top_tail_m2 = sn(y_dp_top_od + wf_dp / 2.0)
    for idx in dp_tail_slots:
        via12(dp_bot["slots"][idx], y_dp_tail_m2, horiz=True, count=2)
        via12(dp_top["slots"][idx], y_dp_top_tail_m2, horiz=True, count=2)
    hbar("M2", dp_bot["slots"][0], dp_bot["slots"][n_dp], y_dp_tail_m2, m2_pad_h)
    hbar("M2", dp_top["slots"][0], dp_top["slots"][n_dp], y_dp_top_tail_m2, m2_pad_h)
    # Drop center X=0 (slot dp_half) on M3 (double V2) from y_dp_tail_m2 straight down to y_t_tail_m2!
    via23(0.0, y_dp_tail_m2, horiz=True, count=2)
    via23(0.0, y_t_tail_m2, horiz=True, count=2)
    vbar("M3", 0.0, y_t_tail_m2, y_dp_tail_m2, m3_pad_h)

    # 100% Mirror-Symmetric 2D Common-Centroid Gate Routing (INP & INN)
    # Left half gates (0..dp_half-1) center = -x_g; Right half gates (dp_half..n_dp-1) center = +x_g
    x_g = sn((dp_top["gates"][dp_half][2] + dp_top["gates"][n_dp - 1][2]) / 2.0)
    # Top row poly bars & contacts at (-x_g, y_dp_gt) [INP] and (+x_g, y_dp_gt) [INN]
    rect("PO", dp_top["gates"][0][0], y_dp_gt - po_pad_h, dp_top["gates"][dp_half - 1][1], y_dp_gt + po_pad_h)
    rect("PO", dp_top["gates"][dp_half][0], y_dp_gt - po_pad_h, dp_top["gates"][n_dp - 1][1], y_dp_gt + po_pad_h)
    for gk in range(n_dp):
        rect("PO", dp_top["gates"][gk][0], y_dp_gt, dp_top["gates"][gk][1], y_dp_top_od)
    poly_ct(-x_g, y_dp_gt)
    poly_ct(+x_g, y_dp_gt)
    # Bottom row poly bars & contacts at (-x_g, y_dp_gb) [INN] and (+x_g, y_dp_gb) [INP]
    rect("PO", dp_bot["gates"][0][0], y_dp_gb - po_pad_h, dp_bot["gates"][dp_half - 1][1], y_dp_gb + po_pad_h)
    rect("PO", dp_bot["gates"][dp_half][0], y_dp_gb - po_pad_h, dp_bot["gates"][n_dp - 1][1], y_dp_gb + po_pad_h)
    for gk in range(n_dp):
        rect("PO", dp_bot["gates"][gk][0], dp_bot["y1"], dp_bot["gates"][gk][1], y_dp_gb)
    poly_ct(-x_g, y_dp_gb)
    poly_ct(+x_g, y_dp_gb)

    # Exact mirror-symmetric M2 + M3 cross-connection (zero same-layer overlap!):
    # Offset bottom-half M3 drops outward to ±x_g_out so left/right M3 tracks never share X.
    x_g_out = sn(x_g + m3_via_pitch)
    # INP: top-left (-x_g, y_dp_gt) -> M3 down to y_ch_lo -> M2 across to (+x_g_out, y_ch_lo)
    #      -> M3 down to (+x_g_out, y_dp_gb) -> M2 left to (+x_g, y_dp_gb)
    via12(-x_g, y_dp_gt, horiz=True, count=2)
    via23(-x_g, y_dp_gt, horiz=True, count=2)
    vbar("M3", -x_g, y_ch_lo, y_dp_gt, m3_pad_h)
    via23(-x_g, y_ch_lo, horiz=True, count=2)
    hbar("M2", -x_g, +x_g_out, y_ch_lo, m2_pad_h)
    via23(+x_g_out, y_ch_lo, horiz=True, count=2)
    vbar("M3", +x_g_out, y_dp_gb, y_ch_lo, m3_pad_h)
    via23(+x_g_out, y_dp_gb, horiz=True, count=2)
    hbar("M2", +x_g, +x_g_out, y_dp_gb, m2_pad_h)
    via12(+x_g, y_dp_gb, horiz=True, count=2)

    # INN (exact mirror of INP!): top-right (+x_g, y_dp_gt) -> M3 down to y_ch_hi -> M2 across to (-x_g_out, y_ch_hi)
    #      -> M3 down to (-x_g_out, y_dp_gb) -> M2 right to (-x_g, y_dp_gb)
    via12(+x_g, y_dp_gt, horiz=True, count=2)
    via23(+x_g, y_dp_gt, horiz=True, count=2)
    vbar("M3", +x_g, y_ch_hi, y_dp_gt, m3_pad_h)
    via23(+x_g, y_ch_hi, horiz=True, count=2)
    hbar("M2", -x_g_out, +x_g, y_ch_hi, m2_pad_h)
    via23(-x_g_out, y_ch_hi, horiz=True, count=2)
    vbar("M3", -x_g_out, y_dp_gb, y_ch_hi, m3_pad_h)
    via23(-x_g_out, y_dp_gb, horiz=True, count=2)
    hbar("M2", -x_g_out, -x_g, y_dp_gb, m2_pad_h)
    via12(-x_g, y_dp_gb, horiz=True, count=2)

    # Drain extraction of 2D diff pair:
    # Bottom row: left odd slots = OUT -> down to y_dp_b_bus1 -> M2 right to +x_trunk
    #             right odd slots = n1  -> down to y_dp_b_bus2 -> M2 left to -x_trunk
    dp_l_drains = list(range(1, dp_half, 2))
    dp_r_drains = list(range(dp_half + 1, n_dp, 2))
    for idx in dp_l_drains:
        sx = dp_bot["slots"][idx]
        vbar("M1", sx, y_dp_b_bus1, dp_bot["y_m1_hi"], bar_h)
        via12(sx, y_dp_b_bus1, horiz=True, count=2)
    hbar("M2", dp_bot["slots"][dp_l_drains[0]], +x_trunk, y_dp_b_bus1, m2_pad_h)
    via23(+x_trunk, y_dp_b_bus1, horiz=True, count=2)

    for idx in dp_r_drains:
        sx = dp_bot["slots"][idx]
        vbar("M1", sx, y_dp_b_bus2, dp_bot["y_m1_hi"], bar_h)
        via12(sx, y_dp_b_bus2, horiz=True, count=2)
    hbar("M2", -x_trunk, dp_bot["slots"][dp_r_drains[-1]], y_dp_b_bus2, m2_pad_h)
    via23(-x_trunk, y_dp_b_bus2, horiz=True, count=2)

    # Top row: left odd slots = n1  -> up to y_dp_t_bus1 -> M2 left to -x_trunk
    #          right odd slots = OUT -> up to y_dp_t_bus2 -> M2 right to +x_trunk
    for idx in dp_l_drains:
        sx = dp_top["slots"][idx]
        vbar("M1", sx, dp_top["y_m1_lo"], y_dp_t_bus1, bar_h)
        via12(sx, y_dp_t_bus1, horiz=True, count=2)
    hbar("M2", -x_trunk, dp_top["slots"][dp_l_drains[-1]], y_dp_t_bus1, m2_pad_h)
    via23(-x_trunk, y_dp_t_bus1, horiz=True, count=2)

    for idx in dp_r_drains:
        sx = dp_top["slots"][idx]
        vbar("M1", sx, dp_top["y_m1_lo"], y_dp_t_bus2, bar_h)
        via12(sx, y_dp_t_bus2, horiz=True, count=2)
    hbar("M2", dp_top["slots"][dp_r_drains[0]], +x_trunk, y_dp_t_bus2, m2_pad_h)
    via23(+x_trunk, y_dp_t_bus2, horiz=True, count=2)

    # --- BLOCK 1 (Top): PMOS Common-Centroid Mirror (D|M4a|M3a|M3b|M4b|D) ---
    # Dummy gates face UP toward top NTAP guardring; active mirror gates (n1) face DOWN toward diff-pair!
    y_p_in_b = sn(gr_dp["y_gt"] + blk_gap_np + rw_gr)
    y_p_out_bus = sn(y_p_in_b + max(gr_pad_y, m2_pad_h + m1_s))  # OUT M2 bus
    y_p_n1_bus = sn(y_p_out_bus + m2_pitch)                      # n1 M2 bus (diode + mirror gate)
    y_p_g = sn(y_p_n1_bus + max(m2_pad_h + po_pad_h + m1_s, m2_pitch))
    y_p_od = sn(y_p_g + g_ct_off)
    pm = mos_strip(0.0, y_p_od, wf_p, pm_act_nf + 2, is_p=True)
    y_p_g_dum = sn(pm["y1"] + g_ct_off)
    y_p_in_t = sn(y_p_g_dum + max(po_pad_h + m1_s + m1_pad_h, gr_pad_y))
    gr_pm = guardring(-x_in_half, y_p_in_b, x_in_half, y_p_in_t, is_p=True)

    # PMOS sources (0, odd active source slots, last -> VDD) straight up to top NTAP guardring
    pm_vdd_slots = [0, *range(1, pm_act_nf + 2, 2), pm_act_nf + 2]
    pm_n1_slots = list(range(pm_nf + 2, 3 * pm_nf + 1, 2))
    pm_out_slots = list(range(2, pm_nf + 1, 2)) + list(range(3 * pm_nf + 2, pm_act_nf + 1, 2))
    for idx in pm_vdd_slots:
        vbar("M1", pm["slots"][idx], pm["y_m1_lo"], gr_pm["yc_t"], bar_h)
    # Outer PMOS dummy gates (0 and pm_act_nf+1) tied UP to top NTAP guardring (S==D==G==B==VDD)
    for gk, sa, sb in ((0, 0, 1), (pm_act_nf + 1, pm_act_nf + 1, pm_act_nf + 2)):
        gx1, gx2, gxc = pm["gates"][gk]
        rect("PO", gx1, pm["y1"], gx2, y_p_g_dum)
        poly_ct(gxc, y_p_g_dum)
        rect("M1", pm["slots"][sa] - bar_h, y_p_g_dum - m1_pad_h, pm["slots"][sb] + bar_h, gr_pm["yc_t"])
    # Mirror active gates (1..pm_act_nf) tied by horizontal PO bar at y_p_g (BELOW OD) -> M1 strap to n1 bus
    rect("PO", pm["gates"][1][0], y_p_g - po_pad_h, pm["gates"][pm_act_nf][1], y_p_g + po_pad_h)
    for gk in range(1, pm_act_nf + 1):
        rect("PO", pm["gates"][gk][0], y_p_g, pm["gates"][gk][1], y_p_od)
    # Connect center gate contact on M1 straight into the n1 M1 bus joining M3 drains (double-V1 arrays!)
    poly_ct(0.0, y_p_g)
    vbar("M1", 0.0, y_p_n1_bus, y_p_g, m1_pad_h)
    for idx in pm_n1_slots:
        sx = pm["slots"][idx]
        vbar("M1", sx, y_p_n1_bus, pm["y_m1_hi"], bar_h)
        via12(sx, y_p_n1_bus, horiz=True, count=2)
    hbar("M1", pm["slots"][pm_n1_slots[0]], pm["slots"][pm_n1_slots[-1]], y_p_n1_bus, m1_pad_h)
    hbar("M2", min(-x_trunk, pm["slots"][pm_n1_slots[0]]), max(pm["slots"][pm_n1_slots[-1]], 0.0), y_p_n1_bus, m2_pad_h)
    via23(-x_trunk, y_p_n1_bus, horiz=True, count=2)
    for idx in pm_out_slots:
        sx = pm["slots"][idx]
        vbar("M1", sx, y_p_out_bus, pm["y_m1_hi"], bar_h)
        via12(sx, y_p_out_bus, horiz=True, count=2)
    hbar("M2", pm["slots"][pm_out_slots[0]], max(pm["slots"][pm_out_slots[-1]], +x_trunk), y_p_out_bus, m2_pad_h)
    via23(+x_trunk, y_p_out_bus, horiz=True, count=2)

    # Vertical symmetric M3 drain trunks connecting 2D Diff Pair <-> PMOS Current Mirror!
    # Left (-x_trunk): n1 from y_dp_b_bus2 up to y_p_n1_bus
    # Right (+x_trunk): OUT from y_dp_b_bus1 up to y_p_out_bus
    vbar("M3", -x_trunk, y_dp_b_bus2, y_p_n1_bus, m3_pad_h)
    vbar("M3", +x_trunk, y_dp_b_bus1, y_p_out_bus, m3_pad_h)

    # Full-height vertical M3 power rails: Left = VDD, Right = VSS (ZERO M1 bridge between guardrings!)
    y_rail_b, y_rail_t = gr_tail["y_gb"], gr_pm["y_gt"]
    vbar("M3", x_vdd, y_rail_b, y_rail_t, rail_hw)
    vbar("M3", x_vss, y_rail_b, y_rail_t, rail_hw)

    def rail_tap(gr, side, v_align):
        tap_hh = sn(max(v1_d_m1, v2_d_m2, v2_d_m3, rw_gr / 2.0))
        yc = sn(gr["y_gt"] - tap_hh) if v_align == "top" else sn(gr["y_gb"] + tap_hh)
        xc = x_vdd if side == "left" else x_vss
        # Shortest horizontal M1 strap from guardring edge into stacked 2x2 V1 -> M2 -> 2x2 V2 -> M3
        if side == "left":
            hbar("M1", xc - rail_hw, gr["xc_l"], yc, tap_hh)
        else:
            hbar("M1", gr["xc_r"], xc + rail_hw, yc, tap_hh)
        off1 = sn(v1_pitch / 2.0)
        for dx in (-off1, off1):
            for dy in (-off1, off1):
                rect("V1", xc + dx - v1_w / 2.0, yc + dy - v1_w / 2.0, xc + dx + v1_w / 2.0, yc + dy + v1_w / 2.0)
        off2 = sn(v2_pitch / 2.0)
        for dx in (-off2, off2):
            for dy in (-off2, off2):
                rect("V2", xc + dx - v2_w / 2.0, yc + dy - v2_w / 2.0, xc + dx + v2_w / 2.0, yc + dy + v2_w / 2.0)
        m2_hh = sn(max(v1_d_m2, v2_d_m2, rail_hw))
        rect("M2", xc - m2_hh, yc - m2_hh, xc + m2_hh, yc + m2_hh)

    # Shortest local M1->2x2 V1->M2->2x2 V2->M3 taps from each guardring to its M3 power rail
    rail_tap(gr_pm, "left", "top")
    rail_tap(gr_dp, "right", "bottom")
    rail_tap(gr_tail, "right", "bottom")

    # 6 Native OA Terminals & Labels placed directly on existing metal (NO extra square pin blocks!)
    y_rail_mid = sn((y_rail_b + y_rail_t) / 2.0)
    pin_defs = [
        ("inp", "input", "M2", -x_g, y_dp_gt),
        ("inn", "input", "M2", +x_g, y_dp_gt),
        ("out", "output", "M2", +x_trunk, y_p_out_bus),
        ("vbias", "input", "M2", 0.0, y_t_g),
        ("vdd", "inputOutput", "M3", x_vdd, y_rail_mid),
        ("vss", "inputOutput", "M3", x_vss, y_rail_mid),
    ]
    lbl_h = sn(max(0.04, min(0.2, m2_w * 0.6)))
    for name, pdir, layer, px, py in pin_defs:
        pxr, pyr = round(px, 9), round(py, 9)
        code.extend(
            [
                f'net=dbMakeNet(cv "{name}")',
                f'dbCreateTerm(net "{name}" "{pdir}")',
                f'figs=dbGetOverlaps(cv list({round(pxr-0.002,9):g}:{round(pyr-0.002,9):g} {round(pxr+0.002,9):g}:{round(pyr+0.002,9):g}) list("{layer}" "drawing"))',
                f'unless(figs error("missing existing {layer} metal at {pxr:g}:{pyr:g} for {name}"))',
                "fig=car(figs)",
                "dbCreatePin(net fig)",
                f'dbCreateLabel(cv list("{layer}" "label") {pxr:g}:{pyr:g} "{name}" "centerCenter" "R0" "roman" {lbl_h:g})',
            ]
        )
    return "\n".join(code)


def _ted_ota5_script():
    return (
        "import os\n"
        "from pyted import *\n"
        + ted_pdk.OTA5_TED_MODULE_SRC
        + """
@module
def Ota5Ted(INP: Input, INN: Input, VBIAS: Input, OUT: Output):
    _opdk_build_ota5_body(
        INP,
        INN,
        VBIAS,
        OUT,
        l_ota=float(os.environ["OPDK_OTA_L_M"]),
        gate_sp_nm=int(os.environ["OPDK_GATE_SPACING_NM"]),
        sp_pm_dp_nm=int(os.environ["OPDK_SP_PM_DP_NM"]),
        sp_dp_tail_nm=int(os.environ["OPDK_SP_DP_TAIL_NM"]),
        dp_wf_m=float(os.environ["OPDK_DP_WF_M"]),
        dp_nf=int(os.environ["OPDK_DP_NF"]),
        dp_m=int(os.environ["OPDK_DP_M"]),
        pm_wf_m=float(os.environ["OPDK_PM_WF_M"]),
        pm_nf=int(os.environ["OPDK_PM_NF"]),
        tail_wf_m=float(os.environ["OPDK_TAIL_WF_M"]),
        tail_nf=int(os.environ["OPDK_TAIL_NF"]),
        dp_dummy_m=0,
    )

@testbench
def Run():
    dut = Ota5Ted()
    out_gds = os.environ["OPDK_TED_RAW_GDS"]
    dut.to_gds(filepath=out_gds)
    dut.kill()

Run()
"""
    )


def _normalize_ted_gds(raw_gds, out_gds, data):
    """Flatten TED GDS into top cell `ota5`, strip debug layers/pin boxes/sub-labels, and return exact on-metal port map."""
    import klayout.db as db

    g = db.Layout()
    g.read(str(raw_gds))
    top = g.top_cells()[0]
    top.flatten(-1, True)
    top.name = CELL

    gds_to_name = {int(v[0]): k for k, v in data["technology"]["display"].items()}
    cands = {k: [] for k in ("inp", "inn", "out", "vbias")}
    for li in list(g.layer_indices()):
        info = g.get_info(li)
        if info.layer == 1000:
            g.delete_layer(li)
            continue
        if info.datatype in (1, 2):
            lname = gds_to_name.get(info.layer)
            for sh in list(top.shapes(li).each()):
                if sh.is_text():
                    txt = sh.text.string
                    pt = (lname, info.layer, sh.text.x, sh.text.y)
                    if txt == "INP" and lname == "M2":
                        cands["inp"].append(pt)
                    elif txt == "INN" and lname == "M2":
                        cands["inn"].append(pt)
                    elif txt == "OUT" and lname == "M2":
                        cands["out"].append(pt)
                    elif txt == "VBIAS" and lname in ("M1", "M2"):
                        cands["vbias"].append(pt)
                    sh.delete()
                elif info.datatype == 1:
                    sh.delete()

    spec.check(all(cands.values()), f"TED GDS missing signal ports: {[k for k, v in cands.items() if not v]}")

    def _center_on_metal(cand):
        lname, gl, x, y = cand
        _, gd = data["technology"]["display"][lname][:2]
        li = g.layer(int(gl), int(gd))
        pt = db.Point(x, y)
        # Prefer the smallest drawing shape on lname containing pt so the label lands dead-center on metal
        hits = [
            sh.bbox()
            for sh in top.shapes(li).each()
            if not sh.is_text() and sh.bbox().enlarged(2, 2).contains(pt)
        ]
        spec.check(hits, f"TED port {cand} not on drawing metal {lname}")
        b = min(hits, key=lambda bx: bx.area())
        c = b.center()
        return (lname, round(c.x * g.dbu, 6), round(c.y * g.dbu, 6))

    # Pick exact 180-deg point-symmetric gate pads for INP and INN, top PMOS OUT M2 bar, and VBIAS pad
    p_inp = _center_on_metal(min(cands["inp"], key=lambda p: (p[2], -p[3])))
    p_inn = _center_on_metal(max(cands["inn"], key=lambda p: (p[2], -p[3])))
    p_out = _center_on_metal(max(cands["out"], key=lambda p: (p[2], p[3])))
    # Place vbias label cleanly inside the left end of the M5 gate bar (still strictly on metal)
    vb_lname, vb_gl, vb_x, vb_y = cands["vbias"][0]
    _, vb_gd = data["technology"]["display"][vb_lname][:2]
    vb_li = g.layer(int(vb_gl), int(vb_gd))
    vb_pt = db.Point(vb_x, vb_y)
    vb_hits = [
        sh.bbox()
        for sh in top.shapes(vb_li).each()
        if not sh.is_text() and sh.bbox().enlarged(2, 2).contains(vb_pt)
    ]
    spec.check(vb_hits, f"TED port vbias not on drawing metal {vb_lname}")
    vb_box = min(vb_hits, key=lambda bx: bx.area())
    vb_lx = min(vb_box.center().x, vb_box.left + max(1, vb_box.height() // 2))
    p_vb = (vb_lname, round(vb_lx * g.dbu, 6), round(vb_box.center().y * g.dbu, 6))

    # Place VDD on the Left full-height M3 rail and VSS on the Right full-height M3 rail
    m3_gl, m3_gd = data["technology"]["display"]["M3"][:2]
    m3_reg = db.Region(top.shapes(g.layer(int(m3_gl), int(m3_gd)))).merged()
    cell_h = top.bbox().height()
    tall_m3 = sorted(
        [p.bbox() for p in m3_reg.each() if p.bbox().height() >= cell_h * 0.8],
        key=lambda bx: bx.left,
    )
    spec.check(len(tall_m3) == 2, f"expected 2 full-height M3 power rails, found {len(tall_m3)}")
    vdd_box, vss_box = tall_m3[0], tall_m3[1]
    p_vdd = ("M3", round(vdd_box.center().x * g.dbu, 6), round(vdd_box.center().y * g.dbu, 6))
    p_vss = ("M3", round(vss_box.center().x * g.dbu, 6), round(vss_box.center().y * g.dbu, 6))

    ports = {
        "inp": p_inp,
        "inn": p_inn,
        "out": p_out,
        "vbias": p_vb,
        "vdd": p_vdd,
        "vss": p_vss,
    }
    g.write(str(out_gds))
    return ports


def _run_ted_layout(work, data):
    ted_work = work / "ted_layout"
    ted_work.mkdir(parents=True, exist_ok=True)
    ted_src = work / "mock130/ted"
    oa_src = work / "mock130/oa"
    env, _ = ted_pdk.mount_ted_env(ted_src, "mock130", ted_work, oa_dir=oa_src)
    ota_p = ted_pdk.ota5_ted_params(data)
    raw_gds = ted_work / "raw_ted.gds"
    env["OPDK_GATE_SPACING_NM"] = str(ota_p["gate_sp_nm"])
    env["OPDK_SP_PM_DP_NM"] = str(ota_p["sp_pm_dp_nm"])
    env["OPDK_SP_DP_TAIL_NM"] = str(ota_p["sp_dp_tail_nm"])
    env["OPDK_OTA_L_M"] = str(ota_p["ota_l_um"] * 1e-6)
    env["OPDK_DP_WF_M"] = str(ota_p["dp_wf_um"] * 1e-6)
    env["OPDK_DP_NF"] = str(ota_p["dp_nf"])
    env["OPDK_DP_M"] = str(ota_p["dp_m"])
    env["OPDK_PM_WF_M"] = str(ota_p["pm_wf_um"] * 1e-6)
    env["OPDK_PM_NF"] = str(ota_p["pm_nf"])
    env["OPDK_TAIL_WF_M"] = str(ota_p["tail_wf_um"] * 1e-6)
    env["OPDK_TAIL_NF"] = str(ota_p["tail_nf"])
    env["OPDK_TED_RAW_GDS"] = str(raw_gds)
    script = ted_work / "gen_ota5.py"
    script.write_text(_ted_ota5_script(), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-B", str(script)],
        cwd=ted_work,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0 or not raw_gds.is_file():
        raise ValueError(
            f"TED ota5 layout failed (rc={proc.returncode}):\n{(proc.stdout + proc.stderr)[-2000:]}"
        )
    import_gds = work / "ted_import.gds"
    ports = _normalize_ted_gds(raw_gds, import_gds, data)
    return import_gds, ports


def _attach_oa_pins_skill(ports, data):
    dirs = {
        "inp": "input",
        "inn": "input",
        "vbias": "input",
        "out": "output",
        "vdd": "inputOutput",
        "vss": "inputOutput",
    }
    m2_w = geom.rule_val(data, "M2.W", 0.28)
    lbl_h = geom.snap(max(0.04, min(0.2, m2_w * 0.6)), geom.metrics(data)["grid"])
    lines = [
        f'cv=dbOpenCellViewByType("{LIB}" "{CELL}" "layout" "maskLayout" "a")',
        'unless(cv error("missing imported layout"))',
        # Remove any stray imported texts/pins before attaching canonical OA labels directly on existing metal
        "foreach(sh cv~>shapes when(sh~>objType==\"label\" || sh~>purpose==\"pin\" dbDeleteObject(sh)))",
    ]
    for pname, (layer, px, py) in ports.items():
        pdir = dirs[pname]
        pxr, pyr = round(px, 6), round(py, 6)
        lines.extend(
            [
                f'net=dbMakeNet(cv "{pname}")',
                f'dbCreateTerm(net "{pname}" "{pdir}")',
                f'figs=dbGetOverlaps(cv list({round(pxr-0.002,6):g}:{round(pyr-0.002,6):g} {round(pxr+0.002,6):g}:{round(pyr+0.002,6):g}) list("{layer}" "drawing"))',
                f'unless(figs error("missing existing {layer} metal at {pxr:g}:{pyr:g} for {pname}"))',
                "fig=car(figs)",
                "dbCreatePin(net fig)",
                f'dbCreateLabel(cv list("{layer}" "label") {pxr:g}:{pyr:g} "{pname}" "centerCenter" "R0" "roman" {lbl_h:g})',
            ]
        )
    lines.extend(["dbSave(cv)", "dbClose(cv)"])
    return "\n".join(lines)


def generate(data, saved=False, *, ted_ports=None):
    if saved:
        init = f'cv=dbOpenCellViewByType("{LIB}" "{CELL}" "schematic" "" "r")\n'
        _, marker, reader = circuit(data).partition(init.strip())
        spec.check(marker and "dbSave(" not in reader, "unexpected schematic template")
        init += reader
    elif ted_ports is not None:
        init = (
            f'techBindTechFile(ddGetObj("{LIB}") "mock130")\n'
            + circuit(data)
            + "\n"
            + _attach_oa_pins_skill(ted_ports, data)
        )
    else:
        init = (
            f'techBindTechFile(ddGetObj("{LIB}") "mock130")\n'
            + circuit(data)
            + "\n"
            + layout_oa(data)
            + "\n dbSave(cv)\n dbClose(cv)"
        )
    return f"""procedure(buildOTA()
 let((cv inst port net fig figs erc)
 {init}
 cv=dbOpenCellViewByType("{LIB}" "{CELL}" "layout" "" "r")
 unless(length(cv~>terminals)==6 && (length(cv~>shapes)>0 || length(cv~>instances)>0) error("bad layout"))
 port=outfile("pins.txt")
 foreach(term cv~>terminals
   fig=car(car(term~>pins)~>figs)
   fprintf(port "%s %s %L\\n" term~>name fig~>layerName centerBox(fig~>bBox)))
 close(port)
 dbClose(cv)
 printf("OTA_SAVED\\n")
 ))
buildOTA()
exit()
"""


def resolve_backend(backend="auto"):
    if backend == "auto":
        return "ted" if ((PDK / "ted").is_dir() and ted_pdk.find_ted_runtime()) else "oa"
    if backend == "ted":
        spec.check((PDK / "ted").is_dir(), f"TED backend requested but missing {PDK / 'ted'}")
        spec.check(ted_pdk.find_ted_runtime(), "TED backend requested but no local TED runtime found")
        return "ted"
    if backend == "oa":
        return "oa"
    raise ValueError(f"unknown backend: {backend}")


def build(saved=False, work=None, backend="auto"):
    data = spec.load(DEFINITION / "requests")
    chosen = "saved" if saved else resolve_backend(backend)
    if work is None:
        work = Path(
            tempfile.mkdtemp(prefix="ota5-", dir=workspace.location(DEFINITION, "runs"))
        )
    else:
        work = work.resolve()
        work.mkdir(parents=True, exist_ok=False)
    print(work, f"backend={chosen}", flush=True)
    os.chdir(work)
    shutil.copytree(PDK, work / "mock130", ignore=shutil.ignore_patterns("qa", "manual"))
    if not (work / "mock130/oa/mock130/tech.db").is_file():
        example.oa(work / "mock130", data)
    if saved:
        shutil.copytree(Path(__file__).resolve().parent / LIB, work / LIB)
    else:
        Path(LIB).mkdir()
    root = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
    Path("cds.lib").write_text(
        f"DEFINE basic {root}/tools/dfII/etc/cdslib/basic\nINCLUDE ./mock130/oa/cds.lib\nDEFINE {LIB} ./{LIB}\n"
    )
    ted_ports = None
    if chosen == "ted":
        import_gds, ted_ports = _run_ted_layout(work, data)
        netlist.execute(
            [
                "strmin",
                "-library",
                LIB,
                "-strmFile",
                str(import_gds),
                "-attachTechFileOfLib",
                "mock130",
                "-layerMap",
                "mock130/oa/mapfile",
                "-logFile",
                "strmin.log",
            ],
            "strmin.console",
        )
    Path("build.il").write_text(generate(data, saved, ted_ports=ted_ports))
    netlist.execute(
        ["virtuoso", "-nocdsinit", "-nograph", "-replay", "build.il", "-log", "oa.log"],
        "console.log",
    )
    spec.check(
        r"\o OTA_SAVED" in Path("oa.log").read_text()
        and "*Error*" not in Path("oa.log").read_text(),
        "OA failed",
    )
    Path("backend.txt").write_text(chosen + "\n")
    print(netlist.read_oa(CELL, data), flush=True)
    Path("si.env").write_text(
        netlist.SI.format(lib=LIB, cell=CELL, view="auLvs", filename="source.cdl")
    )
    netlist.execute(["si", "-batch", "-command", "netlist"], "si.log")
    netlist.execute(
        [
            "strmout",
            "-library",
            LIB,
            "-view",
            "layout",
            "-topCell",
            CELL,
            "-strmFile",
            "raw.gds",
            "-flattenPcells",
            "-flattenVias",
            "-layerMap",
            "mock130/oa/mapfile",
            "-logFile",
            "stream.log",
        ],
        "stream.console",
    )
    return work


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--saved", action="store_true")
    parser.add_argument("--backend", choices=("auto", "ted", "oa"), default="auto")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    build(saved=args.saved, work=args.output, backend=args.backend)
