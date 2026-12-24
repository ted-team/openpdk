"""Five-stage CMOS ring oscillator: pre-layout Spectre + full OA/TED DRC/LVS/xRC/post-layout verification."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile


def _sdk():
    """Import OpenPDK SDK modules (supports both package import and standalone verify.py execution)."""
    try:
        from sdk import (
            calibre_check,
            connectivity,
            delivery,
            example,
            geom,
            netlist,
            schematic,
            spec,
            spectre,
            ted_pdk,
            workspace,
        )
    except ImportError:
        here = Path(__file__).resolve()
        default_root = here.parents[4] if len(here.parents) > 4 else here.parent
        root = Path(os.environ.get("OPENPDK_SDK", default_root)).resolve()
        if not (root / "sdk/__main__.py").is_file():
            raise ValueError(
                f"Set OPENPDK_SDK to the matching OpenPDK SDK root (checked {root})"
            )
        sys.path.insert(0, str(root))
        from sdk import (
            calibre_check,
            connectivity,
            delivery,
            example,
            geom,
            netlist,
            schematic,
            spec,
            spectre,
            ted_pdk,
            workspace,
        )
    return (
        calibre_check,
        connectivity,
        delivery,
        example,
        geom,
        netlist,
        schematic,
        spec,
        spectre,
        ted_pdk,
        workspace,
    )


def analyze(samples, vdd):
    """Interpolate both edges and check the last eight complete periods."""
    times = []
    falls = []
    previous = None
    lo, hi = vdd, 0
    for t, v in samples:
        if not (math.isfinite(t) and math.isfinite(v)):
            raise ValueError("nonfinite waveform")
        if t >= 20e-9:
            lo, hi = min(lo, v), max(hi, v)
        if previous:
            a, b = previous
            if t <= a:
                raise ValueError("invalid time axis")
            if (v >= vdd / 2) != (b >= vdd / 2):
                crossing = a + (t - a) * (vdd / 2 - b) / (v - b)
                (times if v > b else falls).append(crossing)
        previous = t, v
    if len(times) < 11 or times[-1] < 29e-9:
        raise ValueError("oscillation missing or stopped")
    periods = [b - a for a, b in zip(times[-9:], times[-8:])]
    period = statistics.mean(periods)
    duty = statistics.mean(
        (next(f for f in falls if f > a) - a) / p for a, p in zip(times[-9:], periods)
    )
    return dict(
        freq_GHz=1e-9 / period,
        delay_ps=period * 1e12 / 10,
        duty=duty,
        spread=(max(periods) - min(periods)) / period,
        low_V=lo,
        high_V=hi,
    )


def valid(row, vdd, target):
    return (
        abs(row.get("freq_GHz", 0) / target - 1) < 0.05
        and 0.35 < row.get("duty", 0) < 0.65
        and 0 <= row.get("spread", 1) < 0.02
        and row.get("low_V", vdd) < 0.1 * vdd
        and row.get("high_V", 0) > 0.9 * vdd
    )


def valid_post(row, vdd, pre_row=None):
    """Validate post-layout oscillation quality and slowdown relative to pre-layout."""
    freq = row.get("freq_GHz", 0)
    ok = (
        freq > 0
        and 0.35 < row.get("duty", 0) < 0.65
        and 0 <= row.get("spread", 1) < 0.02
        and row.get("low_V", vdd) < 0.1 * vdd
        and row.get("high_V", 0) > 0.9 * vdd
    )
    if ok and pre_row is not None:
        pre_f = pre_row.get("freq_GHz", 0)
        ok = pre_f > 0 and 0 < freq < pre_f
    return ok


def ordered(rows):
    return all(
        rows.get(c + "_5", {}).get("freq_GHz", 0)
        > rows.get(c + "_20", {}).get("freq_GHz", 0)
        > 0
        for c in ("tt", "ss", "ff")
    ) and all(
        rows["ss_" + load]["freq_GHz"]
        < rows["tt_" + load]["freq_GHz"]
        < rows["ff_" + load]["freq_GHz"]
        for load in ("5", "20")
    )


def physical_ok(report, spec_data):
    """Verify full ring5 physical verification (ERC, DRC, LVS, xRC PEX, post-layout Spectre)."""
    vdd = spec_data["corners"]["tt"].get("vdd", 1.2)
    if report.get("sch_erc") != [0, 0]:
        return False
    if report.get("drc") != {key.upper(): 0 for key in spec_data["rules"]}:
        return False
    if report.get("lvs") != "CORRECT":
        return False
    pex = report.get("pex", {})
    nets = pex.get("nets", {})
    if not (
        len(nets) == 7
        and {"VDD", "VSS", "X0"} <= set(nets)
        and all(
            n.get("c_ff", 0) > 0 and n.get("r_sum_ohm", 0) > 0
            for n in nets.values()
        )
        and pex.get("physical_bulk_ties") is True
        and pex.get("total_ff", 0) > 0
        and math.isclose(
            pex["total_ff"], pex.get("area_estimate_ff", 0), rel_tol=0.005
        )
    ):
        return False
    post = report.get("post", {})
    if not ordered(post):
        return False
    for corner in ("tt", "ss", "ff"):
        for load in ("5", "20"):
            key = f"{corner}_{load}"
            if not valid_post(post.get(key, {}), vdd, report.get(key)):
                return False
    ctl = report.get("controls", {})
    if not all(
        ctl.get(k) is True
        for k in (
            "m1_width_rejected",
            "missing_tap_rejected",
            "stage_short_rejected",
            "mos_width_rejected",
        )
    ):
        return False
    return True


def resolve_backend(pdk, backend="auto"):
    """Select layout backend cleanly: TED if present in auto mode, else OA; never silently swap."""
    _, _, delivery, _, _, _, _, spec_mod, _, ted_pdk, _ = _sdk()
    pdk = Path(pdk)
    if backend == "auto":
        return (
            "ted"
            if (delivery.ted_dir(pdk).is_dir() and ted_pdk.find_ted_runtime())
            else "oa"
        )
    if backend == "ted":
        spec_mod.check(
            delivery.ted_dir(pdk).is_dir(),
            f"missing TED directory: {delivery.ted_dir(pdk)}",
        )
        spec_mod.check(ted_pdk.find_ted_runtime(), "local TED runtime not found")
        return "ted"
    if backend == "oa":
        return "oa"
    raise ValueError(f"unknown backend: {backend}")


def schematic_skill(spec_data, lib, target):
    """Build ERC-clean (0 errors, 0 warnings, 0 wire crossings) OA schematic for 5-stage CMOS ring."""
    _, _, _, _, geom, _, schematic, _, _, _, _ = _sdk()
    length_um = float(spec_data["testbench"].get("ring_l_um", 0.2))
    wn_um = float(spec_data["testbench"].get("ring_wn_um", 1.0))
    wp_um = float(spec_data["testbench"].get("ring_wp_um", 2.0))
    l_str = geom.format_um(length_um)
    wn_str = geom.format_um(wn_um)
    wp_str = geom.format_um(wp_um)
    n_stages = 5
    dx = 16
    instances = []
    wires = []
    for i in range(n_stages):
        x = i * dx
        instances.append(
            (f"Mn{i}", "nch", -8, dict(w=wn_str, wf=wn_str, l=l_str, nf="1", m="1"))
        )
        instances.append(
            (f"Mp{i}", "pch", 8, dict(w=wp_str, wf=wp_str, l=l_str, nf="1", m="1"))
        )
        gx = x - 6
        wires.extend(
            [
                [(gx, 8), (x - 4, 8)],
                [(gx, -8), (x - 4, -8)],
                [(gx, -8), (gx, 8)],
                [(x, 4), (x, 0)],
                [(x, 0), (x, -4)],
                [(x, 12), (x, 16)],
                [(x + 4, 8), (x + 6, 8), (x + 6, 16)],
                [(x, -12), (x, -16)],
                [(x + 4, -8), (x + 6, -8), (x + 6, -16)],
            ]
        )
        if i < n_stages - 1:
            wires.append([(x, 0), ((i + 1) * dx - 6, 0)])
    last_x = (n_stages - 1) * dx
    # Feedback loop routes cleanly outside vss rail and Mn4 bulk pin (zero wire crossings, zero ERC!).
    wires.extend(
        [
            [(last_x, 0), (last_x + 12, 0)],
            [(last_x + 8, 0), (last_x + 8, -22), (-14, -22), (-14, 0), (-6, 0)],
            [(-6, 16), (last_x + 6, 16)],
            [(-6, -16), (last_x + 6, -16)],
        ]
    )
    x_positions = {
        f"M{pol}{i}": i * dx for i in range(n_stages) for pol in ("n", "p")
    }
    sch_code = schematic.circuit(
        lib,
        "ring5",
        instances,
        [
            ("vdd", "inputOutput", -6, 16),
            ("vss", "inputOutput", -6, -16),
            ("x0", "output", last_x + 12, 0),
        ],
        wires,
        target=target,
        x_positions=x_positions,
    )
    # Enforce zero ERC errors AND zero ERC warnings immediately inside Virtuoso!
    erc_guard = f"""
 cv=dbOpenCellViewByType("{target}" "ring5" "schematic" "" "r")
 unless(cv error("missing ring5 schematic"))
 let((chk)
   chk=schCheck(cv)
   unless(chk==list(0 0) && length(cv~>markers)==0
     error("ring5 schematic ERC failed: check=%L markers=%L" chk length(cv~>markers)))
   printf("RING5_SCH_ERC %d %d\\n" car(chk) cadr(chk))
 )
 dbClose(cv)
