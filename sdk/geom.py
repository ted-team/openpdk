"""Rule-driven layout geometry shared by SKILL PCells, gate verification, and fixtures."""
import math
import re
from .spec import check

_SI_TO_UM = {
    "a": 1e-12,
    "f": 1e-9,
    "p": 1e-6,
    "n": 1e-3,
    "u": 1.0,
    "m": 1e3,
}
_NUM_RE = re.compile(
    r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?([afpnum])?$"
)


def snap(value, grid):
    """Snap value to manufacturing grid using exact round-half-away-from-zero."""
    q = value / grid
    n = math.floor(abs(q) + 0.5 + 1e-9)
    return round((n if q >= 0 else -n) * grid, 9)


def skill_snap(expr, grid):
    """Emit SKILL round-half-away-from-zero grid snap matching geom.snap()."""
    return (
        f"round(let((_q) _q=float({expr}) / {grid:g} "
        f"if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * {grid:g}"
    )


def skill_parse_um(expr):
    """Emit self-contained SKILL expression parsing SI strings or micron numbers."""
    return (
        f"let((_s _v) if(stringp({expr}) then "
        f'_s=pcreReplace(pcreCompile("^\\\\s+|\\\\s+$") {expr} "" 0) '
        f'unless(pcreMatchp("^[+-]?([0-9]+(\\\\.[0-9]*)?|\\\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) '
        f'error("Invalid numeric value: %L" {expr})) '
        f"_v=cdfParseFloatString(_s) "
        f'unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" {expr})) '
        f'cond((pcreMatchp("[afpnum]$" _s) _v*1e6) '
        f'(pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) '
        f"(t float(_v))) "
        f"else "
        f'unless(numberp({expr}) && {expr} == {expr} && abs({expr}) < 1e300 '
        f'error("Invalid numeric value: %L" {expr})) '
        f"_v=float({expr}) "
        f"if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))"
    )


def rule_val(spec, key, default):
    rule = spec["rules"].get(key)
    return float(rule[-1]) if rule and isinstance(rule[-1], (int, float)) else float(default)


