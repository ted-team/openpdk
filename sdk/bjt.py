"""Synthetic planar-CMOS vertical PNP and Deep N-Well vertical NPN bipolar devices.

All geometry rules, Gummel-Poon parameters, corner scalings, and fixtures are
100% original synthetic teaching models derived from textbook silicon physics
and OpenPDK's own process rules; no foundry NDA data is referenced.
"""

import math
from . import geom, spectre
from .spec import check, identifier, number

_GP_REQUIRED = frozenset(
    {
        "is",
        "bf",
        "nf",
        "vaf",
        "ikf",
        "ise",
        "ne",
        "br",
        "nr",
        "var",
        "rb",
        "re",
        "rc",
        "cje",
        "vje",
        "mje",
        "cjc",
        "vjc",
        "mjc",
        "tf",
        "tr",
        "eg",
        "xti",
        "xtb",
    }
)
_GP_POSITIVE = frozenset(
    {
        "is",
        "bf",
        "nf",
        "vaf",
        "ikf",
        "ise",
        "ne",
        "br",
        "nr",
        "var",
        "rb",
        "re",
        "rc",
        "cje",
        "vje",
        "mje",
        "cjc",
        "vjc",
        "mjc",
        "tf",
        "tr",
        "eg",
        "xti",
    }
)
_GP_OPTIONAL = frozenset({"kf", "af"})

# Default bias point for forward-active DC anchor checks (well inside 0.9-1.8 V VDD)
VBE_ANCHOR = 0.70
VCE_ANCHOR = 0.80
_VT_27C = 1.380649e-23 * 300.15 / 1.602176634e-19


def _ceil_grid(val, grid):
    return round(math.ceil(val / grid - 1e-9) * grid, 9)


def _ceil_even_grid(val, grid):
    step = 2.0 * grid
    return round(math.ceil(val / step - 1e-9) * step, 9)


def validate(spec, names, markers):
    """Validate spec['bjt'] declarations, markers, wells, and Gummel-Poon cards."""
    bjts = spec.get("bjt", {})
    if not bjts:
        return
    layers = spec["layers"]
    check(
        "NP" in layers and "PP" in layers and "NW" in layers,
        "BJT devices require NP, PP, and NW layers",
    )
    req_keys = {"polarity", "marker", "default_w", "default_l", "min_w", "params"}
    opt_keys = {"well", "corners"}
    for key, d in bjts.items():
        check(identifier(key).islower(), key)
        check(isinstance(d, dict), f"bjt.{key} must be a dict")
        check(
            req_keys <= set(d) <= (req_keys | opt_keys),
            f"invalid bjt.{key} fields",
        )
        pol = d["polarity"]
        check(pol in ("pnp", "npn"), f"unsupported BJT polarity {pol!r}")
        marker = d["marker"]
        check(
            isinstance(marker, str) and marker in layers and marker not in markers,
            f"bad BJT marker {marker!r}",
        )
        markers.add(marker)
        well = d.get("well")
        if pol == "npn":
            check(
                well == "DNW" and "DNW" in layers,
                f"npn device {key} requires well='DNW' in layers",
            )
        else:
            check(
                well in (None, "NW"),
                f"pnp device {key} only supports well=None or 'NW'",
            )
        min_w = number(d["min_w"])
        def_w = number(d["default_w"])
        def_l = number(d["default_l"])
        check(
            0.1 <= min_w <= def_w <= 100.0 and min_w <= def_l <= 100.0,
            f"invalid BJT emitter dimensions for {key}",
        )
        p = d["params"]
        check(
            isinstance(p, dict)
            and _GP_REQUIRED <= set(p) <= (_GP_REQUIRED | _GP_OPTIONAL),
            f"invalid BJT Gummel-Poon params for {key}",
        )
        for pk, pv in p.items():
            v = number(pv)
            if pk in _GP_POSITIVE:
                check(v > 0, f"bjt.{key}.params.{pk} must be > 0")
            elif pk == "kf":
                check(v >= 0, f"bjt.{key}.params.kf must be >= 0")
            elif pk == "af":
                check(0 < v <= 3.0, f"bjt.{key}.params.af out of range")
        if "corners" in d:
            cdict = d["corners"]
            check(isinstance(cdict, dict), f"bjt.{key}.corners must be a dict")
            for cname, crow in cdict.items():
                check(
                    cname in spec["corners"]
                    and isinstance(crow, dict)
                    and set(crow) == {"is_scale", "bf_scale", "r_scale"}
                    and all(number(v) > 0 for v in crow.values()),
                    f"invalid bjt.{key}.corners.{cname}",
                )
        check(
            key not in names and not key.startswith(("inv_", "test_")),
            f"cell collision {key}",
        )
        names.add(key)