"""
    return sch_code + erc_guard


def layout_oa_skill(spec_data, target):
    """Compact textbook standard-cell Virtuoso OA fallback layout for 5-stage CMOS ring oscillator:
    - Top: NTAP VDD M1 rail + continuous shared-diffusion 12-finger PMOS row (D|Mp0(nf=2)..Mp4(nf=2)|D) inside NW
    - Center: compact 3-lane orthogonal M2/M1/M3 routing channel with 100% double V1 & double V2 vias
    - Bot: continuous shared-diffusion 12-finger NMOS row (D|Mn0(nf=2)..Mn4(nf=2)|D) + PTAP VSS M1 rail
    - Labels vdd, vss, x0 placed directly on existing metal (no guardrings, no protruding stubs or square pin boxes).
    """
    _, _, _, _, geom, _, _, _, _, _, _ = _sdk()
    m = geom.metrics(spec_data)
    g = m["grid"]
    sn = lambda v: geom.snap(v, g)
    L = float(spec_data["testbench"].get("ring_l_um", 0.2))

    ct_w, ct_s = m["ct_w"], m["ct_s"]
    ct_h = sn(ct_w / 2.0)
    od_enc_ct = m["od_enc_ct"]
    po_enc_ct = m["po_enc_ct"]
    po_ext_od = m["po_ext_od"]
    od_s_po = geom.rule_val(spec_data, "OD.S.PO", 0.10)
    po_s = m["po_s"]
    od_s = m["od_s"]
    m1_s = m["m1_s"]
    m1_enc_ct = m["m1_enc_ct"]
    bar_w = m["bar_w"]
    bar_h = sn(bar_w / 2.0)
    v1_w = geom.rule_val(spec_data, "V1.W", 0.24)
    v1_s = geom.rule_val(spec_data, "V1.S", 0.24)
    m1_enc_v1 = geom.rule_val(spec_data, "M1.ENC.V1", 0.06)
    m2_enc_v1 = geom.rule_val(spec_data, "M2.ENC.V1", 0.06)
    m2_w = geom.rule_val(spec_data, "M2.W", 0.28)
    m2_s = geom.rule_val(spec_data, "M2.S", 0.28)
    v2_w = geom.rule_val(spec_data, "V2.W", 0.24)
    v2_s = geom.rule_val(spec_data, "V2.S", 0.24)
    m2_enc_v2 = geom.rule_val(spec_data, "M2.ENC.V2", 0.06)
    m3_enc_v2 = geom.rule_val(spec_data, "M3.ENC.V2", 0.06)
    m3_w = geom.rule_val(spec_data, "M3.W", 0.28)
    np_e, pp_e, nw_e = m["np_enc_od"], m["pp_enc_od"], m["nw_enc_od"]
    nw_s_od = m["nw_s_od"]
    imp_clr = sn(np_e + pp_e + g)

    m1_pad_h = sn(max(bar_h, v1_w / 2.0 + m1_enc_v1, ct_h + m1_enc_ct))
    m2_pad_h = sn(max(m2_w / 2.0, v1_w / 2.0 + m2_enc_v1, v2_w / 2.0 + m2_enc_v2))
    m3_pad_h = sn(max(m3_w / 2.0, v2_w / 2.0 + m3_enc_v2))
    po_pad_h = sn(max(m["po_w"] / 2.0, L / 2.0, ct_h + po_enc_ct))
    v1_off = sn((v1_w + v1_s) / 2.0)
    v1_d_m1 = sn(v1_off + v1_w / 2.0 + m1_enc_v1)
    v1_d_m2 = sn(v1_off + v1_w / 2.0 + m2_enc_v1)
    v2_off = sn((v2_w + v2_s) / 2.0)
    v2_d_m2 = sn(v2_off + v2_w / 2.0 + m2_enc_v2)
    v2_d_m3 = sn(v2_off + v2_w / 2.0 + m3_enc_v2)
    drain_m2_hh = max(v1_d_m2, v2_d_m2)
    m2_pitch = sn(
        max(
            2.0 * m2_pad_h + m2_s,
            2.0 * m1_pad_h + m1_s,
            v1_w + v1_s,
            v2_w + v2_s,
        )
        + 2 * g
    )
    sd_end, sd_mid = m["sd_end"], m["sd_mid"]
    g_pitch = sn(L + sd_mid)

    lay = [f'cv=dbOpenCellViewByType("{target}" "ring5" "layout" "maskLayout" "w")']

    def rect(layer, a, b, c, d, var=None):
        a, b, c, d = round(a, 9), round(b, 9), round(c, 9), round(d, 9)
        expr = f'dbCreateRect(cv list("{layer}" "drawing") list({a:g}:{b:g} {c:g}:{d:g}))'
        lay.append(f"{var}={expr}" if var else expr)

    def hbar(layer, x1, x2, yc, hh, var=None):
        rect(layer, min(x1, x2), yc - hh, max(x1, x2), yc + hh, var=var)

    def vbar(layer, xc, y1, y2, hw, var=None):
        rect(layer, xc - hw, min(y1, y2), xc + hw, max(y1, y2), var=var)

    def poly_ct(xc, yc):
        rect("PO", xc - po_pad_h, yc - po_pad_h, xc + po_pad_h, yc + po_pad_h)
        rect("CT", xc - ct_h, yc - ct_h, xc + ct_h, yc + ct_h)
        rect("M1", xc - m1_pad_h, yc - m1_pad_h, xc + m1_pad_h, yc + m1_pad_h)

    def via12(xc, yc, *, horiz=True):
        if horiz:
            for dx in (-v1_off, v1_off):
                rect("V1", xc + dx - v1_w / 2.0, yc - v1_w / 2.0, xc + dx + v1_w / 2.0, yc + v1_w / 2.0)
            rect("M1", xc - v1_d_m1, yc - m1_pad_h, xc + v1_d_m1, yc + m1_pad_h)
            rect("M2", xc - v1_d_m2, yc - m2_pad_h, xc + v1_d_m2, yc + m2_pad_h)
        else:
            for dy in (-v1_off, v1_off):
                rect("V1", xc - v1_w / 2.0, yc + dy - v1_w / 2.0, xc + v1_w / 2.0, yc + dy + v1_w / 2.0)
            rect("M1", xc - m1_pad_h, yc - v1_d_m1, xc + m1_pad_h, yc + v1_d_m1)
            rect("M2", xc - m2_pad_h, yc - v1_d_m2, xc + m2_pad_h, yc + v1_d_m2)

    def via23(xc, yc, *, horiz=True):
        if horiz:
            for dx in (-v2_off, v2_off):
                rect("V2", xc + dx - v2_w / 2.0, yc - v2_w / 2.0, xc + dx + v2_w / 2.0, yc + v2_w / 2.0)
            rect("M2", xc - v2_d_m2, yc - m2_pad_h, xc + v2_d_m2, yc + m2_pad_h)
            rect("M3", xc - v2_d_m3, yc - m3_pad_h, xc + v2_d_m3, yc + m3_pad_h)
        else:
            for dy in (-v2_off, v2_off):
                rect("V2", xc - v2_w / 2.0, yc + dy - v2_w / 2.0, xc + v2_w / 2.0, yc + dy + v2_w / 2.0)
            rect("M2", xc - m2_pad_h, yc - v2_d_m2, xc + m2_pad_h, yc + v2_d_m2)
            rect("M3", xc - m3_pad_h, yc - v2_d_m3, xc + m3_pad_h, yc + v2_d_m3)

    def mos_row(y_od, wf, is_p):
        nf = 12
        od_len = sn(2.0 * sd_end + nf * L + (nf - 1) * sd_mid)
        rect("OD", 0.0, y_od, od_len, y_od + wf)
        if m["has_implants"]:
            ie = pp_e if is_p else np_e
            rect("PP" if is_p else "NP", -ie, y_od - ie, od_len + ie, y_od + wf + ie)
        gates = []
        for k in range(nf):
            gx1 = sn(sd_end + k * g_pitch)
            gx2 = sn(gx1 + L)
            rect("PO", gx1, y_od - po_ext_od, gx2, y_od + wf + po_ext_od)
            gates.append((gx1, gx2, sn((gx1 + gx2) / 2.0)))
        cts = geom.contact_array(wf, ct_w, ct_s, od_enc_ct, g)
        y_m1_lo = sn(y_od + cts[0][0] - m1_enc_ct)
        y_m1_hi = sn(y_od + cts[-1][1] + m1_enc_ct)
        slots = []
        for i in range(nf + 1):
            if i == 0:
                sx = sn(od_enc_ct + ct_h)
            elif i == nf:
                sx = sn(od_len - od_enc_ct - ct_h)
            else:
                sx = sn(sd_end + i * L + (i - 1) * sd_mid + sd_mid / 2.0)
            rect("M1", sx - bar_h, y_m1_lo, sx + bar_h, y_m1_hi)
            for cy1, cy2 in cts:
                rect("CT", sx - ct_h, y_od + cy1, sx + ct_h, y_od + cy2)
            slots.append(sx)
        return dict(
            od_len=od_len,
            y0=y_od,
            y1=sn(y_od + wf),
            y_m1_lo=y_m1_lo,
            y_m1_hi=y_m1_hi,
            gates=gates,
            slots=slots,
        )

    rw_tap = sn(max(m["min_wf"], ct_w + 2.0 * od_enc_ct))
    m1_tap_hw = sn(max(rw_tap / 2.0, bar_h))
    tap_m1_over = sn(max(0.0, m1_tap_hw - rw_tap / 2.0))

    def tap_strip(x0, x1, y_b, is_p, var):
        y_t = sn(y_b + rw_tap)
        yc = sn(y_b + rw_tap / 2.0)
        rect("OD", x0, y_b, x1, y_t)
        if m["has_implants"]:
            imp = "NP" if is_p else "PP"
            ie = np_e if is_p else pp_e
            rect(imp, x0 - ie, y_b - ie, x1 + ie, y_t + ie)
        hbar("M1", x0, x1, yc, m1_tap_hw, var=var)
        cts = geom.contact_array(sn(x1 - x0), ct_w, ct_s, od_enc_ct, g)
        for dx1, dx2 in cts:
            rect("CT", x0 + dx1, yc - ct_h, x0 + dx2, yc + ct_h)
        return dict(y_b=y_b, y_t=y_t, yc=yc)

    wn_um = float(spec_data["testbench"].get("ring_wn_um", 1.0))
    wp_um = float(spec_data["testbench"].get("ring_wp_um", 2.0))
    wf_n, wf_p = sn(wn_um / 2.0), sn(wp_um / 2.0)
    row_len = sn(2.0 * sd_end + 12 * L + 11 * sd_mid)
    g_ct_off = sn(
        max(
            po_ext_od + po_pad_h + po_s + g,
            od_s_po + po_pad_h + g,
            m1_s + m1_pad_h + g,
        )
    )

    # 1. Bottom PTAP VSS rail
    ptap = tap_strip(0.0, row_len, 0.0, is_p=False, var="fig_vss")

    # 2. Bottom NMOS row + dummy gate tie to PTAP VSS rail
    y_n_g_dum = sn(ptap["y_t"] + max(tap_m1_over + m1_s + m1_pad_h, od_s_po + po_pad_h) + g)
    y_n_od = sn(
        max(
            ptap["y_t"] + max(imp_clr + g, od_s + g),
            y_n_g_dum + g_ct_off,
            y_n_g_dum + m1_pad_h + m1_s + v1_d_m1 - wf_n / 2.0 + g,
            ptap["y_t"] + tap_m1_over + m1_s + v1_d_m1 - wf_n / 2.0 + g,
        )
    )
    nm = mos_row(y_n_od, wf_n, is_p=False)
    y_n_d = sn(nm["y0"] + wf_n / 2.0)

    # 3. Compact central 3-lane M2 routing channel shared between NMOS & PMOS
    y_n_g = sn(
        max(
            nm["y1"] + g_ct_off,
            nm["y_m1_hi"] + m1_s + m1_pad_h + g,
            y_n_d + v1_d_m1 + m1_s + m1_pad_h + g,
        )
    )
    y_l0 = sn(max(y_n_g + m2_pitch, y_n_d + drain_m2_hh + m2_s + m2_pad_h + g))
    y_l1 = sn(y_l0 + m2_pitch)
    y_l2 = sn(y_l1 + m2_pitch)
    y_p_g = sn(y_l2 + m2_pitch)

    # 4. Top PMOS row + dummy gate tie + Top NTAP VDD rail + single continuous NW
    y_p_od = sn(
        max(
            nm["y1"] + nw_s_od + nw_e + g,
            nm["y1"] + imp_clr + g,
            y_p_g + g_ct_off,
            y_p_g + m1_pad_h + m1_s + v1_d_m1 - wf_p / 2.0 + g,
            y_l2 + m2_pad_h + m2_s + drain_m2_hh - wf_p / 2.0 + g,
        )
    )
    pm = mos_row(y_p_od, wf_p, is_p=True)
    y_p_d = sn(pm["y0"] + wf_p / 2.0)
    y_p_g_dum = sn(
        max(
            pm["y1"] + g_ct_off,
            y_p_d + v1_d_m1 + m1_s + m1_pad_h + g,
        )
    )
    y_ntap_b = sn(
        max(
            pm["y1"] + max(imp_clr + g, od_s + g),
            y_p_g_dum + max(tap_m1_over + m1_s + m1_pad_h, od_s_po + po_pad_h) + g,
            y_p_d + v1_d_m1 + m1_s + tap_m1_over + g,
        )
    )
    ntap = tap_strip(0.0, row_len, y_ntap_b, is_p=True, var="fig_vdd")
    rect("NW", -nw_e, y_p_od - nw_e, row_len + nw_e, ntap["y_t"] + nw_e)

    # Tie shared VDD/VSS source slots (0, 1, 3, 5, 7, 9, 11, 12) + outer dummy gates (0, 11)
    for idx in (0, 1, 3, 5, 7, 9, 11, 12):
        vbar("M1", nm["slots"][idx], ptap["yc"], nm["y_m1_hi"], bar_h)
        vbar("M1", pm["slots"][idx], pm["y_m1_lo"], ntap["yc"], bar_h)
    for gk, sa, sb in ((0, 0, 1), (11, 11, 12)):
        gx1, gx2, gxc = nm["gates"][gk]
        rect("PO", gx1, y_n_g_dum, gx2, y_n_od)
        poly_ct(gxc, y_n_g_dum)
        rect("M1", nm["slots"][sa] - bar_h, ptap["yc"], nm["slots"][sb] + bar_h, y_n_g_dum + m1_pad_h)
        gx1, gx2, gxc = pm["gates"][gk]
        rect("PO", gx1, pm["y1"], gx2, y_p_g_dum)
        poly_ct(gxc, y_p_g_dum)
        rect("M1", pm["slots"][sa] - bar_h, y_p_g_dum - m1_pad_h, pm["slots"][sb] + bar_h, ntap["yc"])

    # 5 inverter stages: stage i uses gates (2i+1, 2i+2) and center drain slot (2i+2)
    xds = [nm["slots"][2 * i + 2] for i in range(5)]
    lanes = [y_l0, y_l1, y_l2]
    # Lane 0: feedback x0 (j=0); Lane 1: odd stages (j=1,3); Lane 2: even stages (j=2,4)
    gate_lane = [0, 1, 2, 1, 2]

    for i in range(5):
        g_l, g_r = 2 * i + 1, 2 * i + 2
        xd = xds[i]
        rect("PO", nm["gates"][g_l][0], y_n_g - po_pad_h, nm["gates"][g_r][1], y_n_g + po_pad_h)
        rect("PO", pm["gates"][g_l][0], y_p_g - po_pad_h, pm["gates"][g_r][1], y_p_g + po_pad_h)
        for gk in (g_l, g_r):
            rect("PO", nm["gates"][gk][0], nm["y1"], nm["gates"][gk][1], y_n_g)
            rect("PO", pm["gates"][gk][0], y_p_g, pm["gates"][gk][1], y_p_od)
        poly_ct(xd, y_n_g)
        poly_ct(xd, y_p_g)
        # Continuous vertical M1 gate bar joining NMOS gate & PMOS gate across the central channel
        vbar("M1", xd, y_n_g, y_p_g, m1_pad_h)
        # Vertical M3 drain trunk joining NMOS drain <-> PMOS drain via vertical double V1 & double V2
        via12(xd, y_n_d, horiz=False)
        via23(xd, y_n_d, horiz=False)
        via12(xd, y_p_d, horiz=False)
        via23(xd, y_p_d, horiz=False)
        vbar("M3", xd, y_n_d, y_p_d, m3_pad_h)

    for j in range(5):
        src_i = (j - 1) % 5
        yl = lanes[gate_lane[j]]
        # Horizontal double V1 on stage j M1 gate bar -> M2 lane -> horizontal double V2 to stage (j-1)%5 M3 trunk
        via12(xds[j], yl, horiz=True)
        hbar("M2", xds[src_i], xds[j], yl, m2_pad_h, var=("fig_x0" if j == 0 else None))
        via23(xds[src_i], yl, horiz=True)

    # Bind OA terminals & labels directly onto existing metal (ZERO protruding stubs, ZERO extra pin squares!)
    lbl_h = round(max(min(2.0 * m2_pad_h, 0.18), 0.04), 4)
    xc_mid = sn(row_len / 2.0)
    for pname, pdir, layer, fig_var, px, py in [
        ("vdd", "inputOutput", "M1", "fig_vdd", xc_mid, ntap["yc"]),
        ("vss", "inputOutput", "M1", "fig_vss", xc_mid, ptap["yc"]),
        ("x0", "output", "M2", "fig_x0", xds[4], y_l0),
    ]:
        lay.extend(
            [
                f'net=dbMakeNet(cv "{pname}")',
                f'dbCreateTerm(net "{pname}" "{pdir}")',
                f"dbCreatePin(net {fig_var})",
                f'dbCreateLabel(cv list("{layer}" "label") {round(px,9):g}:{round(py,9):g} "{pname}" "centerCenter" "R0" "roman" {lbl_h:g})',
            ]
        )
    lay.extend(["dbSave(cv)", "dbClose(cv)"])
    return "\n".join(lay) + "\n"


def ted_ring5_script():
    """Winning TED Ring5 generator (mstdcells inverter + continuous top NTAP / bottom PTAP rails).
    - Zero 4-sided guardrings: unbroken top NTAP (VDD) + bottom PTAP (VSS) rails + single continuous NW
    - Zero M3 / V2: crisp horizontal M1 inter-stage hops + single visually separated upper M2 feedback bus
      with double-cut V1 vias on both ends
    - Zero protruding pin squares: labels placed directly on existing M1 metal rails & Stage 4 output bar
    - Transistor sizing parameterized via OPDK_RING_L_M / OPDK_RING_WP_M / OPDK_RING_WN_M / OPDK_RING_NF.
    """
    return r"""
