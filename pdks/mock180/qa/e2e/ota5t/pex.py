"""Check mock180 physical-tap xRC on the OTA and verify zero floating bulks (no Vtie hack)."""
from pathlib import Path
import math
import re
import shutil
import klayout.db as db

from sdk import geom
from sdk.calibre_check import execute
from sdk.connectivity import METALS
from sdk.spec import check


_CAP_SCALE_FF = {
    "a": 1e-3,
    "f": 1.0,
    "p": 1e3,
    "n": 1e6,
    "u": 1e9,
    "": 1e15,
}


def extract(folder, data):
    rules = Path("mock180/oa/Calibre/rcx/mock180.pex").read_text()
    (folder / "mock180.pex").write_text(rules.replace('"TOP"', '"ota5"'))
    for step in ("phdb", "pdb", "fmt"):
        execute(
            folder,
            step,
            "-xrc",
            "-" + step,
            *(() if step == "phdb" else ("-rc",)),
            "mock180.pex",
        )
    raw = (folder / "pex.sp.pex").read_text()
    nets = {}
    for name, body in re.findall(
        r"^\.subckt PM_OTA5%(\S+)(.*?)^\.ends", raw, re.M | re.S | re.I
    ):
        caps = []
        for cline in re.findall(r"^c\d+\s+.*$", body, re.M | re.I):
            mc = re.match(
                r"^c\d+\s+\S+\s+VSS\s+([\d.eE+-]+)([afpnu]?)\s*$",
                cline.strip(),
                re.I,
            )
            check(mc is not None, f"unexpected xRC capacitor line in {name}: {cline}")
            caps.append(float(mc.group(1)) * _CAP_SCALE_FF[mc.group(2).lower()])
        resist = [
            float(x)
            for x in re.findall(r"^r\d+\s+\S+\s+\S+\s+([\d.eE+-]+)$", body, re.M | re.I)
        ]
        check(
            caps and resist and min(caps + resist) > 0 and name not in nets,
            "invalid RC " + name,
        )
        nets[name] = dict(
            c_ff=sum(caps),
            r_sum_ohm=sum(resist),
            capacitors=len(caps),
            resistors=len(resist),
        )
    # Short single-segment nets (e.g., VBIAS at 40/28nm when labeled directly on gate M1 bar)
    # may be emitted by Calibre xRC as top-level lumped capacitors in pex.sp rather than RC subckts.
    top_raw = (folder / "pex.sp").read_text()
    for cline in re.findall(r"^c\S+\s+.*$", top_raw, re.M | re.I):
        mc = re.match(
            r"^c\S+\s+(\S+)\s+VSS\s+([\d.eE+-]+)([afpnu]?)\s*$",
            cline.strip(),
            re.I,
        )
        check(mc is not None, f"unexpected top-level xRC capacitor line: {cline}")
        lname = mc.group(1)
        c_val = float(mc.group(2)) * _CAP_SCALE_FF[mc.group(3).lower()]
        check(c_val > 0, f"non-positive top-level cap on {lname}: {cline}")
        if lname in nets:
            nets[lname]["c_ff"] += c_val
            nets[lname]["capacitors"] += 1
        else:
            nets[lname] = dict(
                c_ff=c_val,
                r_sum_ohm=0.0,
                capacitors=1,
                resistors=0,
            )
    check(
        len(nets) == 8 and set("INN INP OUT VSS VDD VBIAS".split()) <= nets.keys(),
        "missing RC nets",
    )
    # Symmetric 2D common-centroid differential inputs must extract matched input capacitance.
    check(
        math.isclose(nets["INP"]["c_ff"], nets["INN"]["c_ff"], rel_tol=1e-4),
        f"INP/INN cap mismatch: {nets['INP']} vs {nets['INN']}",
    )
    g = db.Layout()
    g.read(str(folder / "layout.gds"))

    def area(ml):
        gl, gd = data["technology"]["display"][ml][:2]
        return (
            db.Region(g.cell("ota5").begin_shapes_rec(g.layer(gl, gd)))
            .merged()
            .area()
            * g.dbu**2
        )

    expected = sum(area(ml) * METALS[ml][1] for ml in data["technology"]["routes"])
    total = sum(n["c_ff"] for n in nets.values())
    check(math.isclose(total, expected, rel_tol=0.001), f"C {total} != {expected} fF")
    return dict(nets=nets, total_ff=total, area_estimate_ff=expected)


def post_netlist():
    top = Path("pex.sp").read_text()
    rc = Path("pex.sp.pex").read_text()
    calls = Path("pex.sp.OTA5.pxi").read_text()
    pins = re.search(r"^\.subckt OTA5 +(.*)$", top, re.M)[1].split()
    check(
        len(pins) == 6 and set(pins) == set("VSS VDD OUT VBIAS INP INN".split()),
        "xRC pin order",
    )
    mos = [s.split() for s in top.splitlines() if re.match(r"^M\d+ ", s)]
    check(
        len(mos) >= 5
        and any(m[5].upper() == "NCH" for m in mos)
        and any(m[5].upper() == "PCH" for m in mos),
        "xRC device count",
    )

    # Verify EVERY extracted MOS bulk terminal has a real DC resistor path to VSS/VDD (no Vtie hack!).
    rc_unwrapped = re.sub(r"\r?\n\+\s*", " ", rc)
    calls_unwrapped = re.sub(r"\r?\n\+\s*", " ", calls)
    sub_defs = {}
    for sname, hdr, body in re.findall(
        r"^\.subckt\s+(\S+)\s+(.*?)\n(.*?)^\.ends", rc_unwrapped, re.M | re.S | re.I
    ):
        edges = re.findall(r"^r\d+\s+(\S+)\s+(\S+)\s+[\d.eE+-]+\s*$", body, re.M | re.I)
        sub_defs[sname.upper()] = (hdr.split(), edges)
    adj = {}
    for line in calls_unwrapped.splitlines():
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
        check(
            rail in seen,
            f"floating bulk {bulk} (no physical DC path to {rail}): {row}",
        )

    def data_only(text):
        return "\n".join(
            s for s in text.splitlines() if s.strip() and not s.startswith("*")
        )

    deck = (
        data_only(top)
        .replace('.include "pex.sp.pex"', data_only(rc))
        .replace('.include "pex.sp.OTA5.pxi"', data_only(calls))
    )
    check(
        ".include" not in deck
        and "Vtie_" not in deck
        and len(re.findall("^x_PM_", deck, re.M)) == 8,
        "incomplete xRC netlist",
    )
    Path("ota5.pex.sp").write_text(
        "* OTA5 mock180 xRC with physical PTAP/NTAP guard-ring body ties (zero Vtie hacks)\n"
        + deck
        + "\n"
    )
    return " ".join("0" if n == "VSS" else n.lower() for n in pins)