def metrics(spec):
    """Derive all PCell and tap layout dimensions cleanly from the PDK's own rules."""
    tech = spec.get("technology", {})
    grid = float(tech.get("grid_um", 0.005))
    po_w = rule_val(spec, "PO.W", 0.18)
    po_s = rule_val(spec, "PO.S", 0.25)
    od_w = rule_val(spec, "OD.W", 0.22)
    od_s = rule_val(spec, "OD.S", 0.28)
    ct_w = rule_val(spec, "CT.W", 0.20)
    ct_s = rule_val(spec, "CT.S", 0.24)
    od_enc_ct = rule_val(spec, "OD.ENC.CT", 0.08)
    po_enc_ct = rule_val(spec, "PO.ENC.CT", 0.08)
    m1_enc_ct = rule_val(spec, "M1.ENC.CT", 0.06)
    po_s_ct = rule_val(spec, "PO.S.CT", 0.16)
    po_ext_od = rule_val(spec, "PO.EXT.OD", 0.22)
    od_ext_po = rule_val(spec, "OD.EXT.PO", 0.42)
    m1_w = rule_val(spec, "M1.W", 0.24)
    m1_s = rule_val(spec, "M1.S", 0.24)
    np_enc_od = rule_val(spec, "NP.ENC.OD", 0.18)
    pp_enc_od = rule_val(spec, "PP.ENC.OD", 0.18)
    nw_enc_od = rule_val(spec, "NW.ENC.OD", 0.40)
    nw_s_od = rule_val(spec, "NW.S.OD", 0.40)
    res_s_ct = rule_val(spec, "RES.S.CT", 0.22)
    res_w = rule_val(spec, "RES.W", 0.40)

    ct_pitch = snap(ct_w + ct_s, grid)
    bar_w = snap(max(m1_w, ct_w + 2 * m1_enc_ct), grid)
    sd_end = snap(max(od_ext_po, od_enc_ct + ct_w + po_s_ct), grid)
    # Keep inner shared S/D clean for gate-to-CT, poly-to-poly, and adjacent M1 bar spacing.
    min_sd_mid_m1 = snap(bar_w + m1_s - po_w, grid)
    sd_mid = snap(max(po_s, 2 * po_s_ct + ct_w, min_sd_mid_m1), grid)
    # Enforce symmetric half-pitch on grid for clean center contact placement.
    if abs((sd_mid / 2) / grid - round((sd_mid / 2) / grid)) > 1e-6:
        sd_mid = snap(sd_mid + grid, grid)
    # Ensure outer S/D contact center and bar edges stay on grid.
    ct_end_center = snap(od_enc_ct + ct_w / 2, grid)
    if ct_end_center - ct_w / 2 < od_enc_ct - 1e-9:
        ct_end_center = snap(ct_end_center + grid, grid)
    if sd_end - (ct_end_center + ct_w / 2) < po_s_ct - 1e-9:
        sd_end = snap(ct_end_center + ct_w / 2 + po_s_ct, grid)
    # Also ensure outer bar does not clash with gate-adjacent M1 bar at minimum L.
    if sd_end + po_w + sd_mid / 2 - ct_end_center < bar_w + m1_s - 1e-9:
        sd_end = snap(bar_w + m1_s - po_w - sd_mid / 2 + ct_end_center, grid)
    if 2 * (sd_end - ct_end_center) + po_w < bar_w + m1_s - 1e-9:
        sd_end = snap((bar_w + m1_s - po_w) / 2 + ct_end_center, grid)
    min_wf = snap(max(od_w, ct_w + 2 * od_enc_ct), grid)
    min_res_w = snap(max(po_w, ct_w + 2 * po_enc_ct), grid)
    res_head = snap(res_s_ct + ct_w + po_enc_ct, grid)
    res_ct_off = snap(res_s_ct + ct_w / 2, grid)
    imp_enc = snap(max(np_enc_od, pp_enc_od), grid)
    # MOM finger pitch scaled safely above max routing metal width and spacing.
    routes = tech.get("routes", {})
    metal_names = [m for m in ("M1", "M2", "M3", "M4") if m in spec["layers"]]
    max_mw = max((rule_val(spec, m + ".W", 0.28) for m in metal_names), default=0.4)
    max_ms = max((rule_val(spec, m + ".S", 0.28) for m in metal_names), default=0.4)
    # Keep 0.4 um nominal finger width/gap for 180 nm mini; scale for finer nodes.
    mom_fw = snap(max(max_mw, max_ms, 0.4 if po_w >= 0.15 else 0.0), grid)
    if mom_fw <= 0:
        mom_fw = snap(max(max_mw, max_ms), grid)
    # Ensure via fits inside MOM bus with metal enclosure.
    for vname in ("V1", "V2", "V3"):
        if vname in spec["layers"]:
            vw = rule_val(spec, vname + ".W", 0.24)
            v_enc = max(
                rule_val(spec, f"M{vname[1:]}.ENC.{vname}", 0.06),
                rule_val(spec, f"M{int(vname[1:])+1}.ENC.{vname}", 0.06),
            )
            mom_fw = snap(max(mom_fw, vw + 2 * v_enc), grid)
    return dict(
        grid=grid,
        po_w=po_w,
        po_s=po_s,
        od_w=od_w,
        od_s=od_s,
        ct_w=ct_w,
        ct_s=ct_s,
        ct_pitch=ct_pitch,
        od_enc_ct=od_enc_ct,
        po_enc_ct=po_enc_ct,
        m1_enc_ct=m1_enc_ct,
        po_s_ct=po_s_ct,
        po_ext_od=po_ext_od,
        od_ext_po=od_ext_po,
        m1_w=m1_w,
        m1_s=m1_s,
        bar_w=bar_w,
        sd_end=sd_end,
        sd_mid=sd_mid,
        ct_end_center=ct_end_center,
        min_wf=min_wf,
        min_res_w=min_res_w,
        res_s_ct=res_s_ct,
        res_w=res_w,
        res_head=res_head,
        res_ct_off=res_ct_off,
        np_enc_od=np_enc_od,
        pp_enc_od=pp_enc_od,
        imp_enc=imp_enc,
        nw_enc_od=nw_enc_od,
        nw_s_od=nw_s_od,
        mom_fw=mom_fw,
        mom_pitch=snap(2 * mom_fw, grid),
        has_implants="NP" in spec["layers"] and "PP" in spec["layers"],
        metals=metal_names,
        routes=list(routes),
    )


def parse_um(value):
    """Parse SI string (e.g. '1u', '1000u', '1m', '28n', '4e-6') or numeric micron value."""
    if isinstance(value, bool):
        raise ValueError(f"Invalid numeric value: {value!r}")
    if isinstance(value, (int, float)):
        v = float(value)
        if not math.isfinite(v):
            raise ValueError(f"Invalid numeric value: {value!r}")
        return v * 1e6 if 0 < abs(v) < 1e-2 else v
    s = str(value).strip()
    match = _NUM_RE.match(s)
    if not match:
        raise ValueError(f"Invalid numeric value: {value!r}")
    suffix = match.group(1)
    if suffix is not None:
        v = float(s[:-1]) * _SI_TO_UM[suffix]
        if not math.isfinite(v):
            raise ValueError(f"Invalid numeric value: {value!r}")
        return v
    v = float(s)
    if not math.isfinite(v):
        raise ValueError(f"Invalid numeric value: {value!r}")
    if ("e" in s or "E" in s) and 0 < abs(v) < 1e-2:
        return v * 1e6
    return v