def ref_area_um2(d):
    return round(float(d["default_w"]) * float(d["default_l"]), 9)


def default_params(d):
    we = float(d["default_w"])
    le = float(d["default_l"])
    ea = round(we * le, 9)
    ep = round(2.0 * (we + le), 9)
    return [
        ("we", geom.format_um(we)),
        ("le", geom.format_um(le)),
        ("ea", f"{ea:g}"),
        ("ep", f"{ep:g}"),
        ("m", "1"),
    ]


def cases_for(spec, name):
    """Return (we_um, le_um) test matrix (unit square + 2x rectangular emitter)."""
    d = spec["bjt"][name]
    w0 = float(d["default_w"])
    l0 = float(d["default_l"])
    w1 = round(w0 * 2.0, 9)
    return [(w0, l0), (w1, l0)]


def corner_params(d, corner, c):
    """Return Gummel-Poon parameters scaled for the requested process corner."""
    scales = (d.get("corners") or {}).get(corner)
    if scales:
        is_s = float(scales["is_scale"])
        bf_s = float(scales["bf_scale"])
        r_s = float(scales["r_scale"])
    else:
        is_s = 1.0
        bf_s = 1.0
        r_s = float(c.get("r", 1.0))
    p = dict(d["params"])
    p["is"] = p["is"] * is_s
    p["bf"] = p["bf"] * bf_s
    p["ise"] = p["ise"] * is_s
    for rk in ("rb", "re", "rc"):
        p[rk] = p[rk] * r_s
    return p


def spice_card(model_name, d, corner, c, noise=None):
    """Emit standard SPICE Level 1 Gummel-Poon .model card (Spectre + HSPICE compatible)."""
    p = corner_params(d, corner, c)
    pol = d["polarity"]
    order = (
        "is",
        "bf",
        "nf",
        "vaf",
        "ikf",
        "ise",
        "ne",
        "br",
        "nr",
        "var",
        "rb",
        "re",
        "rc",
        "cje",
        "vje",
        "mje",
        "cjc",
        "vjc",
        "mjc",
        "tf",
        "tr",
        "eg",
        "xti",
        "xtb",
    )
    parts = [f".model {model_name} {pol} level=1 tnom=27"]
    for k in order:
        parts.append(f"{k}={p[k]:g}")
    if noise:
        kf = p.get("kf", 1e-15 if pol == "pnp" else 5e-16)
        af = p.get("af", 1.0)
        parts.append(f"kf={kf:g}")
        parts.append(f"af={af:g}")
    return " ".join(parts)


def dc_point(d, corner, c, vbe_abs=VBE_ANCHOR, vce_abs=VCE_ANCHOR, area=1.0, mult=1):
    """Solve exact 27 C SPICE Level 1 Gummel-Poon forward-active DC point."""
    p = corner_params(d, corner, c)
    vt = _VT_27C
    eff = float(area) * float(mult)
    is_e = p["is"] * eff
    ise_e = p["ise"] * eff
    ikf_e = p["ikf"] * eff
    rb_e = p["rb"] / eff
    re_e = p["re"] / eff
    rc_e = p["rc"] / eff
    bf, nf, vaf = p["bf"], p["nf"], p["vaf"]
    ne, br, nr, var = p["ne"], p["br"], p["nr"], p["var"]

    ic = 0.0
    ib = 0.0
    for _ in range(80):
        vbe_i = vbe_abs - ib * rb_e - (ic + ib) * re_e
        vbc_i = vbe_abs - vce_abs - ib * rb_e + ic * rc_e
        exp_f = math.exp(min(vbe_i / (nf * vt), 80.0)) - 1.0
        exp_r = math.exp(min(vbc_i / (nr * vt), 80.0)) - 1.0
        icc = is_e * exp_f
        iec = is_e * exp_r
        q1 = 1.0 / max(1e-6, 1.0 - vbc_i / vaf - vbe_i / var)
        q2 = icc / ikf_e
        qb = 0.5 * q1 * (1.0 + math.sqrt(max(0.0, 1.0 + 4.0 * q2)))
        ic_new = (icc - iec) / qb - iec / br
        ib_new = (
            icc / bf
            + ise_e * (math.exp(min(vbe_i / (ne * vt), 80.0)) - 1.0)
            + iec / br
        )
        # Damped fixed-point update for unconditional convergence at high current
        ic = 0.5 * ic + 0.5 * ic_new
        ib = 0.5 * ib + 0.5 * ib_new
        if abs(ic_new - ic) <= 1e-15 + 1e-12 * abs(ic) and abs(ib_new - ib) <= 1e-15 + 1e-12 * abs(ib):
            ic, ib = ic_new, ib_new
            break
    beta = ic / ib if ib > 0 else 0.0
    gm = ic / (nf * vt)
    return dict(ic_A=ic, ib_A=ib, beta=beta, gm_S=gm, vbe_V=vbe_abs, vce_V=vce_abs)


