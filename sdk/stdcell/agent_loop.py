"""AI + Tools Closed-Loop Standard Cell Synthesis, Signoff Verification, and Repair Engine.

Orchestrates:
  Plan (AI/Symbolic) -> Fold & Z3 SMT Place -> Half-CPP Route -> Emit GDS/LEF/PNG
  -> Calibre DRC (cell + 4-row abutment array) -> Calibre LVS (physical bulk via TAPCELL)
  -> Calibre xRC -> Post-Layout Spectre Functional & Timing Verification -> Diagnostic Repair
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .cell_spec import CellSpec, infer_cell_spec, load_cell_specs
from .eda_kit import emit_gds_layer_map, emit_icc2_techfile, emit_starrc_itf_and_map, emit_verilog_lib
from .gds_gen import (
    emit_abutment_array_gds,
    emit_cell_gds,
    emit_library_gds,
    emit_lvs_wrapper_gds,
)
from .lef_gen import emit_library_lef, emit_tech_lef
from .netlist import CellNetlist, CellPlan, load_plans, parse_cdl, prepare_folded_netlist
from .pin_escape import PinEscapeReport, verify_pin_escape
from .placer import PlacementResult, place_cell
from .router import RouteResult, route_cell
from .tech import CellArch, TechProfile, derive_cell_arch, load_openpdk
from .verify import (
    DRCReport,
    LVSReport,
    SimReport,
    XRCReport,
    run_calibre_drc,
    run_calibre_lvs,
    run_calibre_xrc,
    run_spectre_verify,
)
from .viz import render_cell_png


@dataclass
class CellSynthesisReport:
    cell_name: str
    cell_kind: str
    sites: int
    width_um: float
    height_um: float
    area_um2: float
    num_fingers: int
    aligned_gates: int
    diffusion_breaks: int
    used_m2: bool
    v1_count: int
    m2_nodes: int
    repair_steps: List[str] = field(default_factory=list)
    placement_plan: str = ""
    drc: Optional[dict] = None
    lvs: Optional[dict] = None
    xrc: Optional[dict] = None
    sim: Optional[dict] = None
    pin_escape: Optional[dict] = None
    gds_path: str = ""
    png_path: str = ""
    elapsed_s: float = 0.0
    all_passed: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def synthesize_cell_layout(
    cell: CellNetlist,
    tech: TechProfile,
    arch: CellArch,
    out_dir: Path,
    plan: Optional[CellPlan] = None,
    scale_to_node: bool = False,
    strict_m1_only: bool = False,
) -> Tuple[CellNetlist, PlacementResult, RouteResult, Path, Path, List[str], float]:
    """Run deterministic placement + routing + GDS emission (single-threaded Z3-safe)."""
    t0 = time.time()
    base_plan = CellPlan.from_dict(plan.to_dict()) if plan else CellPlan(cell_name=cell.name)
    repairs: List[str] = []

    scaled_cell, fingers = prepare_folded_netlist(cell, arch, base_plan, scale_to_node=scale_to_node)
    pl = place_cell(scaled_cell, fingers, base_plan)
    rr = route_cell(scaled_cell, pl, tech, arch, base_plan)

    if not rr.success:
        if strict_m1_only:
            for extra in (1, 2):
                cand_plan = CellPlan.from_dict(
                    {**base_plan.to_dict(), "extra_slots": base_plan.extra_slots + extra, "allow_m2": False}
                )
                pl_try = place_cell(scaled_cell, fingers, cand_plan)
                rr_try = route_cell(scaled_cell, pl_try, tech, arch, cand_plan)
                repairs.append(
                    f"M1 congestion on {rr.failed_nets} -> retry extra_slots=+{extra} (M1-only): "
                    f"{'OK' if rr_try.success else 'FAIL'}"
                )
                if rr_try.success:
                    pl, rr = pl_try, rr_try
                    break
        if not rr.success:
            cand_plan = CellPlan.from_dict({**base_plan.to_dict(), "allow_m2": True})
            rr_try = route_cell(scaled_cell, pl, tech, arch, cand_plan)
            repairs.append(
                f"M1 congestion on {rr.failed_nets} -> enable minimal M2 fallback: "
                f"{'OK' if rr_try.success else 'FAIL'} (vias={rr_try.diagnostics.get('vias', 0)})"
            )
            if rr_try.success:
                rr = rr_try
        if not rr.success:
            for extra in (1, 2, 3):
                cand_plan = CellPlan.from_dict(
                    {**base_plan.to_dict(), "extra_slots": base_plan.extra_slots + extra, "allow_m2": True}
                )
                pl_try = place_cell(scaled_cell, fingers, cand_plan)
                rr_try = route_cell(scaled_cell, pl_try, tech, arch, cand_plan)
                repairs.append(
                    f"M2 congestion -> extra_slots=+{extra} with M2: {'OK' if rr_try.success else 'FAIL'}"
                )
                if rr_try.success:
                    pl, rr = pl_try, rr_try
                    break

    if not rr.success:
        raise RuntimeError(f"Routing failed for {cell.name} even after repair loop: {rr.failed_nets}")

    gds_dir = out_dir / "gds"
    ver_dir = out_dir / "verify" / cell.name
    cell_gds = emit_cell_gds(scaled_cell, pl, rr, tech, arch, gds_dir / f"{cell.name}.gds")
    lvs_gds = emit_lvs_wrapper_gds(scaled_cell, pl, rr, tech, arch, ver_dir / f"{cell.name}_lvs_wrap.gds")
    return scaled_cell, pl, rr, cell_gds, lvs_gds, repairs, time.time() - t0


def verify_synthesized_cell(
    scaled_cell: CellNetlist,
    pl: PlacementResult,
    rr: RouteResult,
    cell_gds: Path,
    lvs_gds: Path,
    repairs: List[str],
    synth_s: float,
    tech: TechProfile,
    arch: CellArch,
    out_dir: Path,
    test_spec: Optional[dict] = None,
    run_drc: bool = True,
    run_lvs: bool = True,
    run_xrc: bool = True,
    run_sim: bool = True,
    run_pin_escape: bool = True,
) -> CellSynthesisReport:
    """Run authoritative Calibre DRC/LVS/xRC + Spectre + External Pin-Escape signoff (thread-safe per cell)."""
    t0 = time.time()
    kind = str(pl.stats.get("kind", "logic"))
    ver_dir = out_dir / "verify" / scaled_cell.name

    drc_rep: Optional[DRCReport] = None
    lvs_rep: Optional[LVSReport] = None
    xrc_rep: Optional[XRCReport] = None
    sim_rep: Optional[SimReport] = None
    pin_esc_rep: Optional[PinEscapeReport] = None

    if run_drc and tech.calibre_drc:
        drc_rep = run_calibre_drc(cell_gds, scaled_cell.name, tech, ver_dir / "drc")

    is_logic = (kind == "logic" and len(scaled_cell.transistors) > 0)
    if run_lvs and is_logic and tech.calibre_lvs:
        lvs_rep = run_calibre_lvs(lvs_gds, scaled_cell, tech, ver_dir / "lvs")

    if run_pin_escape and is_logic:
        pin_esc_rep = verify_pin_escape(
            scaled_cell,
            pl,
            rr,
            tech,
            arch,
            ver_dir / "pin_escape",
            run_eda=(run_drc or run_lvs),
        )

    if run_xrc and is_logic and tech.calibre_pex:
        xrc_rep = run_calibre_xrc(lvs_gds, scaled_cell, tech, ver_dir / "xrc")

    if run_sim and is_logic and test_spec and tech.spectre_tt:
        if xrc_rep and xrc_rep.passed and xrc_rep.pex_sp_path:
            sim_netlist = Path(xrc_rep.pex_sp_path)
        else:
            cdl_p = ver_dir / f"{scaled_cell.name}.cdl"
            cdl_p.parent.mkdir(parents=True, exist_ok=True)
            cdl_p.write_text(scaled_cell.to_cdl(tech))
            sim_netlist = cdl_p
        sim_rep = run_spectre_verify(sim_netlist, scaled_cell, test_spec, tech, ver_dir / "sim")

    sites = max(arch.tapcell_sites, pl.num_slots + 1) if kind == "tapcell" else (pl.num_slots + 1)
    w_um = round(sites * arch.cpp, 6)
    h_um = round(arch.cell_height, 6)

    checks = []
    if drc_rep is not None:
        checks.append(drc_rep.passed)
    if lvs_rep is not None:
        checks.append(lvs_rep.passed)
    if pin_esc_rep is not None:
        checks.append(pin_esc_rep.passed)
    if xrc_rep is not None:
        checks.append(xrc_rep.passed)
    if sim_rep is not None:
        checks.append(sim_rep.passed)

    num_fingers = int(pl.stats.get("num_pmos", 0)) + int(pl.stats.get("num_nmos", 0))
    return CellSynthesisReport(
        cell_name=scaled_cell.name,
        cell_kind=kind,
        sites=sites,
        width_um=w_um,
        height_um=h_um,
        area_um2=round(w_um * h_um, 6),
        num_fingers=num_fingers,
        aligned_gates=int(pl.stats.get("aligned_gates", 0)),
        diffusion_breaks=int(pl.stats.get("diffusion_breaks", 0)),
        used_m2=(int(rr.diagnostics.get("m2_nodes", 0)) > 0),
        v1_count=int(rr.diagnostics.get("vias", 0)),
        m2_nodes=int(rr.diagnostics.get("m2_nodes", 0)),
        repair_steps=repairs,
        placement_plan=pl.summary_str(),
        drc=drc_rep.to_dict() if drc_rep else None,
        lvs=lvs_rep.to_dict() if lvs_rep else None,
        xrc=xrc_rep.to_dict() if xrc_rep else None,
        sim=sim_rep.to_dict() if sim_rep else None,
        pin_escape=pin_esc_rep.to_dict() if pin_esc_rep else None,
        gds_path=str(cell_gds),
        png_path="",
        elapsed_s=round(synth_s + (time.time() - t0), 2),
        all_passed=all(checks) if checks else True,
    )


def synthesize_and_verify_cell(
    cell: CellNetlist,
    tech: TechProfile,
    arch: CellArch,
    out_dir: Path,
    plan: Optional[CellPlan] = None,
    test_spec: Optional[dict] = None,
    scale_to_node: bool = False,
    run_drc: bool = True,
    run_lvs: bool = True,
    run_xrc: bool = True,
    run_sim: bool = True,
    run_pin_escape: bool = True,
    render_png: bool = True,
    strict_m1_only: bool = False,
) -> Tuple[CellNetlist, PlacementResult, RouteResult, CellSynthesisReport]:
    """Run closed-loop synthesis -> repair -> signoff verification for a single cell."""
    sc_cell, pl, rr, cell_gds, lvs_gds, repairs, synth_s = synthesize_cell_layout(
        cell, tech, arch, out_dir, plan=plan, scale_to_node=scale_to_node, strict_m1_only=strict_m1_only
    )
    rep = verify_synthesized_cell(
        sc_cell, pl, rr, cell_gds, lvs_gds, repairs, synth_s,
        tech, arch, out_dir, test_spec=test_spec,
        run_drc=run_drc, run_lvs=run_lvs, run_xrc=run_xrc, run_sim=run_sim, run_pin_escape=run_pin_escape,
    )
    if render_png:
        png_p = render_cell_png(
            cell_gds, sc_cell.name, tech, out_dir / "png" / f"{sc_cell.name}.png",
            arch=arch, title=f"{tech.name} BWP{arch.num_tracks}T :: {sc_cell.name} ({rep.sites} sites)",
        )
        rep.png_path = str(png_p)
    return sc_cell, pl, rr, rep


def _sanitize_report(obj: object, base_dir: Path) -> object:
    """Strip host-specific absolute paths from JSON reports before saving into the repo."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("work_dir", "pex_sp_path", "gds_path", "png_path", "escape_gds_path"):
                if isinstance(v, str) and v:
                    try:
                        out[k] = Path(v).resolve().relative_to(base_dir.resolve()).as_posix()
                    except Exception:
                        out[k] = Path(v).name
                else:
                    out[k] = ""
            else:
                out[k] = _sanitize_report(v, base_dir)
        return out
    if isinstance(obj, list):
        return [_sanitize_report(x, base_dir) for x in obj]
    return obj


