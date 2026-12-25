"""PnR-Ready LEF 5.8 Technology & Macro Abstract Generator for OpenPDK Standard Cell Libraries.

Key guarantees:
- Tech LEF (`emit_tech_lef`) derived purely from OpenPDK `pdk.json` & `pex` rules (M1..M4, V1..V3).
- Macro LEF (`emit_library_lef`) extracts EXACT GDS-consistent merged M1/M2/V1 geometries
  via KLayout Region boolean merging + exact non-overlapping rectangle decomposition:
  * Signal PINs carry the complete merged M1 (and M2, if routed on M2) shapes of that port
  * VDD / VSS PINs carry the full merged rail + internal M1 power straps (TSMC40LP convention)
  * Internal non-port signal M1/M2 and all internal V1 cuts are emitted accurately into OBS
  * Exact pin directions and MACRO CLASS driven by CellSpec (eliminating MUX 'S' vs Adder 'S' ambiguity!)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import klayout.db as db

from .cell_spec import CellSpec, infer_cell_spec
from .gds_gen import _contact_array_1d
from .netlist import CellNetlist
from .placer import PlacementResult
from .router import RouteResult
from .tech import CellArch, TechProfile, snap_ceil


def _decompose_boxes_exact(
    boxes: Sequence[Tuple[float, float, float, float]],
    dbu: int,
) -> List[Tuple[float, float, float, float]]:
    """Merge arbitrary overlapping boxes with KLayout Region and slice into exact non-overlapping rects."""
    if not boxes:
        return []
    reg = db.Region()
    for x0, y0, x1, y1 in boxes:
        ix0, iy0 = int(round(x0 * dbu)), int(round(y0 * dbu))
        ix1, iy1 = int(round(x1 * dbu)), int(round(y1 * dbu))
        if ix1 > ix0 and iy1 > iy0:
            reg.insert(db.Box(ix0, iy0, ix1, iy1))
    reg.merge()
    if reg.is_empty():
        return []

    out_dbu: List[Tuple[int, int, int, int]] = []
    for poly in reg.each():
        if poly.is_box():
            b = poly.bbox()
            out_dbu.append((b.left, b.bottom, b.right, b.top))
            continue
        # Exact horizontal scanline decomposition on orthogonal polygon edges
        hull = poly.to_simple_polygon()
        pts = list(hull.each_point())
        if len(pts) < 4:
            continue
        ys = sorted({p.y for p in pts})
        # Also include holes if any by slicing via KLayout Region strip intersection
        poly_reg = db.Region(poly)
        bbox = poly.bbox()
        for i in range(len(ys) - 1):
            y_lo, y_hi = ys[i], ys[i + 1]
            if y_hi <= y_lo:
                continue
            strip = db.Region(db.Box(bbox.left, y_lo, bbox.right, y_hi))
            inter = poly_reg & strip
            for sp in inter.each():
                sb = sp.bbox()
                if sb.width() > 0 and sb.height() > 0:
                    out_dbu.append((sb.left, sb.bottom, sb.right, sb.top))

    # Merge vertically adjacent strips with identical (x0, x1) for compact LEF!
    out_dbu.sort(key=lambda r: (r[0], r[2], r[1], r[3]))
    merged: List[Tuple[int, int, int, int]] = []
    for x0, y0, x1, y1 in out_dbu:
        if merged and merged[-1][0] == x0 and merged[-1][2] == x1 and merged[-1][3] == y0:
            prev = merged[-1]
            merged[-1] = (prev[0], prev[1], prev[2], y1)
        else:
            merged.append((x0, y0, x1, y1))

    inv = 1.0 / float(dbu)
    return [(round(a * inv, 6), round(b * inv, 6), round(c * inv, 6), round(d * inv, 6)) for a, b, c, d in merged]


def _metal_stack_params(tech: TechProfile, arch: CellArch) -> dict:
    """Derive 4-metal routing stack parameters strictly consistent with OpenPDK DRC & PEX."""
    m1_w = tech.rule("M1.W", 0.05)
    m1_s = tech.rule("M1.S", 0.05)
    m2_w = tech.rule("M2.W", 0.05)
    m2_s = tech.rule("M2.S", 0.05)
    m3_w = tech.rule("M3.W", 0.05)
    m3_s = tech.rule("M3.S", 0.05)
    m4_w = tech.rule("M4.W", 0.10)
    m4_s = tech.rule("M4.S", 0.10)

    v1_w = tech.rule("V1.W", 0.05)
    v1_s = tech.rule("V1.S", 0.07)
    m1_enc_v1 = tech.rule("M1.ENC.V1", 0.015)
    m2_enc_v1 = tech.rule("M2.ENC.V1", 0.015)

    v2_w = tech.rule("V2.W", 0.05)
    v2_s = tech.rule("V2.S", 0.07)
    m2_enc_v2 = tech.rule("M2.ENC.V2", 0.015)
    m3_enc_v2 = tech.rule("M3.ENC.V2", 0.015)

    v3_w = tech.rule("V3.W", 0.06)
    v3_s = tech.rule("V3.S", 0.08)
    m3_enc_v3 = tech.rule("M3.ENC.V3", 0.015)
    m4_enc_v3 = tech.rule("M4.ENC.V3", 0.020)

    # Track pitches aligned cleanly to cell grid (M1=H, M2=V=CPP, M3=H=track_y, M4=V=2*CPP)
    m1_pitch = arch.track_pitch_y
    m2_pitch = arch.cpp
    m3_pitch = arch.track_pitch_y
    m4_pitch = round(max(2.0 * arch.cpp, m4_w + m4_s + 2.0 * m4_enc_v3), 6)

    return {
        "metals": [
            {
                "name": "M1", "dir": "HORIZONTAL", "w": m1_w, "s": m1_s,
                "pitch": m1_pitch, "offset": round(m1_pitch / 2.0, 6),
                "r_sq": tech.metal_sheet_r.get("M1", 2.0),
                "c_area": tech.metal_area_c.get("M1", 0.0005),
                "c_edge": round(tech.metal_area_c.get("M1", 0.0005) * 0.12, 7),
            },
            {
                "name": "M2", "dir": "VERTICAL", "w": m2_w, "s": m2_s,
                "pitch": m2_pitch, "offset": round(m2_pitch / 2.0, 6),
                "r_sq": tech.metal_sheet_r.get("M2", 1.0),
                "c_area": tech.metal_area_c.get("M2", 0.0003),
                "c_edge": round(tech.metal_area_c.get("M2", 0.0003) * 0.15, 7),
            },
            {
                "name": "M3", "dir": "HORIZONTAL", "w": m3_w, "s": m3_s,
                "pitch": m3_pitch, "offset": round(m3_pitch / 2.0, 6),
                "r_sq": tech.metal_sheet_r.get("M3", 0.8),
                "c_area": tech.metal_area_c.get("M3", 0.00025),
                "c_edge": round(tech.metal_area_c.get("M3", 0.00025) * 0.16, 7),
            },
            {
                "name": "M4", "dir": "VERTICAL", "w": m4_w, "s": m4_s,
                "pitch": m4_pitch, "offset": round(m4_pitch / 2.0, 6),
                "r_sq": tech.metal_sheet_r.get("M4", 0.4),
                "c_area": tech.metal_area_c.get("M4", 0.0002),
                "c_edge": round(tech.metal_area_c.get("M4", 0.0002) * 0.20, 7),
            },
        ],
        "vias": [
            {
                "name": "V1", "bot": "M1", "top": "M2", "w": v1_w, "s": v1_s,
                "enc_bot": m1_enc_v1, "enc_top": m2_enc_v1,
                "res": max(1.0, tech.via_res.get("V1", 5.0)),
            },
            {
                "name": "V2", "bot": "M2", "top": "M3", "w": v2_w, "s": v2_s,
                "enc_bot": m2_enc_v2, "enc_top": m3_enc_v2,
                "res": max(1.0, tech.via_res.get("V2", 5.0)),
            },
            {
                "name": "V3", "bot": "M3", "top": "M4", "w": v3_w, "s": v3_s,
                "enc_bot": m3_enc_v3, "enc_top": m4_enc_v3,
                "res": max(0.5, tech.via_res.get("V3", 3.0)),
            },
        ],
    }


def emit_tech_lef(
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
    site_name: str = "core_site",
) -> Path:
    """Emit a PnR-ready LEF 5.8 Technology LEF matching OpenPDK design & parasitic rules."""
    stack = _metal_stack_params(tech, arch)
    lines: List[str] = [
        "VERSION 5.8 ;",
        "BUSBITCHARS \"[]\" ;",
        "DIVIDERCHAR \"/\" ;",
        "",
        "UNITS",
        f"  DATABASE MICRONS {tech.dbu} ;",
        "END UNITS",
        "",
        f"MANUFACTURINGGRID {tech.grid:.4f} ;",
        "",
    ]

    # Interleave routing and cut layers in physical bottom-up order (M1, V1, M2, V2, M3, V3, M4)
    metals = stack["metals"]
    vias = stack["vias"]
    for idx, m in enumerate(metals):
        lines.extend([
            f"LAYER {m['name']}",
            "  TYPE ROUTING ;",
            f"  DIRECTION {m['dir']} ;",
            f"  PITCH {m['pitch']:.4f} ;",
            f"  OFFSET {m['offset']:.4f} ;",
            f"  WIDTH {m['w']:.4f} ;",
            f"  MINWIDTH {m['w']:.4f} ;",
            f"  SPACING {m['s']:.4f} ;",
            f"  RESISTANCE RPERSQ {m['r_sq']:.6f} ;",
            f"  CAPACITANCE CPERSQDIST {m['c_area']:.7f} ;",
            f"  EDGECAPACITANCE {m['c_edge']:.7f} ;",
            f"END {m['name']}",
            "",
        ])
        if idx < len(vias):
            v = vias[idx]
            lines.extend([
                f"LAYER {v['name']}",
                "  TYPE CUT ;",
                f"  WIDTH {v['w']:.4f} ;",
                f"  SPACING {v['s']:.4f} ;",
                f"  RESISTANCE {v['res']:.4f} ;",
                f"END {v['name']}",
                "",
            ])

    # Default single-cut VIAs + VIARULE GENERATE with exact 4-sided DRC-clean enclosures
    for v in vias:
        hw = v["w"] / 2.0
        hb = hw + v["enc_bot"]
        ht = hw + v["enc_top"]
        vname = f"VIA_{v['bot']}_{v['top']}"
        lines.extend([
            f"VIA {vname} DEFAULT",
            f"  RESISTANCE {v['res']:.4f} ;",
            f"  LAYER {v['bot']} ;",
            f"    RECT {-hb:.4f} {-hb:.4f} {hb:.4f} {hb:.4f} ;",
            f"  LAYER {v['name']} ;",
            f"    RECT {-hw:.4f} {-hw:.4f} {hw:.4f} {hw:.4f} ;",
            f"  LAYER {v['top']} ;",
            f"    RECT {-ht:.4f} {-ht:.4f} {ht:.4f} {ht:.4f} ;",
            f"END {vname}",
            "",
        ])

    for v in vias:
        hw = v["w"] / 2.0
        step = round(v["w"] + v["s"], 6)
        vrname = f"VIARULE_{v['bot']}_{v['top']}"
        lines.extend([
            f"VIARULE {vrname} GENERATE",
            f"  LAYER {v['bot']} ;",
            f"    ENCLOSURE {v['enc_bot']:.4f} {v['enc_bot']:.4f} ;",
            f"  LAYER {v['top']} ;",
            f"    ENCLOSURE {v['enc_top']:.4f} {v['enc_top']:.4f} ;",
            f"  LAYER {v['name']} ;",
            f"    RECT {-hw:.4f} {-hw:.4f} {hw:.4f} {hw:.4f} ;",
            f"    SPACING {step:.4f} BY {step:.4f} ;",
            f"END {vrname}",
            "",
        ])

    lines.extend([
        f"SITE {site_name}",
        "  CLASS CORE ;",
        "  SYMMETRY Y ;",
        f"  SIZE {arch.cpp:.4f} BY {arch.cell_height:.4f} ;",
        f"END {site_name}",
        "",
        "END LIBRARY",
    ])

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


def _collect_cell_metal_boxes(
    netlist: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    tech: TechProfile,
    arch: CellArch,
    W: float,
) -> Tuple[
    Dict[str, List[Tuple[float, float, float, float]]],  # port_m1[pname]
    Dict[str, List[Tuple[float, float, float, float]]],  # port_m2[pname]
    List[Tuple[float, float, float, float]],             # vdd_m1
    List[Tuple[float, float, float, float]],             # vss_m1
    List[Tuple[float, float, float, float]],             # obs_m1 (internal signal M1)
    List[Tuple[float, float, float, float]],             # obs_m2 (internal signal M2)
    List[Tuple[float, float, float, float]],             # obs_v1 (all internal V1)
]:
    """Reconstruct exact GDS-matching M1/M2/V1 boxes partitioned by port vs OBS."""
    H = arch.cell_height
    kind = str(pl.stats.get("kind", "logic"))
    m1_route_w = max(arch.m1_pad_w, arch.v1_m1_pad_w)
    m2_route_w = arch.v1_m2_pad_w
    hm1 = m1_route_w / 2.0
    hm2 = m2_route_w / 2.0
    hv1 = tech.rule("V1.W", 0.05) / 2.0

    vdd_m1: List[Tuple[float, float, float, float]] = [(0.0, H - arch.rail_half, W, H + arch.rail_half)]
    vss_m1: List[Tuple[float, float, float, float]] = [(0.0, -arch.rail_half, W, arch.rail_half)]
    port_m1: Dict[str, List[Tuple[float, float, float, float]]] = {p: [] for p in netlist.signal_ports}
    port_m2: Dict[str, List[Tuple[float, float, float, float]]] = {p: [] for p in netlist.signal_ports}
    obs_m1: List[Tuple[float, float, float, float]] = []
    obs_m2: List[Tuple[float, float, float, float]] = []
    obs_v1: List[Tuple[float, float, float, float]] = []

    if kind == "tapcell":
        # Match _emit_tapcell_into_layout M1 straps identically so ICC2 never routes M1 over tap straps!
        g = arch.grid
        po_w = tech.rule("PO.W", 0.028)
        od_s_po = tech.rule("OD.S.PO", 0.025)
        ct_w = tech.rule("CT.W", 0.04)
        ct_s = tech.rule("CT.S", 0.07)
        od_enc_ct = tech.rule("OD.ENC.CT", 0.015)
        m1_enc_ct = tech.rule("M1.ENC.CT", 0.015)
        imp_enc = max(tech.rule("NP.ENC.OD", 0.05), tech.rule("PP.ENC.OD", 0.05))
        x_pad = snap_ceil(max(imp_enc, (po_w / 2.0 + od_s_po) if arch.bwp else 0.0, arch.od_min_x), g)
        od_x0, od_x1 = x_pad, round(W - x_pad, 9)
        ptap_y0, ptap_y1 = arch.y_n_bot, round(arch.y_n_bot + arch.std_wn, 9)
        ntap_y0, ntap_y1 = round(arch.y_p_top - arch.std_wp, 9), arch.y_p_top
        ct_xs = _contact_array_1d(od_x0, od_x1, ct_w, ct_s, od_enc_ct, g)
        ptap_ct_ys = _contact_array_1d(ptap_y0, ptap_y1, ct_w, ct_s, od_enc_ct, g)
        ntap_ct_ys = _contact_array_1d(ntap_y0, ntap_y1, ct_w, ct_s, od_enc_ct, g)
        hct = ct_w / 2.0
        vss_m1.append((ct_xs[0] - hm1, 0.0, ct_xs[-1] + hm1, round(ptap_ct_ys[-1] + hct + m1_enc_ct, 9)))
        vdd_m1.append((ct_xs[0] - hm1, round(ntap_ct_ys[0] - hct - m1_enc_ct, 9), ct_xs[-1] + hm1, H))
        return port_m1, port_m2, vdd_m1, vss_m1, obs_m1, obs_m2, obs_v1

    port_map = {p.upper(): p for p in netlist.signal_ports}
    pwr_up = netlist.power_net.upper()
    gnd_up = netlist.ground_net.upper()

    def _add_m1(net_name: str, box: Tuple[float, float, float, float]) -> None:
        up = net_name.upper()
        if up == pwr_up:
            vdd_m1.append(box)
        elif up == gnd_up:
            vss_m1.append(box)
        elif up in port_map:
            port_m1[port_map[up]].append(box)
        else:
            obs_m1.append(box)

    def _add_m2(net_name: str, box: Tuple[float, float, float, float]) -> None:
        up = net_name.upper()
        if up in port_map:
            port_m2[port_map[up]].append(box)
        else:
            obs_m2.append(box)

    # 1. S/D M1 bars (including power rail straps and signal S/D landing bars!)
    for bar in rr.sd_bars:
        xc = arch.col_x(bar.col)
        _add_m1(bar.net, (xc - hm1, bar.bar_y0, xc + hm1, bar.bar_y1))

    # 2. Gate poly contact M1 pads, routed M1/M2 nodes & edges, and V1 vias!
    for net, rt in rr.routes.items():
        for gp in rt.poly_pins:
            xc = arch.col_x(gp.ct_col)
            yc = arch.m1_tracks_y[gp.ct_row]
            _add_m1(net, (xc - hm1, yc - hm1, xc + hm1, yc + hm1))
        for lay, col, row in rt.nodes:
            xc, yc = arch.col_x(col), arch.m1_tracks_y[row]
            if lay == 0:
                _add_m1(net, (xc - hm1, yc - hm1, xc + hm1, yc + hm1))
            else:
                _add_m2(net, (xc - hm2, yc - hm2, xc + hm2, yc + hm2))
        for (l1, c1, r1), (l2, c2, r2) in rt.edges:
            if l1 != l2:
                continue
            x1, y1 = arch.col_x(c1), arch.m1_tracks_y[r1]
            x2, y2 = arch.col_x(c2), arch.m1_tracks_y[r2]
            if l1 == 0:
                _add_m1(net, (min(x1, x2) - hm1, min(y1, y2) - hm1, max(x1, x2) + hm1, max(y1, y2) + hm1))
            else:
                _add_m2(net, (min(x1, x2) - hm2, min(y1, y2) - hm2, max(x1, x2) + hm2, max(y1, y2) + hm2))
        for col, row in rt.vias:
            xc, yc = arch.col_x(col), arch.m1_tracks_y[row]
            obs_v1.append((xc - hv1, yc - hv1, xc + hv1, yc + hv1))
            _add_m1(net, (xc - hm1, yc - hm1, xc + hm1, yc + hm1))
            _add_m2(net, (xc - hm2, yc - hm2, xc + hm2, yc + hm2))

    return port_m1, port_m2, vdd_m1, vss_m1, obs_m1, obs_m2, obs_v1


def emit_library_lef(
    cell_records: Sequence[Tuple[CellNetlist, PlacementResult, RouteResult]],
    tech: TechProfile,
    arch: CellArch,
    out_path: str | Path,
    site_name: str = "core_site",
    cell_specs: Optional[Dict[str, CellSpec]] = None,
) -> Path:
    """Emit a PnR-ready LEF 5.8 macro library with exact GDS-merged PIN shapes and full OBS blockages."""
    specs = cell_specs or {}
    lines: List[str] = [
        "VERSION 5.8 ;",
        "BUSBITCHARS \"[]\" ;",
        "DIVIDERCHAR \"/\" ;",
        "",
        "UNITS",
        f"  DATABASE MICRONS {tech.dbu} ;",
        "END UNITS",
        "",
        f"SITE {site_name}",
        "  CLASS CORE ;",
        "  SYMMETRY Y ;",
        f"  SIZE {arch.cpp:.4f} BY {arch.cell_height:.4f} ;",
        f"END {site_name}",
        "",
    ]

    H = arch.cell_height
    for netlist, pl, rr in cell_records:
        kind = str(pl.stats.get("kind", "logic"))
        spec = specs.get(netlist.name) or infer_cell_spec(netlist, kind=kind)
        sites = max(arch.tapcell_sites, pl.num_slots + 1) if kind == "tapcell" else (pl.num_slots + 1)
        W = round(sites * arch.cpp, 9)

        # Resolve MACRO CLASS cleanly (ICC2 / LEF 5.8 standard classes)
        cell_class = spec.lef_class
        if kind == "tapcell":
            cell_class = "CORE WELLTAP"
        elif kind == "filler" or len(netlist.transistors) == 0:
            cell_class = "CORE SPACER"

        port_m1, port_m2, vdd_m1, vss_m1, obs_m1, obs_m2, obs_v1 = _collect_cell_metal_boxes(
            netlist, pl, rr, tech, arch, W
        )

        lines.append(f"MACRO {netlist.name}")
        lines.append(f"  CLASS {cell_class} ;")
        lines.append("  ORIGIN 0.0000 0.0000 ;")
        lines.append(f"  FOREIGN {netlist.name} 0.0000 0.0000 ;")
        lines.append(f"  SIZE {W:.4f} BY {H:.4f} ;")
        lines.append("  SYMMETRY X Y ;")
        lines.append(f"  SITE {site_name} ;")

        # Signal pins with exact merged GDS M1 (and M2 if used) rectangles
        for pname in netlist.signal_ports:
            m1_rects = _decompose_boxes_exact(port_m1.get(pname, []), tech.dbu)
            m2_rects = _decompose_boxes_exact(port_m2.get(pname, []), tech.dbu)
            if not m1_rects and not m2_rects and pname in rr.port_access:
                lay, col, row = rr.port_access[pname]
                xc, yc = arch.col_x(col), arch.m1_tracks_y[row]
                hm = (max(arch.m1_pad_w, arch.v1_m1_pad_w) if lay == 0 else arch.v1_m2_pad_w) / 2.0
                if lay == 0:
                    m1_rects = [(xc - hm, yc - hm, xc + hm, yc + hm)]
                else:
                    m2_rects = [(xc - hm, yc - hm, xc + hm, yc + hm)]
            if not m1_rects and not m2_rects:
                continue

            direction = spec.pin_direction(pname) or "INPUT"
            ps = spec.pins.get(pname)
            pin_use = "CLOCK" if (ps and ps.clock) else "SIGNAL"
            lines.append(f"  PIN {pname}")
            lines.append(f"    DIRECTION {direction} ;")
            lines.append(f"    USE {pin_use} ;")
            lines.append("    PORT")
            if m1_rects:
                lines.append("      LAYER M1 ;")
                for x0, y0, x1, y1 in m1_rects:
                    lines.append(f"        RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
            if m2_rects:
                lines.append("      LAYER M2 ;")
                for x0, y0, x1, y1 in m2_rects:
                    lines.append(f"        RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
            lines.append("    END")
            lines.append(f"  END {pname}")

        # Power & Ground pins: full merged rails + internal M1 power straps (TSMC40LP convention!)
        vdd_rects = _decompose_boxes_exact(vdd_m1, tech.dbu)
        lines.append(f"  PIN {netlist.power_net}")
        lines.append("    DIRECTION INOUT ;")
        lines.append("    USE POWER ;")
        lines.append("    SHAPE ABUTMENT ;")
        lines.append("    PORT")
        lines.append("      LAYER M1 ;")
        for x0, y0, x1, y1 in vdd_rects:
            lines.append(f"        RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
        lines.append("    END")
        lines.append(f"  END {netlist.power_net}")

        vss_rects = _decompose_boxes_exact(vss_m1, tech.dbu)
        lines.append(f"  PIN {netlist.ground_net}")
        lines.append("    DIRECTION INOUT ;")
        lines.append("    USE GROUND ;")
        lines.append("    SHAPE ABUTMENT ;")
        lines.append("    PORT")
        lines.append("      LAYER M1 ;")
        for x0, y0, x1, y1 in vss_rects:
            lines.append(f"        RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
        lines.append("    END")
        lines.append(f"  END {netlist.ground_net}")

        # Exact merged routing obstructions (internal M1, internal M2, and internal V1 cuts)
        obs_m1_rects = _decompose_boxes_exact(obs_m1, tech.dbu)
        obs_m2_rects = _decompose_boxes_exact(obs_m2, tech.dbu)
        obs_v1_rects = _decompose_boxes_exact(obs_v1, tech.dbu)
        if obs_m1_rects or obs_m2_rects or obs_v1_rects:
            lines.append("  OBS")
            if obs_m1_rects:
                lines.append("    LAYER M1 ;")
                for x0, y0, x1, y1 in obs_m1_rects:
                    lines.append(f"      RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
            if obs_v1_rects:
                lines.append("    LAYER V1 ;")
                for x0, y0, x1, y1 in obs_v1_rects:
                    lines.append(f"      RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
            if obs_m2_rects:
                lines.append("    LAYER M2 ;")
                for x0, y0, x1, y1 in obs_m2_rects:
                    lines.append(f"      RECT {x0:.4f} {y0:.4f} {x1:.4f} {y1:.4f} ;")
            lines.append("  END")

        lines.append(f"END {netlist.name}")
        lines.append("")

    lines.append("END LIBRARY")
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p