def metrics(spec, name=None):
    """Derive rule-driven, grid-aligned concentric BJT ring geometry constants."""
    m = geom.metrics(spec)
    g = m["grid"]
    np_w = geom.rule_val(spec, "NP.W", 0.18)
    pp_w = geom.rule_val(spec, "PP.W", 0.18)
    nw_w = geom.rule_val(spec, "NW.W", 0.34)
    nw_s = geom.rule_val(spec, "NW.S", 0.34)
    dnw_w = geom.rule_val(spec, "DNW.W", 0.80)
    dnw_s = geom.rule_val(spec, "DNW.S", 0.80)
    em_m1_enc = _ceil_grid(max(m["m1_enc_ct"], (m["m1_w"] - m["ct_w"]) / 2.0), g)
    ring_w = _ceil_even_grid(
        max(
            m["min_wf"],
            m["bar_w"],
            np_w - 2.0 * m["np_enc_od"],
            pp_w - 2.0 * m["pp_enc_od"],
        ),
        g,
    )
    m1_over = max(0.0, em_m1_enc - m["od_enc_ct"])
    eb_gap = _ceil_grid(
        max(
            m["od_s"],
            m["np_enc_od"] + m["pp_enc_od"] + 2.0 * g,
            m["m1_s"] + m1_over,
        ),
        g,
    )
    b_in = eb_gap
    b_out = round(b_in + ring_w, 9)

    # Vertical PNP (P+ emitter in NW, N+ base ring in NW, P+ collector ring in psub)
    pnp_nw_out = round(b_out + m["nw_enc_od"], 9)
    pnp_c_in = _ceil_grid(
        max(
            pnp_nw_out + m["nw_s_od"],
            b_out + m["np_enc_od"] + m["pp_enc_od"] + 2.0 * g,
            b_out + m["od_s"],
            b_out + m["m1_s"],
        ),
        g,
    )
    pnp_c_out = round(pnp_c_in + ring_w, 9)
    pnp_mk_out = round(pnp_c_out + m["pp_enc_od"], 9)

    # Deep N-Well Vertical NPN (N+ emitter in isolated P-well, P+ base ring, NW+N+ collector sinker ring)
    npn_nw_in = round(b_out + m["nw_s_od"], 9)
    nw_ring_enc = _ceil_grid(max(m["nw_enc_od"], (nw_w - ring_w) / 2.0), g)
    npn_c_in = _ceil_grid(
        max(
            npn_nw_in + nw_ring_enc,
            b_out + m["pp_enc_od"] + m["np_enc_od"] + 2.0 * g,
            b_out + m["od_s"],
            b_out + m["m1_s"],
        ),
        g,
    )
    npn_c_out = round(npn_c_in + ring_w, 9)
    npn_dnw_out = npn_c_out
    npn_nw_out = round(npn_c_out + nw_ring_enc, 9)
    npn_enc_dnw = 0.0
    for r in spec["rules"].values():
        if r[0] == "enclosure" and r[2] == "DNW":
            npn_enc_dnw = max(npn_enc_dnw, float(r[-1]))
    npn_mk_out = _ceil_grid(
        max(npn_nw_out, npn_dnw_out + npn_enc_dnw, npn_c_out + m["np_enc_od"]),
        g,
    )

    min_e_rule = _ceil_grid(
        max(
            m["min_wf"],
            m["bar_w"],
            nw_s - 2.0 * npn_nw_in + 2.0 * g,
            dnw_w - 2.0 * npn_dnw_out,
        ),
        g,
    )
    if name and name in spec.get("bjt", {}):
        d = spec["bjt"][name]
        min_e = _ceil_grid(max(min_e_rule, float(d["min_w"])), g)
        mk_w = geom.rule_val(spec, d["marker"] + ".W", 0.0)
        mk_out = pnp_mk_out if d["polarity"] == "pnp" else npn_mk_out
        if mk_w > 0:
            min_e = _ceil_grid(max(min_e, mk_w - 2.0 * mk_out), g)
    else:
        min_e = min_e_rule
        for d in spec.get("bjt", {}).values():
            min_e = _ceil_grid(max(min_e, float(d["min_w"])), g)

    return dict(
        grid=g,
        ct_w=m["ct_w"],
        ct_s=m["ct_s"],
        ct_pitch=m["ct_pitch"],
        od_enc_ct=m["od_enc_ct"],
        m1_enc_ct=m["m1_enc_ct"],
        em_m1_enc=em_m1_enc,
        np_enc_od=m["np_enc_od"],
        pp_enc_od=m["pp_enc_od"],
        nw_enc_od=m["nw_enc_od"],
        nw_s_od=m["nw_s_od"],
        ring_w=ring_w,
        eb_gap=eb_gap,
        b_in=b_in,
        b_out=b_out,
        pnp_nw_out=pnp_nw_out,
        pnp_c_in=pnp_c_in,
        pnp_c_out=pnp_c_out,
        pnp_mk_out=pnp_mk_out,
        npn_nw_in=npn_nw_in,
        nw_ring_enc=nw_ring_enc,
        npn_c_in=npn_c_in,
        npn_c_out=npn_c_out,
        npn_dnw_out=npn_dnw_out,
        npn_nw_out=npn_nw_out,
        npn_mk_out=npn_mk_out,
        dnw_w=dnw_w,
        dnw_s=dnw_s,
        min_e=min_e,
    )


