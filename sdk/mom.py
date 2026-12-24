"""Single- and multi-layer interdigitated MOM capacitor, dimensions in microns."""
import math
from . import geom, spectre
from .spec import check
from .pins import pin

REQUEST = {
    "goal": "Two-terminal single/multi-layer stacked MOM capacitor verifying physical finger length l, total finger count m, and layer stack scaling",
    "source": "Original interdigitated MOM example; synthetic edge capacitance coefficient, uncalibrated",
    "layers": ["M2", "MOM"],
    "capacitors": {"mom": {"marker": "MOM", "edge_ff_um": 0.2}},
    "rules": {"M2.W": ["width", "M2", 0.28]},
}


# l is physical finger length from the inside of its bus. Both terminals
# contribute to m. One fixed gap is lost from each adjacent overlap.
PITCH = 0.8
GAP = 0.4
CASES = [(2, 4), (4, 4), (4, 2), (4, 5), (4, 8)]


def cases_for(spec):
    """Return (length, count, bot_layer, top_layer) test matrix for this process."""
    m = geom.metrics(spec)
    rows = [(length, count, 2, 2) for length, count in CASES]
    if len(m["metals"]) >= 3 and "V1" in spec["layers"] and "V2" in spec["layers"]:
        rows.append((4, 4, 1, 3))
    return rows


def dimensions(length, count, bot=2, top=2, gap=GAP, max_metal=4):
    check(type(count) is int and count >= 2, "MOM m must be an integer >= 2")
    check(math.isfinite(length) and length > gap, f"MOM l must exceed {gap:g} um")
    check(
        type(bot) is int and type(top) is int and 1 <= bot <= top <= max_metal,
        f"MOM metal range must satisfy 1 <= bot <= top <= {max_metal}",
    )


def pcell(lib, name, spec, layers):
    """Emit self-contained multi-layer MOM SKILL PCell supporting string or numeric params."""
    m = geom.metrics(spec)
    g = m["grid"]
    fw = m["mom_fw"]
    pitch = m["mom_pitch"]
    marker = layers[spec["capacitors"][name]["marker"]]
    metal_nums = [layers[k] for k in m["metals"]]
    via_specs = []
    for idx in range(1, len(m["metals"])):
        vk = f"V{idx}"
        if vk in layers:
            vw = geom.rule_val(spec, vk + ".W", 0.24)
            vs = geom.rule_val(spec, vk + ".S", 0.24)
            venc = max(
                geom.rule_val(spec, f"M{idx}.ENC.{vk}", 0.06),
                geom.rule_val(spec, f"M{idx+1}.ENC.{vk}", 0.06),
            )
            via_specs.append((idx, layers[vk], vw, vs, venc))
    metal_list = " ".join(str(n) for n in metal_nums)
    via_clauses = ""
    for idx, vnum, vw, vs, venc in via_specs:
        vpitch = geom.snap(vw + vs, g)
        vy_off = geom.snap((fw - vw) / 2.0, g)
        via_clauses += f"""
         when(ml=={idx}
           nv=max(1 floor((span - {2*venc:g} + {vs:g} + 1e-9) / {vpitch:g}))
           vspan={vw:g} + (nv - 1) * {vpitch:g}
           vx0={geom.skill_snap("(span - vspan) / 2.0", g)}
           when(vx0 < {venc:g} - 1e-9 vx0={venc:g})
           foreach(ybase list(0.0 lv+{pitch:g})
             for(j 0 nv-1
               vx=vx0 + j * {vpitch:g}
               dbCreateRect(v list({vnum} "drawing") list(list(vx ybase+{vy_off:g}) list(vx+{vw:g} ybase+{vy_off+vw:g}))))))"""
    return f"""
 pcDefinePCell(list(ddGetObj("{lib}") "{name}" "layout")
   ((l "4") (m "4") (botLayer "2") (topLayer "2"))
   let((v metals lv mv bv tv span x y ml mnum nv vspan vx0 vx net fig)
     lv={geom.skill_parse_um("l")}
     lv={geom.skill_snap("lv", g)}
     mv=fix(round(if(stringp(m) then cdfParseFloatString(m) else float(m))))
     bv=fix(round(if(stringp(botLayer) then cdfParseFloatString(botLayer) else float(botLayer))))
     tv=fix(round(if(stringp(topLayer) then cdfParseFloatString(topLayer) else float(topLayer))))
     metals=list({metal_list})
     unless(mv>=2 && lv>{fw:g}+1e-9 && bv>=1 && bv<=tv && tv<=length(metals)
       error("MOM invalid dimensions l=%L m=%L bot=%L top=%L" l m botLayer topLayer))
     v=pcCellView
     span={pitch:g}*mv-{fw:g}
     for(ml bv tv
       mnum=nth(ml-1 metals)
       if(ml==bv then
         {pin("A", f'dbCreateRect(v list(mnum "drawing") list(0:0 list(span {fw:g})))')}
         {pin("B", f'dbCreateRect(v list(mnum "drawing") list(list(0 lv+{pitch:g}) list(span lv+{3*fw:g})))')}
       else
         dbCreateRect(v list(mnum "drawing") list(0:0 list(span {fw:g})))
         dbCreateRect(v list(mnum "drawing") list(list(0 lv+{pitch:g}) list(span lv+{3*fw:g})))
       )
       for(i 0 mv-1
         x={pitch:g}*i
         y=if(evenp(i) then {fw:g} else {pitch:g})
         dbCreateRect(v list(mnum "drawing") list(list(x y) list(x+{fw:g} y+lv))))
       when(ml < tv{via_clauses}
       ))
     dbCreateRect(v list({marker} "drawing") list(0:0 list(span lv+{3*fw:g})))
   ))
"""