def format_um(um):
    """Format micron float as clean SI string (e.g. 1.0 -> '1u', 0.2 -> '0.2u')."""
    return f"{round(um, 6):g}u"


def contact_array(span, size, spacing, enc, grid):
    """Centered 1D contact coordinates [lo, hi] within [0, span]."""
    pitch = size + spacing
    count = max(1, int(math.floor((span - 2 * enc + spacing + 1e-9) / pitch)))
    total = size + (count - 1) * pitch
    start = snap((span - total) / 2.0, grid)
    if start < enc - 1e-9:
        start = snap(enc, grid)
    return [(round(start + i * pitch, 9), round(start + i * pitch + size, 9)) for i in range(count)]


def mos_layout(spec, pol, marker, w, l, nf=1):
    """Compute exact MOS rectangles and pins in master coordinates."""
    m = metrics(spec)
    g = m["grid"]
    nf = int(round(float(nf)))
    w_um = snap(parse_um(w), g)
    l_um = snap(parse_um(l), g)
    check(nf >= 1, f"invalid nf {nf}")
    wf = snap(w_um / nf, g)
    check(l_um >= m["po_w"] - 1e-9, f"MOS l {l_um} < PO.W {m['po_w']}")
    check(wf >= m["min_wf"] - 1e-9, f"MOS wf {wf} < min {m['min_wf']}")
    od_len = round(2 * m["sd_end"] + nf * l_um + (nf - 1) * m["sd_mid"], 9)
    boxes = [("OD", 0.0, 0.0, od_len, wf)]
    pins = {"G": [], "S": [], "D": []}

    # Gate strips
    for i in range(nf):
        gx = round(m["sd_end"] + i * (l_um + m["sd_mid"]), 9)
        rect = (gx, round(-m["po_ext_od"], 9), round(gx + l_um, 9), round(wf + m["po_ext_od"], 9))
        boxes.append(("PO", *rect))
        pins["G"].append(("PO", *rect))

    # Source / Drain contact arrays and M1 bars
    ct_ys = contact_array(wf, m["ct_w"], m["ct_s"], m["od_enc_ct"], g)
    half_ct = m["ct_w"] / 2.0
    half_bar = m["bar_w"] / 2.0
    y_bar_lo = round(ct_ys[0][0] - m["m1_enc_ct"], 9)
    y_bar_hi = round(ct_ys[-1][1] + m["m1_enc_ct"], 9)
    xs = [m["ct_end_center"]]
    for i in range(1, nf):
        xs.append(round(m["sd_end"] + i * l_um + (i - 1) * m["sd_mid"] + m["sd_mid"] / 2.0, 9))
    xs.append(round(od_len - m["ct_end_center"], 9))
    for idx, xc in enumerate(xs):
        bar = (round(xc - half_bar, 9), y_bar_lo, round(xc + half_bar, 9), y_bar_hi)
        boxes.append(("M1", *bar))
        pins["S" if idx % 2 == 0 else "D"].append(("M1", *bar))
        for y1, y2 in ct_ys:
            boxes.append(("CT", round(xc - half_ct, 9), y1, round(xc + half_ct, 9), y2))

    # Implant, well, and threshold marker
    if m["has_implants"]:
        imp_layer = "PP" if pol == "p" else "NP"
        enc = m["pp_enc_od"] if pol == "p" else m["np_enc_od"]
        boxes.append((imp_layer, round(-enc, 9), round(-enc, 9), round(od_len + enc, 9), round(wf + enc, 9)))
    if pol == "p":
        nw = m["nw_enc_od"]
        nw_rect = (round(-nw, 9), round(-nw, 9), round(od_len + nw, 9), round(wf + nw, 9))
        boxes.append(("NW", *nw_rect))
        pins["B"] = [("NW", *nw_rect)]
    if marker:
        mk = m["imp_enc"] if m["has_implants"] else 0.0
        boxes.append((marker, round(-mk, 9), round(-mk, 9), round(od_len + mk, 9), round(wf + mk, 9)))

    return sorted(boxes), pins, dict(
        od_len=od_len, wf=wf, xs=xs, nct=len(ct_ys), y_bar_lo=y_bar_lo, y_bar_hi=y_bar_hi
    )


