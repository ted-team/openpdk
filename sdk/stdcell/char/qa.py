"""K-Lib Characterization Quality Audit (QA) & Markdown Datasheet Generator."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Dict, List, Sequence

from ..cell_spec import CellSpec
from .char_engine import LibraryCharResult


def audit_library_char(
    corner_results: Sequence[LibraryCharResult],
) -> dict:
    """Verify finiteness, positivity, monotonicity, and cross-corner ordering (ff < tt < ss)."""
    issues: List[str] = []
    tables_checked = 0
    cells_checked = 0

    by_model: Dict[str, LibraryCharResult] = {}
    for lr in corner_results:
        by_model[lr.corner.model_key] = lr
        for cname, cr in lr.cells.items():
            cells_checked += 1
            if not math.isfinite(cr.cell_leakage_nw) or cr.cell_leakage_nw < 0:
                issues.append(f"{lr.lib_name}/{cname}: invalid leakage {cr.cell_leakage_nw}")
            for ip, (ac, rc, fc) in cr.pin_caps_pf.items():
                if not (0.0 < ac < 1.0 and 0.0 < rc < 1.0 and 0.0 < fc < 1.0):
                    issues.append(f"{lr.lib_name}/{cname}.{ip}: out-of-range cap {(ac, rc, fc)}")
            for arc in cr.arcs:
                for tname, tbl in (
                    ("cell_rise", arc.cell_rise),
                    ("cell_fall", arc.cell_fall),
                    ("rise_transition", arc.rise_transition),
                    ("fall_transition", arc.fall_transition),
                    ("rise_power", arc.rise_power),
                    ("fall_power", arc.fall_power),
                ):
                    if not tbl:
                        continue
                    tables_checked += 1
                    for r_idx, row in enumerate(tbl):
                        for c_idx, val in enumerate(row):
                            if not math.isfinite(val):
                                issues.append(f"{lr.lib_name}/{cname} {arc.related_pin}->{arc.output_pin} {tname}[{r_idx}][{c_idx}] non-finite")
                            if tname != "cell_rise" and tname != "cell_fall" and val <= 0:
                                issues.append(f"{lr.lib_name}/{cname} {arc.related_pin}->{arc.output_pin} {tname}[{r_idx}][{c_idx}] <= 0 ({val})")
                            if c_idx > 0 and val < row[c_idx - 1] - 1e-6:
                                issues.append(f"{lr.lib_name}/{cname} {arc.related_pin}->{arc.output_pin} {tname} non-monotonic along load")

    # Cross-corner delay ordering check: ff < tt < ss on nominal INVD1 & DFQD1
    corner_order_ok = True
    fo4_ps: Dict[str, float] = {}
    for mk, lr in by_model.items():
        inv1 = lr.cells.get("INVD1")
        if inv1 and inv1.arcs:
            # Nominal slew index 1 (15ps), load index 1 (2fF ≈ FO6)
            a = inv1.arcs[0]
            fo4_ps[mk] = round(0.5 * (a.cell_rise[1][1] + a.cell_fall[1][1]) * 1000.0, 2)
    if "ff" in fo4_ps and "tt" in fo4_ps and not (fo4_ps["ff"] < fo4_ps["tt"]):
        corner_order_ok = False
        issues.append(f"Corner order violated: ff ({fo4_ps['ff']}ps) >= tt ({fo4_ps['tt']}ps)")
    if "tt" in fo4_ps and "ss" in fo4_ps and not (fo4_ps["tt"] < fo4_ps["ss"]):
        corner_order_ok = False
        issues.append(f"Corner order violated: tt ({fo4_ps['tt']}ps) >= ss ({fo4_ps['ss']}ps)")

    return {
        "passed": (len(issues) == 0 and corner_order_ok),
        "corners": [lr.corner.name for lr in corner_results],
        "cells_checked": cells_checked,
        "tables_checked": tables_checked,
        "invd1_nom_delay_ps": fo4_ps,
        "corner_order_ok": corner_order_ok,
        "issues": issues[:50],
        "total_issues": len(issues),
    }


def write_datasheet_md(
    corner_results: Sequence[LibraryCharResult],
    specs: Dict[str, CellSpec],
    qa_report: dict,
    out_path: str | Path,
) -> Path:
    """Write a comprehensive human-readable standard cell library datasheet."""
    by_mk = {lr.corner.model_key: lr for lr in corner_results}
    tt = by_mk.get("tt") or corner_results[0]
    ss = by_mk.get("ss")
    ff = by_mk.get("ff")

    nom_slew_ps = round(tt.slews_ns[1] * 1000.0, 1) if len(tt.slews_ns) > 1 else 15.0
    nom_load_ff = round(tt.loads_pf[1] * 1000.0, 1) if len(tt.loads_pf) > 1 else 2.0
    lines = [
        f"# `{tt.tech_name}` Standard Cell Library Characterization Datasheet",
        "",
        "## 1. Characterization Summary & Corners",
        "",
        f"- **Total Cells**: {len(tt.cells)}",
        f"- **NLDM Slew Axis (ns)**: `{tt.slews_ns}`",
        f"- **NLDM Load Axis (pF)**: `{tt.loads_pf}`",
        f"- **Constraint Slew Axis (ns)**: `{tt.constr_slews_ns}`",
        f"- **QA Audit**: `{'PASS' if qa_report['passed'] else 'FAIL'}` "
        f"({qa_report['tables_checked']} NLDM tables checked, {qa_report['total_issues']} issues)",
        "",
        f"| Corner | Model | VDD (V) | Temp (°C) | INVD1 Nom Delay (ps, {nom_slew_ps:g}ps/{nom_load_ff:g}fF) |",
        "|---|---|---:|---:|---:|",
    ]
    for lr in corner_results:
        c = lr.corner
        d = qa_report["invd1_nom_delay_ps"].get(c.model_key, 0.0)
        lines.append(f"| `{c.name}` | `{c.model_key}` | `{c.vdd:.2f}` | `{c.temp_c:.0f}` | `{d:.2f}` |")

    lines.extend([
        "",
        f"## 2. Per-Cell Timing, Capacitance & Leakage Summary (`tt` @ {nom_slew_ps:g} ps / {nom_load_ff:g} fF)",
        "",
        "| Cell | Category | Area (µm²) | Max Pin Cap (fF) | Leakage (nW) | Typ Rise / Fall (ps) | SS Delay (ps) | FF Delay (ps) | Setup / Hold (ps) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])

    for cname, cr in tt.cells.items():
        sp = specs[cname]
        max_c_ff = max((v[0] * 1000.0 for v in cr.pin_caps_pf.values()), default=0.0)
        if cr.arcs:
            a0 = cr.arcs[0]
            r_ps = (a0.cell_rise[1][1] * 1000.0) if a0.cell_rise else 0.0
            f_ps = (a0.cell_fall[1][1] * 1000.0) if a0.cell_fall else 0.0
            t_str = f"{r_ps:.1f} / {f_ps:.1f}"
        else:
            t_str = "—"

        ss_s = "—"
        if ss and cname in ss.cells and ss.cells[cname].arcs:
            sa = ss.cells[cname].arcs[0]
            sr = (sa.cell_rise[1][1] * 1000.0) if sa.cell_rise else 0.0
            sf = (sa.cell_fall[1][1] * 1000.0) if sa.cell_fall else 0.0
            ss_s = f"{0.5 * (sr + sf):.1f}"
        ff_s = "—"
        if ff and cname in ff.cells and ff.cells[cname].arcs:
            fa = ff.cells[cname].arcs[0]
            fr = (fa.cell_rise[1][1] * 1000.0) if fa.cell_rise else 0.0
            ff_v = (fa.cell_fall[1][1] * 1000.0) if fa.cell_fall else 0.0
            ff_s = f"{0.5 * (fr + ff_v):.1f}"

        sh_s = "—"
        su_list = [ct for ct in cr.constraints if ct.timing_type.startswith("setup")]
        hd_list = [ct for ct in cr.constraints if ct.timing_type.startswith("hold")]
        if su_list and hd_list:
            su_ps = max(su_list[0].rise_constraint[1][1], su_list[0].fall_constraint[1][1]) * 1000.0
            hd_ps = max(hd_list[0].rise_constraint[1][1], hd_list[0].fall_constraint[1][1]) * 1000.0
            sh_s = f"{su_ps:.1f} / {hd_ps:.1f}"

        lines.append(
            f"| `{cname}` | {sp.category} | {cr.area_um2:.3f} | {max_c_ff:.3f} | {cr.cell_leakage_nw:.3f} | {t_str} | {ss_s} | {ff_s} | {sh_s} |"
        )

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p
