"""Unified CLI for OpenPDK Standard Cell Library Synthesis, K-Lib Characterization, and RTL-to-GDS QA."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Optional, Sequence

from .agent_loop import build_library
from .cell_spec import load_cell_specs
from .char import (
    audit_library_char,
    build_icc2_ndm,
    characterize_library,
    compile_liberty_db,
    default_corners_for_tech,
    emit_liberty,
    write_datasheet_md,
)
from .eda_kit import compile_tluplus
from .flow import emit_pdk_qa_scripts, run_serv_rtl2gds
from .lib_sources import generate_library_sources
from .tech import derive_cell_arch, load_openpdk


def _print_signoff_table(summary: dict) -> None:
    arch = summary["arch"]
    print(
        f"\n=== {summary['tech']} Standard Cell Library Signoff "
        f"({arch['num_tracks']}T, tap={arch['tap_mode']}, BWP={arch['bwp']}, "
        f"site={arch['cpp']}x{arch['cell_height']}um) ==="
    )
    passed_n = sum(1 for c in summary["cells"] if c["all_passed"])
    ad = summary.get("abutment_array_drc")
    ad_s = f"{'PASS' if ad['passed'] else 'FAIL'} ({ad['total_violations']}/{ad['rules_checked']})" if ad else "-"
    print(f"Cells passed: {passed_n}/{summary['total_cells']} | ABUT_ARRAY DRC: {ad_s} | Elapsed: {summary['elapsed_s']}s")
    for c in summary["cells"]:
        if not c["all_passed"]:
            print(
                f"  FAIL {c['cell_name']}: drc={c['drc']} lvs={c['lvs']} "
                f"pin_esc={c.get('pin_escape')} xrc={c['xrc']} sim={c['sim']}"
            )


def run_build_and_char(
    pdk_dir: Path,
    out_dir: Path,
    work_dir: Path,
    jobs: int = 16,
    char_jobs: int = 24,
    corners: Sequence[str] = ("tt", "ss", "ff"),
    skip_build: bool = False,
    skip_char: bool = False,
    skip_flow: bool = False,
    core_util: float = 0.55,
) -> bool:
    """Run full pipeline for one PDK: sources -> 54-cell build+6-gate signoff -> 3-corner K-lib -> SERV RTL-to-GDS."""
    tech = load_openpdk(pdk_dir)
    arch = derive_cell_arch(tech, num_tracks=12, tap_mode="tapless", bwp=True)
    lib_tag = f"{tech.name}_bwp{arch.num_tracks}t"
    sources_dir = out_dir / "sources"
    qa_dir = out_dir / "qa"
    out_dir.mkdir(parents=True, exist_ok=True)
    qa_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    cdl_p = sources_dir / f"{tech.name}_cells.cdl"
    plans_p = sources_dir / f"{tech.name}_plans.json"
    spec_p = sources_dir / f"{tech.name}_spec.json"

    ok = True
    if not skip_build:
        cdl_p, plans_p, spec_p = generate_library_sources(tech, arch, sources_dir)
        summary = build_library(
            pdk_path=pdk_dir,
            cdl_path=cdl_p,
            out_dir=out_dir,
            plans_path=plans_p,
            specs_path=spec_p,
            num_tracks=12,
            tap_mode="tapless",
            bwp=True,
            render_png=False,
            jobs=jobs,
            work_dir=work_dir,
        )
        _print_signoff_table(summary)
        build_ok = summary["all_cells_passed"] and (
            summary["abutment_array_drc"] is None or summary["abutment_array_drc"]["passed"]
        )
        ok = ok and build_ok
        if not build_ok:
            return False

    if not skip_char:
        specs = load_cell_specs(spec_p)
        all_corners = [c for c in default_corners_for_tech(tech) if c.model_key in corners]
        corner_results = []
        lib_paths = []
        db_paths = []
        compile_status: dict = {"lc_db": {}, "tluplus": None, "ndm": None}

        for corner in all_corners:
            print(f"\n>>> [{tech.name}] Characterizing {lib_tag} @ {corner.name} (VDD={corner.vdd}V, T={corner.temp_c}C, jobs={char_jobs}) ...")
            cres = characterize_library(
                pdk_path=pdk_dir,
                lib_out_dir=out_dir,
                specs_path=spec_p,
                corner=corner,
                work_root=work_dir / "char_work",
                jobs=char_jobs,
                verify_root=work_dir,
            )
            corner_results.append(cres)
            lib_p = emit_liberty(cres, specs, out_dir / "lib" / f"{cres.lib_name}.lib")
            lib_paths.append(lib_p)
            db_p = out_dir / "db" / f"{cres.lib_name}.db"
            ok_db, _ = compile_liberty_db(lib_p, db_p, work_dir=work_dir / "compile_work" / f"lc_{corner.name}")
            compile_status["lc_db"][corner.name] = {"passed": ok_db, "file": f"db/{db_p.name}"}
            print(f"    {lib_p.name} ({cres.elapsed_s}s) -> lc_shell {db_p.name}: {'PASS' if ok_db else 'FAIL'}")
            if ok_db:
                db_paths.append(db_p)

        qa_rep = audit_library_char(corner_results)
        ds_p = write_datasheet_md(corner_results, specs, qa_rep, out_dir / f"{lib_tag}_datasheet.md")

        itf_p = out_dir / f"{lib_tag}.itf"
        tlu_p = out_dir / "tluplus" / f"{lib_tag}_typ.tluplus"
        ok_tlu, _ = compile_tluplus(itf_p, tlu_p, work_dir=work_dir / "compile_work" / "grdgenxo")
        compile_status["tluplus"] = {"passed": ok_tlu, "file": f"tluplus/{tlu_p.name}"}
        print(f"    grdgenxo -> {tlu_p.name}: {'PASS' if ok_tlu else 'FAIL'}")

        tf_p = out_dir / f"{lib_tag}.tf"
        lef_p = out_dir / f"{lib_tag}.lef"
        ndm_p = out_dir / "ndm" / f"{lib_tag}.ndm"
        ok_ndm, _ = build_icc2_ndm(
            tf_p, [lef_p], db_paths, ndm_p,
            work_dir=work_dir / "compile_work" / "icc2_lm",
            ws_name=f"{lib_tag}_ws",
        )
        compile_status["ndm"] = {"passed": ok_ndm, "file": f"ndm/{ndm_p.name}"}
        print(f"    icc2_lm_shell -> {ndm_p.name}: {'PASS' if ok_ndm else 'FAIL'}")

        char_summary = {
            "tech": tech.name,
            "lib_tag": lib_tag,
            "qa": qa_rep,
            "compile": compile_status,
            "datasheet": ds_p.name,
            "libs": [f"lib/{p.name}" for p in lib_paths],
        }
        (qa_dir / "char_qa_report.json").write_text(json.dumps(char_summary, indent=2) + "\n")
        print(f"=== [{tech.name}] K-Lib QA: {'PASS' if qa_rep['passed'] else 'FAIL'} | Tables={qa_rep['tables_checked']} | INVD1={qa_rep['invd1_nom_delay_ps']} ps ===")

        char_ok = (
            qa_rep["passed"]
            and all(v["passed"] for v in compile_status["lc_db"].values())
            and compile_status["tluplus"]["passed"]
            and compile_status["ndm"]["passed"]
        )
        ok = ok and char_ok
        if not char_ok:
            return False

    # Always emit/refresh PDK-specific QA Tcl/SDC/runner scripts in stdcells/<pdk>/qa/
    emit_pdk_qa_scripts(tech, arch, qa_dir)

    if not skip_flow:
        flow_rep = run_serv_rtl2gds(
            pdk_dir=pdk_dir,
            lib_dir=out_dir,
            qa_dir=qa_dir,
            work_dir=work_dir / "flow_serv_riscv",
            core_util=core_util,
        )
        ok = ok and flow_rep["all_passed"]

    return ok


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m sdk.stdcell", description="OpenPDK Standard Cell & Digital Flow SDK")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_arch = sub.add_parser("arch-info", help="Print derived BWP12T cell architecture for a PDK")
    p_arch.add_argument("--pdk", required=True)

    p_all = sub.add_parser("all", help="Run full stdcell build + K-lib characterization + SERV RTL-to-GDS QA")
    p_all.add_argument("--pdk", required=True, help="Path to pdks/<pdk>")
    p_all.add_argument("--out", required=True, help="Output stdcells/<pdk> directory")
    p_all.add_argument("--work-dir", default=None, help="Scratch work directory (kept outside repo)")
    p_all.add_argument("--jobs", type=int, default=16, help="Parallel workers for Calibre/Spectre build")
    p_all.add_argument("--char-jobs", type=int, default=24, help="Parallel workers for Spectre K-lib")
    p_all.add_argument("--util", type=float, default=0.55, help="ICC2 core utilization")
    p_all.add_argument("--skip-build", action="store_true")
    p_all.add_argument("--skip-char", action="store_true")
    p_all.add_argument("--skip-flow", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "arch-info":
        tech = load_openpdk(args.pdk)
        arch = derive_cell_arch(tech, num_tracks=12, tap_mode="tapless", bwp=True)
        print(json.dumps({"tech": tech.name, "vdd": tech.vdd, "beta_ratio": tech.beta_ratio, "arch": arch.to_dict()}, indent=2))
        return 0

    if args.cmd == "all":
        pdk_p = Path(args.pdk).resolve()
        out_p = Path(args.out).resolve()
        if args.work_dir:
            ok = run_build_and_char(
                pdk_p, out_p, Path(args.work_dir).resolve(),
                jobs=args.jobs, char_jobs=args.char_jobs,
                skip_build=args.skip_build, skip_char=args.skip_char, skip_flow=args.skip_flow,
                core_util=args.util,
            )
        else:
            with tempfile.TemporaryDirectory(prefix=f"openpdk_{pdk_p.name}_") as td:
                ok = run_build_and_char(
                    pdk_p, out_p, Path(td),
                    jobs=args.jobs, char_jobs=args.char_jobs,
                    skip_build=args.skip_build, skip_char=args.skip_char, skip_flow=args.skip_flow,
                    core_util=args.util,
                )
        return 0 if ok else 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