def layout_audit(gds_path, data):
    """Independent KLayout physical audit enforcing M3 power rails, zero M1 guardring bridge,
    tight guardring packing, double-via V1/V2 everywhere, PMOS signal-flow orientation, and label-only ports."""
    m = geom.metrics(data)
    g = db.Layout()
    g.read(str(gds_path))
    cell = g.cell("ota5")
    check(cell is not None, "missing ota5 cell in layout.gds")
    cell.flatten(-1, True)
    dbu = g.dbu
    tb = cell.bbox()

    def region(layer):
        gl, gd = data["technology"]["display"][layer][:2]
        li = g.find_layer(int(gl), int(gd))
        if li is None:
            return db.Region()
        return db.Region(cell.shapes(li)).merged()

    # 1. Zero extra square pin-layer (datatype 1) polygons
    pin_shape_count = 0
    for li in g.layer_indices():
        info = g.get_info(li)
        if info.datatype == 1:
            for sh in cell.shapes(li).each():
                if not sh.is_text():
                    pin_shape_count += 1
    check(pin_shape_count == 0, f"unexpected pin-layer shapes: {pin_shape_count}")

    # 2. Full-height Left M3 VDD rail & Right M3 VSS rail + M3 labels
    m3_gl, _ = data["technology"]["display"]["M3"][:2]
    m3_lbl_li = g.find_layer(int(m3_gl), 2)
    m3_labels = {}
    if m3_lbl_li is not None:
        for sh in cell.shapes(m3_lbl_li).each():
            if sh.is_text():
                m3_labels[sh.text.string.lower()] = db.Point(sh.text.x, sh.text.y)
    check(
        "vdd" in m3_labels and "vss" in m3_labels,
        f"vdd/vss labels must be on M3, found {sorted(m3_labels)}",
    )
    m3_reg = region("M3")
    tall_m3 = sorted(
        [p for p in m3_reg.each() if p.bbox().height() >= tb.height() * 0.85],
        key=lambda p: p.bbox().left,
    )
    check(
        len(tall_m3) == 2,
        f"expected 2 full-height vertical M3 power rails (>=85% height), found {len(tall_m3)}",
    )
    vdd_rail, vss_rail = tall_m3[0], tall_m3[1]
    check(
        vdd_rail.bbox().contains(m3_labels["vdd"])
        and vss_rail.bbox().contains(m3_labels["vss"])
        and vdd_rail.bbox().right < tb.center().x < vss_rail.bbox().left,
        "VDD must be on Left M3 rail and VSS on Right M3 rail",
    )

    # 3. Separate PTAP guardrings (dp_gr & tail_gr) with ZERO M1 bridge between them
    od_r = region("OD")
    pp_r = region("PP")
    np_r = region("NP")
    nw_r = region("NW")
    m1_r = region("M1")
    ptap_polys = sorted(list(((od_r & pp_r) - nw_r).merged().each()), key=lambda p: p.bbox().bottom)
    ntap_polys = sorted(list((od_r & np_r & nw_r).merged().each()), key=lambda p: p.bbox().bottom)
    check(len(ptap_polys) == 2, f"expected 2 separate PTAP guardrings, found {len(ptap_polys)}")
    check(len(ntap_polys) == 1, f"expected 1 NTAP guardring, found {len(ntap_polys)}")
    tail_ptap, dp_ptap = ptap_polys[0], ptap_polys[1]
    pm_ntap = ntap_polys[0]

    m1_polys = list(m1_r.each())
    tail_m1_ids = {
        idx for idx, p in enumerate(m1_polys) if not (db.Region(p) & db.Region(tail_ptap)).is_empty()
    }
    dp_m1_ids = {
        idx for idx, p in enumerate(m1_polys) if not (db.Region(p) & db.Region(dp_ptap)).is_empty()
    }
    check(
        tail_m1_ids and dp_m1_ids and tail_m1_ids.isdisjoint(dp_m1_ids),
        "dp_gr and tail_gr PTAP guardrings must NOT be bridged on M1 (connect via Right M3 VSS rail only)",
    )

    # 4. Tightest DRC-clean packing between the 3 guardrings
    dp_tail_gap_um = round((dp_ptap.bbox().bottom - tail_ptap.bbox().top) * dbu, 6)
    pm_dp_gap_um = round((pm_ntap.bbox().bottom - dp_ptap.bbox().top) * dbu, 6)
    tol_um = max(4.0 * m["grid"], 0.25 * m["m1_s"])
    max_dp_tail = max(m["od_s"], m["m1_s"], 2.0 * m["pp_enc_od"]) + tol_um
    max_pm_dp = (
        max(m["nw_enc_od"] + m["nw_s_od"], m["np_enc_od"] + m["pp_enc_od"], m["od_s"], m["m1_s"])
        + tol_um
    )
    check(
        0 < dp_tail_gap_um <= max_dp_tail + 1e-6,
        f"dp_gr<->tail_gr OD gap {dp_tail_gap_um:.4f} um exceeds compact limit {max_dp_tail:.4f} um",
    )
    check(
        0 < pm_dp_gap_um <= max_pm_dp + 1e-6,
        f"pm_gr<->dp_gr OD gap {pm_dp_gap_um:.4f} um exceeds compact limit {max_pm_dp:.4f} um",
    )

    # 5. Double-via (>= 2 cuts) guaranteed on EVERY V1 and V2 cluster
    via_stats = {}
    for vl in ("V1", "V2"):
        vw = int(round(geom.rule_val(data, vl + ".W", 0.24) / dbu))
        vs = int(round(geom.rule_val(data, vl + ".S", 0.24) / dbu))
        gl, gd = data["technology"]["display"][vl][:2]
        li = g.find_layer(int(gl), int(gd))
        boxes = [sh.bbox() for sh in cell.shapes(li).each() if not sh.is_text()] if li is not None else []
        check(len(boxes) >= 2, f"missing {vl} vias in layout.gds")
        pad = vs + vw
        parent = list(range(len(boxes)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i in range(len(boxes)):
            bi = boxes[i].enlarged(pad, pad)
            for j in range(i + 1, len(boxes)):
                if bi.overlaps(boxes[j]):
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[ri] = rj
        clusters = {}
        for i in range(len(boxes)):
            clusters.setdefault(find(i), []).append(boxes[i])
        sizes = [len(v) for v in clusters.values()]
        singles = sum(1 for sz in sizes if sz < 2)
        check(
            singles == 0,
            f"found {singles} single-cut {vl} via cluster(s) in layout.gds (all V1/V2 must be >= 2 cuts)",
        )
        via_stats[vl] = dict(clusters=len(clusters), min_cuts=min(sizes), total_cuts=len(boxes))

    # 6. PMOS signal-flow orientation: active mirror gates face DOWN (< PMOS OD), dummy gates face UP (> PMOS OD)
    pm_act_od = (od_r & pp_r & nw_r).merged()
    check(not pm_act_od.is_empty(), "PMOS active OD not found inside NW")
    pm_ob = pm_act_od.bbox()
    po_ct_nw = (region("CT") & region("PO") & nw_r).merged()
    po_ct_boxes = [p.bbox() for p in po_ct_nw.each()]
    below_cts = [b for b in po_ct_boxes if b.center().y < pm_ob.bottom]
    above_cts = [b for b in po_ct_boxes if b.center().y > pm_ob.top]
    check(
        below_cts
        and above_cts
        and min(b.left for b in above_cts) < min(b.left for b in below_cts)
        and max(b.right for b in above_cts) > max(b.right for b in below_cts),
        f"PMOS gate signal-flow check failed: below={len(below_cts)}, above={len(above_cts)}",
    )

    return dict(
        m3_power_rails=True,
        no_guardring_m1_bridge=True,
        no_pin_layer_shapes=True,
        double_via_clean=True,
        pmos_signal_flow=True,
        compact_guardring_packing=True,
        dp_tail_od_gap_um=dp_tail_gap_um,
        pm_dp_od_gap_um=pm_dp_gap_um,
        vias=via_stats,
    )


def controls(base, data):
    """Inject isolated faults in copies only (geometry-derived, backend-agnostic). Keep nominal intact."""
    m = geom.metrics(data)
    for case in ("narrow", "wrong_w", "no_tap", "extra_m2"):
        folder = Path(case)
        folder.mkdir(exist_ok=True)
        for name in ("layout.gds", "source.cdl", "devices.cdl", "mock180.drc", "mock180.lvs"):
            shutil.copy(name, folder)

    # Read top bounding box & OUT M2 pin location from nominal layout.gds
    g_nom = db.Layout()
    g_nom.read("layout.gds")
    c_nom = g_nom.cell("ota5")
    tb = c_nom.bbox()
    right_um = tb.right * g_nom.dbu
    bot_um = tb.bottom * g_nom.dbu

    def add(case, layer, box):
        g = db.Layout()
        dest = Path(case) / "layout.gds"
        g.read(str(dest))
        gl, gd = data["technology"]["display"][layer][:2]
        g.cell("ota5").shapes(g.layer(gl, gd)).insert(db.DBox(*box))
        g.write(str(dest))

    # 1. Narrow M1 fault (0.5 * M1.W) outside bbox -> must trigger M1.W DRC violation.
    nw = geom.snap(m["m1_w"] / 2.0, m["grid"])
    x_flt = geom.snap(right_um + 1.0, m["grid"])
    y_flt = geom.snap(bot_um, m["grid"])
    add("narrow", "M1", (x_flt, y_flt, x_flt + nw, y_flt + 1.0))
    execute(Path("narrow"), "drc", "-drc", "mock180.drc")
    check(
        re.search(
            r"RULECHECK\s+M1\.W\s+.*TOTAL Result Count\s*=\s*[1-9]",
            Path("narrow/drc.summary").read_text(),
        ),
        "missed M1 width fault",
    )

    # 2. Transistor width mismatch (+50% on MM1) -> must trigger LVS property error.
    path = Path("wrong_w/source.cdl")

    def _bump_w(match):
        cur = geom.parse_um(match.group(2))
        return match.group(1) + geom.format_um(geom.snap(cur * 1.5, m["grid"]))

    modified, n = re.subn(
        r"^(MM1\s+.*?\bW=)([^\s]+)", _bump_w, path.read_text(), count=1, flags=re.M
    )
    check(n == 1, "missing M1")
    path.write_text(modified)
    log = execute(
        path.parent, "lvs", "-lvs", "-hier", "-spice", "extracted.sp", "mock180.lvs"
    )
    check(
        "LVS completed. INCORRECT." in log
        and "Property errors" in Path("wrong_w/lvs.report").read_text(),
        "missed width mismatch",
    )

    # 3. Missing substrate tap fault -> deleting ALL PTAP OD (OD & PP - NW) must cause LVS INCORRECT.
    g = db.Layout()
    notap_gds = Path("no_tap/layout.gds")
    g.read(str(notap_gds))
    cell = g.cell("ota5")
    cell.flatten(-1, True)
    od_l = g.layer(*data["technology"]["display"]["OD"][:2])
    pp_l = g.layer(*data["technology"]["display"]["PP"][:2])
    nw_l = g.layer(*data["technology"]["display"]["NW"][:2])
    od_r = db.Region(cell.shapes(od_l)).merged()
    pp_r = db.Region(cell.shapes(pp_l)).merged()
    nw_r = db.Region(cell.shapes(nw_l)).merged()
    ptap_r = (od_r & pp_r) - nw_r
    check(not ptap_r.is_empty(), "PTAP OD not found")
    rem_od = od_r - ptap_r
    cell.shapes(od_l).clear()
    cell.shapes(od_l).insert(rem_od)
    g.write(str(notap_gds))
    log = execute(
        Path("no_tap"), "lvs", "-lvs", "-hier", "-spice", "extracted.sp", "mock180.lvs"
    )
    check("LVS completed. INCORRECT." in log, "missed missing body tap")

    # 4. Extra exact +0.40 um^2 M2 area touching OUT -> +0.4 * METALS["M2"][1] = +0.12 fF (no nominal tab needed).
    m2_gl, m2_gd = data["technology"]["display"]["M2"][:2]
    m2_lbl_l = g_nom.find_layer(int(m2_gl), 2)
    out_pt = None
    if m2_lbl_l is not None:
        rec = c_nom.begin_shapes_rec(m2_lbl_l)
        while not rec.at_end():
            sh = rec.shape()
            if sh.is_text() and sh.text.string.lower() == "out":
                t = sh.text.transformed(rec.trans())
                out_pt = db.Point(t.x, t.y)
                break
            rec.next()
    check(out_pt is not None, "OUT M2 label not found in layout.gds")
    m2_li = g_nom.layer(int(m2_gl), int(m2_gd))
    m2_reg = db.Region(c_nom.begin_shapes_rec(m2_li)).merged()
    out_poly = next((p for p in m2_reg.each() if p.bbox().contains(out_pt)), None)
    check(out_poly is not None, "OUT M2 polygon not found")
    other_m2 = m2_reg - db.Region(out_poly)
    ob = out_poly.bbox()
    dbu = g_nom.dbu
    grid_dbu = max(1, int(round(m["grid"] / dbu)))
    m2_w_dbu = int(round(geom.rule_val(data, "M2.W", 0.28) / dbu))
    m2_s_dbu = int(round(geom.rule_val(data, "M2.S", 0.28) / dbu))
    target_area_dbu2 = int(round(0.4 / (dbu * dbu)))
    cell_right_dbu = tb.right

    def _snap_dbu(val):
        return (int(val) // grid_dbu) * grid_dbu

    # Attach an exact +0.400000 um^2 M2 strip cleanly off OUT without touching any other M2 polygon.
    added_boxes = None
    h400 = int(round(0.4 / dbu))
    out_reg = db.Region(out_poly)
    # Candidate heights: prefer 0.4 um when it fits cleanly inside OUT's Y band, else OUT's own bar height / m2_w
    y_candidates = []
    # Find the exact horizontal span of out_poly near out_pt.y (and near top/bottom of out_poly)
    for h_try in (h400, min(h400, ob.height()), m2_w_dbu):
        h_try = max(m2_w_dbu, _snap_dbu(h_try))
        w_try = max(grid_dbu, int(round((target_area_dbu2 / h_try) / grid_dbu)) * grid_dbu)
        for y_try in (
            _snap_dbu(out_pt.y - h_try // 2),
            _snap_dbu(ob.bottom),
            _snap_dbu(ob.top - h_try),
        ):
            y_candidates.append((y_try, h_try, w_try))
    for y_try, h_try, w_try in y_candidates:
        # Find exact rightmost x of out_poly within [y_try, y_try + h_try]
        band = out_reg & db.Region(db.Box(ob.left, y_try, ob.right, y_try + h_try))
        if band.is_empty():
            continue
        x_r = band.bbox().right
        cand = db.Box(x_r, y_try, x_r + w_try, y_try + h_try)
        touches = not (db.Region(cand.enlarged(1, 0)) & out_reg).is_empty()
        disjoint_out = (db.Region(cand) & out_reg).is_empty()
        clear_other = (other_m2 & db.Region(cand.enlarged(m2_s_dbu, m2_s_dbu))).is_empty()
        if touches and disjoint_out and clear_other:
            added_boxes = [cand]
            break
    if added_boxes is None:
        # Fallback: bridge cleanly past cell_right on a clear horizontal M2 lane with exact remaining area
        x_pad = _snap_dbu(cell_right_dbu + m2_s_dbu + 2 * grid_dbu)
        for y_try in (_snap_dbu(out_pt.y - m2_w_dbu // 2), _snap_dbu(ob.bottom), _snap_dbu(ob.top - m2_w_dbu)):
            band = out_reg & db.Region(db.Box(ob.left, y_try, ob.right, y_try + m2_w_dbu))
            if band.is_empty():
                continue
            x_r = band.bbox().right
            neck = db.Box(x_r, y_try, x_pad, y_try + m2_w_dbu)
            if (other_m2 & db.Region(neck.enlarged(m2_s_dbu, m2_s_dbu))).is_empty():
                neck_added = (db.Region(neck) - m2_reg).area()
                rem = target_area_dbu2 - neck_added
                if rem > 0:
                    pad_h = h400
                    pad_w = max(grid_dbu, int(round((rem / pad_h) / grid_dbu)) * grid_dbu)
                    pad = db.Box(x_pad, y_try, x_pad + pad_w, y_try + pad_h)
                    if (other_m2 & db.Region(pad.enlarged(m2_s_dbu, m2_s_dbu))).is_empty():
                        added_boxes = [neck, pad]
                        break
    check(added_boxes is not None, "could not find DRC-clear +0.4 um^2 M2 attachment on OUT")
    net_added_um2 = ((db.Region(added_boxes) | m2_reg).merged().area() - m2_reg.area()) * dbu * dbu
    check(
        math.isclose(net_added_um2, 0.4, abs_tol=0.001),
        f"unexpected extra_m2 area {net_added_um2:.6f} != 0.4 um^2",
    )
    for bx in added_boxes:
        add("extra_m2", "M2", (bx.left * dbu, bx.bottom * dbu, bx.right * dbu, bx.top * dbu))
    changed = extract(Path("extra_m2"), data)
    delta = changed["nets"]["OUT"]["c_ff"] - base["nets"]["OUT"]["c_ff"]
    check(
        math.isclose(delta, 0.4 * METALS["M2"][1], abs_tol=0.0005),
        f"M2 capacitance sensitivity: {delta} != {0.4 * METALS['M2'][1]}",
    )
    return dict(
        m1_width_rejected=True,
        mos_width_rejected=True,
        missing_tap_rejected=True,
        extra_m2_out_delta_ff=delta,
    )