def _ring_rects(layer, x0, y0, x1, y1, w):
    """Return 4 non-overlapping axis-aligned rectangles forming a closed hollow frame."""
    return [
        (layer, round(x0, 9), round(y0, 9), round(x1, 9), round(y0 + w, 9)),
        (layer, round(x0, 9), round(y1 - w, 9), round(x1, 9), round(y1, 9)),
        (layer, round(x0, 9), round(y0 + w, 9), round(x0 + w, 9), round(y1 - w, 9)),
        (layer, round(x1 - w, 9), round(y0 + w, 9), round(x1, 9), round(y1 - w, 9)),
    ]


def _ring_contacts(x0, y0, x1, y1, ring_w, ct_w, ct_s, od_enc_ct, g):
    """Compute DRC-clean centered CT squares along all four bars of a closed ring."""
    half_ct = ct_w / 2.0
    half_r = ring_w / 2.0
    xs = geom.contact_array(round(x1 - x0, 9), ct_w, ct_s, od_enc_ct, g)
    y_bot = round(y0 + half_r, 9)
    y_top = round(y1 - half_r, 9)
    rects = []
    for cx1, cx2 in xs:
        rx1, rx2 = round(x0 + cx1, 9), round(x0 + cx2, 9)
        rects.append(("CT", rx1, round(y_bot - half_ct, 9), rx2, round(y_bot + half_ct, 9)))
        rects.append(("CT", rx1, round(y_top - half_ct, 9), rx2, round(y_top + half_ct, 9)))
    # Vertical interior contacts strictly clear of top/bottom corner contacts by >= ct_s
    y_lo = round(y_bot + half_ct + ct_s, 9)
    y_hi = round(y_top - half_ct - ct_s, 9)
    vspan = round(y_hi - y_lo, 9)
    if vspan >= ct_w - 1e-9:
        ys = geom.contact_array(vspan, ct_w, ct_s, 0.0, g)
        x_left = round(x0 + half_r, 9)
        x_right = round(x1 - half_r, 9)
        for cy1, cy2 in ys:
            ry1, ry2 = round(y_lo + cy1, 9), round(y_lo + cy2, 9)
            rects.append(("CT", round(x_left - half_ct, 9), ry1, round(x_left + half_ct, 9), ry2))
            rects.append(("CT", round(x_right - half_ct, 9), ry1, round(x_right + half_ct, 9), ry2))
    return rects


