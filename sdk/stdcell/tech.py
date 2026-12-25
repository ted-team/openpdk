"""Process-agnostic PDK Technology Profile and Rule-Driven Standard Cell Architecture.

Inspired by TSMC 40LP BWP12T (12-track, Boundary-With-Poly 1D vertical poly, tapless + TAPCELL)
and FinFET std-cell playbook principles:
- Strict 1D uniform poly pitch (CPP) with shared boundary dummy poly on x=0 and x=W (BWP)
- Clean tapless logic cells (single NW/NP/PP bands) paired with dedicated physical TAPCELL
- Optional legacy tapped mode (built-in rail taps) also supported
- Every dimension derived purely from target PDK rules (`pdk.json`), scaling seamlessly across
  mock40, mock28, mock65, mock90, mock130, and mock180.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def snap_ceil(value: float, grid: float) -> float:
    return round(math.ceil((value - 1e-12) / grid) * grid, 9)


def snap_floor(value: float, grid: float) -> float:
    return round(math.floor((value + 1e-12) / grid) * grid, 9)


def snap_nearest(value: float, grid: float) -> float:
    return round(round(value / grid) * grid, 9)


@dataclass
class TechProfile:
    """Normalized planar CMOS technology parameters extracted from an OpenPDK or foundry PDK."""

    name: str
    pdk_dir: Optional[str]
    dbu: int
    grid: float
    vdd: float
    layers: Dict[str, Tuple[int, int]]
    pin_layers: Dict[str, Tuple[int, int]]
    label_layers: Dict[str, Tuple[int, int]]
    rules: Dict[str, float]
    mos_models: Dict[str, Dict[str, str]]
    vt_markers: Dict[str, Optional[str]]
    beta_ratio: float = 2.0
    calibre_drc: Optional[str] = None
    calibre_lvs: Optional[str] = None
    calibre_pex: Optional[str] = None
    calibre_devices_cdl: Optional[str] = None
    spectre_tt: Optional[str] = None
    spectre_corners: Dict[str, str] = field(default_factory=dict)
    metal_sheet_r: Dict[str, float] = field(default_factory=dict)   # ohm/sq
    metal_area_c: Dict[str, float] = field(default_factory=dict)    # pF/um^2
    via_res: Dict[str, float] = field(default_factory=dict)         # ohm/via

    def rule(self, key: str, default: float) -> float:
        return float(self.rules.get(key, default))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CellArch:
    """Rule-derived Standard Cell Architecture (default: TSMC40LP-style 12T BWP tapless)."""

    tech_name: str
    num_tracks: int
    tap_mode: str  # "tapless" (TSMC40LP BWP12T + TAPCELL) or "tapped" (rail-embedded taps)
    bwp: bool      # True: Boundary-With-Poly (shared dummy poly on x=0 and x=W, strict 1D vertical poly)
    grid: float
    track_pitch_y: float
    cpp: float
    half_cpp: float
    cell_height: float
    rail_width: float
    rail_half: float

    # Tap geometry (used in tapped rails OR inside dedicated TAPCELL)
    tap_od_half: float
    tap_imp_half: float
    tapcell_sites: int

    # Active device windows (NMOS bottom-aligned to y_n_bot; PMOS top-aligned to y_p_top)
    y_n_bot: float
    y_n_top: float
    y_p_bot: float
    y_p_top: float
    w_n_max: float
    w_p_max: float
    min_wf: float
    # Standard uniform single-finger widths (matching TSMC40LP fixed-fin/fixed-W discipline!)
    std_wn: float
    std_wp: float

    # Well and implant Y boundaries
    y_imp_mid: float
    y_nw_bot: float
    y_nw_top: float
    nw_overhang_x: float

    # Routing grid parameters
    m1_tracks_y: List[float]
    poly_ct_track_idx: int
    m1_pad_w: float
    po_pad_w: float
    v1_m1_pad_w: float
    v1_m2_pad_w: float
    od_endcap_from_ct: float
    od_min_x: float
    l_min: float

    # Scale relative to mock40 (L=0.04um) for porting 40nm netlists across nodes
    scale_vs_40: float = 1.0

    def col_x(self, col: int) -> float:
        """Exact micron X for half-CPP grid column `col`.

        Even cols (0, 2, 4, ...): S/D contact centers at (k + 0.5) * cpp
        Odd  cols (1, 3, 5, ...): Gate poly centers   at (k + 1.0) * cpp
        Note: BWP dummy edge polys sit at x=0.0 and x=W=(num_slots+1)*cpp.
        """
        return round((col + 1) * self.half_cpp, 9)

    def gate_x(self, slot: int) -> float:
        return self.col_x(2 * slot + 1)

    def sd_x(self, sd_idx: int) -> float:
        return self.col_x(2 * sd_idx)

    def cell_width(self, num_slots: int) -> float:
        return round((num_slots + 1) * self.cpp, 9)

    def to_dict(self) -> dict:
        return asdict(self)


def load_openpdk(pdk_path: str | Path) -> TechProfile:
    """Load an OpenPDK node directory (e.g. ~/exp/openpdk/pdks/mock40) or pdk.json."""
    p = Path(pdk_path).expanduser().resolve()
    if p.is_dir():
        pdk_json = p / "pdk.json"
        pdk_dir = p
    else:
        pdk_json = p
        pdk_dir = p.parent
    raw = json.loads(pdk_json.read_text())
    name = pdk_dir.name

    rules: Dict[str, float] = {}
    for sec in raw.values():
        if isinstance(sec, dict) and "rules" in sec:
            for rname, rdef in sec["rules"].items():
                if isinstance(rdef, list) and rdef and isinstance(rdef[-1], (int, float)):
                    rules[rname] = float(rdef[-1])

    tech = raw["technology"]["technology"]
    dbu = int(tech.get("dbu", 1000))
    grid = float(tech.get("grid_um", 0.005))
    vdd = float(raw["base"]["corners"]["tt"]["vdd"])

    layers: Dict[str, Tuple[int, int]] = {}
    pin_layers: Dict[str, Tuple[int, int]] = {}
    label_layers: Dict[str, Tuple[int, int]] = {}
    for lname, entry in tech["display"].items():
        gds_l, gds_d = int(entry[0]), int(entry[1])
        layers[lname] = (gds_l, gds_d)
        if lname in ("PO", "M1", "M2", "M3", "M4"):
            pin_layers[lname] = (gds_l, 1)
            label_layers[lname] = (gds_l, 2)
    layers["PRB"] = (127, 0)

    mos_models: Dict[str, Dict[str, str]] = {}
    vt_markers: Dict[str, Optional[str]] = {}
    for sec in raw.values():
        if isinstance(sec, dict) and "mos" in sec:
            for vt, mdef in sec["mos"].items():
                suf = "" if vt == "svt" else f"_{vt}"
                mos_models[vt] = {"n": f"nch{suf}", "p": f"pch{suf}"}
                vt_markers[vt] = mdef.get("marker")

    beta_ratio = 2.0
    try:
        ion_n = raw["base"]["corners"]["tt"]["bsim4"]["n"]["spectre"]["ion_uA"]["svt"]
        ion_p = raw["base"]["corners"]["tt"]["bsim4"]["p"]["spectre"]["ion_uA"]["svt"]
        if ion_n > 0 and ion_p > 0:
            beta_ratio = round(max(1.4, min(2.4, 0.85 * (ion_n / ion_p))), 2)
    except Exception:
        pass

    oa_dir = pdk_dir / "oa"
    cal_dir = oa_dir / "Calibre"
    drc_p = cal_dir / "drc" / f"{name}.drc"
    lvs_p = cal_dir / "lvs" / f"{name}.lvs"
    pex_p = cal_dir / "rcx" / f"{name}.pex"
    dev_p = cal_dir / "lvs" / "devices.cdl"
    scs_dir = oa_dir / "models" / "spectre"
    scs_p = scs_dir / "tt.scs"
    spectre_corners: Dict[str, str] = {}
    for corner in ("tt", "ss", "ff"):
        cp = scs_dir / f"{corner}.scs"
        if cp.is_file():
            spectre_corners[corner] = str(cp)

    metal_sheet_r: Dict[str, float] = {}
    metal_area_c: Dict[str, float] = {}
    via_res: Dict[str, float] = {}
    if pex_p.is_file():
        pex_txt = pex_p.read_text(errors="replace")
        for mname, val in re.findall(r"RESISTANCE\s+SHEET\s+g_(M\d+)\s+\[\s*([0-9.eE+-]+)", pex_txt):
            metal_sheet_r[mname.upper()] = float(val)
        for mname, val in re.findall(r"CAPACITANCE\s+INTRINSIC\s+g_(M\d+)\s+\[\s*([0-9.eE+-]+)", pex_txt):
            metal_area_c[mname.upper()] = float(val)
        for vname, val in re.findall(r"RESISTANCE\s+CONNECTION\s+VIANAME\s+g_(V\d+)\s+\[\s*([0-9.eE+-]+)", pex_txt):
            via_res[vname.upper()] = float(val)

    return TechProfile(
        name=name,
        pdk_dir=str(pdk_dir),
        dbu=dbu,
        grid=grid,
        vdd=vdd,
        layers=layers,
        pin_layers=pin_layers,
        label_layers=label_layers,
        rules=rules,
        mos_models=mos_models,
        vt_markers=vt_markers,
        beta_ratio=beta_ratio,
        calibre_drc=str(drc_p) if drc_p.is_file() else None,
        calibre_lvs=str(lvs_p) if lvs_p.is_file() else None,
        calibre_pex=str(pex_p) if pex_p.is_file() else None,
        calibre_devices_cdl=str(dev_p) if dev_p.is_file() else None,
        spectre_tt=str(scs_p) if scs_p.is_file() else None,
        spectre_corners=spectre_corners,
        metal_sheet_r=metal_sheet_r,
        metal_area_c=metal_area_c,
        via_res=via_res,
    )


def derive_cell_arch(
    tech: TechProfile,
    num_tracks: int = 12,
    tap_mode: str = "tapless",
    bwp: bool = True,
) -> CellArch:
    """Derive a DRC-clean Standard Cell Architecture from `tech`.

    Default matches TSMC40LP BWP12T: 12 tracks, tapless + TAPCELL, Boundary-With-Poly 1D gates.
    """
    g = tech.grid
    po_w = tech.rule("PO.W", 0.04)
    po_s = tech.rule("PO.S", 0.10)
    od_w = tech.rule("OD.W", 0.06)
    od_s = tech.rule("OD.S", 0.08)
    ct_w = tech.rule("CT.W", 0.06)
    od_enc_ct = tech.rule("OD.ENC.CT", 0.02)
    po_enc_ct = tech.rule("PO.ENC.CT", 0.02)
    m1_enc_ct = tech.rule("M1.ENC.CT", 0.02)
    po_s_ct = tech.rule("PO.S.CT", 0.04)
    po_ext_od = tech.rule("PO.EXT.OD", 0.10)
    od_ext_po = tech.rule("OD.EXT.PO", 0.11)
    od_s_po = tech.rule("OD.S.PO", 0.03)
    m1_w = tech.rule("M1.W", 0.07)
    m1_s = tech.rule("M1.S", 0.07)
    m2_w = tech.rule("M2.W", 0.07)
    m2_s = tech.rule("M2.S", 0.07)
    v1_w = tech.rule("V1.W", 0.07)
    m1_enc_v1 = tech.rule("M1.ENC.V1", 0.02)
    m2_enc_v1 = tech.rule("M2.ENC.V1", 0.02)
    nw_enc_od = tech.rule("NW.ENC.OD", 0.12)
    nw_s_od = tech.rule("NW.S.OD", 0.11)
    np_enc_od = tech.rule("NP.ENC.OD", 0.05)
    pp_enc_od = tech.rule("PP.ENC.OD", 0.05)
    np_w = tech.rule("NP.W", 0.18)
    pp_w = tech.rule("PP.W", 0.18)
    imp_enc = max(np_enc_od, pp_enc_od)
    imp_min_w = max(np_w, pp_w)

    m1_pad = snap_ceil(max(m1_w, ct_w + 2.0 * m1_enc_ct), g)
    po_pad = snap_ceil(max(po_w, ct_w + 2.0 * po_enc_ct), g)
    v1_m1_pad = snap_ceil(max(m1_w, v1_w + 2.0 * m1_enc_v1), g)
    v1_m2_pad = snap_ceil(max(m2_w, v1_w + 2.0 * m2_enc_v1), g)
    max_m1_pad = max(m1_pad, v1_m1_pad)

    # Horizontal track pitch Y: guarantees CT, V1, M1, M2, and split-gate PO.S on adjacent tracks!
    track_pitch_y = snap_ceil(
        max(max_m1_pad + m1_s, v1_m2_pad + m2_s, po_pad + po_s),
        g,
    )

    od_endcap_from_ct = snap_ceil(ct_w / 2.0 + od_enc_ct, g)

    # Half-CPP constraints (single-cell + BWP dummy poly + horizontal abutment + diffusion break!)
    half_cpp_terms = [
        (po_w + ct_w) / 2.0 + po_s_ct,               # Gate PO to S/D CT
        imp_enc + od_endcap_from_ct,                 # NP/PP enclosure inside [0, W]
        od_s / 2.0 + od_endcap_from_ct,              # OD.S across cell boundary
        od_ext_po + po_w / 2.0 - od_endcap_from_ct,  # OD.EXT.PO at outer gate
        (po_pad + po_s) / 2.0,                       # Adjacent gate PO contact pads
        (po_w + od_ext_po + od_s_po) / 2.0,          # Stepped shared diffusion clearance
        (max_m1_pad + m1_s) / 2.0,                   # Adjacent S/D column M1 pads
        (v1_m2_pad + m2_s) / 2.0,                    # Adjacent S/D column M2/V1 pads
        (od_s + 2.0 * od_endcap_from_ct) / 2.0,      # Diffusion break across 1 empty slot
        imp_min_w / 2.0,                             # Standalone FILL1 passes NP.W / PP.W!
    ]
    if bwp:
        # BWP boundary dummy poly sits at x=0 ([-po_w/2, +po_w/2]): must clear OD by OD.S.PO and CT by PO.S.CT
        half_cpp_terms.append(po_w / 2.0 + od_s_po + od_endcap_from_ct)
    half_cpp = snap_ceil(max(half_cpp_terms), g)
    cpp = round(2.0 * half_cpp, 9)
    od_min_x = round(half_cpp - od_endcap_from_ct, 9)
    nw_overhang_x = snap_ceil(max(0.0, nw_enc_od - od_min_x), g)

    # Vertical stack-up
    cell_height = round(num_tracks * track_pitch_y, 9)
    # Interior M1 routing tracks sit at half-track offsets: (1.5, 2.5, ..., num_tracks - 1.5) * track_pitch_y
    m1_tracks_y = [
        snap_nearest((j + 1.5) * track_pitch_y, g) for j in range(num_tracks - 2)
    ]

    # Power rail half-width (centered at Y=0 for VSS and Y=H for VDD; matches TSMC40LP ~1.0-1.1 track wide)
    rail_half_min = snap_ceil(max(m1_w / 2.0, ct_w / 2.0 + m1_enc_ct), g)
    rail_half_max = snap_floor(m1_tracks_y[0] - max_m1_pad / 2.0 - m1_s, g)
    rail_half = snap_nearest(min(rail_half_max, max(rail_half_min, 0.55 * track_pitch_y)), g)
    if rail_half > rail_half_max + 1e-12:
        rail_half = rail_half_max
    rail_width = round(2.0 * rail_half, 9)

    tap_od_half = snap_ceil(max(od_w / 2.0, ct_w / 2.0 + od_enc_ct), g)
    tap_imp_half = snap_ceil(max(imp_min_w / 2.0, tap_od_half + imp_enc), g)

    if tap_mode == "tapped":
        y_n_bot = snap_ceil(
            max(
                tap_imp_half + imp_enc,
                tap_od_half + od_s,
                tap_od_half + od_s_po + po_ext_od,
                ct_w / 2.0 + po_s_ct + po_ext_od,
            ),
            g,
        )
    else:
        # Tapless (TSMC40LP BWP12T): clean clearance across flipped VSS/VDD rails for OD.S, PO.S, NP/PP enc
        y_n_bot = snap_ceil(
            max(od_s / 2.0, po_ext_od + po_s / 2.0, imp_enc),
            g,
        )

    y_p_top = round(cell_height - y_n_bot, 9)

    # Primary poly-contact track index slightly below midline (~45% height -> PMOS ~1.15x..1.4x taller than NMOS)
    if num_tracks >= 12:
        poly_ct_track_idx = 4  # Track 5.5 * pitch_y (out of 10 interior tracks 0..9)
    elif num_tracks >= 10:
        poly_ct_track_idx = 3
    else:
        poly_ct_track_idx = 2

    y_po_ct = m1_tracks_y[poly_ct_track_idx]
    po_od_clear = max(od_s_po, po_s_ct - od_enc_ct)

    y_n_top = snap_floor(y_po_ct - po_pad / 2.0 - po_od_clear, g)
    y_nw_bot = snap_ceil(y_n_top + nw_s_od, g)
    y_p_bot = snap_ceil(
        max(
            y_nw_bot + nw_enc_od,
            y_po_ct + po_pad / 2.0 + po_od_clear,
            y_n_top + 2.0 * imp_enc,
            y_n_top + od_s,
        ),
        g,
    )
    y_imp_mid = snap_nearest(
        max(y_n_top + imp_enc, min(y_p_bot - imp_enc, y_nw_bot)),
        g,
    )
    # In tapless mode, flipped MX row above shares VDD at Y=H; NW covers [y_nw_bot, H + nw_enc_od] so rows merge!
    if tap_mode == "tapped":
        nw_top_target = cell_height + tap_od_half
    else:
        nw_top_target = cell_height
    y_nw_top = snap_ceil(nw_top_target + nw_enc_od, g)

    min_wf = snap_ceil(max(od_w, ct_w + 2.0 * od_enc_ct), g)
    w_n_max = round(y_n_top - y_n_bot, 9)
    w_p_max = round(y_p_top - y_p_bot, 9)

    # Standard uniform single-finger widths (TSMC40LP style: leaves generous gap for multi-track M1!)
    std_wn = snap_nearest(max(min_wf, min(w_n_max, 0.55 * w_n_max)), g)
    std_wp = snap_nearest(max(min_wf, min(w_p_max, 0.85 * w_p_max)), g)

    # TAPCELL minimum width in sites (needs room for BWP dummy polys + imp_enc + tap OD + contacts)
    # Tap OD centered inside TAPCELL of width W_tap = tapcell_sites * cpp:
    # Need W_tap >= 2*(po_w/2 + od_s_po) + 2*od_endcap_from_ct AND >= imp_min_w + 2*imp_enc
    min_tap_w = max(
        po_w + 2.0 * od_s_po + max(od_w, 2.0 * od_endcap_from_ct),
        2.0 * imp_enc + max(od_w, 2.0 * od_endcap_from_ct),
        imp_min_w,
    )
    tapcell_sites = max(2, int(math.ceil((min_tap_w - 1e-9) / cpp)))
    if tapcell_sites < 3 and num_tracks >= 12:
        tapcell_sites = 3  # Gives generous 2-column multi-contact tap array matching TSMC40LP robustness!

    if w_n_max < min_wf - 1e-9 or w_p_max < min_wf - 1e-9:
        raise ValueError(
            f"Cell height ({num_tracks}T = {cell_height} um) too small for {tech.name}: "
            f"w_n_max={w_n_max}, w_p_max={w_p_max}, min_wf={min_wf}"
        )

    return CellArch(
        tech_name=tech.name,
        num_tracks=num_tracks,
        tap_mode=tap_mode,
        bwp=bwp,
        grid=g,
        track_pitch_y=track_pitch_y,
        cpp=cpp,
        half_cpp=half_cpp,
        cell_height=cell_height,
        rail_width=rail_width,
        rail_half=rail_half,
        tap_od_half=tap_od_half,
        tap_imp_half=tap_imp_half,
        tapcell_sites=tapcell_sites,
        y_n_bot=y_n_bot,
        y_n_top=y_n_top,
        y_p_bot=y_p_bot,
        y_p_top=y_p_top,
        w_n_max=w_n_max,
        w_p_max=w_p_max,
        min_wf=min_wf,
        std_wn=std_wn,
        std_wp=std_wp,
        y_imp_mid=y_imp_mid,
        y_nw_bot=y_nw_bot,
        y_nw_top=y_nw_top,
        nw_overhang_x=nw_overhang_x,
        m1_tracks_y=m1_tracks_y,
        poly_ct_track_idx=poly_ct_track_idx,
        m1_pad_w=m1_pad,
        po_pad_w=po_pad,
        v1_m1_pad_w=v1_m1_pad,
        v1_m2_pad_w=v1_m2_pad,
        od_endcap_from_ct=od_endcap_from_ct,
        od_min_x=od_min_x,
        l_min=po_w,
        scale_vs_40=round(po_w / 0.04, 6),
    )


def node_char_profile(tech: TechProfile, arch: Optional[CellArch] = None) -> dict:
    """Derive node-appropriate NLDM slew/load/constraint grids and simulation time scales."""
    l_min = arch.l_min if arch is not None else tech.rule("PO.W", 0.04)
    if l_min <= 0.032:
        t_scale, c_scale = 1.0, 1.0
    elif l_min <= 0.050:
        t_scale, c_scale = 1.5, 1.5
    elif l_min <= 0.075:
        t_scale, c_scale = 2.0, 2.0
    elif l_min <= 0.110:
        t_scale, c_scale = 3.0, 3.0
    elif l_min <= 0.155:
        t_scale, c_scale = 4.0, 4.0
    elif tech.vdd >= 1.5:
        t_scale, c_scale = 5.0, 5.0
    else:
        # 180 nm low-voltage (e.g., mini @ 1.2 V) has lower drive -> wider slew & sim horizon
        t_scale, c_scale = 8.0, 5.0

    base_slews = (0.005, 0.015, 0.040, 0.100, 0.220)
    base_loads = (0.0005, 0.0020, 0.0080, 0.0250, 0.0800)
    base_constr = (0.010, 0.050, 0.180)
    return {
        "t_scale": t_scale,
        "c_scale": c_scale,
        "slews_ns": tuple(round(x * t_scale, 4) for x in base_slews),
        "loads_pf": tuple(round(x * c_scale, 5) for x in base_loads),
        "constr_slews_ns": tuple(round(x * t_scale, 4) for x in base_constr),
    }


def node_flow_profile(tech: TechProfile, arch: CellArch) -> dict:
    """Derive node-appropriate SDC timing targets, TB I/O delay, and ICC2 PG geometry."""
    cp = node_char_profile(tech, arch)
    t_scale = cp["t_scale"]
    c_scale = cp["c_scale"]
    g = arch.grid

    l_min = arch.l_min
    if l_min <= 0.032:
        clk_period_ns = 2.0
    elif l_min <= 0.050:
        clk_period_ns = 3.0
    elif l_min <= 0.075:
        clk_period_ns = 4.0
    elif l_min <= 0.110:
        clk_period_ns = 6.0
    elif l_min <= 0.155:
        clk_period_ns = 10.0
    elif tech.vdd >= 1.5:
        clk_period_ns = 12.0
    else:
        clk_period_ns = 25.0

    m4_w = tech.rule("M4.W", 0.10)
    m4_s = tech.rule("M4.S", 0.10)
    v3_enc4 = tech.rule("M4.ENC.V3", 0.02)

    m1_pitch = arch.track_pitch_y
    m2_pitch = arch.cpp
    m3_pitch = arch.track_pitch_y
    m4_pitch = round(max(2.0 * arch.cpp, m4_w + m4_s + 2.0 * v3_enc4), 6)

    core_offset = snap_ceil(2.0 * arch.cell_height, g)
    tap_dist = snap_nearest(60.0 * arch.cpp, g)
    ring_w = snap_ceil(max(6.0 * m4_w, 0.34 * arch.cell_height), g)
    ring_s = snap_ceil(max(4.0 * m4_s, 0.22 * arch.cell_height), g)
    ring_off = snap_ceil(max(8.0 * m4_s, 0.44 * arch.cell_height), g)
    m4_stripe_w = snap_ceil(max(2.0 * arch.cpp, 3.0 * m4_w), g)
    m4_stripe_pitch = snap_nearest(60.0 * arch.cpp, g)

    v_ss = round(tech.vdd * 0.90, 3)
    v_ff = round(tech.vdd * 1.10, 3)

    in_max = round(0.15 * clk_period_ns, 3)
    in_min = round(0.025 * clk_period_ns, 3)
    tb_io_delay_ns = round(0.05 * clk_period_ns, 3)

    return {
        "clk_period_ns": clk_period_ns,
        "clk_half_ns": round(0.5 * clk_period_ns, 4),
        "clk_unc_setup_ns": round(0.04 * clk_period_ns, 3),
        "clk_unc_hold_ns": round(0.015 * clk_period_ns, 3),
        "icc2_hold_unc_ns": round(0.015 * clk_period_ns + min(0.180, 0.015 * clk_period_ns), 3),
        "clk_trans_ns": round(0.040 * t_scale, 3),
        "in_delay_max_ns": in_max,
        "in_delay_min_ns": in_min,
        "out_delay_max_ns": in_max,
        "out_delay_min_ns": in_min,
        "in_trans_ns": round(0.030 * t_scale, 3),
        "out_load_pf": round(0.008 * c_scale, 5),
        "max_trans_ns": round(0.200 * t_scale, 3),
        "tb_io_delay_ns": tb_io_delay_ns,
        "v_ss": v_ss,
        "v_ff": v_ff,
        "m1_offset": round(m1_pitch / 2.0, 6),
        "m2_offset": round(m2_pitch / 2.0, 6),
        "m3_offset": round(m3_pitch / 2.0, 6),
        "m4_offset": round(m4_pitch / 2.0, 6),
        "core_offset": core_offset,
        "tap_dist": tap_dist,
        "ring_w": ring_w,
        "ring_s": ring_s,
        "ring_off": ring_off,
        "m4_stripe_w": m4_stripe_w,
        "m4_stripe_pitch": m4_stripe_pitch,
        "m1_rail_w": arch.rail_width,
    }