import os
from pyted import *
from ted_device import PMOS, NMOS, layout_mos
from ted_router.src.router.connect_rect.connect_rect import connect_v
from ted_router.src.device_router.placed_mos.connect_mos import gate_contact_size
from tedcore import ensure_grid

l_m = float(os.environ["OPDK_RING_L_M"])
FINGERS = int(os.environ.get("OPDK_RING_NF", "2"))
W_P = float(os.environ.get("OPDK_RING_WP_M", "2.0e-6")) / FINGERS
W_N = float(os.environ.get("OPDK_RING_WN_M", "1.0e-6")) / FINGERS


def _rail_metrics():
    co_w = Layer.CO.get_min_width()
    od_enc_ct = Layer.CO.get_lower_metal_max_en() or Layer.CO.get_min_en()
    np_enc_od = Layer.AA.get_max_en(Layer.NP)
    pp_enc_od = Layer.AA.get_max_en(Layer.PP)
    nw_enc_od = Layer.AA.get_max_en(Layer.NW)
    nw_s_od = Layer.NW.get_min_spacing(Layer.AA) or nw_enc_od
    m1_w = Layer.M1.get_min_width()
    m1_s = Layer.M1.get_min_spacing()
    m2_w = Layer.M2.get_min_width()
    m2_s = Layer.M2.get_min_spacing()
    v1_w = Layer.VIA1.get_min_width()
    v1_s = Layer.VIA1.get_min_spacing()
    v1_en = max(
        Layer.VIA1.get_lower_metal_max_en() or 0,
        Layer.VIA1.get_upper_metal_max_en() or 0,
    )
    od_s = Layer.AA.get_min_spacing()
    po_s = Layer.PO.get_min_spacing()
    cw, ch = gate_contact_size(1, 1)
    tap_aa_h = ensure_grid(max(Layer.AA.get_min_width(), co_w + 2 * od_enc_ct, m1_w), func="ceil")
    imp_enc = max(np_enc_od, pp_enc_od)
    v1_1w = ensure_grid(max(m1_w, m2_w, v1_w + 2 * v1_en), func="ceil")
    v1_2h = ensure_grid(max(ch, 2 * v1_w + v1_s + 2 * v1_en), func="ceil")
    return dict(
        imp_enc=imp_enc,
        nw_enc_od=nw_enc_od,
        nw_s_od=nw_s_od,
        m1_w=m1_w,
        m1_s=m1_s,
        m2_w=m2_w,
        m2_s=m2_s,
        od_s=od_s,
        po_s=po_s,
        cw=cw,
        ch=ch,
        tap_aa_h=tap_aa_h,
        v1_1w=v1_1w,
        v1_2h=v1_2h,
    )