def layout(spec, name, we, le):
    """Compute exact BJT layout rectangles and physical M1 pins (C, B, E)."""
    d = spec["bjt"][name]
    pol = d["polarity"]
    marker = d["marker"]
    bm = metrics(spec, name)
    g = bm["grid"]
    we_um = geom.snap(geom.parse_um(we), g)
    le_um = geom.snap(geom.parse_um(le), g)
    check(
        we_um >= bm["min_e"] - 1e-9 and le_um >= bm["min_e"] - 1e-9,
        f"BJT {name} emitter {we_um}x{le_um} < min {bm['min_e']}",
    )

    boxes = [("OD", 0.0, 0.0, we_um, le_um)]
    pins = {"C": [], "B": [], "E": []}

    # 1. Center Emitter CT 2D array + M1 plate + implant
    exs = geom.contact_array(we_um, bm["ct_w"], bm["ct_s"], bm["od_enc_ct"], g)
    eys = geom.contact_array(le_um, bm["ct_w"], bm["ct_s"], bm["od_enc_ct"], g)
    for x1, x2 in exs:
        for y1, y2 in eys:
            boxes.append(("CT", x1, y1, x2, y2))
    em_m1 = (
        "M1",
        round(exs[0][0] - bm["em_m1_enc"], 9),
        round(eys[0][0] - bm["em_m1_enc"], 9),
        round(exs[-1][1] + bm["em_m1_enc"], 9),
        round(eys[-1][1] + bm["em_m1_enc"], 9),
    )
    boxes.append(em_m1)
    pins["E"].append(em_m1)

    if pol == "pnp":
        e_imp, e_enc = "PP", bm["pp_enc_od"]
        b_imp, b_enc = "NP", bm["np_enc_od"]
        c_imp, c_enc = "PP", bm["pp_enc_od"]
        c_in, c_out = bm["pnp_c_in"], bm["pnp_c_out"]
        mk_out = bm["pnp_mk_out"]
    else:
        e_imp, e_enc = "NP", bm["np_enc_od"]
        b_imp, b_enc = "PP", bm["pp_enc_od"]
        c_imp, c_enc = "NP", bm["np_enc_od"]
        c_in, c_out = bm["npn_c_in"], bm["npn_c_out"]
        mk_out = bm["npn_mk_out"]

    boxes.append((e_imp, round(-e_enc, 9), round(-e_enc, 9), round(we_um + e_enc, 9), round(le_um + e_enc, 9)))

    # 2. Concentric Base ring (OD + M1 + CT + implant frame)
    b_in, b_out = bm["b_in"], bm["b_out"]
    bx0, by0, bx1, by1 = round(-b_out, 9), round(-b_out, 9), round(we_um + b_out, 9), round(le_um + b_out, 9)
    boxes.extend(_ring_rects("OD", bx0, by0, bx1, by1, bm["ring_w"]))
    b_m1s = _ring_rects("M1", bx0, by0, bx1, by1, bm["ring_w"])
    boxes.extend(b_m1s)
    pins["B"].extend(b_m1s)
    boxes.extend(
        _ring_contacts(bx0, by0, bx1, by1, bm["ring_w"], bm["ct_w"], bm["ct_s"], bm["od_enc_ct"], g)
    )
    boxes.extend(
        _ring_rects(
            b_imp,
            round(bx0 - b_enc, 9),
            round(by0 - b_enc, 9),
            round(bx1 + b_enc, 9),
            round(by1 + b_enc, 9),
            round(bm["ring_w"] + 2.0 * b_enc, 9),
        )
    )

    # 3. Concentric Collector ring (OD + M1 + CT + implant frame)
    cx0, cy0, cx1, cy1 = round(-c_out, 9), round(-c_out, 9), round(we_um + c_out, 9), round(le_um + c_out, 9)
    boxes.extend(_ring_rects("OD", cx0, cy0, cx1, cy1, bm["ring_w"]))
    c_m1s = _ring_rects("M1", cx0, cy0, cx1, cy1, bm["ring_w"])
    boxes.extend(c_m1s)
    pins["C"].extend(c_m1s)
    boxes.extend(
        _ring_contacts(cx0, cy0, cx1, cy1, bm["ring_w"], bm["ct_w"], bm["ct_s"], bm["od_enc_ct"], g)
    )
    boxes.extend(
        _ring_rects(
            c_imp,
            round(cx0 - c_enc, 9),
            round(cy0 - c_enc, 9),
            round(cx1 + c_enc, 9),
            round(cy1 + c_enc, 9),
            round(bm["ring_w"] + 2.0 * c_enc, 9),
        )
    )

    # 4. Well(s) and recognition marker
    if pol == "pnp":
        nw_o = bm["pnp_nw_out"]
        boxes.append(("NW", round(-nw_o, 9), round(-nw_o, 9), round(we_um + nw_o, 9), round(le_um + nw_o, 9)))
    else:
        nw_o = bm["npn_nw_out"]
        nw_w_ring = round(bm["npn_nw_out"] - bm["npn_nw_in"], 9)
        boxes.extend(
            _ring_rects(
                "NW",
                round(-nw_o, 9),
                round(-nw_o, 9),
                round(we_um + nw_o, 9),
                round(le_um + nw_o, 9),
                nw_w_ring,
            )
        )
        dnw_o = bm["npn_dnw_out"]
        boxes.append(("DNW", round(-dnw_o, 9), round(-dnw_o, 9), round(we_um + dnw_o, 9), round(le_um + dnw_o, 9)))

    boxes.append((marker, round(-mk_out, 9), round(-mk_out, 9), round(we_um + mk_out, 9), round(le_um + mk_out, 9)))

    # Label coordinates (centered on each M1 terminal: E at center, B on bottom base bar, C on bottom collector bar)
    info = dict(
        we=we_um,
        le=le_um,
        b_out=b_out,
        c_out=c_out,
        mk_out=mk_out,
        ring_w=bm["ring_w"],
        label_e=(round(we_um / 2.0, 9), round(le_um / 2.0, 9)),
        label_b=(round(we_um / 2.0, 9), round(by0 + bm["ring_w"] / 2.0, 9)),
        label_c=(round(we_um / 2.0, 9), round(cy0 + bm["ring_w"] / 2.0, 9)),
    )
    return sorted(boxes), pins, info


