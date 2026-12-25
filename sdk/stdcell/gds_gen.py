"""Exact Rule-Driven GDSII Layout Emitter (TSMC40LP BWP12T Tapless + Tapped + Full Abutment Array).

Emits:
- Core logic cells (with BWP shared boundary dummy poly on x=0 and x=W when arch.bwp=True)
- Dedicated physical TAPCELL (P+ sub tap + N+ well tap with clean abutment-safe swapped implants)
- Physical filler cells (FILL1/FILL2/FILL4 with continuous rails, well, implants, and BWP dummy poly)
- LVS/xRC physical-bulk wrapper ([TAPCELL | DUT] for zero-VIRTUAL-CONNECT OpenPDK verification)
- Full-coverage 4-row abutment verification array (R0/MY/MX/R180, shared VDD & VSS rails, TAPCELLs)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import klayout.db as db

from .netlist import CellNetlist
from .placer import PlacementResult
from .router import GatePolyPin, RouteResult
from .tech import CellArch, TechProfile, snap_ceil, snap_floor, snap_nearest


def _insert_merged(
    layout: db.Layout,
    cell: db.Cell,
    layer_tuple: Tuple[int, int],
    boxes: Sequence[Tuple[float, float, float, float]],
) -> None:
    """Merge rectangles cleanly via KLayout Region (Playbook rule: zero overlapping same-layer rects)."""
    if not boxes:
        return
    l_idx = layout.layer(*layer_tuple)
    reg = db.Region()
    inv_dbu = round(1.0 / layout.dbu)
    for x0, y0, x1, y1 in boxes:
        ix0 = int(round(x0 * inv_dbu))
        iy0 = int(round(y0 * inv_dbu))
        ix1 = int(round(x1 * inv_dbu))
        iy1 = int(round(y1 * inv_dbu))
        if ix1 > ix0 and iy1 > iy0:
            reg.insert(db.Box(ix0, iy0, ix1, iy1))
    reg.merge()
    cell.shapes(l_idx).insert(reg)


def _contact_array_1d(lo: float, hi: float, ct_w: float, ct_s: float, enc: float, grid: float) -> List[float]:
    """Return centered contact center coordinates fitting strictly inside [lo + enc, hi - enc]."""
    c_min = snap_ceil(lo + enc + ct_w / 2.0, grid)
    c_max = snap_floor(hi - enc - ct_w / 2.0, grid)
    if c_max < c_min - 1e-9:
        return [snap_nearest(0.5 * (lo + hi), grid)]
    pitch = round(ct_w + ct_s, 9)
    cnt = max(1, int(math.floor((c_max - c_min + 1e-9) / pitch)) + 1)
    total = (cnt - 1) * pitch
    start = snap_nearest(0.5 * (c_min + c_max - total), grid)
    start = max(c_min, min(c_max - total, start))
    return [round(start + i * pitch, 9) for i in range(cnt)]


def _emit_tapcell_into_layout(
    layout: db.Layout,
    cell_name: str,
    netlist: CellNetlist,
    num_sites: int,
    tech: TechProfile,
    arch: CellArch,
) -> db.Cell:
    """Emit a dedicated TSMC40LP-style BWP physical well/substrate TAPCELL.

    Bottom half [0, y_imp_mid]: PP implant + PTAP OD + CT array + M1 strap to VSS (Y=0).
    Top half [y_imp_mid, H]:    NP implant + NTAP OD + CT array + M1 strap to VDD (Y=H).
    Swapped implants stay strictly inside [0, W] x [0, H] so horizontal and vertical
    abutment with ANY logic cell (R0/MX/MY/R180) satisfies NP.DISJOINT.PP & NP/PP.ENC.OD!
    """
    c = layout.create_cell(cell_name)
    sites = max(arch.tapcell_sites, num_sites)
    W = round(sites * arch.cpp, 9)
    H = arch.cell_height
    g = arch.grid

    po_w = tech.rule("PO.W", 0.04)
    po_ext_od = tech.rule("PO.EXT.OD", 0.10)
    od_s_po = tech.rule("OD.S.PO", 0.03)
    ct_w = tech.rule("CT.W", 0.06)
    ct_s = tech.rule("CT.S", 0.09)
    od_enc_ct = tech.rule("OD.ENC.CT", 0.02)
    m1_enc_ct = tech.rule("M1.ENC.CT", 0.02)
    imp_enc = max(tech.rule("NP.ENC.OD", 0.05), tech.rule("PP.ENC.OD", 0.05))

    boxes: Dict[str, List[Tuple[float, float, float, float]]] = {
        "OD": [], "PO": [], "CT": [], "M1": [], "NW": [], "NP": [], "PP": [],
        "PRB": [(0.0, 0.0, W, H)],
    }

    # Power rails
    boxes["M1"].append((0.0, -arch.rail_half, W, arch.rail_half))
    boxes["M1"].append((0.0, H - arch.rail_half, W, H + arch.rail_half))

    # Continuous NWell matching all core logic cells
    boxes["NW"].append((-arch.nw_overhang_x, arch.y_nw_bot, W + arch.nw_overhang_x, arch.y_nw_top))

    # Swapped implants (PP on bottom for PTAP, NP on top for NTAP) strictly inside [0, W] x [0, H]
    boxes["PP"].append((0.0, 0.0, W, arch.y_imp_mid))
    boxes["NP"].append((0.0, arch.y_imp_mid, W, H))

    # BWP boundary dummy poly strips on x=0 and x=W (exact match to logic cells!)
    if arch.bwp:
        po_y0 = round(arch.y_n_bot - po_ext_od, 9)
        po_y1 = round(arch.y_p_top + po_ext_od, 9)
        boxes["PO"].append((-po_w / 2.0, po_y0, po_w / 2.0, po_y1))
        boxes["PO"].append((W - po_w / 2.0, po_y0, W + po_w / 2.0, po_y1))

    # Tap OD X span clears boundary dummy poly (od_s_po) AND boundary implant edge (imp_enc)
    x_pad = snap_ceil(max(imp_enc, (po_w / 2.0 + od_s_po) if arch.bwp else 0.0, arch.od_min_x), g)
    od_x0 = x_pad
    od_x1 = round(W - x_pad, 9)

    # PTAP OD (bottom) & NTAP OD (top) matching core active Y bounds (guaranteed NW.S.OD & NW.ENC.OD!)
    ptap_y0, ptap_y1 = arch.y_n_bot, round(arch.y_n_bot + arch.std_wn, 9)
    ntap_y0, ntap_y1 = round(arch.y_p_top - arch.std_wp, 9), arch.y_p_top
    boxes["OD"].append((od_x0, ptap_y0, od_x1, ptap_y1))
    boxes["OD"].append((od_x0, ntap_y0, od_x1, ntap_y1))

    # Multi-contact arrays inside PTAP and NTAP
    ct_xs = _contact_array_1d(od_x0, od_x1, ct_w, ct_s, od_enc_ct, g)
    ptap_ct_ys = _contact_array_1d(ptap_y0, ptap_y1, ct_w, ct_s, od_enc_ct, g)
    ntap_ct_ys = _contact_array_1d(ntap_y0, ntap_y1, ct_w, ct_s, od_enc_ct, g)

    hct = ct_w / 2.0
    hm1 = max(arch.m1_pad_w, arch.v1_m1_pad_w) / 2.0
    for cx in ct_xs:
        for cy in ptap_ct_ys:
            boxes["CT"].append((cx - hct, cy - hct, cx + hct, cy + hct))
        for cy in ntap_ct_ys:
            boxes["CT"].append((cx - hct, cy - hct, cx + hct, cy + hct))
    # Emit ONE solid wide M1 strap covering all tap columns (zero narrow same-net slots!)
    boxes["M1"].append((ct_xs[0] - hm1, 0.0, ct_xs[-1] + hm1, round(ptap_ct_ys[-1] + hct + m1_enc_ct, 9)))
    boxes["M1"].append((ct_xs[0] - hm1, round(ntap_ct_ys[0] - hct - m1_enc_ct, 9), ct_xs[-1] + hm1, H))

    for lname, blist in boxes.items():
        if lname in tech.layers and blist:
            _insert_merged(layout, c, tech.layers[lname], blist)

    m1_pin_l = layout.layer(*tech.pin_layers["M1"])
    m1_lbl_l = layout.layer(*tech.label_layers["M1"])
    c.shapes(m1_pin_l).insert(db.DBox(0.0, -arch.rail_half, W, arch.rail_half))
    c.shapes(m1_lbl_l).insert(db.DText(netlist.ground_net, W / 2.0, 0.0))
    c.shapes(m1_pin_l).insert(db.DBox(0.0, H - arch.rail_half, W, H + arch.rail_half))
    c.shapes(m1_lbl_l).insert(db.DText(netlist.power_net, W / 2.0, H))
    return c


def _emit_cell_into_layout(
    layout: db.Layout,
    cell_name: str,
    netlist: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    tech: TechProfile,
    arch: CellArch,
) -> db.Cell:
    """Populate a single standard cell (logic, filler, or tapcell) with exact DRC-clean geometry."""
    kind = pl.stats.get("kind", "logic")
    if kind == "tapcell":
        return _emit_tapcell_into_layout(layout, cell_name, netlist, pl.num_slots + 1, tech, arch)

    c = layout.create_cell(cell_name)
    S = pl.num_slots
    W = arch.cell_width(S)
    H = arch.cell_height
    g = arch.grid

    po_w = tech.rule("PO.W", 0.04)
    po_ext_od = tech.rule("PO.EXT.OD", 0.10)
    od_ext_po = tech.rule("OD.EXT.PO", 0.11)
    od_s_po = tech.rule("OD.S.PO", 0.03)
    ct_w = tech.rule("CT.W", 0.06)
    m1_w = tech.rule("M1.W", 0.07)
    m2_w = tech.rule("M2.W", 0.07)
    v1_w = tech.rule("V1.W", 0.07)
    imp_enc = max(tech.rule("NP.ENC.OD", 0.05), tech.rule("PP.ENC.OD", 0.05))

    boxes: Dict[str, List[Tuple[float, float, float, float]]] = {
        "OD": [], "PO": [], "CT": [], "M1": [], "M2": [], "V1": [],
        "NW": [], "NP": [], "PP": [],
        "PRB": [(0.0, 0.0, W, H)],
    }

    # 1. Power rails (VSS centered at Y=0, VDD centered at Y=H)
    boxes["M1"].append((0.0, -arch.rail_half, W, arch.rail_half))
    boxes["M1"].append((0.0, H - arch.rail_half, W, H + arch.rail_half))

    # 2. Well, Implants, and (optional) Rail-Embedded Taps
    if arch.tap_mode == "tapped":
        boxes["OD"].append((arch.od_min_x, -arch.tap_od_half, W - arch.od_min_x, arch.tap_od_half))
        boxes["OD"].append((arch.od_min_x, H - arch.tap_od_half, W - arch.od_min_x, H + arch.tap_od_half))
        for k in range(S + 1):
            xc = arch.sd_x(k)
            boxes["CT"].append((xc - ct_w / 2.0, -ct_w / 2.0, xc + ct_w / 2.0, ct_w / 2.0))
            boxes["CT"].append((xc - ct_w / 2.0, H - ct_w / 2.0, xc + ct_w / 2.0, H + ct_w / 2.0))
        boxes["PP"].append((0.0, -arch.tap_imp_half, W, arch.tap_imp_half))
        boxes["NP"].append((0.0, arch.tap_imp_half, W, arch.y_imp_mid))
        boxes["PP"].append((0.0, arch.y_imp_mid, W, H - arch.tap_imp_half))
        boxes["NP"].append((0.0, H - arch.tap_imp_half, W, H + arch.tap_imp_half))
    else:
        # Clean TSMC40LP tapless 2-band implants strictly within [0, W] x [0, H]
        boxes["NP"].append((0.0, 0.0, W, arch.y_imp_mid))
        boxes["PP"].append((0.0, arch.y_imp_mid, W, H))

    boxes["NW"].append((-arch.nw_overhang_x, arch.y_nw_bot, W + arch.nw_overhang_x, arch.y_nw_top))

    # 3. BWP Boundary Dummy Poly on x=0 and x=W (and regular interior dummy poly for FILL cells!)
    if arch.bwp:
        po_y0 = round(arch.y_n_bot - po_ext_od, 9)
        po_y1 = round(arch.y_p_top + po_ext_od, 9)
        boxes["PO"].append((-po_w / 2.0, po_y0, po_w / 2.0, po_y1))
        boxes["PO"].append((W - po_w / 2.0, po_y0, W + po_w / 2.0, po_y1))
        if kind == "filler":
            for s in range(S):
                gx = arch.gate_x(s)
                boxes["PO"].append((gx - po_w / 2.0, po_y0, gx + po_w / 2.0, po_y1))

    # 4. Active diffusion (OD) strips with stepped transitions for varying transistor widths
    for row_pol, slots in (("n", pl.nmos_slots), ("p", pl.pmos_slots)):
        for s in range(S):
            pf = slots[s]
            if pf is None:
                continue
            gx = arch.gate_x(s)
            hl = pf.tx.l / 2.0
            gate_x0 = round(gx - hl, 9)
            gate_x1 = round(gx + hl, 9)

            prev_f = slots[s - 1] if s > 0 else None
            if prev_f is None:
                x0 = round(arch.sd_x(s) - arch.od_endcap_from_ct, 9)
            elif pf.tx.w > prev_f.tx.w + 1e-9:
                prev_gx1 = round(arch.gate_x(s - 1) + prev_f.tx.l / 2.0, 9)
                x0 = snap_floor(gate_x0 - od_ext_po, g)
                x0 = max(x0, snap_ceil(prev_gx1 + od_s_po, g))
            else:
                x0 = arch.sd_x(s)

            next_f = slots[s + 1] if (s + 1 < S) else None
            if next_f is None:
                x1 = round(arch.sd_x(s + 1) + arch.od_endcap_from_ct, 9)
            elif pf.tx.w > next_f.tx.w + 1e-9:
                next_gx0 = round(arch.gate_x(s + 1) - next_f.tx.l / 2.0, 9)
                x1 = snap_ceil(gate_x1 + od_ext_po, g)
                x1 = min(x1, snap_floor(next_gx0 - od_s_po, g))
            else:
                x1 = arch.sd_x(s + 1)

            if row_pol == "n":
                y0, y1 = arch.y_n_bot, round(arch.y_n_bot + pf.tx.w, 9)
            else:
                y0, y1 = round(arch.y_p_top - pf.tx.w, 9), arch.y_p_top
            boxes["OD"].append((x0, y0, x1, y1))

            mk = tech.vt_markers.get(pf.tx.vt)
            if mk and mk in tech.layers:
                boxes.setdefault(mk, []).append((x0 - imp_enc, y0 - imp_enc, x1 + imp_enc, y1 + imp_enc))

    # 5. Collect chosen poly pins indexed by (slot, side)
    pins_by_slot: Dict[Tuple[int, str], List[GatePolyPin]] = {}
    for rt in rr.routes.values():
        for gp in rt.poly_pins:
            pins_by_slot.setdefault((gp.slot, gp.side), []).append(gp)

    # 6. Gate Poly (PO) vertical 1D strips
    for s in range(S):
        pf = pl.pmos_slots[s]
        nf = pl.nmos_slots[s]
        if pf is None and nf is None:
            # In BWP mode, keep uniform dummy poly pitch across diffusion breaks too!
            if arch.bwp and kind == "logic":
                gx = arch.gate_x(s)
                po_y0 = round(arch.y_n_bot - po_ext_od, 9)
                po_y1 = round(arch.y_p_top + po_ext_od, 9)
                boxes["PO"].append((gx - po_w / 2.0, po_y0, gx + po_w / 2.0, po_y1))
            continue
        gx = arch.gate_x(s)
        if pf and nf and pf.gate_net == nf.gate_net:
            l_eff = max(pf.tx.l, nf.tx.l)
            hl = l_eff / 2.0
            y0 = round(arch.y_n_bot - po_ext_od, 9)
            y1 = round(arch.y_p_top + po_ext_od, 9)
            boxes["PO"].append((gx - hl, y0, gx + hl, y1))
        else:
            if nf is not None:
                hl = nf.tx.l / 2.0
                y0 = round(arch.y_n_bot - po_ext_od, 9)
                y1 = round(arch.y_n_bot + nf.tx.w + po_ext_od, 9)
                for gp in pins_by_slot.get((s, "n"), []):
                    yc = arch.m1_tracks_y[gp.ct_row]
                    y1 = max(y1, round(yc + arch.po_pad_w / 2.0, 9))
                boxes["PO"].append((gx - hl, y0, gx + hl, y1))
            if pf is not None:
                hl = pf.tx.l / 2.0
                y0 = round(arch.y_p_top - pf.tx.w - po_ext_od, 9)
                y1 = round(arch.y_p_top + po_ext_od, 9)
                for gp in pins_by_slot.get((s, "p"), []):
                    yc = arch.m1_tracks_y[gp.ct_row]
                    y0 = min(y0, round(yc - arch.po_pad_w / 2.0, 9))
                boxes["PO"].append((gx - hl, y0, gx + hl, y1))

    # 7. Horizontal Poly Jumpers (only emitted in non-BWP legacy mode)
    for pj in rr.poly_jumpers:
        x0 = arch.gate_x(pj.slot_left)
        x1 = arch.gate_x(pj.slot_right)
        yc = arch.m1_tracks_y[pj.row]
        boxes["PO"].append((x0, yc - po_w / 2.0, x1, yc + po_w / 2.0))

    # 8. Gate Poly Contacts, centered PO landing islands, and M1 pads
    m1_route_w = max(arch.m1_pad_w, arch.v1_m1_pad_w)
    m2_route_w = arch.v1_m2_pad_w
    for rt in rr.routes.values():
        for gp in rt.poly_pins:
            xc = arch.col_x(gp.ct_col)
            gx = arch.col_x(gp.gate_col)
            yc = arch.m1_tracks_y[gp.ct_row]
            hp = arch.po_pad_w / 2.0
            hm1 = m1_route_w / 2.0
            hct = ct_w / 2.0
            boxes["PO"].append((xc - hp, yc - hp, xc + hp, yc + hp))
            if gp.ct_col != gp.gate_col:
                boxes["PO"].append((min(xc, gx), yc - po_w / 2.0, max(xc, gx), yc + po_w / 2.0))
            boxes["CT"].append((xc - hct, yc - hct, xc + hct, yc + hct))
            boxes["M1"].append((xc - hm1, yc - hm1, xc + hm1, yc + hm1))

    # 9. S/D Contacts (CT) and S/D M1 bars (including VDD/VSS rail straps)
    for bar in rr.sd_bars:
        xc = arch.col_x(bar.col)
        hm1 = m1_route_w / 2.0
        hct = ct_w / 2.0
        boxes["M1"].append((xc - hm1, bar.bar_y0, xc + hm1, bar.bar_y1))
        for cy in bar.ct_ys:
            boxes["CT"].append((xc - hct, cy - hct, xc + hct, cy + hct))

    # 10. Routed Metal Wires (M1, optional M2) and Via1 (V1)
    # Using uniform pad-matched wide metal width eliminates all same-net concave notches/slots!
    for rt in rr.routes.values():
        for lay, col, row in rt.nodes:
            xc = arch.col_x(col)
            yc = arch.m1_tracks_y[row]
            hw = (m1_route_w if lay == 0 else m2_route_w) / 2.0
            lname = "M1" if lay == 0 else "M2"
            boxes[lname].append((xc - hw, yc - hw, xc + hw, yc + hw))
        for (l1, c1, r1), (l2, c2, r2) in rt.edges:
            if l1 != l2:
                continue
            x1, y1 = arch.col_x(c1), arch.m1_tracks_y[r1]
            x2, y2 = arch.col_x(c2), arch.m1_tracks_y[r2]
            hw = (m1_route_w if l1 == 0 else m2_route_w) / 2.0
            lname = "M1" if l1 == 0 else "M2"
            boxes[lname].append((min(x1, x2) - hw, min(y1, y2) - hw, max(x1, x2) + hw, max(y1, y2) + hw))
        for col, row in rt.vias:
            xc = arch.col_x(col)
            yc = arch.m1_tracks_y[row]
            hv = v1_w / 2.0
            hm1 = m1_route_w / 2.0
            hm2 = m2_route_w / 2.0
            boxes["V1"].append((xc - hv, yc - hv, xc + hv, yc + hv))
            boxes["M1"].append((xc - hm1, yc - hm1, xc + hm1, yc + hm1))
            boxes["M2"].append((xc - hm2, yc - hm2, xc + hm2, yc + hm2))

    # Merge all touching same-layer rectangles cleanly into single polygons!
    for lname, blist in boxes.items():
        if lname in tech.layers and blist:
            _insert_merged(layout, c, tech.layers[lname], blist)

    # 11. Pin rectangles (datatype 1) & Text Labels (datatype 2) matching OpenPDK mapfile / Calibre LVS
    m1_pin_l = layout.layer(*tech.pin_layers["M1"])
    m1_lbl_l = layout.layer(*tech.label_layers["M1"])
    m2_pin_l = layout.layer(*tech.pin_layers["M2"])
    m2_lbl_l = layout.layer(*tech.label_layers["M2"])

    c.shapes(m1_pin_l).insert(db.DBox(0.0, -arch.rail_half, W, arch.rail_half))
    c.shapes(m1_lbl_l).insert(db.DText(netlist.ground_net, W / 2.0, 0.0))
    c.shapes(m1_pin_l).insert(db.DBox(0.0, H - arch.rail_half, W, H + arch.rail_half))
    c.shapes(m1_lbl_l).insert(db.DText(netlist.power_net, W / 2.0, H))

    for pname, (lay, col, row) in rr.port_access.items():
        xc = arch.col_x(col)
        yc = arch.m1_tracks_y[row]
        if lay == 0:
            hm = arch.m1_pad_w / 2.0
            c.shapes(m1_pin_l).insert(db.DBox(xc - hm, yc - hm, xc + hm, yc + hm))
            c.shapes(m1_lbl_l).insert(db.DText(pname, xc, yc))
        else:
            hm = arch.v1_m2_pad_w / 2.0
            c.shapes(m2_pin_l).insert(db.DBox(xc - hm, yc - hm, xc + hm, yc + hm))
            c.shapes(m2_lbl_l).insert(db.DText(pname, xc, yc))

    return c


def emit_cell_gds(
    netlist: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
) -> Path:
    """Emit a standalone GDSII file for one standard cell."""
    layout = db.Layout()
    layout.dbu = 1.0 / tech.dbu
    _emit_cell_into_layout(layout, netlist.name, netlist, pl, rr, tech, arch)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    layout.write(str(p))
    return p


def emit_lvs_wrapper_gds(
    netlist: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
) -> Path:
    """Emit a flattened [TAPCELL | DUT] GDSII under top cell `netlist.name` for physical-bulk LVS/xRC.

    In tapless 40nm BWP architecture, logic cells have no internal well taps; abutting a TAPCELL
    on the left provides real physical NTAP->NW and PTAP->psub ties so OpenPDK Calibre LVS/xRC
    verifies exact transistor netlist AND physical bulk connectivity with ZERO VIRTUAL CONNECT!
    """
    layout = db.Layout()
    layout.dbu = 1.0 / tech.dbu
    if arch.tap_mode == "tapped" or pl.stats.get("kind") in ("tapcell", "filler"):
        _emit_cell_into_layout(layout, netlist.name, netlist, pl, rr, tech, arch)
    else:
        inv_dbu = round(1.0 / layout.dbu)
        tap_net = CellNetlist(name="_TAP_SUB", ports=["VDD", "VSS"], transistors=[])
        tap_cell = _emit_tapcell_into_layout(layout, "_TAP_SUB", tap_net, arch.tapcell_sites, tech, arch)
        dut_cell = _emit_cell_into_layout(layout, "_DUT_SUB", netlist, pl, rr, tech, arch)
        w_tap_dbu = int(round(arch.tapcell_sites * arch.cpp * inv_dbu))

        top = layout.create_cell(netlist.name)
        top.insert(db.CellInstArray(tap_cell.cell_index(), db.Trans(db.Trans.R0, 0, 0)))
        top.insert(db.CellInstArray(dut_cell.cell_index(), db.Trans(db.Trans.R0, w_tap_dbu, 0)))
        top.flatten(-1, True)
        # Cleanly merge overlapping shapes (boundary dummy poly, rails, NW) at top level
        # NOTE: materialize merged polygons to a Python list BEFORE .clear() (KLayout deep-region gotcha!)
        for lname in ("OD", "PO", "M1", "M2", "NW", "NP", "PP"):
            if lname in tech.layers:
                li = layout.find_layer(*tech.layers[lname])
                if li is not None:
                    polys = list(db.Region(top.begin_shapes_rec(li)).merged().each())
                    top.shapes(li).clear()
                    for poly in polys:
                        top.shapes(li).insert(poly)
        # Keep only one VDD and one VSS text label at top to avoid duplicate port label noise
        m1_lbl_l = layout.find_layer(*tech.label_layers["M1"])
        if m1_lbl_l is not None:
            seen_pg = set()
            for sh in list(top.shapes(m1_lbl_l).each()):
                if sh.is_text() and sh.text.string.upper() in ("VDD", "VSS"):
                    key = sh.text.string.upper()
                    if key in seen_pg:
                        sh.delete()
                    else:
                        seen_pg.add(key)

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    layout.write(str(p))
    return p


def emit_library_gds(
    cell_records: Sequence[Tuple[CellNetlist, PlacementResult, RouteResult]],
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
) -> Path:
    """Emit a single multi-cell library GDSII file containing all cells."""
    layout = db.Layout()
    layout.dbu = 1.0 / tech.dbu
    for netlist, pl, rr in cell_records:
        _emit_cell_into_layout(layout, netlist.name, netlist, pl, rr, tech, arch)
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    layout.write(str(p))
    return p


def emit_abutment_array_gds(
    cell_records: Sequence[Tuple[CellNetlist, PlacementResult, RouteResult]],
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
    top_name: str = "ABUT_ARRAY",
) -> Path:
    """Emit a full-coverage 4-row abutment verification array (Playbook verification.md standard).

    Exercises:
    - Row 0 (R0/MY), Row 1 (MX/R180 sharing VDD with Row 0),
      Row 2 (R0/MY sharing VSS with Row 1), Row 3 (MX/R180 sharing VDD with Row 2)
    - Dedicated TAPCELL placed in every row (avoiding TAPCELL-next-to-TAPCELL)
    - Every logic cell and filler cell tested in both normal and mirrored horizontal orientations
    - All rows padded to equal width with FILL cells
    """
    layout = db.Layout()
    layout.dbu = 1.0 / tech.dbu
    top = layout.create_cell(top_name)
    inv_dbu = round(1.0 / layout.dbu)
    H_dbu = int(round(arch.cell_height * inv_dbu))
    cpp_dbu = int(round(arch.cpp * inv_dbu))

    sub_by_name: Dict[str, Tuple[db.Cell, int, str]] = {}
    logic_list: List[str] = []
    tap_name: Optional[str] = None
    fill1_name: Optional[str] = None
    fill_list: List[str] = []

    for netlist, pl, rr in cell_records:
        kind = str(pl.stats.get("kind", "logic"))
        c = _emit_cell_into_layout(layout, netlist.name, netlist, pl, rr, tech, arch)
        sites = max(arch.tapcell_sites, pl.num_slots + 1) if kind == "tapcell" else (pl.num_slots + 1)
        w_dbu = int(round(sites * arch.cpp * inv_dbu))
        sub_by_name[netlist.name] = (c, w_dbu, kind)
        if kind == "tapcell":
            tap_name = netlist.name
        elif kind == "filler":
            fill_list.append(netlist.name)
            if sites == 1:
                fill1_name = netlist.name
        else:
            logic_list.append(netlist.name)

    # Ensure we always have a 1-site filler and a TAPCELL for clean row padding
    if fill1_name is None:
        f_net = CellNetlist(name="_FILL1", ports=["VDD", "VSS"], transistors=[])
        f_pl = PlacementResult("_FILL1", 0, [], [], stats={"kind": "filler"})
        f_rr = RouteResult("_FILL1", True, [], [], {}, {})
        fc = _emit_cell_into_layout(layout, "_FILL1", f_net, f_pl, f_rr, tech, arch)
        sub_by_name["_FILL1"] = (fc, cpp_dbu, "filler")
        fill1_name = "_FILL1"

    if tap_name is None and arch.tap_mode == "tapless":
        t_net = CellNetlist(name="_TAPCELL", ports=["VDD", "VSS"], transistors=[])
        tc = _emit_tapcell_into_layout(layout, "_TAPCELL", t_net, arch.tapcell_sites, tech, arch)
        sub_by_name["_TAPCELL"] = (tc, arch.tapcell_sites * cpp_dbu, "tapcell")
        tap_name = "_TAPCELL"

    # Build 4 distinct cell sequences exercising diverse neighbor pairs & mid-row TAPCELLs
    def make_row_seq(order: List[str], insert_tap_mid: bool = True) -> List[str]:
        seq: List[str] = []
        if fill_list:
            seq.append(fill_list[0])
        mid = len(order) // 2
        for i, nm in enumerate(order):
            if insert_tap_mid and tap_name and i == mid:
                seq.append(tap_name)
            seq.append(nm)
        if tap_name and not insert_tap_mid:
            seq.insert(1, tap_name)
        if fill_list:
            seq.append(fill_list[-1])
        return seq

    row_seqs = [
        make_row_seq(logic_list, insert_tap_mid=True),
        make_row_seq(list(reversed(logic_list)), insert_tap_mid=False),
        make_row_seq(logic_list[len(logic_list) // 2 :] + logic_list[: len(logic_list) // 2], insert_tap_mid=True),
        make_row_seq(logic_list[::-2] + logic_list[-2::-2], insert_tap_mid=False),
    ]

    # Pad all rows to exact equal width using fill1
    def seq_width(seq: List[str]) -> int:
        return sum(sub_by_name[nm][1] for nm in seq)

    max_w = max(seq_width(s) for s in row_seqs)
    for seq in row_seqs:
        while seq_width(seq) + cpp_dbu <= max_w:
            seq.append(fill1_name)

    # Place 4 rows alternating R0 (even rows) and MX (odd rows, sharing VDD with row below & VSS with row above!)
    for row_idx, seq in enumerate(row_seqs):
        flipped_y = (row_idx % 2 == 1)
        x_cur = 0
        for idx, nm in enumerate(seq):
            c, w_dbu, _ = sub_by_name[nm]
            flipped_x = ((idx + row_idx) % 2 == 1)
            if not flipped_y:
                y_off = row_idx * H_dbu
                tr = db.Trans(db.Trans.M90, x_cur + w_dbu, y_off) if flipped_x else db.Trans(db.Trans.R0, x_cur, y_off)
            else:
                y_off = (row_idx + 1) * H_dbu
                tr = db.Trans(db.Trans.R180, x_cur + w_dbu, y_off) if flipped_x else db.Trans(db.Trans.M0, x_cur, y_off)
            top.insert(db.CellInstArray(c.cell_index(), tr))
            x_cur += w_dbu

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    layout.write(str(p))
    return p