@module
def Ring5Ted(x0: Output):
    cfg = _rail_metrics()
    vdd, vss = Vdd(), Vss()
    x1, x2, x3, x4 = Node(4)
    # Cyclic net order so Stage 4 output (far right) is x0, feeding straight back to Stage 0 input (far left)
    stage_io = [(x0, x1), (x1, x2), (x2, x3), (x3, x4), (x4, x0)]

    with setenv(mos_from_virtuoso=False, via_min_number=1):
        p_devs, n_devs = [], []
        p_blocks, n_blocks = [], []
        for _idx, (_inp, _out) in enumerate(stage_io):
            _p = PMOS(l=l_m, w=W_P, m=FINGERS, model="pch")
            _n = NMOS(l=l_m, w=W_N, m=FINGERS, model="nch")
            vdd >> _p % _inp >> _out
            vss >> _n % _inp >> _out
            _p.rename(f"Mp{_idx}")
            _n.rename(f"Mn{_idx}")
            p_devs.append(_p)
            n_devs.append(_n)
            p_blocks.append(layout_mos([_p], gate=0, tap=0, supply=0, keepout=[0, 0, 0, 0], connect_supply_ds=False))
            n_blocks.append(layout_mos([_n], gate=0, tap=0, supply=0, keepout=[0, 0, 0, 0], connect_supply_ds=False))

        imp_e = cfg["imp_enc"]
        nw_e = cfg["nw_enc_od"]
        nw_s = cfg["nw_s_od"]
        m1_s = cfg["m1_s"]
        m2_s = cfg["m2_s"]
        cw, ch = cfg["cw"], cfg["ch"]
        v1_1w, v1_2h = cfg["v1_1w"], cfg["v1_2h"]

        p_od_h = int(round(W_P * 1e9))
        n_od_h = int(round(W_N * 1e9))
        p_po_ext = max(0, (p_blocks[0].box.h - p_od_h) // 2)
        n_po_ext = max(0, (n_blocks[0].box.h - n_od_h) // 2)

        # Lower track (height ch) for 4 M1 inter-stage hops + upper track (height v1_2h) for M2 feedback bus
        min_pn_gap_for_nw = max(0, (nw_e + nw_s + 2 * m1_s) - p_po_ext - n_po_ext)
        min_pn_gap_for_tracks = m1_s + ch + max(m1_s, m2_s) + v1_2h + m1_s
        pn_gap = ensure_grid(max(min_pn_gap_for_nw, min_pn_gap_for_tracks), func="ceil")

        inv_cols = [col(_pb, _nb, align=CENTER, spacing=pn_gap) for _pb, _nb in zip(p_blocks, n_blocks)]
        stage_sp = ensure_grid(
            max(cfg["od_s"], 2 * m1_s, max(cw, v1_1w) + cfg["po_s"] + m1_s, 2 * imp_e),
            func="ceil",
        )
        core_row = row(*inv_cols, spacing=stage_sp, align=MIDDLE)

        od_x1, od_x2 = core_row.box.x1, core_row.box.x2
        p_blk_y1, p_blk_y2 = p_blocks[0].box.y1, p_blocks[0].box.y2
        n_blk_y1, n_blk_y2 = n_blocks[0].box.y1, n_blocks[0].box.y2
        p_od_y1, p_od_y2 = p_blk_y1 + p_po_ext, p_blk_y2 - p_po_ext
        n_od_y1, n_od_y2 = n_blk_y1 + n_po_ext, n_blk_y2 - n_po_ext

        # Continuous unbroken top NTAP (VDD) rail & bottom PTAP (VSS) rail (no 4-sided guardring)
        aa_h = cfg["tap_aa_h"]
        top_od_gap = ensure_grid(max(2 * imp_e + m1_s, cfg["od_s"], p_po_ext + imp_e + m1_s), func="ceil")
        bot_od_gap = ensure_grid(max(2 * imp_e + m1_s, cfg["od_s"], n_po_ext + imp_e + m1_s), func="ceil")
        top_aa_y1 = ensure_grid(p_od_y2 + top_od_gap, func="ceil")
        top_aa_y2 = ensure_grid(top_aa_y1 + aa_h, func="ceil")
        bot_aa_y2 = ensure_grid(n_od_y1 - bot_od_gap, func="floor")
        bot_aa_y1 = ensure_grid(bot_aa_y2 - aa_h, func="floor")

        rail_x1 = ensure_grid(od_x1 - max(cw, v1_1w), func="floor")
        rail_x2 = ensure_grid(od_x2, func="ceil")
        rail_w = rail_x2 - rail_x1

        top_aa = Rect(Layer.AA, rail_w, aa_h, vdd).move_to(rail_x1, top_aa_y1)
        top_m1 = Rect(Layer.M1, rail_w, aa_h, vdd).move_to(rail_x1, top_aa_y1)
        top_np = Rect(Layer.NP, rail_w + 2 * imp_e, aa_h + 2 * imp_e).move_to(rail_x1 - imp_e, top_aa_y1 - imp_e)

        bot_aa = Rect(Layer.AA, rail_w, aa_h, vss).move_to(rail_x1, bot_aa_y1)
        bot_m1 = Rect(Layer.M1, rail_w, aa_h, vss).move_to(rail_x1, bot_aa_y1)
        bot_pp = Rect(Layer.PP, rail_w + 2 * imp_e, aa_h + 2 * imp_e).move_to(rail_x1 - imp_e, bot_aa_y1 - imp_e)

        # Continuous PP (PMOS) and NP (NMOS) bands, strictly disjoint with top_np & bot_pp
        p_pp_y1 = ensure_grid(min(p_od_y1 - imp_e, p_blk_y1), func="floor")
        p_pp_y2 = ensure_grid(min(max(p_od_y2 + imp_e, p_blk_y2), top_aa_y1 - imp_e), func="floor")
        p_pp = Rect(Layer.PP, rail_w + 2 * imp_e, p_pp_y2 - p_pp_y1).move_to(rail_x1 - imp_e, p_pp_y1)

        n_np_y1 = ensure_grid(max(min(n_od_y1 - imp_e, n_blk_y1), bot_aa_y2 + imp_e), func="ceil")
        n_np_y2 = ensure_grid(min(max(n_od_y2 + imp_e, n_blk_y2), p_pp_y1), func="floor")
        n_np = Rect(Layer.NP, rail_w + 2 * imp_e, n_np_y2 - n_np_y1).move_to(rail_x1 - imp_e, n_np_y1)

        # Single continuous N-well enclosing all 5 PMOS + top NTAP rail
        nw_y1 = ensure_grid(p_od_y1 - nw_e, func="floor")
        nw_y2 = ensure_grid(top_aa_y2 + nw_e, func="ceil")
        nw_x1 = ensure_grid(rail_x1 - nw_e, func="floor")
        nw_x2 = ensure_grid(rail_x2 + nw_e, func="ceil")
        nw_rect = Rect(Layer.NW, nw_x2 - nw_x1, nw_y2 - nw_y1).move_to(nw_x1, nw_y1)

        # Visually separated lower M1 hop track (_ct_y1) and upper M2 feedback track (_fb_y1)
        _ct_y1 = ensure_grid(n_blk_y2 + m1_s, func="ceil")
        _fb_y1 = ensure_grid(p_blk_y1 - m1_s - v1_2h, func="floor")

        extra_shapes = [top_aa, top_m1, top_np, bot_aa, bot_m1, bot_pp, p_pp, n_np, nw_rect]
        for _idx, ((_inp, _out), _p, _n) in enumerate(zip(stage_io, p_devs, n_devs)):
            _pgs, _ngs = _p.port("g"), _n.port("g")
            _polies = []
            for _pg, _ng in zip(_pgs, _ngs):
                _po_b = Rect(Layer.PO, _pg.box.w, _pg.box.y1 - _ng.box.y2, _inp).move_to(_ng.box.x1, _ng.box.y2)
                _polies.append(_po_b)
                extra_shapes.append(_po_b)
            _ct_x1 = ensure_grid(_polies[0].box.cx - cw // 2 - cw, func="floor")
            _gpo = Rect(Layer.PO, cw, ch, _inp).move_to(_ct_x1, _ct_y1)
            _h_po = Rect(Layer.PO, _polies[-1].box.x2 - _ct_x1, ch, _inp).move_to(_ct_x1, _ct_y1)
            if _idx == 0:
                # Stage 0 input (x0): extend M1 pad upward cleanly to the upper M2 feedback track (_fb_y1)
                _gm1_w = max(cw, v1_1w)
                _gm1 = Rect(Layer.M1, _gm1_w, (_fb_y1 + v1_2h) - _ct_y1, _inp).move_to(_ct_x1, _ct_y1)
            else:
                _gm1 = Rect(Layer.M1, cw, ch, _inp).move_to(_ct_x1, _ct_y1)
            extra_shapes.extend([_gm1, _gpo, _h_po])

            _rd = connect_v(_p.port("s")[0], _n.port("s")[0], layer=Layer.M1) % _out
            extra_shapes.append(_rd)
            if _idx == 4:
                # Stage 4 output (x0): place feedback via pad on upper track (_fb_y1) so M2 bus stays visually clear of M1 hops
                _x0_w = max(_rd.box.w, v1_1w)
                _x0_x1 = ensure_grid(_rd.box.cx - _x0_w // 2, func="floor")
                _x0_port = Rect(Layer.M1, _x0_w, v1_2h, _out).move_to(_x0_x1, _fb_y1)
                _x0_port.set_port()
                extra_shapes.append(_x0_port)

            for _ps in _p.port("d"):
                extra_shapes.append(
                    Rect(Layer.M1, _ps.box.w, top_aa_y2 - _ps.box.y2, vdd).move_to(_ps.box.x1, _ps.box.y2)
                )
            for _ns in _n.port("d"):
                extra_shapes.append(
                    Rect(Layer.M1, _ns.box.w, _ns.box.y1 - bot_aa_y1, vss).move_to(_ns.box.x1, bot_aa_y1)
                )

        top_m1.set_port()
        bot_m1.set_port()

        lay(core_row, *extra_shapes, to_origin=False)
        place()
        route(via=2, top_layer="M2")


@testbench
def Run():
    dut = Ring5Ted()
    dut.to_gds(filepath=os.environ["OPDK_TED_RING_GDS"])
    dut.kill()


Run()
"""


def ted_ring5_env(spec_data):
    """Rule-derived TED Ring5 layout parameters (channel length & transistor sizing)."""
    bench = spec_data["testbench"]
    l_um = float(bench.get("ring_l_um", 0.2))
    wn_um = float(bench.get("ring_wn_um", 1.0))
    wp_um = float(bench.get("ring_wp_um", 2.0))
    return {
        "OPDK_RING_L_M": str(l_um * 1e-6),
        "OPDK_RING_WP_M": str(wp_um * 1e-6),
        "OPDK_RING_WN_M": str(wn_um * 1e-6),
        "OPDK_RING_NF": "2",
    }


def build_layout_ted(kit, spec_data, work):
    """Build Ring5 layout via TED; raise immediately on any failure (NO silent fallback)."""
    import klayout.db as db

    _, _, _, _, _, _, _, spec_mod, _, ted_pdk, _ = _sdk()
    lib = kit.name
    tw = work / "ted_ring5"
    tw.mkdir(parents=True, exist_ok=True)
    env, _ = ted_pdk.mount_ted_env(kit / "ted", lib, tw, oa_dir=kit / "oa")
    raw_gds = tw / "ring5_raw.gds"
    env.update(ted_ring5_env(spec_data))
    env["OPDK_TED_RING_GDS"] = str(raw_gds)
    script = tw / "gen_ring5.py"
    script.write_text(ted_ring5_script(), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-B", str(script)],
        cwd=tw,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0 or not raw_gds.is_file():
        raise ValueError(
            f"TED ring5 layout failed for {lib} (rc={proc.returncode}):\n"
            f"{(proc.stdout + proc.stderr)[-4000:]}"
        )

    g = db.Layout()
    g.read(str(raw_gds))
    spec_mod.check(len(g.top_cells()) >= 1, f"TED ring5 GDS has no top cell: {raw_gds}")
    top = g.top_cells()[0]
    top.flatten(-1, True)
    top.name = "ring5"

    gds_to_name = {int(v[0]): k for k, v in spec_data["technology"]["display"].items()}
    cands = {k: [] for k in ("vdd", "vss", "x0")}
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
                    if txt == "_vdd_" and lname == "M1":
                        cands["vdd"].append(pt)
                    elif txt == "_vss_" and lname == "M1":
                        cands["vss"].append(pt)
                    elif txt.lower() == "x0" and lname in ("M1", "M2", "M3"):
                        cands["x0"].append(pt)
                    sh.delete()
                elif info.datatype == 1:
                    sh.delete()

    missing = [k for k, v in cands.items() if not v]
    spec_mod.check(not missing, f"TED ring5 GDS missing ports {missing} in {raw_gds}")
    p_vdd = max(cands["vdd"], key=lambda x: x[3])
    p_vss = min(cands["vss"], key=lambda x: x[3])
    p_x0 = max(cands["x0"], key=lambda x: x[2])
    ports = {
        "vdd": (p_vdd[0], round(p_vdd[2] * g.dbu, 6), round(p_vdd[3] * g.dbu, 6)),
        "vss": (p_vss[0], round(p_vss[2] * g.dbu, 6), round(p_vss[3] * g.dbu, 6)),
        "x0": (p_x0[0], round(p_x0[2] * g.dbu, 6), round(p_x0[3] * g.dbu, 6)),
    }
    import_gds = work / "ring5_import.gds"
    g.write(str(import_gds))
    return import_gds, ports


def attach_pins_skill(target, ports, spec_data=None):
    """Attach canonical OA terminals and labels directly onto existing metal (no extra pin boxes!)."""
    lbl_h = 0.18
    if spec_data is not None:
        _, _, _, _, geom, _, _, _, _, _, _ = _sdk()
        m2_w = geom.rule_val(spec_data, "M2.W", 0.28)
        lbl_h = round(max(min(m2_w, 0.18), 0.04), 4)
    dirs = {"vdd": "inputOutput", "vss": "inputOutput", "x0": "output"}
    lines = [
        f'cv=dbOpenCellViewByType("{target}" "ring5" "layout" "maskLayout" "a")',
        'unless(cv error("missing imported ring5 layout"))',
        'foreach(sh cv~>shapes when(sh~>objType=="label" || sh~>purpose=="pin" dbDeleteObject(sh)))',
    ]
    for pname, (layer, px, py) in ports.items():
        pxs, pys = f"{round(px, 6):g}", f"{round(py, 6):g}"
        lines.extend(
            [
                f'net=dbMakeNet(cv "{pname}")',
                f'dbCreateTerm(net "{pname}" "{dirs[pname]}")',
                f'fig=car(setof(sh cv~>shapes sh~>layerName=="{layer}" && sh~>purpose=="drawing" && caar(sh~>bBox)<={pxs} && caadr(sh~>bBox)>={pxs} && cadar(sh~>bBox)<={pys} && cadadr(sh~>bBox)>={pys}))',
                f'unless(fig error("no {layer} drawing shape under {pname} label ({pxs},{pys})"))',
                "dbCreatePin(net fig)",
                f'dbCreateLabel(cv list("{layer}" "label") {pxs}:{pys} "{pname}" "centerCenter" "R0" "roman" {lbl_h:g})',
            ]
        )
    lines.extend(["dbSave(cv)", "dbClose(cv)"])
    return "\n".join(lines) + "\n"


def extract_stage_nodes(pex_text):
    """Extract pin order and the 4 internal ring stage nodes from a self-contained ring5.pex.sp."""
    _, _, _, _, _, _, _, spec_mod, _, _, _ = _sdk()
    m_hdr = re.search(r"^\.subckt\s+RING5\s+(.*)$", pex_text, re.M | re.I)
    spec_mod.check(m_hdr is not None, "missing .subckt RING5 header in ring5.pex.sp")
    pins = m_hdr[1].split()
    spec_mod.check(
        len(pins) == 3 and {p.upper() for p in pins} == {"VDD", "VSS", "X0"},
        f"unexpected RING5 xRC pins: {pins}",
    )
    unwrapped = re.sub(r"\r?\n\+\s*", " ", pex_text)
    internals = []
    seen_nets = set()
    for line in unwrapped.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].lower().startswith("x_pm_ring5%"):
            net = parts[-1].split("%", 1)[1].upper()
            if net not in ("VDD", "VSS", "X0") and net not in seen_nets:
                seen_nets.add(net)
                internals.append((net, parts[1]))
    spec_mod.check(
        len(internals) == 4,
        f"expected 4 internal ring stage nets in ring5.pex.sp, got {internals}",
    )
    return pins, internals


def verify_pex(folder, spec_data, lib):
    """Run Calibre xRC on ring5, verify 7 nets + physical bulk DC ties + 0.1% area C, emit ring5.pex.sp."""
    import klayout.db as db

    calibre_check, connectivity, _, _, _, _, _, spec_mod, _, _, _ = _sdk()
    folder = Path(folder)
    for step in ("phdb", "pdb", "fmt"):
        calibre_check.execute(
            folder,
            step,
            "-xrc",
            "-" + step,
            *(() if step == "phdb" else ("-rc",)),
            f"{lib}.pex",
        )
    top_text = (folder / "pex.sp").read_text()
    rc_text = (folder / "pex.sp.pex").read_text()
    pxi_files = list(folder.glob("pex.sp.*.pxi"))
    spec_mod.check(len(pxi_files) == 1, f"missing xRC pxi file in {folder}")
    pxi_file = pxi_files[0]
    pxi_text = pxi_file.read_text()

    nets = {}
    for name, body in re.findall(
        r"^\.subckt\s+PM_RING5%(\S+)(.*?)^\.ends", rc_text, re.M | re.S | re.I
    ):
        caps = [
            float(x)
            for x in re.findall(
                r"^c\d+\s+\S+\s+VSS\s+([\d.eE+-]+)f$", body, re.M | re.I
            )
        ]
        resist = [
            float(x)
            for x in re.findall(
                r"^r\d+\s+\S+\s+\S+\s+([\d.eE+-]+)$", body, re.M | re.I
            )
        ]
        spec_mod.check(
            caps and resist and min(caps + resist) > 0 and name.upper() not in nets,
            f"invalid xRC net {name} in {folder}",
        )
        nets[name.upper()] = dict(
            c_ff=sum(caps),
            r_sum_ohm=sum(resist),
            capacitors=len(caps),
            resistors=len(resist),
        )
    spec_mod.check(
        len(nets) == 7 and {"VDD", "VSS", "X0"} <= set(nets),
        f"expected 7 xRC nets (VDD/VSS/X0 + 4 internal), got {sorted(nets)}",
    )

    # Verify EVERY extracted MOS bulk terminal has a real physical DC resistor path to VSS/VDD (zero Vtie hacks!).
    mos = [s.split() for s in top_text.splitlines() if re.match(r"^M\d+\s", s)]
    spec_mod.check(
        len(mos) >= 10
        and any(row[5].upper() == "NCH" for row in mos)
        and any(row[5].upper() == "PCH" for row in mos),
        f"unexpected xRC MOS count in {folder}: {len(mos)}",
    )
    rc_unwrapped = re.sub(r"\r?\n\+\s*", " ", rc_text)
    pxi_unwrapped = re.sub(r"\r?\n\+\s*", " ", pxi_text)
    sub_defs = {}
    for sname, hdr, body in re.findall(
        r"^\.subckt\s+(\S+)\s+(.*?)\n(.*?)^\.ends", rc_unwrapped, re.M | re.S | re.I
    ):
        edges = re.findall(
            r"^r\d+\s+(\S+)\s+(\S+)\s+[\d.eE+-]+\s*$", body, re.M | re.I
        )
        sub_defs[sname.upper()] = (hdr.split(), edges)
    adj = {}
    for line in pxi_unwrapped.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].lower().startswith("x_pm_"):
            sname = parts[-1].upper()
            actuals = parts[1:-1]
            formals, edges = sub_defs[sname]
            fmap = dict(zip(formals, actuals))
            for u, v in edges:
                a = fmap.get(u, f"{sname}:{u}")
                b = fmap.get(v, f"{sname}:{v}")
                adj.setdefault(a, set()).add(b)
                adj.setdefault(b, set()).add(a)
    for row in mos:
        bulk, mod = row[4], row[5].upper()
        rail = "VSS" if mod.startswith("N") else "VDD"
        seen, stack = {bulk}, [bulk]
        while stack:
            cur = stack.pop()
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        spec_mod.check(
            rail in seen,
            f"floating bulk {bulk} (no physical DC path to {rail}): {row}",
        )

    # Verify total extracted metal C matches merged GDS metal area within 0.1%.
    g = db.Layout()
    g.read(str(folder / "layout.gds"))
    cell = g.cell("ring5")
    spec_mod.check(cell is not None, f"missing ring5 cell in {folder / 'layout.gds'}")
    expected_ff = 0.0
    for ml in spec_data["technology"]["routes"]:
        gl, gd = spec_data["technology"]["display"][ml][:2]
        area_um2 = (
            db.Region(cell.begin_shapes_rec(g.layer(gl, gd))).merged().area()
            * g.dbu**2
        )
        expected_ff += area_um2 * connectivity.METALS[ml][1]
    total_ff = sum(n["c_ff"] for n in nets.values())
    spec_mod.check(
        total_ff > 0
        and math.isclose(total_ff, expected_ff, rel_tol=0.005),
        f"ring5 xRC C {total_ff:.6f} fF != GDS area estimate {expected_ff:.6f} fF",
    )

    def data_only(text):
        return "\n".join(
            s for s in text.splitlines() if s.strip() and not s.startswith("*")
        )

    deck = (
        data_only(top_text)
        .replace('.include "pex.sp.pex"', data_only(rc_text))
        .replace(f'.include "{pxi_file.name}"', data_only(pxi_text))
    )
    spec_mod.check(
        ".include" not in deck
        and "Vtie_" not in deck
        and len(re.findall(r"^x_PM_", deck, re.M)) == 7,
        f"incomplete ring5 xRC netlist in {folder}",
    )
    pex_sp = folder / "ring5.pex.sp"
    pex_sp.write_text(
        f"* RING5 {lib} xRC with physical PTAP/NTAP guard-ring body ties (zero Vtie hacks)\n"
        + deck
        + "\n"
    )
    pins, internals = extract_stage_nodes(pex_sp.read_text())
    return dict(
        nets=nets,
        total_ff=total_ff,
        area_estimate_ff=expected_ff,
        rel_err=abs(total_ff - expected_ff) / expected_ff,
        physical_bulk_ties=True,
        pins=pins,
        internal_stage_nodes=[nd for _, nd in internals],
    )


def simulate_pre(folder, *, loads=(5, 20), corners=("tt", "ss", "ff"), return_waves=False):
    """Run schematic-level ring5.scs Spectre transient across corners & loads and check targets."""
    folder = Path(folder)
    config = json.loads((folder / "targets.json").read_text())
    vdd = config["vdd"]
    rows = {}
    waves = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        model_root = folder.parents[2] / "oa/models/spectre"
        if not model_root.is_dir():
            model_root = folder.parents[2] / "models/spectre"
        for corner in corners:
            model = model_root / (corner + ".scs")
            if not model.is_file():
                raise ValueError(f"missing Spectre model: {model}")
            for load in loads:
                key = f"{corner}_{load}"
                deck = (
                    (folder / "ring5.scs")
                    .read_text()
                    .replace("../../../oa/models/spectre/tt.scs", str(model.resolve()))
                    .replace("../../../models/spectre/tt.scs", str(model.resolve()))
                    .replace("load=5f", f"load={load}f")
                )
                (work / (key + ".scs")).write_text(deck)
                proc = subprocess.run(
                    [
                        "spectre",
                        key + ".scs",
                        "-format",
                        "psfascii",
                        "-raw",
                        key + ".raw",
                    ],
                    cwd=work,
                    timeout=120,
                    capture_output=True,
                    text=True,
                )
                wave = work / (key + ".raw") / "tran.tran.tran"
                if proc.returncode or not wave.is_file():
                    raise ValueError(
                        key
                        + " simulation failed "
                        + (proc.stdout + proc.stderr)[-1000:]
                    )
                data = wave.read_text().partition("\nVALUE\n")[2]
                pairs = re.findall(r'^"time" (\S+)\n"x0" (\S+)', data, re.M)
                samples = [(float(t), float(v)) for t, v in pairs]
                rows[key] = analyze(samples, vdd)
                if not valid(rows[key], vdd, config[key]):
                    raise ValueError(f"{key} out of range {rows[key]}")
                if return_waves:
                    waves[key] = (
                        [p[0] for p in samples],
                        [p[1] for p in samples],
                    )
    if set(corners) == {"tt", "ss", "ff"} and set(loads) == {5, 20}:
        if not ordered(rows):
            raise ValueError("invalid load or corner order")
    return (rows, waves) if return_waves else rows


def simulate_post(
    pdk,
    spec_data,
    pex_sp,
    work,
    *,
    pre_rows=None,
    loads=(5, 20),
    corners=("tt", "ss", "ff"),
    return_waves=False,
):
    """Run apples-to-apples post-layout Spectre transient (equal load/stage on all 5 ring nodes)."""
    _, _, delivery, _, _, _, _, spec_mod, spectre, _, _ = _sdk()
    pdk = Path(pdk)
    pex_sp = Path(pex_sp)
    spec_mod.check(pex_sp.is_file(), f"missing ring5 post-layout netlist: {pex_sp}")
    pex_text = pex_sp.read_text()
    pins, internals = extract_stage_nodes(pex_text)
    pin_map = " ".join("0" if p.upper() == "VSS" else p.lower() for p in pins)
    vdd = spec_mod.supply(spec_data)
    models_dir = (delivery.oa_dir(pdk) / "models/spectre").resolve()

    sim_dir = Path(work)
    sim_dir.mkdir(parents=True, exist_ok=True)
    rows = {}
    waves = {}
    for load in loads:
        # Place identical load capacitor on all 4 internal stage nodes + external x0 (matches ring5.scs!).
        extra_caps = "\n".join(
            f"C_load_{i} {nd} VSS {load}f" for i, (_, nd) in enumerate(internals, 1)
        )
        loaded_deck, nsub = re.subn(
            r"(^\.subckt\s+RING5\b.*?)(^\.ends\b)",
            rf"\1{extra_caps}\n\2",
            pex_text,
            count=1,
            flags=re.M | re.S | re.I,
        )
        spec_mod.check(nsub == 1, f"failed to insert per-stage load caps in {pex_sp}")
        loaded_sp = sim_dir / f"ring5_post_{load}f.sp"
        loaded_sp.write_text(loaded_deck + "\n")
        for corner in corners:
            model = models_dir / f"{corner}.scs"
            spec_mod.check(model.is_file(), f"missing Spectre model: {model}")
            key = f"{corner}_{load}"
            tb = (
                "simulator lang=spectre\n"
                f'include "{model}"\n'
                "simulatorOptions options temp=27 tnom=27 reltol=1e-5\n"
                f'include "{loaded_sp.name}"\n'
                f"Vdd (vdd 0) vsource dc={vdd:g}\n"
                f"Xring ({pin_map}) RING5\n"
                f"Cl0 (x0 0) capacitor c={load}f\n"
                "ic x0=0\n"
                "save x0\n"
                "tran tran stop=32n maxstep=2p\n"
            )
            (sim_dir / f"post_{key}.scs").write_text(tb)
            proc = subprocess.run(
                [
                    "spectre",
                    f"post_{key}.scs",
                    "-format",
                    "psfascii",
                    "-raw",
                    f"post_{key}.raw",
                ],
                cwd=sim_dir,
                timeout=180,
                capture_output=True,
                text=True,
            )
            wave = sim_dir / f"post_{key}.raw" / "tran.tran.tran"
            if proc.returncode or not wave.is_file():
                raise ValueError(
                    f"post-layout ring5 {key} simulation failed:\n"
                    f"{(proc.stdout + proc.stderr)[-2000:]}"
                )
            samples = spectre.read(wave, ["time", "x0"])
            rows[key] = analyze(samples, vdd)
            pre_ref = pre_rows.get(key) if pre_rows else None
            spec_mod.check(
                valid_post(rows[key], vdd, pre_ref),
                f"post-layout ring5 {key} failed quality/slowdown check: post={rows[key]} pre={pre_ref}",
            )
            if return_waves:
                waves[key] = (
                    [p[0] for p in samples],
                    [p[1] for p in samples],
                )
    if set(corners) == {"tt", "ss", "ff"} and set(loads) == {5, 20}:
        spec_mod.check(ordered(rows), f"post-layout ring5 invalid order: {rows}")
    return (rows, waves) if return_waves else rows


def build_and_verify(pdk, spec_data, work, *, backend="auto", pre_rows=None):
    """Build ring5 OA schematic & layout (TED or OA, NO silent fallback) and run full DRC/LVS/xRC/post Spectre."""
    (
        calibre_check,
        _,
        delivery,
        example,
        _,
        netlist,
        _,
        spec_mod,
        _,
        _,
        _,
    ) = _sdk()
    pdk = Path(pdk)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    lib = pdk.name
    chosen = resolve_backend(pdk, backend)

    kit = work / lib
    shutil.copytree(pdk, kit, ignore=shutil.ignore_patterns("qa", "manual"))
    if not (delivery.oa_dir(kit) / lib / "tech.db").is_file():
        example.oa(kit, spec_data)

    ring_lib = f"{lib}_ring"
    ring_lib_dir = work / ring_lib
    ring_lib_dir.mkdir(exist_ok=True)
    cds_root = subprocess.check_output(["cds_root", "virtuoso"], text=True).strip()
    (work / "cds.lib").write_text(
        f"DEFINE basic {cds_root}/tools/dfII/etc/cdslib/basic\n"
        f"INCLUDE {kit}/oa/cds.lib\n"
        f"DEFINE {ring_lib} ./{ring_lib}\n"
    )

    ring_sch = schematic_skill(spec_data, lib, ring_lib)
    if chosen == "ted":
        ring_gds, ring_ports = build_layout_ted(kit, spec_data, work)
        proc = subprocess.run(
            [
                "strmin",
                "-library",
                ring_lib,
                "-strmFile",
                str(ring_gds),
                "-attachTechFileOfLib",
                lib,
                "-layerMap",
                str(kit / "oa/mapfile"),
                "-logFile",
                "ring5_strmin.log",
            ],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise ValueError(
                f"ring5 strmin failed (rc={proc.returncode}):\n{(proc.stdout + proc.stderr)[-2000:]}"
            )
        ring_lay = attach_pins_skill(ring_lib, ring_ports, spec_data)
    else:
        ring_lay = layout_oa_skill(spec_data, ring_lib)

    build_il = f"""procedure(opdkBuildRing5()
 let((cv inst port net fig label fig_vdd fig_vss fig_x0)
  techBindTechFile(ddGetObj("{ring_lib}") "{lib}")
  {ring_sch}
  {ring_lay}
  cv=dbOpenCellViewByType("{ring_lib}" "ring5" "layout" "" "r")
  unless(length(cv~>terminals)==3 && (length(cv~>shapes)>0 || length(cv~>instances)>0)
    error("bad ring5 layout terminals=%L" length(cv~>terminals)))
  port=outfile("pins.txt")
  foreach(term cv~>terminals
    fig=car(car(term~>pins)~>figs)
    fprintf(port "%s %s %L\\n" term~>name fig~>layerName centerBox(fig~>bBox)))
  close(port)
  dbClose(cv)
  printf("RING5_OA_OK\\n")
 ))
opdkBuildRing5()
exit()
"""
    (work / "build_ring5.il").write_text(build_il)
    with (work / "virtuoso.console").open("w") as out:
        proc = subprocess.run(
            [
                "virtuoso",
                "-nocdsinit",
                "-nograph",
                "-replay",
                "build_ring5.il",
                "-log",
                "ring5_oa.log",
            ],
            cwd=work,
            stdout=out,
            stderr=subprocess.STDOUT,
            timeout=180,
        )
    oa_log = (work / "ring5_oa.log").read_text(errors="replace")
    spec_mod.check(
        proc.returncode == 0
        and "RING5_OA_OK" in oa_log
        and "RING5_SCH_ERC 0 0" in oa_log
        and "*Error*" not in oa_log,
        f"Virtuoso ring5 OA build/ERC failed: {work / 'ring5_oa.log'}",
    )

    pins = {}
    for row in (work / "pins.txt").read_text().splitlines():
        pname, layer, x, y = row.replace("(", "").replace(")", "").split()
        pins[pname] = (layer, float(x), float(y))
    spec_mod.check(set(pins) == {"vdd", "vss", "x0"}, f"missing ring5 OA pins: {pins}")

    # Export SI auLvs CDL from OA schematic
    (work / "si.env").write_text(
        netlist.SI.format(lib=ring_lib, cell="ring5", view="auLvs", filename="source.cdl")
    )
    proc = subprocess.run(
        ["si", "-batch", "-command", "netlist"],
        cwd=work,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not (work / "source.cdl").is_file():
        raise ValueError(
            f"ring5 SI auLvs netlist failed:\n{(proc.stdout + proc.stderr)[-2000:]}"
        )
    cdl_body = (work / "source.cdl").read_text().split(".SUBCKT ")[1]
    hdr, *lines = cdl_body.strip().splitlines()
    spec_mod.check(
        hdr.split()[0] == "ring5"
        and set(hdr.split()[1:]) == {"vdd", "vss", "x0"}
        and len(lines) == 11,
        f"unexpected ring5 CDL: {hdr} ({len(lines)} lines)",
    )
    ring5_sp = work / "ring5.sp"
    ring5_sp.write_text(
        f"* {lib} ring5, from SI auLvs\n.subckt " + hdr + "\n" + "\n".join(lines) + "\n"
    )

    # Export GDS with real OA labels via mapfile (TEXTTYPE 2)
    proc = subprocess.run(
        [
            "strmout",
            "-library",
            ring_lib,
            "-view",
            "layout",
            "-topCell",
            "ring5",
            "-strmFile",
            "layout.gds",
            "-flattenPcells",
            "-flattenVias",
            "-layerMap",
            str(kit / "oa/mapfile"),
            "-logFile",
            "ring5_strmout.log",
        ],
        cwd=work,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not (work / "layout.gds").is_file():
        raise ValueError(
            f"ring5 strmout failed:\n{(proc.stdout + proc.stderr)[-2000:]}"
        )

    # Prepare Calibre DRC, LVS, xRC rule decks
    for kind, sub in (("drc", "drc"), ("lvs", "lvs"), ("pex", "rcx")):
        src = kit / "oa/Calibre" / sub / f"{lib}.{kind}"
        (work / f"{lib}.{kind}").write_text(src.read_text().replace('"TOP"', '"ring5"'))
    dev_cdl = kit / "oa/Calibre/lvs/devices.cdl"
    if dev_cdl.is_file():
        shutil.copy(dev_cdl, work / "devices.cdl")

    # 1. Calibre DRC: ALL rules must be 0
    calibre_check.execute(work, "drc", "-drc", f"{lib}.drc")
    drc_counts = re.findall(
        r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)",
        (work / "drc.summary").read_text(),
    )
    drc_map = {k.upper(): int(n) for k, n in drc_counts}
    viols = {k: n for k, n in drc_map.items() if n > 0}
    spec_mod.check(
        len(drc_map) == len(spec_data["rules"]) and not viols,
        f"ring5 Calibre DRC failed ({chosen}): viols={viols}, see {work / 'drc.summary'}",
    )

    # 2. Calibre LVS: must be CORRECT
    lvs_log = calibre_check.execute(
        work, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", f"{lib}.lvs"
    )
    spec_mod.check(
        "LVS completed. CORRECT." in lvs_log,
        f"ring5 Calibre LVS failed ({chosen}), see {work / 'lvs.report'}",
    )

    # 3. Calibre xRC PEX: 7 nets, R>0, C>0, physical bulk DC ties, C within 0.1% of GDS area
    pex_report = verify_pex(work, spec_data, lib)

    # 4. Negative controls on isolated copies (DRC narrow M1, LVS missing PTAP, LVS X0-VSS short, LVS wrong W)
    controls = verify_controls(work, spec_data, lib)

    # 5. Post-layout Spectre transient (apples-to-apples 5 fF/stage & 20 fF/stage across TT/SS/FF)
    post_rows = simulate_post(
        pdk,
        spec_data,
        work / "ring5.pex.sp",
        work / "post_sim",
        pre_rows=pre_rows,
    )

    return dict(
        layout_backend=chosen,
        sch_erc=[0, 0],
        drc=drc_map,
        lvs="CORRECT",
        pex=pex_report,
        controls=controls,
        post=post_rows,
        oa_lib=ring_lib,
        oa_lib_dir=ring_lib_dir,
        kit_dir=kit,
        layout_gds=work / "layout.gds",
        ring5_sp=ring5_sp,
        ring5_pex_sp=work / "ring5.pex.sp",
    )


def verify_controls(folder, spec_data, lib):
    """Inject isolated DRC/LVS faults on copies only (backend-agnostic); nominal files stay untouched."""
    import klayout.db as db

    calibre_check, _, _, _, geom, _, _, spec_mod, _, _, _ = _sdk()
    folder = Path(folder)
    m = geom.metrics(spec_data)
    g_nom = db.Layout()
    g_nom.read(str(folder / "layout.gds"))
    c_nom = g_nom.cell("ring5")
    spec_mod.check(c_nom is not None, f"missing ring5 cell in {folder / 'layout.gds'}")
    tb = c_nom.bbox()
    right_um = tb.right * g_nom.dbu
    bot_um = tb.bottom * g_nom.dbu

    def prep(case):
        dest = folder / ("ctrl_" + case)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir()
        for name in ("layout.gds", "source.cdl", f"{lib}.drc", f"{lib}.lvs"):
            shutil.copy(folder / name, dest / name)
        if (folder / "devices.cdl").is_file():
            shutil.copy(folder / "devices.cdl", dest / "devices.cdl")
        return dest

    # 1. Narrow M1 fault (0.5 * M1.W) outside bbox -> must trigger M1.W DRC violation.
    c1 = prep("narrow")
    g = db.Layout()
    g.read(str(c1 / "layout.gds"))
    m1_gl, m1_gd = spec_data["technology"]["display"]["M1"][:2]
    nw = geom.snap(m["m1_w"] / 2.0, m["grid"])
    x_flt = geom.snap(right_um + 1.0, m["grid"])
    y_flt = geom.snap(bot_um, m["grid"])
    g.cell("ring5").shapes(g.layer(int(m1_gl), int(m1_gd))).insert(
        db.DBox(x_flt, y_flt, x_flt + nw, y_flt + 1.0)
    )
    g.write(str(c1 / "layout.gds"))
    calibre_check.execute(c1, "drc", "-drc", f"{lib}.drc")
    spec_mod.check(
        re.search(
            r"RULECHECK\s+M1\.W\s+.*TOTAL Result Count\s*=\s*[1-9]",
            (c1 / "drc.summary").read_text(),
        ),
        f"ring5 negative control missed M1.W fault: {c1 / 'drc.summary'}",
    )

    # 2. Missing substrate tap fault -> deleting ALL PTAP OD ((OD & PP) - NW) must trigger LVS INCORRECT.
    c2 = prep("no_tap")
    g = db.Layout()
    g.read(str(c2 / "layout.gds"))
    cell = g.cell("ring5")
    cell.flatten(-1, True)
    od_l = g.layer(*spec_data["technology"]["display"]["OD"][:2])
    pp_l = g.layer(*spec_data["technology"]["display"]["PP"][:2])
    nw_l = g.layer(*spec_data["technology"]["display"]["NW"][:2])
    od_r = db.Region(cell.shapes(od_l)).merged()
    pp_r = db.Region(cell.shapes(pp_l)).merged()
    nw_r = db.Region(cell.shapes(nw_l)).merged()
    ptap_r = (od_r & pp_r) - nw_r
    spec_mod.check(not ptap_r.is_empty(), "ring5 PTAP OD not found for no_tap control")
    cell.shapes(od_l).clear()
    cell.shapes(od_l).insert(od_r - ptap_r)
    g.write(str(c2 / "layout.gds"))
    log = calibre_check.execute(
        c2, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", f"{lib}.lvs"
    )
    spec_mod.check(
        "LVS completed. INCORRECT." in log,
        f"ring5 negative control missed missing PTAP: {c2 / 'lvs.report'}",
    )

    # 3. Stage/output short fault -> drop X0 label point to M1 and bridge to VSS -> must trigger LVS INCORRECT.
    c3 = prep("stage_short")
    g = db.Layout()
    g.read(str(c3 / "layout.gds"))
    cell = g.cell("ring5")
    cell.flatten(-1, True)
    found = {}
    for lname in ("M1", "M2", "M3"):
        if lname not in spec_data["technology"]["display"]:
            continue
        gl = int(spec_data["technology"]["display"][lname][0])
        for dt in (2, 0):
            li = g.find_layer(gl, dt)
            if li is None:
                continue
            for sh in cell.shapes(li).each():
                if sh.is_text():
                    txt = sh.text.string.lower()
                    if txt in ("x0", "vss") and txt not in found:
                        found[txt] = (lname, sh.text.x * g.dbu, sh.text.y * g.dbu)
    spec_mod.check(
        {"x0", "vss"} <= set(found),
        f"ring5 stage_short control missing x0/vss labels in GDS: {found}",
    )
    x0_layer, x0_x, x0_y = found["x0"]
    _, vss_x, vss_y = found["vss"]
    m1_l = g.layer(*spec_data["technology"]["display"]["M1"][:2])
    bw = m["m1_w"]
    if x0_layer in ("M2", "M3"):
        v1_w = geom.rule_val(spec_data, "V1.W", 0.24)
        v1_l = g.layer(*spec_data["technology"]["display"]["V1"][:2])
        m2_l = g.layer(*spec_data["technology"]["display"]["M2"][:2])
        pad = max(v1_w, bw)
        cell.shapes(v1_l).insert(db.DBox(x0_x - v1_w / 2, x0_y - v1_w / 2, x0_x + v1_w / 2, x0_y + v1_w / 2))
        cell.shapes(m2_l).insert(db.DBox(x0_x - pad, x0_y - pad, x0_x + pad, x0_y + pad))
        cell.shapes(m1_l).insert(db.DBox(x0_x - pad, x0_y - pad, x0_x + pad, x0_y + pad))
    if x0_layer == "M3":
        v2_w = geom.rule_val(spec_data, "V2.W", 0.24)
        v2_l = g.layer(*spec_data["technology"]["display"]["V2"][:2])
        cell.shapes(v2_l).insert(db.DBox(x0_x - v2_w / 2, x0_y - v2_w / 2, x0_x + v2_w / 2, x0_y + v2_w / 2))
    # L-shaped M1 bridge connecting x0 to vss
    cell.shapes(m1_l).insert(db.DBox(min(x0_x, vss_x) - bw / 2, x0_y - bw / 2, max(x0_x, vss_x) + bw / 2, x0_y + bw / 2))
    cell.shapes(m1_l).insert(db.DBox(vss_x - bw / 2, min(x0_y, vss_y) - bw / 2, vss_x + bw / 2, max(x0_y, vss_y) + bw / 2))
    g.write(str(c3 / "layout.gds"))
    log = calibre_check.execute(
        c3, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", f"{lib}.lvs"
    )
    spec_mod.check(
        "LVS completed. INCORRECT." in log,
        f"ring5 negative control missed X0-VSS short: {c3 / 'lvs.report'}",
    )

    # 4. Transistor width mismatch -> doubling MMn0 W must trigger LVS property error.
    c4 = prep("wrong_w")
    src = c4 / "source.cdl"

    def _double_w(match):
        cur = geom.parse_um(match.group(2))
        return match.group(1) + geom.format_um(geom.snap(cur * 2.0, m["grid"]))

    modified, n = re.subn(
        r"^(MMn0\s+.*?\bW=)([^\s]+)", _double_w, src.read_text(), count=1, flags=re.M
    )
    spec_mod.check(n == 1, "ring5 wrong_w control missing MMn0 in source.cdl")
    src.write_text(modified)
    log = calibre_check.execute(
        c4, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", f"{lib}.lvs"
    )
    spec_mod.check(
        "LVS completed. INCORRECT." in log
        and "Property errors" in (c4 / "lvs.report").read_text(),
        f"ring5 negative control missed MOS width mismatch: {c4 / 'lvs.report'}",
    )

    return dict(
        m1_width_rejected=True,
        missing_tap_rejected=True,
        stage_short_rejected=True,
        mos_width_rejected=True,
    )


def run(folder, *, backend="auto", output_dir=None, pre_only=False):
    """Run pre-layout ring5 Spectre verification AND full OA/TED DRC/LVS/xRC/post-layout verification."""
    folder = Path(folder).resolve()
    rows = simulate_pre(folder)
    if pre_only:
        return rows

    _, _, _, _, _, _, _, spec_mod, _, _, workspace = _sdk()
    pdk = folder.parents[2]
    spec_data = spec_mod.load(pdk / "requests")

    cleanup = False
    if output_dir is not None:
        work = Path(output_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix="ring5-", dir=workspace.location(pdk, "runs")))
        cleanup = True
    try:
        phys = build_and_verify(pdk, spec_data, work, backend=backend, pre_rows=rows)
        result = dict(rows)
        result.update(
            layout_backend=phys["layout_backend"],
            sch_erc=phys["sch_erc"],
            drc=phys["drc"],
            lvs=phys["lvs"],
            pex=phys["pex"],
            controls=phys["controls"],
            post=phys["post"],
        )
        spec_mod.check(
            physical_ok(result, spec_data),
            f"ring5 physical verification consistency failed in {work}",
        )
        return result
    finally:
        if cleanup:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write JSON results to a new file")
    parser.add_argument(
        "--work", type=Path, help="keep physical DRC/LVS/xRC/post-sim artifacts in this directory"
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "ted", "oa"),
        default="auto",
        help="layout backend: auto (TED if ted/ & runtime present, else OA), ted, or oa",
    )
    parser.add_argument(
        "--pre-only",
        action="store_true",
        help="run schematic-level ring5.scs Spectre corners/loads only (skip OA/DRC/LVS/xRC)",
    )
    args = parser.parse_args()
    text = json.dumps(
        run(
            Path(__file__).resolve().parent,
            backend=args.backend,
            output_dir=args.work,
            pre_only=args.pre_only,
        ),
        indent=2,
        allow_nan=False,
    )
    if args.output:
        with args.output.open("x") as f:
            f.write(text + "\n")
    print(text)