def extract(layout, spec):
    m = geom.metrics(spec)
    fw = m["mom_fw"]
    pitch = m["mom_pitch"]
    names = [k for k, d in spec["capacitors"].items() if layout.get(d["marker"])]
    check(len(names) == 1, "MOM marker count")
    name = names[0]
    marker_layer = spec["capacitors"][name]["marker"]
    active = [ml for ml in m["metals"] if layout.get(ml)]
    check(active, "MOM missing metal")
    first_rects = sorted(layout[active[0]], key=lambda r: r[1])
    check(len(first_rects) >= 4, "MOM finger count")
    bottom, top = first_rects[0], first_rects[-1]
    fingers = sorted(first_rects[1:-1])
    count = len(fingers)
    length = round(fingers[0][3] - fingers[0][1], 9)
    bot = int(active[0][1:])
    top_l = int(active[-1][1:])
    check(active == [f"M{i}" for i in range(bot, top_l + 1)], "MOM non-contiguous layers")
    dimensions(length, count, bot, top_l, fw, max(len(m["metals"]), 2))
    span = round(bottom[2] - bottom[0], 9)
    check(math.isclose(span, pitch * count - fw, abs_tol=1e-8), "MOM finger count")
    expected_boxes, _, _ = geom.mom_layout(spec, marker_layer, length, count, bot, top_l)

    def grid(shapes):
        return sorted(tuple(round(v, 8) for v in r) for r in shapes)

    for ml in active:
        exp_m = [b[1:] for b in expected_boxes if b[0] == ml]
        check(grid(layout[ml]) == grid(exp_m), "MOM connectivity or spacing")
    for idx in range(bot, top_l):
        vl = f"V{idx}"
        exp_v = [b[1:] for b in expected_boxes if b[0] == vl]
        check(grid(layout.get(vl, [])) == grid(exp_v), f"MOM via mismatch {vl}")
    check(
        grid(layout[marker_layer]) == grid([(0, 0, span, top[3])]),
        "MOM enclosure",
    )
    return name, length, count, len(active)


def measure(layout, spec, name, length, count, corner, nlayer=1):
    m = geom.metrics(spec)
    dev, leng, n, nl = extract(layout, spec)
    check((dev, leng, n, nl) == (name, length, count, nlayer), "MOM LVS mismatch")
    stage = f"{dev}_l{length}_m{count}_n{nl}_{corner}"
    deck = (
        spectre.header(corner + ".scs")
        + f"""Vtest (x 0) vsource dc=0 mag=1
Xtest (x 0) {dev} l_um={leng} nfinger={n} nlayer={nl}
save Vtest:p
ac ac start=1M stop=2M lin=2
"""
    )
    current = abs(spectre.run(stage, deck, {"ac.ac": ["Vtest:p"]})["ac.ac"][0][0])
    value = current * 1e15 / (2 * math.pi * 1e6)
    target = nl * (count - 1) * (length - m["mom_fw"]) * spec["capacitors"][name]["edge_ff_um"]
    check(math.isclose(value, target, rel_tol=1e-5), stage + " capacitance")
    return value