def pcell(lib, name, spec, layers):
    """Emit self-contained Cadence SKILL PCell matching bjt.layout() to 1e-9 um."""
    d = spec["bjt"][name]
    pol = d["polarity"]
    bm = metrics(spec, name)
    g = bm["grid"]
    def_w = geom.format_um(float(d["default_w"]))
    def_l = geom.format_um(float(d["default_l"]))
    od_l = layers["OD"]
    ct_l = layers["CT"]
    m1_l = layers["M1"]
    nw_l = layers["NW"]
    np_l = layers["NP"]
    pp_l = layers["PP"]
    mk_l = layers[d["marker"]]
    if pol == "pnp":
        e_imp_l, e_enc = pp_l, bm["pp_enc_od"]
        b_imp_l, b_enc = np_l, bm["np_enc_od"]
        c_imp_l, c_enc = pp_l, bm["pp_enc_od"]
        c_out = bm["pnp_c_out"]
        mk_out = bm["pnp_mk_out"]
        well_code = (
            f'     dbCreateRect(v list({nw_l} "drawing") '
            f'list(list(-{bm["pnp_nw_out"]:g} -{bm["pnp_nw_out"]:g}) '
            f'list(wev+{bm["pnp_nw_out"]:g} lev+{bm["pnp_nw_out"]:g})))\n'
        )
    else:
        e_imp_l, e_enc = np_l, bm["np_enc_od"]
        b_imp_l, b_enc = pp_l, bm["pp_enc_od"]
        c_imp_l, c_enc = np_l, bm["np_enc_od"]
        c_out = bm["npn_c_out"]
        mk_out = bm["npn_mk_out"]
        dnw_l = layers["DNW"]
        nw_o = bm["npn_nw_out"]
        nw_rw = round(bm["npn_nw_out"] - bm["npn_nw_in"], 9)
        dnw_o = bm["npn_dnw_out"]
        well_code = (
            f'     foreach(r list(\n'
            f'       list(list(-{nw_o:g} -{nw_o:g}) list(wev+{nw_o:g} -{nw_o:g}+{nw_rw:g}))\n'
            f'       list(list(-{nw_o:g} lev+{nw_o:g}-{nw_rw:g}) list(wev+{nw_o:g} lev+{nw_o:g}))\n'
            f'       list(list(-{nw_o:g} -{nw_o:g}+{nw_rw:g}) list(-{nw_o:g}+{nw_rw:g} lev+{nw_o:g}-{nw_rw:g}))\n'
            f'       list(list(wev+{nw_o:g}-{nw_rw:g} -{nw_o:g}+{nw_rw:g}) list(wev+{nw_o:g} lev+{nw_o:g}-{nw_rw:g})))\n'
            f'       dbCreateRect(v list({nw_l} "drawing") r))\n'
            f'     dbCreateRect(v list({dnw_l} "drawing") '
            f'list(list(-{dnw_o:g} -{dnw_o:g}) list(wev+{dnw_o:g} lev+{dnw_o:g})))\n'
        )
    b_out = bm["b_out"]
    rw = bm["ring_w"]
    ct_w = bm["ct_w"]
    ct_s = bm["ct_s"]
    ct_p = bm["ct_pitch"]
    od_e = bm["od_enc_ct"]
    em_e = bm["em_m1_enc"]
    half_ct = round(ct_w / 2.0, 9)
    half_r = round(rw / 2.0, 9)
    b_imp_w = round(rw + 2.0 * b_enc, 9)
    c_imp_w = round(rw + 2.0 * c_enc, 9)
    return f"""
 pcDefinePCell(list(ddGetObj("{lib}") "{name}" "layout")
   ((we "{def_w}") (le "{def_l}"))
   let((v wev lev nx ny xspan yspan x0 y0 i j fig netE netB netC
        bjtPol minE ringW bOut cOut mkOut
        rx0 ry0 rx1 ry1 ncx xcs cx0 ybot ytop ylo yhi vspan ncy ycs cy0 xl xr)
     bjtPol="{pol}"
     minE={bm['min_e']:g}
     ringW={rw:g}
     bOut={b_out:g}
     cOut={c_out:g}
     mkOut={mk_out:g}
     wev={geom.skill_parse_um("we")}
     lev={geom.skill_parse_um("le")}
     wev={geom.skill_snap("wev", g)}
     lev={geom.skill_snap("lev", g)}
     unless(wev>=minE-1e-9 && lev>=minE-1e-9
       error("BJT invalid we=%L le=%L (min=%g um)" we le minE))
     v=pcCellView
     dbCreateRect(v list({od_l} "drawing") list(0:0 list(wev lev)))
     nx=max(1 floor((wev - {2*od_e:g} + {ct_s:g} + 1e-9) / {ct_p:g}))
     ny=max(1 floor((lev - {2*od_e:g} + {ct_s:g} + 1e-9) / {ct_p:g}))
     xspan={ct_w:g} + (nx - 1)*{ct_p:g}
     yspan={ct_w:g} + (ny - 1)*{ct_p:g}
     x0={geom.skill_snap("(wev - xspan) / 2.0", g)}
     when(x0 < {od_e:g} - 1e-9 x0={od_e:g})
     y0={geom.skill_snap("(lev - yspan) / 2.0", g)}
     when(y0 < {od_e:g} - 1e-9 y0={od_e:g})
     for(i 0 nx-1
       for(j 0 ny-1
         dbCreateRect(v list({ct_l} "drawing") list(list(x0+i*{ct_p:g} y0+j*{ct_p:g}) list(x0+i*{ct_p:g}+{ct_w:g} y0+j*{ct_p:g}+{ct_w:g})))))
     netE=dbMakeNet(v "E")
     dbCreateTerm(netE "E" "inputOutput")
     fig=dbCreateRect(v list({m1_l} "drawing") list(list(x0-{em_e:g} y0-{em_e:g}) list(x0+xspan+{em_e:g} y0+yspan+{em_e:g})))
     dbCreatePin(netE fig)
     dbCreateRect(v list({e_imp_l} "drawing") list(list(-{e_enc:g} -{e_enc:g}) list(wev+{e_enc:g} lev+{e_enc:g})))
     netB=dbMakeNet(v "B")
     dbCreateTerm(netB "B" "inputOutput")
     netC=dbMakeNet(v "C")
     dbCreateTerm(netC "C" "inputOutput")
     foreach(ring list(list(netB bOut {b_imp_l} {b_enc:g} {b_imp_w:g}) list(netC cOut {c_imp_l} {c_enc:g} {c_imp_w:g}))
       rx0=-cadr(ring)
       ry0=-cadr(ring)
       rx1=wev+cadr(ring)
       ry1=lev+cadr(ring)
       foreach(r list(
         list(list(rx0 ry0) list(rx1 ry0+ringW))
         list(list(rx0 ry1-ringW) list(rx1 ry1))
         list(list(rx0 ry0+ringW) list(rx0+ringW ry1-ringW))
         list(list(rx1-ringW ry0+ringW) list(rx1 ry1-ringW)))
         dbCreateRect(v list({od_l} "drawing") r)
         fig=dbCreateRect(v list({m1_l} "drawing") r)
         dbCreatePin(car(ring) fig))
       ncx=max(1 floor(((rx1 - rx0) - {2*od_e:g} + {ct_s:g} + 1e-9) / {ct_p:g}))
       xcs={ct_w:g} + (ncx - 1)*{ct_p:g}
       cx0={geom.skill_snap("((rx1 - rx0) - xcs) / 2.0", g)}
       when(cx0 < {od_e:g} - 1e-9 cx0={od_e:g})
       ybot=ry0+{half_r:g}
       ytop=ry1-{half_r:g}
       for(i 0 ncx-1
         dbCreateRect(v list({ct_l} "drawing") list(list(rx0+cx0+i*{ct_p:g} ybot-{half_ct:g}) list(rx0+cx0+i*{ct_p:g}+{ct_w:g} ybot+{half_ct:g})))
         dbCreateRect(v list({ct_l} "drawing") list(list(rx0+cx0+i*{ct_p:g} ytop-{half_ct:g}) list(rx0+cx0+i*{ct_p:g}+{ct_w:g} ytop+{half_ct:g}))))
       ylo=ybot+{half_ct:g}+{ct_s:g}
       yhi=ytop-{half_ct:g}-{ct_s:g}
       vspan=yhi-ylo
       when(vspan >= {ct_w:g} - 1e-9
         ncy=max(1 floor((vspan + {ct_s:g} + 1e-9) / {ct_p:g}))
         ycs={ct_w:g} + (ncy - 1)*{ct_p:g}
         cy0={geom.skill_snap("(vspan - ycs) / 2.0", g)}
         when(cy0 < -1e-9 cy0=0.0)
         xl=rx0+{half_r:g}
         xr=rx1-{half_r:g}
         for(j 0 ncy-1
           dbCreateRect(v list({ct_l} "drawing") list(list(xl-{half_ct:g} ylo+cy0+j*{ct_p:g}) list(xl+{half_ct:g} ylo+cy0+j*{ct_p:g}+{ct_w:g})))
           dbCreateRect(v list({ct_l} "drawing") list(list(xr-{half_ct:g} ylo+cy0+j*{ct_p:g}) list(xr+{half_ct:g} ylo+cy0+j*{ct_p:g}+{ct_w:g})))))
       let((impL impE impW ix0 iy0 ix1 iy1)
         impL=caddr(ring)
         impE=cadddr(ring)
         impW=nth(4 ring)
         ix0=rx0-impE
         iy0=ry0-impE
         ix1=rx1+impE
         iy1=ry1+impE
         foreach(r list(
           list(list(ix0 iy0) list(ix1 iy0+impW))
           list(list(ix0 iy1-impW) list(ix1 iy1))
           list(list(ix0 iy0+impW) list(ix0+impW iy1-impW))
           list(list(ix1-impW iy0+impW) list(ix1 iy1-impW)))
           dbCreateRect(v list(impL "drawing") r))))
{well_code}     dbCreateRect(v list({mk_l} "drawing") list(list(-mkOut -mkOut) list(wev+mkOut lev+mkOut)))
   ))
"""


def extract(layout_shapes, spec, expected):
    """Extract BJT device geometry and verify emitter, rings, wells, and marker."""
    d = spec["bjt"][expected]
    marker_layer = d["marker"]
    markers = layout_shapes.get(marker_layer, [])
    check(len(markers) == 1, "BJT marker count")
    mk_box = markers[0]
    ods = layout_shapes.get("OD", [])
    check(len(ods) == 9, f"BJT OD shape count {len(ods)} != 9")
    # Center emitter is the unique OD rectangle enclosed strictly inside all outer rings
    center_ods = [
        r
        for r in ods
        if r[0] > mk_box[0] + 1e-9
        and r[1] > mk_box[1] + 1e-9
        and r[2] < mk_box[2] - 1e-9
        and r[3] < mk_box[3] - 1e-9
    ]
    # Innermost OD has the largest min(x0-mk_x0, y0-mk_y0)
    emitter = max(center_ods, key=lambda r: min(r[0] - mk_box[0], r[1] - mk_box[1]))
    we = round(emitter[2] - emitter[0], 9)
    le = round(emitter[3] - emitter[1], 9)
    exp_boxes, _, _ = layout(spec, expected, we, le)
    dx, dy = emitter[0], emitter[1]

    def norm_expected(layer):
        return sorted(
            (
                round(b[1] + dx, 8),
                round(b[2] + dy, 8),
                round(b[3] + dx, 8),
                round(b[4] + dy, 8),
            )
            for b in exp_boxes
            if b[0] == layer
        )

    def norm_actual(layer):
        return sorted(tuple(round(v, 8) for v in r) for r in layout_shapes.get(layer, []))

    used_layers = {b[0] for b in exp_boxes}
    for lay in used_layers:
        check(norm_actual(lay) == norm_expected(lay), f"BJT {expected} geometry mismatch on {lay}")
    return expected, we, le