def build_library(
    pdk_path: str | Path,
    cdl_path: str | Path,
    out_dir: str | Path,
    plans_path: Optional[str | Path] = None,
    vectors_path: Optional[str | Path] = None,
    specs_path: Optional[str | Path] = None,
    cell_filter: Optional[Sequence[str]] = None,
    num_tracks: int = 12,
    tap_mode: str = "tapless",
    bwp: bool = True,
    scale_to_node: bool = False,
    run_drc: bool = True,
    run_lvs: bool = True,
    run_xrc: bool = True,
    run_sim: bool = True,
    run_pin_escape: bool = True,
    render_png: bool = False,
    strict_m1_only: bool = False,
    jobs: int = 4,
    work_dir: Optional[str | Path] = None,
) -> dict:
    """Build and fully verify an entire standard cell library for `pdk_path`."""
    t_start = time.time()
    tech = load_openpdk(pdk_path)
    arch = derive_cell_arch(tech, num_tracks=num_tracks, tap_mode=tap_mode, bwp=bwp)
    cells = parse_cdl(cdl_path)
    plans = load_plans(plans_path) if plans_path else {}
    specs: Dict[str, CellSpec] = load_cell_specs(specs_path) if specs_path else {}
    vectors = json.loads(Path(vectors_path).read_text()) if (vectors_path and Path(vectors_path).is_file()) else {}
    for cname, sp in specs.items():
        if sp.test_spec and cname not in vectors:
            vectors[cname] = sp.test_spec

    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    qa_dir = out / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    wd = Path(work_dir).resolve() if work_dir is not None else out
    wd.mkdir(parents=True, exist_ok=True)

    selected = list(cells.keys())
    if cell_filter:
        fset = set(cell_filter)
        selected = [c for c in selected if c in fset]

    # Phase 1 (main thread, Z3-safe): place, route, emit per-cell GDS into scratch work_dir
    synth_items = [
        synthesize_cell_layout(
            cells[cname], tech, arch, wd,
            plan=plans.get(cname), scale_to_node=scale_to_node, strict_m1_only=strict_m1_only,
        )
        for cname in selected
    ]

    # Phase 2 (parallel subprocesses): run Calibre DRC/LVS/xRC + Spectre across `jobs` workers
    def _verify_item(item):
        sc_cell, pl, rr, cell_gds, lvs_gds, repairs, synth_s = item
        return verify_synthesized_cell(
            sc_cell, pl, rr, cell_gds, lvs_gds, repairs, synth_s,
            tech, arch, wd, test_spec=vectors.get(sc_cell.name),
            run_drc=run_drc, run_lvs=run_lvs, run_xrc=run_xrc, run_sim=run_sim, run_pin_escape=run_pin_escape,
        )

    if jobs > 1 and len(synth_items) > 1:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            reports = list(pool.map(_verify_item, synth_items))
    else:
        reports = [_verify_item(item) for item in synth_items]

    # Phase 3 (main thread): optional per-cell PNG rendering into scratch work_dir
    records: List[Tuple[CellNetlist, PlacementResult, RouteResult]] = []
    for (sc_cell, pl, rr, cell_gds, _, _, _), rep in zip(synth_items, reports):
        if render_png:
            png_p = render_cell_png(
                cell_gds, sc_cell.name, tech, wd / "png" / f"{sc_cell.name}.png",
                arch=arch, title=f"{tech.name} BWP{arch.num_tracks}T :: {sc_cell.name} ({rep.sites} sites)",
            )
            rep.png_path = str(png_p)
        records.append((sc_cell, pl, rr))

    # Emit unified library GDS, Tech LEF, exact Macro LEF, CDL, Verilog, ICC2 TF/ITF/GDS-map into `out`
    lib_tag = f"{tech.name}_bwp{num_tracks}t" if bwp else f"{tech.name}_{num_tracks}t"
    site_name = f"{lib_tag}_site"
    resolved_specs = {
        sc.name: specs.get(sc.name) or infer_cell_spec(sc, kind=str(pl.stats.get("kind", "logic")), test_spec=vectors.get(sc.name))
        for sc, pl, _ in records
    }
    lib_gds = emit_library_gds(records, tech, arch, out / f"{lib_tag}.gds")
    tech_lef = emit_tech_lef(tech, arch, out / f"{lib_tag}_tech.lef", site_name=site_name)
    lib_lef = emit_library_lef(
        records, tech, arch, out / f"{lib_tag}.lef", site_name=site_name, cell_specs=resolved_specs
    )
    lib_cdl = out / f"{lib_tag}.cdl"
    lib_cdl.write_text("\n".join(sc.to_cdl(tech) for sc, _, _ in records))
    lib_v = emit_verilog_lib([resolved_specs[sc.name] for sc, _, _ in records], out / f"{lib_tag}.v")
    lib_tf = emit_icc2_techfile(tech, arch, out / f"{lib_tag}.tf", site_name=site_name)
    lib_itf, lib_lmap = emit_starrc_itf_and_map(tech, arch, out, lib_tag)
    gds_map = emit_gds_layer_map(tech, out / f"{lib_tag}_gds.map")

    abut_gds = emit_abutment_array_gds(records, tech, arch, wd / f"{lib_tag}_abut_array.gds", top_name="ABUT_ARRAY")
    abut_drc: Optional[DRCReport] = None
    if run_drc and tech.calibre_drc:
        abut_drc = run_calibre_drc(abut_gds, "ABUT_ARRAY", tech, wd / "verify" / "ABUT_ARRAY_drc")

    summary = {
        "tech": tech.name,
        "lib_tag": lib_tag,
        "arch": arch.to_dict(),
        "total_cells": len(reports),
        "all_cells_passed": all(r.all_passed for r in reports),
        "abutment_array_drc": _sanitize_report(abut_drc.to_dict(), out) if abut_drc else None,
        "outputs": {
            "library_gds": lib_gds.name,
            "tech_lef": tech_lef.name,
            "library_lef": lib_lef.name,
            "library_cdl": lib_cdl.name,
            "library_verilog": lib_v.name,
            "icc2_tf": lib_tf.name,
            "starrc_itf": lib_itf.name,
            "starrc_layermap": lib_lmap.name,
            "gds_layer_map": gds_map.name,
        },
        "elapsed_s": round(time.time() - t_start, 2),
        "cells": [_sanitize_report(r.to_dict(), out) for r in reports],
    }
    (qa_dir / "signoff_report.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary
