"""Authoritative Physical & Electrical Signoff Verification Harness.

Runs real EDA tools from the environment against unmodified OpenPDK rules:
- Calibre DRC (standalone cells + full-coverage 4-row abutment array)
- Calibre LVS (physical-bulk [TAPCELL | DUT] wrapper, zero VIRTUAL CONNECT)
- Calibre xRC (parasitic R+C extraction + physical bulk DC continuity check)
- Spectre post-layout transient simulation (truth table, DFF capture, tPLH/tPHL timing)
"""

from __future__ import annotations

import glob
import math
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .netlist import CellNetlist
from .tech import TechProfile, node_char_profile


@dataclass
class DRCReport:
    passed: bool
    total_violations: int
    rules_checked: int
    violating_rules: Dict[str, int] = field(default_factory=dict)
    work_dir: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LVSReport:
    passed: bool
    status: str
    work_dir: str = ""
    details: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class XRCReport:
    passed: bool
    cap_ff: float = 0.0
    res_ohm: float = 0.0
    bulk_dc_ok: bool = False
    pex_sp_path: str = ""
    work_dir: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SimReport:
    passed: bool
    vectors_passed: int = 0
    vectors_total: int = 0
    tplh_ps: Optional[float] = None
    tphl_ps: Optional[float] = None
    skew: Optional[float] = None
    work_dir: str = ""
    details: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _patch_svrf_top(svrf_text: str, top_cell: str) -> str:
    """Replace LAYOUT PRIMARY and SOURCE PRIMARY with `top_cell`."""
    out = re.sub(r'LAYOUT\s+PRIMARY\s+"[^"]*"', f'LAYOUT PRIMARY "{top_cell}"', svrf_text)
    out = re.sub(r'SOURCE\s+PRIMARY\s+"[^"]*"', f'SOURCE PRIMARY "{top_cell}"', out)
    return out


def run_calibre_drc(
    gds_path: str | Path,
    top_cell: str,
    tech: TechProfile,
    work_dir: str | Path,
) -> DRCReport:
    """Run real Calibre DRC using the target OpenPDK's unmodified SVRF rule deck."""
    if not tech.calibre_drc:
        return DRCReport(passed=False, total_violations=-1, rules_checked=0, error="No Calibre DRC deck in TechProfile")

    wd = Path(work_dir)
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(gds_path, wd / "layout.gds")
    svrf = _patch_svrf_top(Path(tech.calibre_drc).read_text(), top_cell)
    deck_path = wd / f"{tech.name}.drc"
    deck_path.write_text(svrf)

    proc = subprocess.run(
        ["calibre", "-drc", deck_path.name],
        cwd=wd,
        capture_output=True,
        text=True,
        timeout=300,
    )
    (wd / "drc.log").write_text(proc.stdout + "\n" + proc.stderr)
    summary_p = wd / "drc.summary"
    if proc.returncode != 0 or not summary_p.is_file():
        return DRCReport(
            passed=False,
            total_violations=-1,
            rules_checked=0,
            work_dir=str(wd),
            error=f"Calibre DRC exited {proc.returncode}",
        )

    summary = summary_p.read_text(errors="replace")
    results = {
        k.upper(): int(n)
        for k, n in re.findall(r"RULECHECK\s+(\S+)\s+.*?TOTAL Result Count\s*=\s*(\d+)", summary)
    }
    viols = {k: v for k, v in results.items() if v > 0}
    total = sum(viols.values())
    return DRCReport(
        passed=(len(results) > 0 and total == 0),
        total_violations=total,
        rules_checked=len(results),
        violating_rules=viols,
        work_dir=str(wd),
    )


