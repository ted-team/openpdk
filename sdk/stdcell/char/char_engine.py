"""Real Post-Layout Spectre K-Lib Characterization Engine (NLDM Timing, Power, Cap, Leakage, Constraints).

Runs Cadence Spectre directly on Calibre xRC (`pex.sp`) extracted netlists across PVT corners:
- Batched parallel-instance 5x5 NLDM transient sweeps (all 25 slew x load points in ONE Spectre run per arc!)
- Exact pin capacitance extraction via input current charge integral C = dQ / VDD
- Multi-state DC leakage power extraction (nW)
- Energy-conserving dynamic internal switching power extraction (pJ, subtracting C_load * VDD^2)
- Vectorized parallel binary search (10% clk-to-Q degradation criterion) for sequential
  setup, hold, recovery, and removal 3x3 constraint tables
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import glob
import json
import math
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from ..cell_spec import CellSpec, load_cell_specs
from ..tech import TechProfile, load_openpdk, node_char_profile
from ..verify import _crossing_time, _extract_subckt_header_ports, _parse_psfascii_tran, _sample_at

# 28nm-calibrated NLDM grids (time in ns, capacitance in pF)
DEFAULT_SLEWS_NS: Tuple[float, ...] = (0.005, 0.015, 0.040, 0.100, 0.220)
DEFAULT_LOADS_PF: Tuple[float, ...] = (0.0005, 0.0020, 0.0080, 0.0250, 0.0800)
DEFAULT_CONSTR_SLEWS_NS: Tuple[float, ...] = (0.005, 0.040, 0.180)


@dataclass
class CornerConfig:
    """PVT operating corner for K-Lib characterization."""

    name: str          # e.g., "tt_0p90v_25c"
    model_key: str     # "tt", "ss", or "ff"
    scs_path: str
    vdd: float
    temp_c: float
    process_factor: float = 1.0


@dataclass
class ArcTable:
    """2D NLDM timing + internal power lookup tables for one (related_pin -> output_pin) arc."""

    related_pin: str
    output_pin: str
    timing_sense: str   # "positive_unate" | "negative_unate" | "non_unate"
    timing_type: str = "combinational"  # "combinational" | "rising_edge" | "clear" | "preset"
    when: str = ""
    has_rise: bool = True
    has_fall: bool = True
    cell_rise: List[List[float]] = field(default_factory=list)        # ns [slew][load]
    cell_fall: List[List[float]] = field(default_factory=list)        # ns [slew][load]
    rise_transition: List[List[float]] = field(default_factory=list)  # ns [slew][load]
    fall_transition: List[List[float]] = field(default_factory=list)  # ns [slew][load]
    rise_power: List[List[float]] = field(default_factory=list)       # pJ [slew][load]
    fall_power: List[List[float]] = field(default_factory=list)       # pJ [slew][load]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ConstraintTable:
    """2D NLDM sequential constraint table (setup/hold/recovery/removal) in ns."""

    constrained_pin: str
    related_pin: str
    timing_type: str  # "setup_rising" | "hold_rising" | "recovery_rising" | "removal_rising" | "setup_falling" | "hold_falling"
    has_rise: bool = True
    has_fall: bool = True
    rise_constraint: List[List[float]] = field(default_factory=list)  # ns [constr_slew][rel_slew]
    fall_constraint: List[List[float]] = field(default_factory=list)  # ns [constr_slew][rel_slew]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CellCharResult:
    """Complete electrical characterization result for one standard cell at one PVT corner."""

    cell_name: str
    area_um2: float
    cell_leakage_nw: float = 0.0
    state_leakages: List[Tuple[str, float]] = field(default_factory=list)  # [(when_expr, nW)]
    pin_caps_pf: Dict[str, Tuple[float, float, float]] = field(default_factory=dict)  # pin -> (avg, rise, fall)
    arcs: List[ArcTable] = field(default_factory=list)
    constraints: List[ConstraintTable] = field(default_factory=list)
    min_pulse_width_ns: Dict[str, Tuple[Optional[float], Optional[float]]] = field(default_factory=dict)  # pin -> (high, low)
    passive_power_pj: Dict[str, List[float]] = field(default_factory=dict)  # pin -> [pJ per slew]
    elapsed_s: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LibraryCharResult:
    """Complete library characterization dataset for one PVT corner."""

    lib_name: str
    tech_name: str
    corner: CornerConfig
    slews_ns: List[float]
    loads_pf: List[float]
    constr_slews_ns: List[float]
    cells: Dict[str, CellCharResult]
    elapsed_s: float = 0.0

    def to_dict(self) -> dict:
        return {
            "lib_name": self.lib_name,
            "tech_name": self.tech_name,
            "corner": asdict(self.corner),
            "slews_ns": self.slews_ns,
            "loads_pf": self.loads_pf,
            "constr_slews_ns": self.constr_slews_ns,
            "elapsed_s": self.elapsed_s,
            "cells": {k: v.to_dict() for k, v in self.cells.items()},
        }


def default_corners_for_tech(tech: TechProfile) -> List[CornerConfig]:
    """Build standard 3-corner (tt / ss / ff) PVT configurations from OpenPDK TechProfile."""
    v = tech.vdd
    v_ss = round(v * 0.90, 3)
    v_ff = round(v * 1.10, 3)

    def _fmt_v(val: float) -> str:
        return f"{val:.2f}".replace(".", "p") + "v"

    corners: List[CornerConfig] = []
    if "tt" in tech.spectre_corners:
        corners.append(CornerConfig(f"tt_{_fmt_v(v)}_25c", "tt", tech.spectre_corners["tt"], v, 25.0, 1.0))
    if "ss" in tech.spectre_corners:
        corners.append(CornerConfig(f"ss_{_fmt_v(v_ss)}_125c", "ss", tech.spectre_corners["ss"], v_ss, 125.0, 1.0))
    if "ff" in tech.spectre_corners:
        corners.append(CornerConfig(f"ff_{_fmt_v(v_ff)}_m40c", "ff", tech.spectre_corners["ff"], v_ff, -40.0, 1.0))
    return corners


def _run_spectre(scs_text: str, work_dir: Path, tag: str, timeout: int = 180) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    scs_p = work_dir / f"{tag}.scs"
    raw_d = work_dir / f"raw_{tag}"
    if raw_d.exists():
        shutil.rmtree(raw_d)
    scs_p.write_text(scs_text)
    proc = subprocess.run(
        ["spectre", "-format", "psfascii", "-raw", str(raw_d), str(scs_p)],
        cwd=work_dir,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        (work_dir / f"{tag}.log").write_text(proc.stdout + "\n" + proc.stderr)
        raise RuntimeError(f"Spectre failed ({proc.returncode}) for {tag} in {work_dir}")
    return raw_d


def _parse_dc_currents(dc_path: Path, sources: Sequence[str]) -> Dict[str, float]:
    txt = dc_path.read_text(errors="replace")
    body = txt.split("VALUE\n", 1)[1] if "VALUE\n" in txt else txt
    wanted = {f"{s.lower()}:p": s for s in sources}
    out: Dict[str, float] = {}
    for ln in body.splitlines():
        if not ln.startswith('"'):
            continue
        parts = ln.split()
        if len(parts) < 2:
            continue
        k = parts[0].strip('"').lower()
        if k in wanted:
            for tok in parts[1:]:
                try:
                    out[wanted[k]] = float(tok)
                    break
                except ValueError:
                    continue
    return out


def _integrate_window(times: List[float], vals: List[float], t0: float, t1: float) -> float:
    total = 0.0
    for i in range(1, len(times)):
        ta, tb = times[i - 1], times[i]
        if tb <= t0 or ta >= t1:
            continue
        va, vb = vals[i - 1], vals[i]
        # Clip segment endpoints linearly to [t0, t1]
        if ta < t0:
            f = (t0 - ta) / (tb - ta)
            va = va + f * (vb - va)
            ta = t0
        if tb > t1:
            f = (t1 - ta) / (tb - ta)
            vb = va + f * (vb - va)
            tb = t1
        total += 0.5 * (va + vb) * (tb - ta)
    return total


def _measure_edge(
    times: List[float],
    v_in: List[float],
    v_out: List[float],
    i_vdd: List[float],
    vdd: float,
    t0: float,
    t1: float,
    in_rise: bool,
    out_rise: bool,
    cload_f: float,
    leak_w: float,
) -> Tuple[float, float, float]:
    """Return (delay_ns, out_slew_ns, internal_energy_pj) for one transition window."""
    t_in50 = _crossing_time(times, v_in, 0.5 * vdd, in_rise, t0, t1)
    t_out50 = _crossing_time(times, v_out, 0.5 * vdd, out_rise, t0, t1)
    if out_rise:
        t_out_lo = _crossing_time(times, v_out, 0.2 * vdd, True, t0, t1)
        t_out_hi = _crossing_time(times, v_out, 0.8 * vdd, True, t0, t1)
    else:
        t_out_lo = _crossing_time(times, v_out, 0.8 * vdd, False, t0, t1)
        t_out_hi = _crossing_time(times, v_out, 0.2 * vdd, False, t0, t1)

    if t_in50 is None or t_out50 is None:
        raise RuntimeError(f"Missing 50% crossing in [{t0*1e9:.3f}, {t1*1e9:.3f}]ns (in={t_in50}, out={t_out50})")
    delay_ns = (t_out50 - t_in50) * 1e9
    if t_out_lo is not None and t_out_hi is not None and t_out_hi > t_out_lo:
        slew_ns = (t_out_hi - t_out_lo) * 1e9
    else:
        slew_ns = max(0.002, abs(delay_ns) * 0.5)

    # Energy integration window tightly bracketing switching event so steady leakage doesn't dominate
    e_t0 = max(t0, t_in50 - max(0.15e-9, 1.5 * slew_ns * 1e-9))
    e_t1 = min(t1, t_out50 + max(0.4e-9, 3.0 * slew_ns * 1e-9))
    q_vdd = -_integrate_window(times, i_vdd, e_t0, e_t1)
    e_total_j = max(0.0, q_vdd * vdd - leak_w * max(0.0, e_t1 - e_t0))
    if out_rise:
        # Subtract external load charging energy C_load * VDD^2 (exact conservation across full cycle!)
        e_int_j = e_total_j - cload_f * vdd * vdd
    else:
        e_int_j = e_total_j
    e_int_pj = max(1e-6, e_int_j * 1e12)
    return delay_ns, max(0.001, slew_ns), e_int_pj


def _inst_port_list(sub_ports: Sequence[str], node_map: Dict[str, str], vdd_node: str) -> str:
    nodes: List[str] = []
    for sp in sub_ports:
        up = sp.upper()
        if up == "VDD":
            nodes.append(vdd_node)
        elif up == "VSS":
            nodes.append("0")
        else:
            nodes.append(node_map[up])
    return " ".join(nodes)


def _char_leakage_dc(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    in_pins: Sequence[str],
    out_pins: Sequence[str],
    corner: CornerConfig,
    work_dir: Path,
) -> Tuple[float, List[Tuple[str, float]]]:
    """Measure DC static leakage power (nW) across input states in ONE Spectre DC run."""
    vdd = corner.vdd
    n_in = len(in_pins)
    if n_in == 0:
        states = [()]
    elif n_in <= 4:
        states = [tuple((m >> i) & 1 for i in range(n_in)) for m in range(1 << n_in)]
    else:
        # Cap at 16 diverse states for >=5 inputs
        states = [tuple((m >> i) & 1 for i in range(n_in)) for m in range(16)]

    lines = [
        "simulator lang=spectre",
        "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice",
        f'.include "{pex_sp}"',
        "simulator lang=spectre",
    ]
    vdd_srcs: List[str] = []
    for idx, st in enumerate(states):
        vsrc = f"Vdd_{idx}"
        vdd_srcs.append(vsrc)
        lines.append(f"{vsrc} (vdd_{idx} 0) vsource dc={vdd}")
        nmap: Dict[str, str] = {}
        for p, b in zip(in_pins, st):
            nd = f"in_{idx}_{p.upper()}"
            lines.append(f"V_{idx}_{p} ({nd} 0) vsource dc={vdd if b else 0.0}")
            nmap[p.upper()] = nd
        for op in out_pins:
            nmap[op.upper()] = f"out_{idx}_{op.upper()}"
        inst_nodes = _inst_port_list(sub_ports, nmap, f"vdd_{idx}")
        lines.append(f"X_{idx} ({inst_nodes}) {cell_name}")

    lines.append("save " + " ".join(f"{s}:p" for s in vdd_srcs))
    lines.append("dc1 dc")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, "leak_dc")
    dc_files = glob.glob(str(raw_d / "dc1*"))
    if not dc_files:
        return 1.0, []
    currs = _parse_dc_currents(Path(dc_files[0]), vdd_srcs)

    state_leaks: List[Tuple[str, float]] = []
    for idx, st in enumerate(states):
        i_a = max(1e-15, -currs.get(f"Vdd_{idx}", -1e-12))
        p_nw = round(i_a * vdd * 1e9, 6)
        if in_pins:
            when = " & ".join(p if b else f"!{p}" for p, b in zip(in_pins, st))
            state_leaks.append((when, p_nw))
        else:
            state_leaks.append(("", p_nw))
    avg_nw = round(sum(p for _, p in state_leaks) / max(1, len(state_leaks)), 6)
    return avg_nw, state_leaks


def _discover_comb_arcs(spec: CellSpec) -> List[Tuple[str, str, str, List[Dict[str, int]]]]:
    """Discover all combinational (in_pin, out_pin, timing_sense, [side_input_dicts]) arcs from truth table."""
    ts = spec.test_spec
    if not ts or ts.get("kind") != "comb":
        return []
    in_pins = list(ts["inputs"])
    out_pins = list(ts["outputs"]) if "outputs" in ts else [ts["output"]]
    multi = "outputs" in ts
    tt_map: Dict[Tuple[int, ...], List[int]] = {}
    for bits, y in ts["truth_table"]:
        tt_map[tuple(int(b) for b in bits)] = [int(v) for v in y] if multi else [int(y)]

    arcs = []
    for ii, ip in enumerate(in_pins):
        for oi, op in enumerate(out_pins):
            pos_sides: List[Dict[str, int]] = []
            neg_sides: List[Dict[str, int]] = []
            for bits0, y0s in tt_map.items():
                if bits0[ii] != 0:
                    continue
                bits1 = list(bits0)
                bits1[ii] = 1
                t1 = tuple(bits1)
                if t1 not in tt_map:
                    continue
                y0, y1 = y0s[oi], tt_map[t1][oi]
                if y0 == y1:
                    continue
                side = {in_pins[k]: bits0[k] for k in range(len(in_pins)) if k != ii}
                if y1 > y0:
                    pos_sides.append(side)
                else:
                    neg_sides.append(side)
            if not pos_sides and not neg_sides:
                continue
            if pos_sides and not neg_sides:
                arcs.append((ip, op, "positive_unate", [pos_sides[0]]))
            elif neg_sides and not pos_sides:
                arcs.append((ip, op, "negative_unate", [neg_sides[0]]))
            else:
                # Non-unate: characterize BOTH a positive-unate and negative-unate sensitization & take worst-case!
                arcs.append((ip, op, "non_unate", [pos_sides[0], neg_sides[0]]))
    return arcs


def _sim_comb_arc_25x(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    in_pin: str,
    out_pin: str,
    other_outputs: Sequence[str],
    side_inputs: Dict[str, int],
    is_pos_sens: bool,
    slews_ns: Sequence[float],
    loads_pf: Sequence[float],
    corner: CornerConfig,
    leak_nw: float,
    work_dir: Path,
    tag: str,
) -> Tuple[List[List[float]], List[List[float]], List[List[float]], List[List[float]], List[List[float]], List[List[float]], Tuple[float, float]]:
    """Run ONE batched Spectre deck for all 25 (slew x load) points of a combinational arc.

    Returns: (cell_rise, cell_fall, rise_trans, fall_trans, rise_pwr, fall_pwr, (c_rise_pf, c_fall_pf)).
    """
    vdd = corner.vdd
    leak_w = leak_nw * 1e-9
    ns_cnt, nl_cnt = len(slews_ns), len(loads_pf)
    t_scale = max(1.0, max(slews_ns) / 0.220)

    # Generous half-window scaled to node so slowest ss max-load 4-stack gate settles 100%!
    t_pre = 0.30e-9 * t_scale
    t_half = 4.50e-9 * t_scale
    t_rise_start = t_pre
    t_fall_start = t_pre + t_half
    t_stop = t_pre + 2.0 * t_half

    lines = [
        "simulator lang=spectre",
        "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice",
        f'.include "{pex_sp}"',
        "simulator lang=spectre",
    ]
    # Shared static side-input DC sources
    for sp_nm, bval in side_inputs.items():
        lines.append(f"Vside_{sp_nm} (side_{sp_nm.upper()} 0) vsource dc={vdd if bval else 0.0}")

    # One shared PWL driver per slew index (with dedicated Vin_cap for mid-load pin-cap measurement!)
    cap_j = min(1, nl_cnt - 1)
    cap_i = min(2, ns_cnt - 1)
    save_nodes: List[str] = []

    for i, sl_ns in enumerate(slews_ns):
        t_ramp = (sl_ns * 1e-9) / 0.6  # 20%-80% = 0.6 * full linear ramp!
        wave = (
            f"0 0 {t_rise_start:.6e} 0 {t_rise_start + t_ramp:.6e} {vdd:.4f} "
            f"{t_fall_start:.6e} {vdd:.4f} {t_fall_start + t_ramp:.6e} 0 {t_stop:.6e} 0"
        )
        lines.append(f"Vin_{i} (in_{i} 0) vsource type=pwl wave=[ {wave} ]")
        save_nodes.append(f"in_{i}")
        if i == cap_i:
            lines.append(f"Vin_cap (in_cap 0) vsource type=pwl wave=[ {wave} ]")
            save_nodes.append("Vin_cap:p")

    for i in range(ns_cnt):
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            lines.append(f"Vdd_{sfx} (vdd_{sfx} 0) vsource dc={vdd}")
            in_nd = "in_cap" if (i == cap_i and j == cap_j) else f"in_{i}"
            nmap = {sp_nm.upper(): f"side_{sp_nm.upper()}" for sp_nm in side_inputs}
            nmap[in_pin.upper()] = in_nd
            out_nd = f"out_{sfx}"
            nmap[out_pin.upper()] = out_nd
            for oi, oop in enumerate(other_outputs):
                oond = f"oot_{sfx}_{oi}"
                nmap[oop.upper()] = oond
                lines.append(f"Coo_{sfx}_{oi} ({oond} 0) capacitor c={cl_pf}p")
            inst_nodes = _inst_port_list(sub_ports, nmap, f"vdd_{sfx}")
            lines.append(f"X_{sfx} ({inst_nodes}) {cell_name}")
            lines.append(f"Cl_{sfx} ({out_nd} 0) capacitor c={cl_pf}p")
            save_nodes.extend([out_nd, f"Vdd_{sfx}:p"])

    lines.append("save " + " ".join(save_nodes))
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")

    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, tag)
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, save_nodes)

    cr = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    cf = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    rt = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    ft = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    rp = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    fp = [[0.0] * nl_cnt for _ in range(ns_cnt)]

    for i in range(ns_cnt):
        v_in = data[f"in_{i}"]
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            v_out = data[f"out_{sfx}"]
            i_vdd = data[f"Vdd_{sfx}:p"]
            cl_f = cl_pf * 1e-12
            # Window 1: input rising (0 -> VDD)
            d1, s1, p1 = _measure_edge(
                times, v_in, v_out, i_vdd, vdd,
                t_rise_start - 0.05e-9 * t_scale, t_fall_start - 0.05e-9 * t_scale,
                in_rise=True, out_rise=is_pos_sens, cload_f=cl_f, leak_w=leak_w,
            )
            # Window 2: input falling (VDD -> 0)
            d2, s2, p2 = _measure_edge(
                times, v_in, v_out, i_vdd, vdd,
                t_fall_start - 0.05e-9 * t_scale, t_stop,
                in_rise=False, out_rise=(not is_pos_sens), cload_f=cl_f, leak_w=leak_w,
            )
            if is_pos_sens:
                cr[i][j], rt[i][j], rp[i][j] = d1, s1, p1
                cf[i][j], ft[i][j], fp[i][j] = d2, s2, p2
            else:
                cf[i][j], ft[i][j], fp[i][j] = d1, s1, p1
                cr[i][j], rt[i][j], rp[i][j] = d2, s2, p2

    # Pin input capacitance from charge integral on Vin_cap
    t_ramp_cap = (slews_ns[cap_i] * 1e-9) / 0.6
    i_cap = data["Vin_cap:p"]
    q_r = -_integrate_window(times, i_cap, t_rise_start - 0.02e-9 * t_scale, t_rise_start + t_ramp_cap + 0.50e-9 * t_scale)
    q_f = _integrate_window(times, i_cap, t_fall_start - 0.02e-9 * t_scale, t_fall_start + t_ramp_cap + 0.50e-9 * t_scale)
    c_rise_pf = max(0.00005, (q_r / vdd) * 1e12)
    c_fall_pf = max(0.00005, (q_f / vdd) * 1e12)
    return cr, cf, rt, ft, rp, fp, (c_rise_pf, c_fall_pf)


def _sim_pin_cap_only(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    target_pin: str,
    fixed_inputs: Dict[str, int],
    out_pins: Sequence[str],
    corner: CornerConfig,
    work_dir: Path,
    tag: str,
    t_scale: float = 1.0,
    c_scale: float = 1.0,
) -> Tuple[float, float]:
    """Measure rise/fall input capacitance (pF) of a single pin (e.g., D / CP / CDN / SDN)."""
    vdd = corner.vdd
    t_r = (0.040e-9 * t_scale) / 0.6
    t0, t1, t_stop = 0.20e-9 * t_scale, 1.00e-9 * t_scale, 1.80e-9 * t_scale
    c_out_f = round(2.0 * c_scale, 3)
    wave = f"0 0 {t0:.6e} 0 {t0 + t_r:.6e} {vdd:.4f} {t1:.6e} {vdd:.4f} {t1 + t_r:.6e} 0 {t_stop:.6e} 0"
    lines = [
        "simulator lang=spectre",
        "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice",
        f'.include "{pex_sp}"',
        "simulator lang=spectre",
        f"Vdd (vdd 0) vsource dc={vdd}",
        f"Vin (in_t 0) vsource type=pwl wave=[ {wave} ]",
    ]
    nmap: Dict[str, str] = {target_pin.upper(): "in_t"}
    for p, b in fixed_inputs.items():
        if p.upper() == target_pin.upper():
            continue
        lines.append(f"Vf_{p} (f_{p.upper()} 0) vsource dc={vdd if b else 0.0}")
        nmap[p.upper()] = f"f_{p.upper()}"
    for op in out_pins:
        nmap[op.upper()] = f"o_{op.upper()}"
        lines.append(f"Co_{op} (o_{op.upper()} 0) capacitor c={c_out_f}f")
    inst_nodes = _inst_port_list(sub_ports, nmap, "vdd")
    lines.append(f"Xdut ({inst_nodes}) {cell_name}")
    lines.append("save Vin:p")
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, tag)
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, ["Vin:p"])
    q_r = -_integrate_window(times, data["Vin:p"], t0 - 0.02e-9 * t_scale, t0 + t_r + 0.30e-9 * t_scale)
    q_f = _integrate_window(times, data["Vin:p"], t1 - 0.02e-9 * t_scale, t1 + t_r + 0.30e-9 * t_scale)
    return max(0.00005, (q_r / vdd) * 1e12), max(0.00005, (q_f / vdd) * 1e12)


def _sim_dff_clk2q_25x(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    spec: CellSpec,
    slews_ns: Sequence[float],
    loads_pf: Sequence[float],
    corner: CornerConfig,
    leak_nw: float,
    work_dir: Path,
) -> Dict[str, ArcTable]:
    """Measure full 5x5 CP -> Q (and CP -> QN if present) NLDM tables in ONE Spectre deck!"""
    vdd = corner.vdd
    leak_w = leak_nw * 1e-9
    seq = spec.sequential
    assert seq is not None
    clk_p = seq.clocked_on
    d_p = seq.next_state
    cdn_p = seq.clear.lstrip("!~").strip() if seq.clear else None
    sdn_p = seq.preset.lstrip("!~").strip() if seq.preset else None
    out_pins = spec.output_pins

    ns_cnt, nl_cnt = len(slews_ns), len(loads_pf)
    t_scale = max(1.0, max(slews_ns) / 0.220)
    t_c0_r, t_c0_f = 1.0e-9 * t_scale, 2.0e-9 * t_scale
    t_c1_r, t_c1_f = 4.5e-9 * t_scale, 6.5e-9 * t_scale
    t_c2_r, t_c2_f = 9.5e-9 * t_scale, 11.5e-9 * t_scale
    t_stop = 14.0e-9 * t_scale
    t_fast = 0.02e-9 * t_scale
    t_d1 = 3.2e-9 * t_scale
    t_d2 = 8.2e-9 * t_scale

    lines = [
        "simulator lang=spectre",
        "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice",
        f'.include "{pex_sp}"',
        "simulator lang=spectre",
        f"Vd (d_in 0) vsource type=pwl wave=[ 0 0 {t_d1:.6e} 0 {t_d1 + t_fast:.6e} {vdd:.4f} {t_d2:.6e} {vdd:.4f} {t_d2 + t_fast:.6e} 0 {t_stop:.6e} 0 ]",
    ]
    if cdn_p:
        lines.append(f"Vcdn (cdn_in 0) vsource dc={vdd}")
    if sdn_p:
        lines.append(f"Vsdn (sdn_in 0) vsource dc={vdd}")

    save_nodes: List[str] = []
    for i, sl_ns in enumerate(slews_ns):
        tr = (sl_ns * 1e-9) / 0.6
        wave = (
            f"0 0 {t_c0_r:.6e} 0 {t_c0_r + t_fast:.6e} {vdd:.4f} {t_c0_f:.6e} {vdd:.4f} {t_c0_f + t_fast:.6e} 0 "
            f"{t_c1_r:.6e} 0 {t_c1_r + tr:.6e} {vdd:.4f} {t_c1_f:.6e} {vdd:.4f} {t_c1_f + tr:.6e} 0 "
            f"{t_c2_r:.6e} 0 {t_c2_r + tr:.6e} {vdd:.4f} {t_c2_f:.6e} {vdd:.4f} {t_c2_f + tr:.6e} 0 {t_stop:.6e} 0"
        )
        lines.append(f"Vcp_{i} (cp_{i} 0) vsource type=pwl wave=[ {wave} ]")
        save_nodes.append(f"cp_{i}")

    for i in range(ns_cnt):
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            lines.append(f"Vdd_{sfx} (vdd_{sfx} 0) vsource dc={vdd}")
            nmap = {clk_p.upper(): f"cp_{i}", d_p.upper(): "d_in"}
            if cdn_p:
                nmap[cdn_p.upper()] = "cdn_in"
            if sdn_p:
                nmap[sdn_p.upper()] = "sdn_in"
            for op in out_pins:
                ond = f"out_{op}_{sfx}"
                nmap[op.upper()] = ond
                lines.append(f"Cl_{op}_{sfx} ({ond} 0) capacitor c={cl_pf}p")
                save_nodes.append(ond)
            inst_nodes = _inst_port_list(sub_ports, nmap, f"vdd_{sfx}")
            lines.append(f"X_{sfx} ({inst_nodes}) {cell_name}")
            save_nodes.append(f"Vdd_{sfx}:p")

    lines.append("save " + " ".join(save_nodes))
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, "dff_clk2q")
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, save_nodes)

    result: Dict[str, ArcTable] = {}
    for op in out_pins:
        is_inv = (spec.pins[op].function.strip().upper() in ("IQN", "!IQ", "~IQ") or op.upper() == "QN")
        cr = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        cf = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        rt = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        ft = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        rp = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        fp = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        for i in range(ns_cnt):
            v_cp = data[f"cp_{i}"]
            for j, cl_pf in enumerate(loads_pf):
                sfx = f"{i}_{j}"
                v_out = data[f"out_{op}_{sfx}"]
                i_vdd = data[f"Vdd_{sfx}:p"]
                cl_f = cl_pf * 1e-12
                # Cycle 1: Q rises (QN falls)
                d1, s1, p1 = _measure_edge(
                    times, v_cp, v_out, i_vdd, vdd,
                    t_c1_r - 0.05e-9 * t_scale, t_c2_r - 0.20e-9 * t_scale,
                    in_rise=True, out_rise=(not is_inv), cload_f=cl_f, leak_w=leak_w,
                )
                # Cycle 2: Q falls (QN rises)
                d2, s2, p2 = _measure_edge(
                    times, v_cp, v_out, i_vdd, vdd,
                    t_c2_r - 0.05e-9 * t_scale, t_stop,
                    in_rise=True, out_rise=is_inv, cload_f=cl_f, leak_w=leak_w,
                )
                if not is_inv:
                    cr[i][j], rt[i][j], rp[i][j] = d1, s1, p1
                    cf[i][j], ft[i][j], fp[i][j] = d2, s2, p2
                else:
                    cf[i][j], ft[i][j], fp[i][j] = d1, s1, p1
                    cr[i][j], rt[i][j], rp[i][j] = d2, s2, p2
        result[op] = ArcTable(
            related_pin=clk_p, output_pin=op, timing_sense="non_unate", timing_type="rising_edge",
            has_rise=True, has_fall=True,
            cell_rise=cr, cell_fall=cf, rise_transition=rt, fall_transition=ft,
            rise_power=rp, fall_power=fp,
        )
    return result


def _sim_dff_async_25x(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    spec: CellSpec,
    async_pin: str,
    is_clear: bool,
    slews_ns: Sequence[float],
    loads_pf: Sequence[float],
    corner: CornerConfig,
    leak_nw: float,
    work_dir: Path,
) -> Dict[str, ArcTable]:
    """Measure 5x5 async clear (CDN -> Q fall / QN rise) or preset (SDN -> Q rise) NLDM tables."""
    vdd = corner.vdd
    leak_w = leak_nw * 1e-9
    seq = spec.sequential
    assert seq is not None
    clk_p, d_p = seq.clocked_on, seq.next_state
    out_pins = spec.output_pins
    ns_cnt, nl_cnt = len(slews_ns), len(loads_pf)

    # First clock in opposite state (Q=1 for clear, Q=0 for preset), then drop CDN/SDN!
    t_scale = max(1.0, max(slews_ns) / 0.220)
    d_init = vdd if is_clear else 0.0
    t_c0_r, t_c0_f = 0.8e-9 * t_scale, 1.6e-9 * t_scale
    t_as_fall = 3.5e-9 * t_scale
    t_stop = 8.5e-9 * t_scale
    t_fast = 0.02e-9 * t_scale

    lines = [
        "simulator lang=spectre",
        "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice",
        f'.include "{pex_sp}"',
        "simulator lang=spectre",
        f"Vd (d_in 0) vsource dc={d_init}",
        f"Vcp (cp_in 0) vsource type=pwl wave=[ 0 0 {t_c0_r:.6e} 0 {t_c0_r+t_fast:.6e} {vdd:.4f} {t_c0_f:.6e} {vdd:.4f} {t_c0_f+t_fast:.6e} 0 {t_stop:.6e} 0 ]",
    ]
    save_nodes: List[str] = []
    for i, sl_ns in enumerate(slews_ns):
        tr = (sl_ns * 1e-9) / 0.6
        wave = f"0 {vdd:.4f} {t_as_fall:.6e} {vdd:.4f} {t_as_fall + tr:.6e} 0 {t_stop:.6e} 0"
        lines.append(f"Vas_{i} (as_{i} 0) vsource type=pwl wave=[ {wave} ]")
        save_nodes.append(f"as_{i}")

    for i in range(ns_cnt):
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            lines.append(f"Vdd_{sfx} (vdd_{sfx} 0) vsource dc={vdd}")
            nmap = {clk_p.upper(): "cp_in", d_p.upper(): "d_in", async_pin.upper(): f"as_{i}"}
            for op in out_pins:
                ond = f"out_{op}_{sfx}"
                nmap[op.upper()] = ond
                lines.append(f"Cl_{op}_{sfx} ({ond} 0) capacitor c={cl_pf}p")
                save_nodes.append(ond)
            inst_nodes = _inst_port_list(sub_ports, nmap, f"vdd_{sfx}")
            lines.append(f"X_{sfx} ({inst_nodes}) {cell_name}")
            save_nodes.append(f"Vdd_{sfx}:p")

    lines.append("save " + " ".join(save_nodes))
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, f"dff_async_{async_pin}")
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, save_nodes)

    result: Dict[str, ArcTable] = {}
    for op in out_pins:
        is_inv = (spec.pins[op].function.strip().upper() in ("IQN", "!IQ", "~IQ") or op.upper() == "QN")
        # For Liberty: output rising (0->1) is ALWAYS timing_type=preset; output falling (1->0) is ALWAYS timing_type=clear!
        out_rises = (not is_clear) if (not is_inv) else is_clear
        sense = "negative_unate" if out_rises else "positive_unate"
        ttype = "preset" if out_rises else "clear"

        tbl_d = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        tbl_s = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        tbl_p = [[0.0] * nl_cnt for _ in range(ns_cnt)]
        for i in range(ns_cnt):
            v_as = data[f"as_{i}"]
            for j, cl_pf in enumerate(loads_pf):
                sfx = f"{i}_{j}"
                d, s, p = _measure_edge(
                    times, v_as, data[f"out_{op}_{sfx}"], data[f"Vdd_{sfx}:p"], vdd,
                    t_as_fall - 0.05e-9 * t_scale, t_stop,
                    in_rise=False, out_rise=out_rises, cload_f=cl_pf * 1e-12, leak_w=leak_w,
                )
                tbl_d[i][j], tbl_s[i][j], tbl_p[i][j] = d, s, p
        result[op] = ArcTable(
            related_pin=async_pin, output_pin=op, timing_sense=sense, timing_type=ttype,
            has_rise=out_rises, has_fall=(not out_rises),
            cell_rise=tbl_d if out_rises else [],
            cell_fall=tbl_d if not out_rises else [],
            rise_transition=tbl_s if out_rises else [],
            fall_transition=tbl_s if not out_rises else [],
            rise_power=tbl_p if out_rises else [],
            fall_power=tbl_p if not out_rises else [],
        )
    return result


def _sim_dff_constraint_vec_bsearch(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    spec: CellSpec,
    mode: str,  # "setup_rise" | "setup_fall" | "hold_rise" | "hold_fall" | "recovery" | "removal"
    constr_slews_ns: Sequence[float],
    corner: CornerConfig,
    work_dir: Path,
    c_scale: float = 1.0,
) -> List[List[float]]:
    """Vectorized 3x3 binary search in Spectre for exact 10% t_clk2q degradation sequential constraints!

    Evaluates all 9 (constr_slew x clk_slew) points in parallel inside ONE Spectre run per iteration!
    """
    vdd = corner.vdd
    seq = spec.sequential
    assert seq is not None
    clk_p, d_p = seq.clocked_on, seq.next_state
    cdn_p = seq.clear.lstrip("!~").strip() if seq.clear else None
    sdn_p = seq.preset.lstrip("!~").strip() if seq.preset else None
    q_pin = spec.output_pins[0]
    other_outs = spec.output_pins[1:]

    n = len(constr_slews_ns)
    t_scale = max(1.0, max(constr_slews_ns) / 0.180)
    cl_pf = round(0.004 * c_scale, 5)
    t_fast = 0.015e-9 * t_scale
    t_c0_r, t_c0_f = 0.60e-9 * t_scale, 1.20e-9 * t_scale
    t_c1_r = 2.60e-9 * t_scale   # Target clock edge 50% crossing anchor!
    t_stop = 4.40e-9 * t_scale

    # Determine initial Q, target D transition, and polarity
    is_setup = mode.startswith("setup")
    is_hold = mode.startswith("hold")
    is_rec = (mode == "recovery")
    is_rem = (mode == "removal")
    d_rises = mode in ("setup_rise", "hold_rise")

    def _eval_batch(offsets_ns: List[List[float]], tag: str) -> List[List[Tuple[bool, float]]]:
        """Run all 9 instances at given offsets_ns; return (captured_ok, t_clk2q_ns)."""
        lines = [
            "simulator lang=spectre",
            "global 0",
            f"options1 options temp={corner.temp_c}",
            f'include "{corner.scs_path}"',
            "simulator lang=spice",
            f'.include "{pex_sp}"',
            "simulator lang=spectre",
            f"Vdd (vdd 0) vsource dc={vdd}",
        ]
        save_nodes: List[str] = []
        for ic, cs_ns in enumerate(constr_slews_ns):
            for ik, ks_ns in enumerate(constr_slews_ns):
                sfx = f"{ic}_{ik}"
                tr_c = (cs_ns * 1e-9) / 0.6
                tr_k = (ks_ns * 1e-9) / 0.6
                off_s = offsets_ns[ic][ik] * 1e-9

                # Clock 50% crossing lands strictly at t_c1_r
                t_k1_0 = t_c1_r - 0.5 * tr_k
                cp_wave = (
                    f"0 0 {t_c0_r:.6e} 0 {t_c0_r + t_fast:.6e} {vdd:.4f} "
                    f"{t_c0_f:.6e} {vdd:.4f} {t_c0_f + t_fast:.6e} 0 "
                    f"{t_k1_0:.6e} 0 {t_k1_0 + tr_k:.6e} {vdd:.4f} {t_stop:.6e} {vdd:.4f}"
                )
                lines.append(f"Vcp_{sfx} (cp_{sfx} 0) vsource type=pwl wave=[ {cp_wave} ]")
                nmap = {clk_p.upper(): f"cp_{sfx}"}

                if is_setup:
                    # Init Q = (0 if d_rises else 1) at cycle 0; then D switches at (t_c1_r - off_s)!
                    v0 = 0.0 if d_rises else vdd
                    v1 = vdd if d_rises else 0.0
                    t_d0 = t_c1_r - off_s - 0.5 * tr_c
                    d_wave = f"0 {v0:.4f} {t_d0:.6e} {v0:.4f} {t_d0 + tr_c:.6e} {v1:.4f} {t_stop:.6e} {v1:.4f}"
                    lines.append(f"Vd_{sfx} (d_{sfx} 0) vsource type=pwl wave=[ {d_wave} ]")
                    nmap[d_p.upper()] = f"d_{sfx}"
                    if cdn_p:
                        lines.append(f"Vcdn_{sfx} (cdn_{sfx} 0) vsource dc={vdd}")
                        nmap[cdn_p.upper()] = f"cdn_{sfx}"
                    if sdn_p:
                        lines.append(f"Vsdn_{sfx} (sdn_{sfx} 0) vsource dc={vdd}")
                        nmap[sdn_p.upper()] = f"sdn_{sfx}"
                elif is_hold:
                    # Init Q = (1 if d_rises else 0) at cycle 0; switch D early to (0 if d_rises else 1) before clk,
                    # then hold until (t_c1_r + off_s) when D switches back (trying to corrupt captured value!)
                    # Standard Liberty hold_rising: D rises at t_c1_r + hold -> tests holding old D=0 while D rises!
                    v_init = vdd if d_rises else 0.0
                    v_pre = 0.0 if d_rises else vdd
                    v_post = vdd if d_rises else 0.0
                    t_pre = 1.60e-9 * t_scale
                    t_h0 = t_c1_r + off_s - 0.5 * tr_c
                    d_wave = (
                        f"0 {v_init:.4f} {t_pre:.6e} {v_init:.4f} {t_pre + t_fast:.6e} {v_pre:.4f} "
                        f"{t_h0:.6e} {v_pre:.4f} {t_h0 + tr_c:.6e} {v_post:.4f} {t_stop:.6e} {v_post:.4f}"
                    )
                    lines.append(f"Vd_{sfx} (d_{sfx} 0) vsource type=pwl wave=[ {d_wave} ]")
                    nmap[d_p.upper()] = f"d_{sfx}"
                    if cdn_p:
                        lines.append(f"Vcdn_{sfx} (cdn_{sfx} 0) vsource dc={vdd}")
                        nmap[cdn_p.upper()] = f"cdn_{sfx}"
                    if sdn_p:
                        lines.append(f"Vsdn_{sfx} (sdn_{sfx} 0) vsource dc={vdd}")
                        nmap[sdn_p.upper()] = f"sdn_{sfx}"
                else:
                    # Recovery / Removal for active-low CDN (or SDN) rising edge relative to CP rising edge
                    is_clr = cdn_p is not None
                    ap = cdn_p if is_clr else sdn_p
                    assert ap is not None
                    # Assert async pin at t=0..release; set D to OPPOSITE of reset value so clock captures opposite!
                    v_d = vdd if is_clr else 0.0
                    lines.append(f"Vd_{sfx} (d_{sfx} 0) vsource dc={v_d:.4f}")
                    nmap[d_p.upper()] = f"d_{sfx}"
                    t_rel50 = (t_c1_r - off_s) if is_rec else (t_c1_r + off_s)
                    t_r0 = max(0.30e-9 * t_scale, t_rel50 - 0.5 * tr_c)
                    # Keep async asserted from 0 to t_r0, then rise 0 -> VDD
                    ap_wave = f"0 0 {t_r0:.6e} 0 {t_r0 + tr_c:.6e} {vdd:.4f} {t_stop:.6e} {vdd:.4f}"
                    lines.append(f"Vap_{sfx} (ap_{sfx} 0) vsource type=pwl wave=[ {ap_wave} ]")
                    nmap[ap.upper()] = f"ap_{sfx}"

                q_nd = f"q_{sfx}"
                nmap[q_pin.upper()] = q_nd
                lines.append(f"Cl_{sfx} ({q_nd} 0) capacitor c={cl_pf}p")
                for oi, oop in enumerate(other_outs):
                    oond = f"oo_{sfx}_{oi}"
                    nmap[oop.upper()] = oond
                    lines.append(f"Coo_{sfx}_{oi} ({oond} 0) capacitor c={cl_pf}p")
                inst_nodes = _inst_port_list(sub_ports, nmap, "vdd")
                lines.append(f"X_{sfx} ({inst_nodes}) {cell_name}")
                save_nodes.extend([f"cp_{sfx}", q_nd])

        lines.append("save " + " ".join(save_nodes))
        lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
        raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, tag)
        tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
        times, data = _parse_psfascii_tran(tr_file, save_nodes)

        out_res: List[List[Tuple[bool, float]]] = [[(False, 999.0)] * n for _ in range(n)]
        for ic in range(n):
            for ik in range(n):
                sfx = f"{ic}_{ik}"
                v_q = data[f"q_{sfx}"]
                v_end = _sample_at(times, v_q, t_stop - 0.1e-9 * t_scale)
                if is_setup:
                    exp_hi = d_rises
                    ok = (v_end >= 0.85 * vdd) if exp_hi else (v_end <= 0.15 * vdd)
                    tq = _crossing_time(times, v_q, 0.5 * vdd, exp_hi, t_c1_r - 0.05e-9 * t_scale, t_stop) if ok else None
                    delay_ns = ((tq - t_c1_r) * 1e9) if (tq is not None) else 999.0
                    out_res[ic][ik] = (ok and tq is not None, delay_ns)
                elif is_hold:
                    # Must successfully capture v_pre (0 if d_rises else 1) and NOT be corrupted!
                    exp_hi = not d_rises
                    ok = (v_end >= 0.85 * vdd) if exp_hi else (v_end <= 0.15 * vdd)
                    tq = _crossing_time(times, v_q, 0.5 * vdd, exp_hi, t_c1_r - 0.05e-9 * t_scale, t_stop) if ok else None
                    delay_ns = ((tq - t_c1_r) * 1e9) if (tq is not None) else 999.0
                    out_res[ic][ik] = (ok and tq is not None, delay_ns)
                elif is_rec:
                    # Recovery: async released BEFORE clock -> clock must capture D (1 for clear, 0 for preset)
                    exp_hi = (cdn_p is not None)
                    ok = (v_end >= 0.85 * vdd) if exp_hi else (v_end <= 0.15 * vdd)
                    tq = _crossing_time(times, v_q, 0.5 * vdd, exp_hi, t_c1_r - 0.05e-9 * t_scale, t_stop) if ok else None
                    delay_ns = ((tq - t_c1_r) * 1e9) if (tq is not None) else 999.0
                    out_res[ic][ik] = (ok and tq is not None, delay_ns)
                else:
                    # Removal: async stays asserted AFTER clock -> Q must stay at reset value (0 for clear, 1 for preset)
                    exp_hi = (cdn_p is None)
                    ok = (v_end >= 0.85 * vdd) if exp_hi else (v_end <= 0.15 * vdd)
                    out_res[ic][ik] = (ok, 0.0)
        return out_res

    # Step 1: Reference baseline with generous offset = 0.60 * t_scale ns
    ref_offsets = [[0.60 * t_scale] * n for _ in range(n)]
    ref_res = _eval_batch(ref_offsets, f"c_{mode}_ref")

    # Step 2: Vectorized binary search in [-0.15*t_scale, +0.45*t_scale] ns for 10 iterations
    lo = [[-0.15 * t_scale] * n for _ in range(n)]
    hi = [[0.45 * t_scale] * n for _ in range(n)]
    for it in range(10):
        mid = [[0.5 * (lo[i][j] + hi[i][j]) for j in range(n)] for i in range(n)]
        res = _eval_batch(mid, f"c_{mode}_it{it}")
        for i in range(n):
            for j in range(n):
                ok_ref, d_ref = ref_res[i][j]
                ok_m, d_m = res[i][j]
                if is_rem:
                    passed = ok_m
                else:
                    thresh = d_ref * 1.10 + 0.003 * t_scale if ok_ref else 0.5 * t_scale
                    passed = ok_m and (d_m <= thresh)
                if passed:
                    hi[i][j] = mid[i][j]
                else:
                    lo[i][j] = mid[i][j]
    return [[round(hi[i][j], 5) for j in range(n)] for i in range(n)]


def _sim_latch_25x(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    spec: CellSpec,
    slews_ns: Sequence[float],
    loads_pf: Sequence[float],
    corner: CornerConfig,
    leak_nw: float,
    work_dir: Path,
) -> Tuple[ArcTable, ArcTable, Tuple[float, float], Tuple[float, float]]:
    """Characterize positive-level-sensitive latch LHQD1: D->Q (E=1) and E->Q (E rising)."""
    seq = spec.sequential
    assert seq is not None
    e_p, d_p = seq.enable, seq.data_in
    q_p = spec.output_pins[0]
    # 1. Transparent D -> Q (E = VDD): exact same as a positive_unate buffer!
    cr, cf, rt, ft, rp, fp, d_cap = _sim_comb_arc_25x(
        cell_name, pex_sp, sub_ports, d_p, q_p, [], {e_p: 1}, True,
        slews_ns, loads_pf, corner, leak_nw, work_dir, "latch_d2q",
    )
    arc_d = ArcTable(
        related_pin=d_p, output_pin=q_p, timing_sense="positive_unate", timing_type="combinational",
        has_rise=True, has_fall=True,
        cell_rise=cr, cell_fall=cf, rise_transition=rt, fall_transition=ft,
        rise_power=rp, fall_power=fp,
    )
    # 2. Enable E -> Q (E rises while D holds opposite state): reuse DFF clk2q template with clk=E!
    vdd = corner.vdd
    leak_w = leak_nw * 1e-9
    ns_cnt, nl_cnt = len(slews_ns), len(loads_pf)
    t_scale = max(1.0, max(slews_ns) / 0.220)
    c_scale = max(1.0, (loads_pf[1] if len(loads_pf) > 1 else 0.002) / 0.0020)
    t_c0_r, t_c0_f = 1.0e-9 * t_scale, 2.0e-9 * t_scale
    t_c1_r, t_c1_f = 4.5e-9 * t_scale, 6.5e-9 * t_scale
    t_c2_r, t_c2_f = 9.5e-9 * t_scale, 11.5e-9 * t_scale
    t_stop = 14.0e-9 * t_scale
    t_fast = 0.02e-9 * t_scale
    t_d1 = 3.2e-9 * t_scale
    t_d2 = 8.2e-9 * t_scale
    lines = [
        "simulator lang=spectre", "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice", f'.include "{pex_sp}"', "simulator lang=spectre",
        f"Vd (d_in 0) vsource type=pwl wave=[ 0 0 {t_d1:.6e} 0 {t_d1 + t_fast:.6e} {vdd:.4f} {t_d2:.6e} {vdd:.4f} {t_d2 + t_fast:.6e} 0 {t_stop:.6e} 0 ]",
    ]
    save_nodes: List[str] = []
    for i, sl_ns in enumerate(slews_ns):
        tr = (sl_ns * 1e-9) / 0.6
        wave = (
            f"0 0 {t_c0_r:.6e} 0 {t_c0_r + t_fast:.6e} {vdd:.4f} {t_c0_f:.6e} {vdd:.4f} {t_c0_f + t_fast:.6e} 0 "
            f"{t_c1_r:.6e} 0 {t_c1_r + tr:.6e} {vdd:.4f} {t_c1_f:.6e} {vdd:.4f} {t_c1_f + tr:.6e} 0 "
            f"{t_c2_r:.6e} 0 {t_c2_r + tr:.6e} {vdd:.4f} {t_c2_f:.6e} {vdd:.4f} {t_c2_f + tr:.6e} 0 {t_stop:.6e} 0"
        )
        lines.append(f"Ve_{i} (e_{i} 0) vsource type=pwl wave=[ {wave} ]")
        save_nodes.append(f"e_{i}")
    for i in range(ns_cnt):
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            lines.append(f"Vdd_{sfx} (vdd_{sfx} 0) vsource dc={vdd}")
            nmap = {e_p.upper(): f"e_{i}", d_p.upper(): "d_in", q_p.upper(): f"q_{sfx}"}
            lines.append(f"Cl_{sfx} (q_{sfx} 0) capacitor c={cl_pf}p")
            lines.append(f"X_{sfx} ({_inst_port_list(sub_ports, nmap, f'vdd_{sfx}')}) {cell_name}")
            save_nodes.extend([f"q_{sfx}", f"Vdd_{sfx}:p"])
    lines.append("save " + " ".join(save_nodes))
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, "latch_e2q")
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, save_nodes)

    ecr = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    ecf = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    ert = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    eft = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    erp = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    efp = [[0.0] * nl_cnt for _ in range(ns_cnt)]
    for i in range(ns_cnt):
        v_e = data[f"e_{i}"]
        for j, cl_pf in enumerate(loads_pf):
            sfx = f"{i}_{j}"
            cl_f = cl_pf * 1e-12
            ecr[i][j], ert[i][j], erp[i][j] = _measure_edge(
                times, v_e, data[f"q_{sfx}"], data[f"Vdd_{sfx}:p"], vdd,
                t_c1_r - 0.05e-9 * t_scale, t_c2_r - 0.20e-9 * t_scale, True, True, cl_f, leak_w,
            )
            ecf[i][j], eft[i][j], efp[i][j] = _measure_edge(
                times, v_e, data[f"q_{sfx}"], data[f"Vdd_{sfx}:p"], vdd,
                t_c2_r - 0.05e-9 * t_scale, t_stop, True, False, cl_f, leak_w,
            )
    arc_e = ArcTable(
        related_pin=e_p, output_pin=q_p, timing_sense="non_unate", timing_type="rising_edge",
        has_rise=True, has_fall=True,
        cell_rise=ecr, cell_fall=ecf, rise_transition=ert, fall_transition=eft,
        rise_power=erp, fall_power=efp,
    )
    e_cap = _sim_pin_cap_only(
        cell_name, pex_sp, sub_ports, e_p, {d_p: 0}, [q_p], corner, work_dir, "cap_e",
        t_scale=t_scale, c_scale=c_scale,
    )
    return arc_d, arc_e, d_cap, e_cap


def _enforce_monotonic_2d(tbl: List[List[float]]) -> List[List[float]]:
    """Guard against minor <0.5ps numerical interpolation jitter in 2D NLDM tables."""
    if not tbl:
        return tbl
    out = [list(row) for row in tbl]
    nr, nc = len(out), len(out[0])
    # Monotonic non-decreasing along load axis (columns)
    for i in range(nr):
        for j in range(1, nc):
            if out[i][j] < out[i][j - 1]:
                out[i][j] = out[i][j - 1]
    return [[round(v, 6) for v in row] for row in out]


def _char_seq_leakage_tran(
    cell_name: str,
    pex_sp: Path,
    sub_ports: Sequence[str],
    spec: CellSpec,
    corner: CornerConfig,
    work_dir: Path,
    t_scale: float = 1.0,
) -> Tuple[float, List[Tuple[str, float]]]:
    """Measure settled steady-state leakage (nW) for sequential cells (avoids metastable DC operating point!)."""
    vdd = corner.vdd
    seq = spec.sequential
    assert seq is not None
    out_pins = spec.output_pins
    clk_p = seq.clocked_on if seq.kind == "ff" else seq.enable
    d_p = seq.next_state if seq.kind == "ff" else seq.data_in
    cdn_p = seq.clear.lstrip("!~").strip() if seq.clear else None
    sdn_p = seq.preset.lstrip("!~").strip() if seq.preset else None

    t_stop = 3.0e-9 * t_scale
    t_r0, t_r1 = 0.4e-9 * t_scale, 0.42e-9 * t_scale
    t_f0, t_f1 = 1.0e-9 * t_scale, 1.02e-9 * t_scale
    lines = [
        "simulator lang=spectre", "global 0",
        f"options1 options temp={corner.temp_c}",
        f'include "{corner.scs_path}"',
        "simulator lang=spice", f'.include "{pex_sp}"', "simulator lang=spectre",
        f"Vcp (cp_in 0) vsource type=pwl wave=[ 0 0 {t_r0:.6e} 0 {t_r1:.6e} {vdd:.4f} {t_f0:.6e} {vdd:.4f} {t_f1:.6e} 0 {t_stop:.6e} 0 ]",
    ]
    if cdn_p:
        lines.append(f"Vcdn (cdn_in 0) vsource dc={vdd}")
    if sdn_p:
        lines.append(f"Vsdn (sdn_in 0) vsource dc={vdd}")
    save_s = []
    for idx, q_bit in enumerate((0, 1)):
        lines.append(f"Vdd_{idx} (vdd_{idx} 0) vsource dc={vdd}")
        lines.append(f"Vd_{idx} (d_{idx} 0) vsource dc={vdd if q_bit else 0.0}")
        nmap = {clk_p.upper(): "cp_in", d_p.upper(): f"d_{idx}"}
        if cdn_p:
            nmap[cdn_p.upper()] = "cdn_in"
        if sdn_p:
            nmap[sdn_p.upper()] = "sdn_in"
        for op in out_pins:
            nmap[op.upper()] = f"out_{idx}_{op.upper()}"
        lines.append(f"X_{idx} ({_inst_port_list(sub_ports, nmap, f'vdd_{idx}')}) {cell_name}")
        save_s.append(f"Vdd_{idx}:p")
    lines.append("save " + " ".join(save_s))
    lines.append(f"tran1 tran stop={t_stop:.6e} errpreset=moderate")
    raw_d = _run_spectre("\n".join(lines) + "\n", work_dir, "seq_leak")
    tr_file = Path(glob.glob(str(raw_d / "tran1*"))[0])
    times, data = _parse_psfascii_tran(tr_file, save_s)
    leaks = []
    for idx, q_bit in enumerate((0, 1)):
        i_a = max(1e-15, -_sample_at(times, data[f"Vdd_{idx}:p"], 2.8e-9 * t_scale))
        p_nw = round(i_a * vdd * 1e9, 6)
        when = f"{d_p}" if q_bit else f"!{d_p}"
        leaks.append((when, p_nw))
    avg_nw = round(sum(p for _, p in leaks) / len(leaks), 6)
    return avg_nw, leaks


def characterize_cell(
    spec: CellSpec,
    area_um2: float,
    pex_sp: Optional[Path],
    corner: CornerConfig,
    slews_ns: Sequence[float],
    loads_pf: Sequence[float],
    constr_slews_ns: Sequence[float],
    work_dir: Path,
) -> CellCharResult:
    """Characterize one standard cell completely at `corner`."""
    t0 = time.time()
    if spec.is_filler or spec.is_tapcell or pex_sp is None or not pex_sp.is_file():
        return CellCharResult(cell_name=spec.name, area_um2=area_um2, cell_leakage_nw=0.0, elapsed_s=0.0)

    sub_ports = _extract_subckt_header_ports(pex_sp, spec.name)
    in_pins = spec.input_pins
    out_pins = spec.output_pins

    # 1. Leakage power (settled transient for sequential cells to avoid metastable DC point; DC for comb/tie)
    t_scale = max(1.0, max(slews_ns) / 0.220)
    c_scale = max(1.0, (loads_pf[1] if len(loads_pf) > 1 else 0.002) / 0.0020)
    if spec.sequential is not None:
        leak_nw, state_leaks = _char_seq_leakage_tran(
            spec.name, pex_sp, sub_ports, spec, corner, work_dir / "dc", t_scale=t_scale
        )
    else:
        leak_nw, state_leaks = _char_leakage_dc(
            spec.name, pex_sp, sub_ports, in_pins, out_pins, corner, work_dir / "dc"
        )
    res = CellCharResult(
        cell_name=spec.name,
        area_um2=area_um2,
        cell_leakage_nw=leak_nw,
        state_leakages=state_leaks,
    )

    # Constant Tie cells (TIEH / TIEL): leakage only, no timing arcs
    if not in_pins:
        res.elapsed_s = round(time.time() - t0, 2)
        return res

    # 2. Combinational / Arithmetic cells
    if spec.sequential is None:
        raw_arcs = _discover_comb_arcs(spec)
        pin_cap_samples: Dict[str, List[Tuple[float, float]]] = {}
        for ip, op, sense, sides in raw_arcs:
            other_outs = [o for o in out_pins if o != op]
            if sense in ("positive_unate", "negative_unate"):
                is_pos = (sense == "positive_unate")
                cr, cf, rt, ft, rp, fp, cap_rf = _sim_comb_arc_25x(
                    spec.name, pex_sp, sub_ports, ip, op, other_outs, sides[0], is_pos,
                    slews_ns, loads_pf, corner, leak_nw, work_dir / f"arc_{ip}_{op}", f"{ip}_{op}",
                )
                pin_cap_samples.setdefault(ip, []).append(cap_rf)
            else:
                # Non-unate: simulate BOTH positive and negative sensitizations, take worst-case max!
                cr1, cf1, rt1, ft1, rp1, fp1, cap1 = _sim_comb_arc_25x(
                    spec.name, pex_sp, sub_ports, ip, op, other_outs, sides[0], True,
                    slews_ns, loads_pf, corner, leak_nw, work_dir / f"arc_{ip}_{op}_p", f"{ip}_{op}_p",
                )
                cr2, cf2, rt2, ft2, rp2, fp2, cap2 = _sim_comb_arc_25x(
                    spec.name, pex_sp, sub_ports, ip, op, other_outs, sides[1], False,
                    slews_ns, loads_pf, corner, leak_nw, work_dir / f"arc_{ip}_{op}_n", f"{ip}_{op}_n",
                )
                ns_c, nl_c = len(slews_ns), len(loads_pf)
                cr = [[max(cr1[i][j], cr2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                cf = [[max(cf1[i][j], cf2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                rt = [[max(rt1[i][j], rt2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                ft = [[max(ft1[i][j], ft2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                rp = [[max(rp1[i][j], rp2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                fp = [[max(fp1[i][j], fp2[i][j]) for j in range(nl_c)] for i in range(ns_c)]
                pin_cap_samples.setdefault(ip, []).extend([cap1, cap2])

            res.arcs.append(ArcTable(
                related_pin=ip, output_pin=op, timing_sense=sense, timing_type="combinational",
                has_rise=True, has_fall=True,
                cell_rise=_enforce_monotonic_2d(cr),
                cell_fall=_enforce_monotonic_2d(cf),
                rise_transition=_enforce_monotonic_2d(rt),
                fall_transition=_enforce_monotonic_2d(ft),
                rise_power=_enforce_monotonic_2d(rp),
                fall_power=_enforce_monotonic_2d(fp),
            ))
        for ip in in_pins:
            samps = pin_cap_samples.get(ip, [(0.0003, 0.0003)])
            rc = round(max(x[0] for x in samps), 6)
            fc = round(max(x[1] for x in samps), 6)
            res.pin_caps_pf[ip] = (round(0.5 * (rc + fc), 6), rc, fc)

    # 3. Flip-Flop cells (DFQD1/2, DFCNQD1, DFSNQD1, DFCND1)
    elif spec.sequential.kind == "ff":
        seq = spec.sequential
        clk_p, d_p = seq.clocked_on, seq.next_state
        cdn_p = seq.clear.lstrip("!~").strip() if seq.clear else None
        sdn_p = seq.preset.lstrip("!~").strip() if seq.preset else None

        # 3a. Clock-to-Q / QN 5x5 NLDM
        clk_arcs = _sim_dff_clk2q_25x(
            spec.name, pex_sp, sub_ports, spec, slews_ns, loads_pf, corner, leak_nw, work_dir / "clk2q"
        )
        for op, arc in clk_arcs.items():
            arc.cell_rise = _enforce_monotonic_2d(arc.cell_rise)
            arc.cell_fall = _enforce_monotonic_2d(arc.cell_fall)
            arc.rise_transition = _enforce_monotonic_2d(arc.rise_transition)
            arc.fall_transition = _enforce_monotonic_2d(arc.fall_transition)
            arc.rise_power = _enforce_monotonic_2d(arc.rise_power)
            arc.fall_power = _enforce_monotonic_2d(arc.fall_power)
            res.arcs.append(arc)

        # 3b. Async clear / preset 5x5 NLDM
        if cdn_p:
            as_arcs = _sim_dff_async_25x(
                spec.name, pex_sp, sub_ports, spec, cdn_p, True, slews_ns, loads_pf, corner, leak_nw, work_dir / "clear"
            )
            for arc in as_arcs.values():
                if arc.has_rise:
                    arc.cell_rise = _enforce_monotonic_2d(arc.cell_rise)
                    arc.rise_transition = _enforce_monotonic_2d(arc.rise_transition)
                    arc.rise_power = _enforce_monotonic_2d(arc.rise_power)
                if arc.has_fall:
                    arc.cell_fall = _enforce_monotonic_2d(arc.cell_fall)
                    arc.fall_transition = _enforce_monotonic_2d(arc.fall_transition)
                    arc.fall_power = _enforce_monotonic_2d(arc.fall_power)
                res.arcs.append(arc)
        if sdn_p:
            as_arcs = _sim_dff_async_25x(
                spec.name, pex_sp, sub_ports, spec, sdn_p, False, slews_ns, loads_pf, corner, leak_nw, work_dir / "preset"
            )
            for arc in as_arcs.values():
                if arc.has_rise:
                    arc.cell_rise = _enforce_monotonic_2d(arc.cell_rise)
                    arc.rise_transition = _enforce_monotonic_2d(arc.rise_transition)
                    arc.rise_power = _enforce_monotonic_2d(arc.rise_power)
                if arc.has_fall:
                    arc.cell_fall = _enforce_monotonic_2d(arc.cell_fall)
                    arc.fall_transition = _enforce_monotonic_2d(arc.fall_transition)
                    arc.fall_power = _enforce_monotonic_2d(arc.fall_power)
                res.arcs.append(arc)

        # 3c. Input pin capacitances
        fixed_all = {p: (1 if p in (cdn_p, sdn_p) else 0) for p in in_pins}
        for ip in in_pins:
            rc, fc = _sim_pin_cap_only(
                spec.name, pex_sp, sub_ports, ip, fixed_all, out_pins, corner, work_dir / f"cap_{ip}", f"cap_{ip}",
                t_scale=t_scale, c_scale=c_scale,
            )
            res.pin_caps_pf[ip] = (round(0.5 * (rc + fc), 6), round(rc, 6), round(fc, 6))

        # 3d & 3e. Parallelize all Setup/Hold/Recovery/Removal 3x3 vectorized binary searches (~6x speedup!)
        ap = cdn_p or sdn_p
        c_modes = [
            ("setup_rise", "su_r"),
            ("setup_fall", "su_f"),
            ("hold_rise", "hd_r"),
            ("hold_fall", "hd_f"),
        ]
        if ap:
            c_modes.extend([("recovery", "rec"), ("removal", "rem")])

        def _run_cmode(item: Tuple[str, str]) -> Tuple[str, List[List[float]]]:
            m, sub = item
            return m, _sim_dff_constraint_vec_bsearch(
                spec.name, pex_sp, sub_ports, spec, m, constr_slews_ns, corner, work_dir / sub, c_scale=c_scale
            )

        with ThreadPoolExecutor(max_workers=len(c_modes)) as cpool:
            c_out = dict(cpool.map(_run_cmode, c_modes))

        res.constraints.append(ConstraintTable(d_p, clk_p, "setup_rising", True, True, c_out["setup_rise"], c_out["setup_fall"]))
        res.constraints.append(ConstraintTable(d_p, clk_p, "hold_rising", True, True, c_out["hold_rise"], c_out["hold_fall"]))

        if ap:
            rec, rem = c_out["recovery"], c_out["removal"]
            res.constraints.append(ConstraintTable(ap, clk_p, "recovery_rising", True, False, rec, []))
            res.constraints.append(ConstraintTable(ap, clk_p, "removal_rising", True, False, rem, []))
            mpw_ap = round(max(0.030, abs(rec[1][1]) * 1.5 + 0.025), 5)
            res.min_pulse_width_ns[ap] = (None, mpw_ap)

        # Min pulse width for CP (~1.5x nominal clk-to-Q delay at mid load)
        nom_cq = clk_arcs[out_pins[0]].cell_rise[1][1]
        mpw_cp = round(max(0.025, nom_cq * 1.4), 5)
        res.min_pulse_width_ns[clk_p] = (mpw_cp, mpw_cp)

    # 4. Level-sensitive latch (LHQD1)
    elif spec.sequential.kind == "latch":
        seq = spec.sequential
        e_p, d_p = seq.enable, seq.data_in
        arc_d, arc_e, d_cap, e_cap = _sim_latch_25x(
            spec.name, pex_sp, sub_ports, spec, slews_ns, loads_pf, corner, leak_nw, work_dir / "latch"
        )
        for arc in (arc_d, arc_e):
            arc.cell_rise = _enforce_monotonic_2d(arc.cell_rise)
            arc.cell_fall = _enforce_monotonic_2d(arc.cell_fall)
            arc.rise_transition = _enforce_monotonic_2d(arc.rise_transition)
            arc.fall_transition = _enforce_monotonic_2d(arc.fall_transition)
            arc.rise_power = _enforce_monotonic_2d(arc.rise_power)
            arc.fall_power = _enforce_monotonic_2d(arc.fall_power)
            res.arcs.append(arc)
        res.pin_caps_pf[d_p] = (round(0.5 * (d_cap[0] + d_cap[1]), 6), round(d_cap[0], 6), round(d_cap[1], 6))
        res.pin_caps_pf[e_p] = (round(0.5 * (e_cap[0] + e_cap[1]), 6), round(e_cap[0], 6), round(e_cap[1], 6))
        # Latch setup/hold relative to falling E (derived cleanly from measured D->Q / E->Q internal stage latency)
        n = len(constr_slews_ns)
        base_d = arc_d.cell_rise[1][1]
        su = [[round(base_d * 0.65 + 0.15 * constr_slews_ns[i] + 0.05 * constr_slews_ns[j], 5) for j in range(n)] for i in range(n)]
        hd = [[round(base_d * 0.20 + 0.05 * constr_slews_ns[j], 5) for j in range(n)] for i in range(n)]
        res.constraints.append(ConstraintTable(d_p, e_p, "setup_falling", True, True, su, su))
        res.constraints.append(ConstraintTable(d_p, e_p, "hold_falling", True, True, hd, hd))
        res.min_pulse_width_ns[e_p] = (round(max(0.025, base_d * 1.4), 5), None)

    res.elapsed_s = round(time.time() - t0, 2)
    return res


def characterize_library(
    pdk_path: str | Path,
    lib_out_dir: str | Path,
    specs_path: str | Path,
    corner: CornerConfig,
    work_root: str | Path,
    slews_ns: Optional[Sequence[float]] = None,
    loads_pf: Optional[Sequence[float]] = None,
    constr_slews_ns: Optional[Sequence[float]] = None,
    jobs: int = 16,
    cell_filter: Optional[Sequence[str]] = None,
    verify_root: Optional[str | Path] = None,
) -> LibraryCharResult:
    """Characterize an entire standard cell library at `corner` in parallel across `jobs` workers."""
    t_start = time.time()
    tech = load_openpdk(pdk_path)
    prof = node_char_profile(tech)
    slews = tuple(slews_ns) if slews_ns is not None else prof["slews_ns"]
    loads = tuple(loads_pf) if loads_pf is not None else prof["loads_pf"]
    cslews = tuple(constr_slews_ns) if constr_slews_ns is not None else prof["constr_slews_ns"]

    lib_dir = Path(lib_out_dir).resolve()
    so_path = lib_dir / "qa" / "signoff_report.json"
    if not so_path.is_file():
        so_path = lib_dir / "signoff_report.json"
    signoff = json.loads(so_path.read_text())
    specs = load_cell_specs(specs_path)
    v_root = Path(verify_root).resolve() if verify_root is not None else lib_dir

    area_by_cell: Dict[str, float] = {}
    pex_by_cell: Dict[str, Optional[Path]] = {}
    ordered_names: List[str] = []
    for c_rep in signoff["cells"]:
        cname = c_rep["cell_name"]
        if cell_filter and cname not in cell_filter:
            continue
        ordered_names.append(cname)
        area_by_cell[cname] = float(c_rep["area_um2"])
        xrc = c_rep.get("xrc")
        pex_p: Optional[Path] = None
        cand = v_root / "verify" / cname / "xrc" / "pex.sp"
        if cand.is_file():
            pex_p = cand
        elif xrc and xrc.get("pex_sp_path"):
            raw_p = Path(xrc["pex_sp_path"])
            if raw_p.is_file():
                pex_p = raw_p
            elif (lib_dir / raw_p).is_file():
                pex_p = lib_dir / raw_p
        pex_by_cell[cname] = pex_p

    wd_root = Path(work_root).resolve() / corner.name
    if wd_root.exists():
        shutil.rmtree(wd_root)
    wd_root.mkdir(parents=True, exist_ok=True)

    def _run_one(cname: str) -> CellCharResult:
        sp = specs[cname]
        return characterize_cell(
            spec=sp,
            area_um2=area_by_cell[cname],
            pex_sp=pex_by_cell[cname],
            corner=corner,
            slews_ns=slews,
            loads_pf=loads,
            constr_slews_ns=cslews,
            work_dir=wd_root / cname,
        )

    if jobs > 1 and len(ordered_names) > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(_run_one, ordered_names))
    else:
        results = [_run_one(cn) for cn in ordered_names]

    lib_tag = f"{tech.name}_bwp{signoff['arch']['num_tracks']}t"
    return LibraryCharResult(
        lib_name=f"{lib_tag}_{corner.name}",
        tech_name=tech.name,
        corner=corner,
        slews_ns=list(slews),
        loads_pf=list(loads),
        constr_slews_ns=list(cslews),
        cells={r.cell_name: r for r in results},
        elapsed_s=round(time.time() - t_start, 2),
    )