def measure(layout_shapes, spec, name, we, le, corner):
    """Verify BJT layout extraction and forward-active Spectre DC current."""
    dev, mw, ml = extract(layout_shapes, spec, name)
    check(
        dev == name and math.isclose(mw, we, abs_tol=1e-8) and math.isclose(ml, le, abs_tol=1e-8),
        "BJT LVS mismatch",
    )
    d = spec["bjt"][name]
    pol = d["polarity"]
    sign = 1.0 if pol == "npn" else -1.0
    stage = f"{name}_{we:g}x{le:g}_{corner}"
    deck = (
        spectre.header(corner + ".scs")
        + f"""Vc (c 0) vsource dc={sign * VCE_ANCHOR:g}
Vb (b 0) vsource dc={sign * VBE_ANCHOR:g}
Qtest (c b 0) {name} we={we:g}u le={le:g}u m=1
save Vc:p Vb:p
bias dc
"""
    )
    ic_br, ib_br = spectre.run(stage, deck, {"bias.dc": ["Vc:p", "Vb:p"]})["bias.dc"][0]
    ic = -sign * ic_br
    ib = -sign * ib_br
    area = (we * le) / ref_area_um2(d)
    target = dc_point(d, corner, spec["corners"][corner], VBE_ANCHOR, VCE_ANCHOR, area=area)
    check(
        ic > 0
        and ib > 0
        and math.isclose(ic, target["ic_A"], rel_tol=1e-2)
        and math.isclose(ib, target["ib_A"], rel_tol=2e-2),
        f"{stage} BJT DC mismatch: ic={ic:g} (exp {target['ic_A']:g}), ib={ib:g} (exp {target['ib_A']:g})",
    )
    return ic * 1e6