def run_calibre_lvs(
    gds_path: str | Path,
    cell: CellNetlist,
    tech: TechProfile,
    work_dir: str | Path,
) -> LVSReport:
    """Run real Calibre LVS (physical well/substrate bulk verification, zero VIRTUAL CONNECT)."""
    if not tech.calibre_lvs:
        return LVSReport(passed=False, status="NO_DECK", details="No Calibre LVS deck in TechProfile")

    wd = Path(work_dir)
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(gds_path, wd / "layout.gds")
    (wd / "source.cdl").write_text(cell.to_cdl(tech))
    if tech.calibre_devices_cdl and Path(tech.calibre_devices_cdl).is_file():
        shutil.copyfile(tech.calibre_devices_cdl, wd / "devices.cdl")
    else:
        (wd / "devices.cdl").write_text("* empty devices.cdl\n")

    svrf = _patch_svrf_top(Path(tech.calibre_lvs).read_text(), cell.name)
    deck_path = wd / f"{tech.name}.lvs"
    deck_path.write_text(svrf)

    proc = subprocess.run(
        ["calibre", "-lvs", "-hier", "-spice", "extracted.sp", deck_path.name],
        cwd=wd,
        capture_output=True,
        text=True,
        timeout=300,
    )
    log = proc.stdout + "\n" + proc.stderr
    (wd / "lvs.log").write_text(log)

    correct = "LVS completed. CORRECT." in log
    status = "CORRECT" if correct else ("INCORRECT" if "INCORRECT" in log else f"EXIT_{proc.returncode}")
    details = ""
    rep_p = wd / "lvs.report"
    if not correct and rep_p.is_file():
        # Extract key summary lines from lvs.report for AI diagnosis
        rep_txt = rep_p.read_text(errors="replace")
        m = re.search(r"OVERALL COMPARISON RESULTS.*?(?=\n\n\n|\Z)", rep_txt, re.S)
        details = (m.group(0)[:1200] if m else rep_txt[:1200])
    return LVSReport(passed=correct, status=status, work_dir=str(wd), details=details)


_CAP_TO_FF = {
    "a": 1e-3, "af": 1e-3, "f": 1.0, "ff": 1.0,
    "p": 1e3, "pf": 1e3, "n": 1e6, "nf": 1e6,
    "u": 1e9, "uf": 1e9, "m": 1e12, "mf": 1e12, "": 1e15,
}
_CAP_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)(af|ff|pf|nf|uf|mf|[afpnum]?)$", re.I)


def _parse_caps_ff(text: str, name_re: str) -> float:
    total = 0.0
    for tok in re.findall(rf"^{name_re}\s+\S+\s+\S+\s+(\S+)\s*$", text, re.M | re.I):
        m = _CAP_RE.fullmatch(tok)
        if m:
            total += float(m.group(1)) * _CAP_TO_FF[m.group(2).lower()]
    return total


def run_calibre_xrc(
    gds_path: str | Path,
    cell: CellNetlist,
    tech: TechProfile,
    work_dir: str | Path,
) -> XRCReport:
    """Run 3-step Calibre xRC parasitic extraction + verify physical bulk DC path."""
    if not tech.calibre_pex:
        return XRCReport(passed=False, error="No Calibre PEX deck in TechProfile")

    wd = Path(work_dir)
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(gds_path, wd / "layout.gds")
    (wd / "source.cdl").write_text(cell.to_cdl(tech))
    if tech.calibre_devices_cdl and Path(tech.calibre_devices_cdl).is_file():
        shutil.copyfile(tech.calibre_devices_cdl, wd / "devices.cdl")
    else:
        (wd / "devices.cdl").write_text("* empty\n")

    svrf = _patch_svrf_top(Path(tech.calibre_pex).read_text(), cell.name)
    deck_path = wd / f"{tech.name}.pex"
    deck_path.write_text(svrf)

    for step in ("phdb", "pdb", "fmt"):
        cmd = ["calibre", "-xrc", f"-{step}"]
        if step != "phdb":
            cmd.append("-rcc")
        cmd.append(deck_path.name)
        proc = subprocess.run(cmd, cwd=wd, capture_output=True, text=True, timeout=300)
        (wd / f"{step}.log").write_text(proc.stdout + "\n" + proc.stderr)
        if proc.returncode != 0:
            return XRCReport(passed=False, work_dir=str(wd), error=f"xRC -{step} failed ({proc.returncode})")

    pex_sp = wd / "pex.sp"
    pex_net = wd / "pex.sp.pex"
    if not pex_sp.is_file() or not pex_net.is_file():
        return XRCReport(passed=False, work_dir=str(wd), error="Missing pex.sp / pex.sp.pex")

    top_txt = pex_sp.read_text(errors="replace")
    nets_txt = pex_net.read_text(errors="replace")
    c_ff = _parse_caps_ff(nets_txt, r"c\d+") + _parse_caps_ff(top_txt, r"c_\d+")
    r_ohm = sum(
        float(v)
        for v in re.findall(r"^r\d+\s+\S+\s+\S+\s+([0-9.eE+-]+)\s*$", nets_txt, re.M | re.I)
    )

    # Verify every extracted MOS bulk has a real physical DC resistor path to VSS/VDD!
    bulk_ok = True
    mos_lines = [s.split() for s in top_txt.splitlines() if re.match(r"^M\S+\s", s, re.I)]
    pxi_files = list(wd.glob("pex.sp.*.pxi"))
    if mos_lines and pxi_files:
        pxi_txt = re.sub(r"\r?\n\+\s*", " ", pxi_files[0].read_text(errors="replace"))
        nets_joined = re.sub(r"\r?\n\+\s*", " ", nets_txt)
        sub_defs: Dict[str, Tuple[List[str], List[Tuple[str, str]]]] = {}
        for sname, header_pins, body in re.findall(
            r"^\.subckt\s+(\S+)\s+(.*?)\n(.*?)^\.ends", nets_joined, re.M | re.S | re.I
        ):
            edges = re.findall(r"^r\d+\s+(\S+)\s+(\S+)\s+[0-9.eE+-]+\s*$", body, re.M | re.I)
            sub_defs[sname.upper()] = (header_pins.split(), edges)
        adj: Dict[str, set] = {}
        for ln in pxi_txt.splitlines():
            parts = ln.split()
            if len(parts) >= 3 and parts[0].lower().startswith("x_pm_"):
                sname = parts[-1].upper()
                if sname not in sub_defs:
                    continue
                formals, edges = sub_defs[sname]
                fmap = dict(zip(formals, parts[1:-1]))
                for u, v in edges:
                    a, b = fmap.get(u, u), fmap.get(v, v)
                    adj.setdefault(a, set()).add(b)
                    adj.setdefault(b, set()).add(a)
        for parts in mos_lines:
            bulk, mod = parts[4], parts[5].upper()
            target_rail = "VSS" if mod.startswith("N") else "VDD"
            seen, stack = {bulk}, [bulk]
            while stack:
                cur = stack.pop()
                for nxt in adj.get(cur, ()):
                    if nxt not in seen:
                        seen.add(nxt)
                        stack.append(nxt)
            if target_rail not in seen and target_rail.lower() not in {x.lower() for x in seen}:
                bulk_ok = False
                break

    return XRCReport(
        passed=(c_ff > 0 and bulk_ok),
        cap_ff=round(c_ff, 4),
        res_ohm=round(r_ohm, 4),
        bulk_dc_ok=bulk_ok,
        pex_sp_path=str(pex_sp),
        work_dir=str(wd),
        error="" if bulk_ok else "Floating MOS bulk detected in xRC netlist",
    )


def _parse_psfascii_tran(tran_path: Path, sigs: Sequence[str]) -> Tuple[List[float], Dict[str, List[float]]]:
    txt = tran_path.read_text(errors="replace")
    body = txt.split("VALUE\n", 1)[1] if "VALUE\n" in txt else txt
    wanted = {s.lower(): s for s in sigs}
    times: List[float] = []
    data: Dict[str, List[float]] = {s: [] for s in sigs}
    cur: Dict[str, float] = {}
    cur_t: Optional[float] = None
    for ln in body.splitlines():
        if not ln.startswith('"'):
            continue
        parts = ln.split()
        if len(parts) < 2:
            continue
        key = parts[0].strip('"').lower()
        if key == "time":
            if cur_t is not None and all(s in cur for s in sigs):
                times.append(cur_t)
                for s in sigs:
                    data[s].append(cur[s])
            cur_t = float(parts[1])
            cur = {}
        elif key in wanted:
            cur[wanted[key]] = float(parts[1])
    if cur_t is not None and all(s in cur for s in sigs):
        times.append(cur_t)
        for s in sigs:
            data[s].append(cur[s])
    return times, data


def _sample_at(times: List[float], vals: List[float], t_query: float) -> float:
    for i in range(1, len(times)):
        if times[i] >= t_query:
            dt = times[i] - times[i - 1]
            if dt <= 0:
                return vals[i]
            f = (t_query - times[i - 1]) / dt
            return vals[i - 1] + f * (vals[i] - vals[i - 1])
    return vals[-1]


def _crossing_time(times: List[float], vals: List[float], thresh: float, rising: bool, t0: float, t1: float) -> Optional[float]:
    for i in range(1, len(times)):
        if times[i] < t0 or times[i - 1] > t1:
            continue
        if rising and vals[i - 1] < thresh <= vals[i]:
            return times[i - 1] + (thresh - vals[i - 1]) / (vals[i] - vals[i - 1]) * (times[i] - times[i - 1])
        if (not rising) and vals[i - 1] > thresh >= vals[i]:
            return times[i - 1] + (vals[i - 1] - thresh) / (vals[i - 1] - vals[i]) * (times[i] - times[i - 1])
    return None


def _extract_subckt_header_ports(sp_path: Path, cell_name: str) -> List[str]:
    txt = sp_path.read_text(errors="replace")
    m = re.search(rf"^\.subckt\s+{re.escape(cell_name)}\s+(.*?)(?:\n(?!\+)|\Z)", txt, re.M | re.S | re.I)
    if not m:
        raise ValueError(f"Could not find .subckt {cell_name} in {sp_path}")
    raw = re.sub(r"\n\+", " ", m.group(1))
    return raw.split()


def run_spectre_verify(
    netlist_path: str | Path,
    cell: CellNetlist,
    test_spec: dict,
    tech: TechProfile,
    work_dir: str | Path,
    cload_ff: Optional[float] = None,
) -> SimReport:
    """Run Spectre transient functional + timing verification on post-layout xRC (or CDL) netlist."""
    if not tech.spectre_tt or not Path(tech.spectre_tt).is_file():
        return SimReport(passed=False, details="No Spectre model file in TechProfile")

    wd = Path(work_dir)
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True, exist_ok=True)

    sp_path = Path(netlist_path).resolve()
    sub_ports = _extract_subckt_header_ports(sp_path, cell.name)
    vdd = tech.vdd
    v_mid = 0.5 * vdd
    # Scale load cap and time step by node profile (handles 28nm..180nm including low-VDD mini)
    prof = node_char_profile(tech)
    t_scale = prof["t_scale"]
    c_scale = prof["c_scale"]
    cload = cload_ff if cload_ff is not None else round(5.0 * c_scale, 2)
    t_step = 0.5e-9 * t_scale
    t_edge = 20e-12 * t_scale

    kind = test_spec["kind"]
    # Support both single `output` and multi-output `outputs` (e.g., HA1D1/FA1D1 S & CO, DFCND1 Q & QN)
    if "outputs" in test_spec:
        out_pins = list(test_spec["outputs"])
    else:
        out_pins = [test_spec["output"]]
    if test_spec.get("qn") and test_spec["qn"] not in out_pins:
        out_pins.append(test_spec["qn"])
    out_pin = out_pins[0]

    # Map subcircuit ports to testbench nodes (preserving exact case from pex.sp!)
    tb_port_map: Dict[str, str] = {}
    for sp in sub_ports:
        up = sp.upper()
        if up == "VDD":
            tb_port_map[sp] = "vdd"
        elif up == "VSS":
            tb_port_map[sp] = "0"
        else:
            tb_port_map[sp] = f"sig_{up}"
    inst_nodes = " ".join(tb_port_map[p] for p in sub_ports)
    out_nodes = [f"sig_{p.upper()}" for p in out_pins]
    out_node = out_nodes[0]

    pwl_lines: List[str] = []
    # Each checkpoint: (t_check, node_name, expected_bit)
    check_points: List[Tuple[float, str, int]] = []
    # Each delay window: (in_node, out_node, t0, t1, in_rise, out_rise)
    delay_windows: List[Tuple[str, str, float, float, bool, bool]] = []

    if kind == "const":
        t_stop = 2.0 * t_step
        check_points.append((1.5 * t_step, out_node, int(test_spec["expected"])))
        sigs = list(out_nodes)
    elif kind == "comb":
        in_names = test_spec["inputs"]
        tt = test_spec["truth_table"]
        multi_out = len(out_pins) > 1
        seq = list(tt) + [tt[0]]
        pwl_pts: Dict[str, List[Tuple[float, float]]] = {nm: [] for nm in in_names}
        t_cur = 0.0
        for idx, (bits, exp_y) in enumerate(seq):
            exp_list = list(exp_y) if multi_out else [int(exp_y)]
            t_hold_start = t_cur
            t_hold_end = t_cur + t_step
            for b, nm in zip(bits, in_names):
                v = vdd if b else 0.0
                if idx == 0:
                    pwl_pts[nm].append((0.0, v))
                else:
                    prev_v = pwl_pts[nm][-1][1]
                    pwl_pts[nm].append((t_hold_start, prev_v))
                    pwl_pts[nm].append((t_hold_start + t_edge, v))
                pwl_pts[nm].append((t_hold_end - 1e-13, v))
            if idx < len(tt):
                for onode, eb in zip(out_nodes, exp_list):
                    check_points.append((t_hold_end - 0.1 * t_step, onode, int(eb)))
            if idx > 0:
                prev_bits, prev_y = seq[idx - 1]
                prev_list = list(prev_y) if multi_out else [int(prev_y)]
                changed = [nm for nm, b0, b1 in zip(in_names, prev_bits, bits) if b0 != b1]
                if len(changed) == 1:
                    in_rise = bits[in_names.index(changed[0])] == 1
                    for onode, py_b, cy_b in zip(out_nodes, prev_list, exp_list):
                        if py_b != cy_b:
                            delay_windows.append(
                                (f"sig_{changed[0].upper()}", onode, t_hold_start, t_hold_end, in_rise, cy_b == 1)
                            )
            t_cur = t_hold_end
        t_stop = t_cur
        for nm in in_names:
            wave = " ".join(f"{t:.6e} {v:.4f}" for t, v in pwl_pts[nm])
            pwl_lines.append(f"V_{nm} (sig_{nm.upper()} 0) vsource type=pwl wave=[ {wave} ]")
        sigs = list(out_nodes) + [f"sig_{nm.upper()}" for nm in in_names]
    elif kind == "dff":
        clk_nm = test_spec["clk"]
        d_nm = test_spec["data"]
        cdn_nm = test_spec.get("cdn")  # Active-low async clear
        sdn_nm = test_spec.get("sdn")  # Active-low async preset
        qn_nm = test_spec.get("qn")    # Complementary output QN
        q_node = f"sig_{test_spec['output'].upper()}"
        qn_node = f"sig_{qn_nm.upper()}" if qn_nm else None
        seq = list(test_spec["sequence"])

        t_per = 2.0 * t_step
        clk_pts: List[Tuple[float, float]] = [(0.0, 0.0)]
        d_pts: List[Tuple[float, float]] = [(0.0, 0.0)]
        cdn_pts: List[Tuple[float, float]] = [(0.0, vdd)] if cdn_nm else []
        sdn_pts: List[Tuple[float, float]] = [(0.0, vdd)] if sdn_nm else []

        def _add_q_chk(t_c: float, q_bit: int) -> None:
            check_points.append((t_c, q_node, int(q_bit)))
            if qn_node is not None:
                check_points.append((t_c, qn_node, 1 - int(q_bit)))

        t_cursor = 0.0
        for k, d_val in enumerate(seq):
            t_base = t_cursor
            t_d_chg = t_base + 0.15 * t_per
            t_clk_rise = t_base + 0.50 * t_per
            t_clk_fall = t_base + 0.90 * t_per
            v_d = vdd if d_val else 0.0
            d_pts.extend([(t_d_chg, d_pts[-1][1]), (t_d_chg + t_edge, v_d)])
            clk_pts.extend([
                (t_clk_rise, 0.0), (t_clk_rise + t_edge, vdd),
                (t_clk_fall, vdd), (t_clk_fall + t_edge, 0.0),
            ])
            _add_q_chk(t_clk_rise + 0.35 * t_per, int(d_val))
            if k > 0 and seq[k] != seq[k - 1]:
                delay_windows.append(
                    (f"sig_{clk_nm.upper()}", q_node, t_clk_rise, t_clk_fall, True, seq[k] == 1)
                )
            t_cursor += t_per

        # If async active-low CDN exists: clock in 1, then pulse CDN=0 with CP=0 & D=1 -> Q must clear to 0, then clock in 1 again
        if cdn_nm:
            # Cycle A: capture Q=1
            t_base = t_cursor
            d_pts.extend([(t_base + 0.15 * t_per, d_pts[-1][1]), (t_base + 0.15 * t_per + t_edge, vdd)])
            clk_pts.extend([
                (t_base + 0.50 * t_per, 0.0), (t_base + 0.50 * t_per + t_edge, vdd),
                (t_base + 0.85 * t_per, vdd), (t_base + 0.85 * t_per + t_edge, 0.0),
            ])
            _add_q_chk(t_base + 0.80 * t_per, 1)
            t_cursor += t_per
            # Cycle B: assert CDN=0 while CP=0 and D=1 -> Q must go 0 asynchronously!
            t_base = t_cursor
            t_clr_lo = t_base + 0.15 * t_per
            t_clr_hi = t_base + 0.65 * t_per
            cdn_pts.extend([
                (t_clr_lo, vdd), (t_clr_lo + t_edge, 0.0),
                (t_clr_hi, 0.0), (t_clr_hi + t_edge, vdd),
            ])
            _add_q_chk(t_base + 0.55 * t_per, 0)
            t_cursor += t_per
            # Cycle C: release CDN=1 and clock in D=1 -> Q returns to 1!
            t_base = t_cursor
            clk_pts.extend([
                (t_base + 0.35 * t_per, 0.0), (t_base + 0.35 * t_per + t_edge, vdd),
                (t_base + 0.80 * t_per, vdd), (t_base + 0.80 * t_per + t_edge, 0.0),
            ])
            _add_q_chk(t_base + 0.75 * t_per, 1)
            t_cursor += t_per

        # If async active-low SDN exists: clock in 0, then pulse SDN=0 with CP=0 & D=0 -> Q must preset to 1, then clock in 0
        if sdn_nm:
            t_base = t_cursor
            d_pts.extend([(t_base + 0.15 * t_per, d_pts[-1][1]), (t_base + 0.15 * t_per + t_edge, 0.0)])
            clk_pts.extend([
                (t_base + 0.50 * t_per, 0.0), (t_base + 0.50 * t_per + t_edge, vdd),
                (t_base + 0.85 * t_per, vdd), (t_base + 0.85 * t_per + t_edge, 0.0),
            ])
            _add_q_chk(t_base + 0.80 * t_per, 0)
            t_cursor += t_per
            t_base = t_cursor
            t_set_lo = t_base + 0.15 * t_per
            t_set_hi = t_base + 0.65 * t_per
            sdn_pts.extend([
                (t_set_lo, vdd), (t_set_lo + t_edge, 0.0),
                (t_set_hi, 0.0), (t_set_hi + t_edge, vdd),
            ])
            _add_q_chk(t_base + 0.55 * t_per, 1)
            t_cursor += t_per
            t_base = t_cursor
            clk_pts.extend([
                (t_base + 0.35 * t_per, 0.0), (t_base + 0.35 * t_per + t_edge, vdd),
                (t_base + 0.80 * t_per, vdd), (t_base + 0.80 * t_per + t_edge, 0.0),
            ])
            _add_q_chk(t_base + 0.75 * t_per, 0)
            t_cursor += t_per

        t_stop = t_cursor + 0.2 * t_per
        clk_pts.append((t_stop, 0.0))
        d_pts.append((t_stop, d_pts[-1][1]))
        pwl_lines.append(
            f"V_{clk_nm} (sig_{clk_nm.upper()} 0) vsource type=pwl wave=[ "
            + " ".join(f"{t:.6e} {v:.4f}" for t, v in clk_pts) + " ]"
        )
        pwl_lines.append(
            f"V_{d_nm} (sig_{d_nm.upper()} 0) vsource type=pwl wave=[ "
            + " ".join(f"{t:.6e} {v:.4f}" for t, v in d_pts) + " ]"
        )
        sigs = list(out_nodes) + [f"sig_{clk_nm.upper()}", f"sig_{d_nm.upper()}"]
        if cdn_nm:
            cdn_pts.append((t_stop, vdd))
            pwl_lines.append(
                f"V_{cdn_nm} (sig_{cdn_nm.upper()} 0) vsource type=pwl wave=[ "
                + " ".join(f"{t:.6e} {v:.4f}" for t, v in cdn_pts) + " ]"
            )
            sigs.append(f"sig_{cdn_nm.upper()}")
        if sdn_nm:
            sdn_pts.append((t_stop, vdd))
            pwl_lines.append(
                f"V_{sdn_nm} (sig_{sdn_nm.upper()} 0) vsource type=pwl wave=[ "
                + " ".join(f"{t:.6e} {v:.4f}" for t, v in sdn_pts) + " ]"
            )
            sigs.append(f"sig_{sdn_nm.upper()}")
    elif kind == "latch":
        e_nm = test_spec["enable"]
        d_nm = test_spec["data"]
        # Sequence of (E, D, expected_Q) phases: test transparent 0->1->0->1, hold 1 while D=0, transparent 0, hold 0 while D=1
        phases = [
            (1, 0, 0),
            (1, 1, 1),
            (0, 1, 1),
            (0, 0, 1),  # Hold 1 while D drops to 0!
            (1, 0, 0),  # Transparent drop to 0!
            (0, 0, 0),
            (0, 1, 0),  # Hold 0 while D rises to 1!
            (1, 1, 1),  # Transparent rise to 1!
        ]
        e_pts: List[Tuple[float, float]] = []
        d_pts_l: List[Tuple[float, float]] = []
        t_cur = 0.0
        for idx, (ev, dv, exp_q) in enumerate(phases):
            ve, vd = (vdd if ev else 0.0), (vdd if dv else 0.0)
            if idx == 0:
                e_pts.append((0.0, ve))
                d_pts_l.append((0.0, vd))
            else:
                e_pts.extend([(t_cur, e_pts[-1][1]), (t_cur + t_edge, ve)])
                d_pts_l.extend([(t_cur, d_pts_l[-1][1]), (t_cur + t_edge, vd)])
            e_pts.append((t_cur + t_step - 1e-13, ve))
            d_pts_l.append((t_cur + t_step - 1e-13, vd))
            check_points.append((t_cur + 0.85 * t_step, out_node, exp_q))
            if idx > 0 and phases[idx - 1][0] == 1 and ev == 1 and phases[idx - 1][1] != dv:
                delay_windows.append((f"sig_{d_nm.upper()}", out_node, t_cur, t_cur + t_step, dv == 1, exp_q == 1))
            t_cur += t_step
        t_stop = t_cur
        pwl_lines.append(
            f"V_{e_nm} (sig_{e_nm.upper()} 0) vsource type=pwl wave=[ "
            + " ".join(f"{t:.6e} {v:.4f}" for t, v in e_pts) + " ]"
        )
        pwl_lines.append(
            f"V_{d_nm} (sig_{d_nm.upper()} 0) vsource type=pwl wave=[ "
            + " ".join(f"{t:.6e} {v:.4f}" for t, v in d_pts_l) + " ]"
        )
        sigs = list(out_nodes) + [f"sig_{e_nm.upper()}", f"sig_{d_nm.upper()}"]
    else:
        return SimReport(passed=False, details=f"Unsupported test kind: {kind}")

    # Load capacitors on EVERY output pin!
    cload_lines = "\n".join(
        f"Cload_{idx} ({onode} 0) capacitor c={cload}f" for idx, onode in enumerate(out_nodes)
    )

    # Build Spectre wrapper netlist (note: include SPICE-syntax xRC/CDL netlist inside `simulator lang=spice`!)
    tb_scs = f"""simulator lang=spectre
global 0
include "{tech.spectre_tt}"

simulator lang=spice
.include "{sp_path}"
simulator lang=spectre

Vdd (vdd 0) vsource dc={vdd}
{chr(10).join(pwl_lines)}
Xdut ({inst_nodes}) {cell.name}
{cload_lines}

tran1 tran stop={t_stop:.6e} maxstep={t_edge/2:.6e}
"""
    tb_path = wd / "tb.scs"
    tb_path.write_text(tb_scs)
    proc = subprocess.run(
        ["spectre", "-format", "psfascii", "-raw", str(wd / "raw"), str(tb_path)],
        cwd=wd,
        capture_output=True,
        text=True,
        timeout=120,
    )
    (wd / "spectre.log").write_text(proc.stdout + "\n" + proc.stderr)
    tr_files = glob.glob(str(wd / "raw/tran1*"))
    if proc.returncode != 0 or not tr_files:
        return SimReport(passed=False, work_dir=str(wd), details=f"Spectre failed ({proc.returncode})")

    times, data = _parse_psfascii_tran(Path(tr_files[0]), sigs)
    if len(times) < 5:
        return SimReport(passed=False, work_dir=str(wd), details="Empty transient waveform")

    passed_vecs = 0
    mismatches: List[str] = []
    for idx, (t_chk, chk_node, exp_bit) in enumerate(check_points):
        v_meas = _sample_at(times, data[chk_node], t_chk)
        ok = (v_meas >= 0.8 * vdd) if exp_bit == 1 else (v_meas <= 0.2 * vdd)
        if ok:
            passed_vecs += 1
        else:
            mismatches.append(f"vec{idx}({chk_node})@t={t_chk*1e9:.2f}ns: got {v_meas:.3f}V expected bit={exp_bit}")

    # Measure tPLH / tPHL delays
    tplhs: List[float] = []
    tphls: List[float] = []
    for in_nd, out_nd, t0, t1, in_rise, out_rise in delay_windows:
        if in_nd not in data or out_nd not in data:
            continue
        ti = _crossing_time(times, data[in_nd], v_mid, in_rise, t0, t1)
        to = _crossing_time(times, data[out_nd], v_mid, out_rise, t0, t1)
        if ti is not None and to is not None and to >= ti:
            d_ps = (to - ti) * 1e12
            if out_rise:
                tplhs.append(d_ps)
            else:
                tphls.append(d_ps)

    tplh = round(sum(tplhs) / len(tplhs), 2) if tplhs else None
    tphl = round(sum(tphls) / len(tphls), 2) if tphls else None
    skew = round(tplh / tphl, 2) if (tplh and tphl and tphl > 0) else None

    return SimReport(
        passed=(passed_vecs == len(check_points)),
        vectors_passed=passed_vecs,
        vectors_total=len(check_points),
        tplh_ps=tplh,
        tphl_ps=tphl,
        skew=skew,
        work_dir=str(wd),
        details="; ".join(mismatches) if mismatches else "OK",
    )