def rpoly_layout(spec, marker, w, l):
    """Compute exact rpoly rectangles and pins with RES kept clear of CT arrays."""
    m = metrics(spec)
    g = m["grid"]
    w_um = snap(parse_um(w), g)
    l_um = snap(parse_um(l), g)
    check(w_um >= m["min_res_w"] - 1e-9, f"rpoly w {w_um} < min {m['min_res_w']}")
    check(l_um >= m["res_w"] - 1e-9, f"rpoly l {l_um} < RES.W {m['res_w']}")
    head = m["res_head"]
    ct_off = m["res_ct_off"]
    ct_ys = contact_array(w_um, m["ct_w"], m["ct_s"], m["po_enc_ct"], g)
    half_ct = m["ct_w"] / 2.0
    half_bar = m["bar_w"] / 2.0
    y_bar_lo = round(min(0.0, ct_ys[0][0] - m["m1_enc_ct"]), 9)
    y_bar_hi = round(max(w_um, ct_ys[-1][1] + m["m1_enc_ct"]), 9)
    res_pad = round(math.ceil(max(0.0, (m["res_w"] - w_um) / 2.0) / g - 1e-9) * g, 9)
    boxes = [
        ("PO", round(-head, 9), 0.0, round(l_um + head, 9), w_um),
        (marker, 0.0, round(-res_pad, 9), l_um, round(w_um + res_pad, 9)),
    ]
    pins = {}
    for term, xc in (("A", -ct_off), ("B", round(l_um + ct_off, 9))):
        bar = (round(xc - half_bar, 9), y_bar_lo, round(xc + half_bar, 9), y_bar_hi)
        boxes.append(("M1", *bar))
        pins[term] = [("M1", *bar)]
        for y1, y2 in ct_ys:
            boxes.append(("CT", round(xc - half_ct, 9), y1, round(xc + half_ct, 9), y2))
    return sorted(boxes), pins, dict(head=head, ct_off=ct_off, nct=len(ct_ys))


def mom_layout(spec, marker, l, count, bot_layer=2, top_layer=2):
    """Compute exact single- or multi-layer interdigitated MOM capacitor geometry."""
    m = metrics(spec)
    g = m["grid"]
    fw = m["mom_fw"]
    pitch = m["mom_pitch"]
    count = int(round(float(count)))
    bot = int(round(float(bot_layer)))
    top = int(round(float(top_layer)))
    l_um = snap(parse_um(l), g)
    max_m = len(m["metals"])
    check(count >= 2, "MOM m must be an integer >= 2")
    check(l_um > fw + 1e-9, f"MOM l must exceed {fw} um")
    check(1 <= bot <= top <= max_m, f"invalid MOM metal range {bot}..{top}")
    span = round(pitch * count - fw, 9)
    top_y = round(l_um + 3 * fw, 9)
    bus_b_lo = round(l_um + pitch, 9)
    boxes = [(marker, 0.0, 0.0, span, top_y)]
    pins = {"A": [], "B": []}
    for layer_idx in range(bot, top + 1):
        ml = f"M{layer_idx}"
        bus_a = (0.0, 0.0, span, fw)
        bus_b = (0.0, bus_b_lo, span, top_y)
        boxes.append((ml, *bus_a))
        boxes.append((ml, *bus_b))
        if layer_idx == bot:
            pins["A"].append((ml, *bus_a))
            pins["B"].append((ml, *bus_b))
        for i in range(count):
            x = round(pitch * i, 9)
            y = fw if i % 2 == 0 else pitch
            boxes.append((ml, x, y, round(x + fw, 9), round(y + l_um, 9)))
    # Connect stacked metal buses with centered via arrays
    for layer_idx in range(bot, top):
        vl = f"V{layer_idx}"
        vw = rule_val(spec, vl + ".W", 0.24)
        vs = rule_val(spec, vl + ".S", 0.24)
        venc = max(
            rule_val(spec, f"M{layer_idx}.ENC.{vl}", 0.06),
            rule_val(spec, f"M{layer_idx+1}.ENC.{vl}", 0.06),
        )
        vxs = contact_array(span, vw, vs, venc, g)
        vy_off = snap((fw - vw) / 2.0, g)
        for y_base in (0.0, bus_b_lo):
            vy1 = round(y_base + vy_off, 9)
            vy2 = round(vy1 + vw, 9)
            for vx1, vx2 in vxs:
                boxes.append((vl, vx1, vy1, vx2, vy2))
    return sorted(boxes), pins, dict(span=span, top_y=top_y, fw=fw, pitch=pitch, nlayer=top - bot + 1)
