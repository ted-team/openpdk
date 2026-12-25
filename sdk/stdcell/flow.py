"""Generalized End-to-End RTL-to-GDS + Calibre Signoff Flow & Per-PDK QA Script Emitter.

Generates per-PDK Tcl/SDC/runner scripts into `stdcells/<pdk>/qa/`:
  - `dc_syn.tcl`          (Synopsys Design Compiler logic synthesis, flattened for clean LVS)
  - `icc2_pnr.tcl`        (Synopsys IC Compiler II PnR with PDK-derived tracks, voltages & PG grid)
  - `pt_sta.tcl`          (Synopsys PrimeTime multi-corner signoff STA)
  - `serv_riscv_core.sdc` (Node-scaled timing constraints for SERV RV32I+Zicsr core)
  - `run_qa.py`           (Standalone per-PDK QA flow runner)

And orchestrates all 7 digital verification stages on real EDA tools:
  1. VCS RTL Simulation (53-instruction RV32I self-checking program)
  2. Synopsys DC Synthesis
  3. VCS Post-Synthesis Gate-Level Simulation
  4. Synopsys ICC2 PnR (Floorplan -> Tapcells -> PG -> Place -> CTS -> Route -> Fill -> GDS/SPEF/SDF)
  5. Synopsys PrimeTime Signoff STA (SS Setup + FF Hold)
  6. VCS Post-PnR Gate-Level + SDF Timing Simulation
  7. KLayout Full-Chip GDS Merge + Verilog-to-CDL + Unmodified OpenPDK Calibre DRC & LVS + Layout PNG
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .char.char_engine import default_corners_for_tech
from .eda_kit import merge_chip_gds, verilog_to_cdl
from .tech import CellArch, TechProfile, derive_cell_arch, load_openpdk, node_flow_profile
from .verify import run_calibre_drc
from .viz import render_chip_png

DESIGNS_DIR = Path(__file__).resolve().parent / "designs" / "serv_riscv"


def default_serv_files() -> Tuple[List[Path], Path, List[Path], Path]:
    """Return (rtl_files, tb_file, tb_extra_files, hex_file) for the bundled SERV RV32I benchmark."""
    rtl_dir = DESIGNS_DIR / "rtl"
    tb_dir = DESIGNS_DIR / "tb"
    rtl_files = sorted(rtl_dir.glob("*.v"))
    tb_file = tb_dir / "tb_serv_riscv.v"
    tb_extra = [tb_dir / "serv_rf_ram.v"]
    hex_file = tb_dir / "rv32i_test.hex"
    return rtl_files, tb_file, tb_extra, hex_file


def emit_pdk_qa_scripts(
    tech: TechProfile,
    arch: CellArch,
    qa_dir: str | Path,
) -> Dict[str, Path]:
    """Emit PDK-specific DC/ICC2/PT Tcl scripts, SDC constraints, and `run_qa.py` into `qa_dir`."""
    qdir = Path(qa_dir)
    qdir.mkdir(parents=True, exist_ok=True)
    fp = node_flow_profile(tech, arch)
    lib_tag = f"{tech.name}_bwp{arch.num_tracks}t" if arch.bwp else f"{tech.name}_{arch.num_tracks}t"
    site_name = f"{lib_tag}_site"
    para_name = f"{lib_tag}_typ"

    dc_tcl = f"""# Parameterized Synopsys Design Compiler (dc_shell) Synthesis Script for OpenPDK {tech.name} ({lib_tag})
# Environment inputs:
#   TOP_MODULE, RTL_FILES (space-separated), SDC_FILE, OUT_DIR, DB_SS, DB_FF, DB_TT

set top_module $env(TOP_MODULE)
set rtl_files  [split $env(RTL_FILES) " "]
set sdc_file   $env(SDC_FILE)
set out_dir    $env(OUT_DIR)
set db_ss      $env(DB_SS)
set db_ff      $env(DB_FF)
set db_tt      $env(DB_TT)

file mkdir $out_dir
file mkdir $out_dir/reports
file mkdir $out_dir/work

define_design_lib WORK -path $out_dir/work

set_app_var target_library [list $db_ss]
set_app_var link_library   [list "*" $db_ss]
set_app_var synthetic_library [list dw_foundation.sldb]

# Clean Verilog naming rules compatible with ICC2, PT, VCS, and Calibre LVS
set_app_var verilogout_no_tri true
set_app_var verilogout_equation false
set_app_var verilogout_show_unconnected_pins false
set_app_var bus_naming_style {{%s[%d]}}
set_app_var bus_inference_style {{%s[%d]}}

# Keep physical-only cells out of logic synthesis; allow TIEH/TIEL & DLY1D1 if needed
set_dont_use [get_lib_cells */FILL*]
set_dont_use [get_lib_cells */TAPCELL]

# Analyze & Elaborate RTL
foreach f $rtl_files {{
    set f [string trim $f]
    if {{$f ne ""}} {{
        analyze -format verilog $f
    }}
}}
elaborate $top_module
current_design $top_module
link
uniquify

# Apply timing & design constraints
source $sdc_file

check_design > $out_dir/reports/check_design.rpt

# Prevent feedthroughs and constant-to-port `assign` statements (critical for clean PnR & LVS!)
set_fix_multiple_port_nets -all -buffer_constants

# Full optimization synthesis (flatten for clean single-module PnR/LVS)
compile_ultra

if {{[sizeof_collection [get_cells -quiet -hierarchical -filter "is_hierarchical == true"]] > 0}} {{
    ungroup -all -flatten
    set_fix_multiple_port_nets -all -buffer_constants
    compile_ultra -incremental
}}

# Enforce clean Verilog bus/instance naming
change_names -rules verilog -hierarchy

# Generate comprehensive synthesis reports
report_qor                                     > $out_dir/reports/qor.rpt
report_area -hierarchy                         > $out_dir/reports/area.rpt
report_reference                               > $out_dir/reports/reference.rpt
report_cell                                    > $out_dir/reports/cells.rpt
report_timing -delay_type max -max_paths 10 -transition_time -capacitance -nets > $out_dir/reports/timing_setup.rpt
report_timing -delay_type min -max_paths 10 -transition_time -capacitance -nets > $out_dir/reports/timing_hold.rpt
report_power -hierarchy                        > $out_dir/reports/power.rpt
report_constraint -all_violators               > $out_dir/reports/constraints.rpt

# Export mapped netlist, SDC, DDC, and pre-layout SDF
write -format verilog -hierarchy -output $out_dir/${{top_module}}.syn.v
write_sdc -nosplit                       $out_dir/${{top_module}}.syn.sdc
write -format ddc     -hierarchy -output $out_dir/${{top_module}}.syn.ddc
write_sdf                                $out_dir/${{top_module}}.syn.sdf

quit
"""

    icc2_tcl = f"""# Parameterized Synopsys IC Compiler II (icc2_shell) Automated PnR Script for OpenPDK {tech.name} ({lib_tag})
# Node geometry & operating voltages derived from pdks/{tech.name}/pdk.json
# Environment inputs:
#   TOP_MODULE, SYN_VERILOG, SDC_FILE, OUT_DIR
#   TF_FILE, STDCELL_NDM, TLUPLUS_FILE, LAYERMAP_FILE, GDS_MAP_FILE
#   CORE_UTIL (default 0.55), SITE_NAME (default {site_name})

set top_module    $env(TOP_MODULE)
set syn_verilog   $env(SYN_VERILOG)
set sdc_file      $env(SDC_FILE)
set out_dir       $env(OUT_DIR)
set tf_file       $env(TF_FILE)
set stdcell_ndm   $env(STDCELL_NDM)
set tluplus_file  $env(TLUPLUS_FILE)
set layermap_file $env(LAYERMAP_FILE)
set gds_map_file  $env(GDS_MAP_FILE)
set core_util     [expr {{[info exists env(CORE_UTIL)] ? $env(CORE_UTIL) : 0.55}}]
set site_name     [expr {{[info exists env(SITE_NAME)] ? $env(SITE_NAME) : "{site_name}"}}]

file mkdir $out_dir
file mkdir $out_dir/reports
set design_lib $out_dir/${{top_module}}_ndm
file delete -force $design_lib

set_host_options -max_cores 8

# 1. Create NDM design library & configure 4-metal routing directions/offsets (aligned to {lib_tag})
create_lib $design_lib -technology $tf_file -ref_libs [list $stdcell_ndm]

set_attribute [get_layers M1] routing_direction horizontal
set_attribute [get_layers M2] routing_direction vertical
set_attribute [get_layers M3] routing_direction horizontal
set_attribute [get_layers M4] routing_direction vertical
set_attribute [get_layers M1] track_offset {fp['m1_offset']:.4f}
set_attribute [get_layers M2] track_offset {fp['m2_offset']:.4f}
set_attribute [get_layers M3] track_offset {fp['m3_offset']:.4f}
set_attribute [get_layers M4] track_offset {fp['m4_offset']:.4f}

# 2. Read synthesized gate-level Verilog & link
read_verilog -top $top_module $syn_verilog
current_block $top_module
link_block

# 3. Parasitic tech (TLUPlus) & Dual-Corner MCMM (ss setup + ff hold)
read_parasitic_tech -tlup $tluplus_file -layermap $layermap_file -name {para_name}

remove_scenarios -all
remove_modes -all
remove_corners -all

create_mode func
create_corner ss
set_process_number 1.0 -corner ss
set_temperature 125.0  -corner ss
set_voltage {fp['v_ss']:.3f} -object_list [get_supply_nets VDD] -corner ss
set_voltage 0.000 -object_list [get_supply_nets VSS] -corner ss
set_parasitic_parameters -corners ss -early_spec {para_name} -late_spec {para_name}

create_corner ff
set_process_number 1.0 -corner ff
set_temperature -40.0  -corner ff
set_voltage {fp['v_ff']:.3f} -object_list [get_supply_nets VDD] -corner ff
set_voltage 0.000 -object_list [get_supply_nets VSS] -corner ff
set_parasitic_parameters -corners ff -early_spec {para_name} -late_spec {para_name}

create_scenario -mode func -corner ss -name func_ss
create_scenario -mode func -corner ff -name func_ff

current_scenario func_ss
source $sdc_file
set_scenario_status func_ss -active true -setup true  -hold false -max_transition true -max_capacitance true -leakage_power false -dynamic_power true

current_scenario func_ff
source $sdc_file
set_scenario_status func_ff -active true -setup false -hold true  -max_transition false -max_capacitance false -leakage_power false -dynamic_power false
# Add hold over-constraint margin during PnR opt so final signoff hold has positive slack under exact SDC
set_clock_uncertainty -hold {fp['icc2_hold_unc_ns']:.3f} [all_clocks]

current_scenario func_ss
set_app_options -name time.remove_clock_reconvergence_pessimism -value true

# 4. Floorplan & IO Pin Placement
initialize_floorplan \\
    -core_utilization $core_util \\
    -side_ratio {{1 1}} \\
    -core_offset {{{fp['core_offset']:.4f} {fp['core_offset']:.4f}}} \\
    -flip_first_row true \\
    -site_def $site_name

# Place IO pins cleanly on M2/M3 with comfortable spacing
set_block_pin_constraints -self -allowed_layers {{M2 M3}} -pin_spacing 2
place_pins -self

# 5. Physical Tapcell Insertion (guarantees physical well/substrate ties for zero-VIRTUAL-CONNECT LVS!)
create_tap_cells -lib_cell [get_lib_cells */TAPCELL] -distance {fp['tap_dist']:.4f} -pattern stagger

# 6. Power & Ground Network (PG Ring on M3/M4 + Vertical M4 Stripes + M1 Standard-Cell Follow-Pin)
create_net -power VDD
create_net -ground VSS
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]

create_pg_ring_pattern pg_ring_pat \\
    -horizontal_layer M3 -horizontal_width {fp['ring_w']:.4f} -horizontal_spacing {fp['ring_s']:.4f} \\
    -vertical_layer   M4 -vertical_width   {fp['ring_w']:.4f} -vertical_spacing   {fp['ring_s']:.4f}
set_pg_strategy strat_ring -core \\
    -pattern {{{{name: pg_ring_pat}} {{nets: {{VDD VSS}}}} {{offset: {{{fp['ring_off']:.4f} {fp['ring_off']:.4f}}}}}}} \\
    -extension {{{{stop: outermost_ring}}}}

create_pg_mesh_pattern pg_mesh_pat \\
    -layers {{{{{{vertical_layer: M4}} {{width: {fp['m4_stripe_w']:.4f}}} {{spacing: interleaving}} {{pitch: {fp['m4_stripe_pitch']:.4f}}}}}}}
set_pg_strategy strat_mesh -core \\
    -pattern {{{{name: pg_mesh_pat}} {{nets: {{VDD VSS}}}}}} \\
    -extension {{{{stop: outermost_ring}}}}

create_pg_std_cell_conn_pattern pg_rail_pat \\
    -layers {{M1}} -rail_width {fp['m1_rail_w']:.4f}
set_pg_strategy strat_rails -core \\
    -pattern {{{{name: pg_rail_pat}} {{nets: {{VDD VSS}}}}}} \\
    -extension {{{{stop: outermost_ring}}}}

compile_pg -strategies {{strat_ring strat_mesh strat_rails}}

# Create top-level VDD and VSS ports + M4 ring terminals for full-chip Calibre LVS!
if {{[sizeof_collection [get_ports -quiet VDD]] == 0}} {{
    create_port -direction inout VDD
    connect_net [get_nets VDD] [get_ports VDD]
}}
if {{[sizeof_collection [get_ports -quiet VSS]] == 0}} {{
    create_port -direction inout VSS
    connect_net [get_nets VSS] [get_ports VSS]
}}
set vdd_m4 [index_collection [get_shapes -of_objects [get_nets VDD] -filter "layer_name == M4"] 0]
set vss_m4 [index_collection [get_shapes -of_objects [get_nets VSS] -filter "layer_name == M4"] 0]
create_terminal -of_objects $vdd_m4
create_terminal -of_objects $vss_m4

check_pg_connectivity > $out_dir/reports/pg_connectivity.rpt
check_pg_drc          > $out_dir/reports/pg_drc.rpt

# 7. Configure CTS, Hold-Fix, Tie, and Routing Layers
set_ignored_layers -min_routing_layer M1 -max_routing_layer M4
set_app_options -name route.common.global_max_layer_mode -value hard
set_app_options -name route.common.net_max_layer_mode -value hard
set_app_options -name opt.tie_cell.max_fanout -value 16

set_lib_cell_purpose -exclude cts [get_lib_cells */*]
set_lib_cell_purpose -include cts [get_lib_cells {{*/CKBD2 */CKBD4 */INVD2 */INVD4 */BUFFD2 */BUFFD4}}]
set_lib_cell_purpose -include hold [get_lib_cells {{*/DLY1D1 */BUFFD1 */BUFFD2 */INVD1 */INVD2}}]

# 8. Placement & Setup Optimization + Tie Cell Insertion
set_app_options -name opt.port.eliminate_verilog_assign -value true
set_app_options -name place.coarse.continue_on_missing_scandef -value true
set_clock_routing_rules -default_rule -min_routing_layer M2 -max_routing_layer M4
place_opt
add_tie_cells -tie_high_lib_cells [get_lib_cells */TIEH] -tie_low_lib_cells [get_lib_cells */TIEL] -legalize
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]

# 9. Clock Tree Synthesis & Post-CTS Hold/Setup Optimization
set_app_options -name clock_opt.flow.enable_ccd -value false
set_app_options -name cts.common.user_instance_name_prefix -value CTS_
clock_opt
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]

# 10. Detail Routing & Post-Route Optimization
set_app_options -name route.detail.optimize_wire_via_effort_level -value medium
set_app_options -name route.detail.drc_convergence_effort_level -value high
set_app_options -name route_opt.flow.enable_ccd -value false
route_auto
route_opt

# 11. Chip Finishing: Filler Insertion + Final PG Connection + Legality/DRC/LVS Verification
create_stdcell_fillers -lib_cells [get_lib_cells {{*/FILL8 */FILL4 */FILL2 */FILL1}}]
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]
remove_stdcell_fillers_with_violation
route_detail -incremental true
create_stdcell_fillers -lib_cells [get_lib_cells {{*/FILL8 */FILL4 */FILL2 */FILL1}}]
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]

# Restore exact unmodified SDC hold uncertainty before final signoff timing reports
current_scenario func_ff
source $sdc_file
current_scenario func_ss

# 12. ICC2 Signoff Checks & Reports
check_legality -verbose                   > $out_dir/reports/legality.rpt
check_routes                              > $out_dir/reports/check_routes.rpt
check_lvs -max_errors 200                 > $out_dir/reports/check_lvs.rpt
report_utilization                        > $out_dir/reports/utilization.rpt
report_qor                                > $out_dir/reports/qor.rpt
report_clock_qor                          > $out_dir/reports/clock_qor.rpt
report_power                              > $out_dir/reports/power.rpt
report_design -all                        > $out_dir/reports/design.rpt
report_timing -scenarios func_ss -delay_type max -max_paths 10 -significant_digits 4 -nets -transition_time -capacitance > $out_dir/reports/timing_setup_ss.rpt
report_timing -scenarios func_ff -delay_type min -max_paths 10 -significant_digits 4 -nets -transition_time -capacitance > $out_dir/reports/timing_hold_ff.rpt

# 13. Export Signoff Collateral: GDS, Sim Verilog, LVS PG Verilog, DEF, SPEF, SDF
write_gds \\
    -design $top_module \\
    -keep_data_type \\
    -output_pin all \\
    -allow_design_mismatch \\
    $out_dir/${{top_module}}.routed.gds

write_verilog \\
    -exclude {{all_physical_cells leaf_module_declarations pg_objects}} \\
    $out_dir/${{top_module}}.pnr.sim.v

write_verilog \\
    -include {{pg_netlist}} \\
    $out_dir/${{top_module}}.pnr.lvs.v

write_def $out_dir/${{top_module}}.pnr.def
write_parasitics -output $out_dir/${{top_module}}.pnr
write_sdf -corner ss $out_dir/${{top_module}}.pnr.ss.sdf
write_sdf -corner ff $out_dir/${{top_module}}.pnr.ff.sdf

save_block
save_lib
quit
"""

    pt_tcl = f"""# Parameterized Synopsys PrimeTime (pt_shell) Signoff STA Script for OpenPDK {tech.name} ({lib_tag})
# Environment inputs:
#   TOP_MODULE, PNR_VERILOG, SDC_FILE, SPEF_FILE, DB_FILE, CORNER_TAG, CHECK_MODE (max|min), OUT_DIR

set top_module  $env(TOP_MODULE)
set pnr_verilog $env(PNR_VERILOG)
set sdc_file    $env(SDC_FILE)
set spef_file   $env(SPEF_FILE)
set db_file     $env(DB_FILE)
set corner_tag  $env(CORNER_TAG)
set check_mode  $env(CHECK_MODE)
set out_dir     $env(OUT_DIR)

file mkdir $out_dir

set_app_var target_library [list $db_file]
set_app_var link_library   [list "*" $db_file]
set_app_var timing_remove_clock_reconvergence_pessimism true

read_verilog $pnr_verilog
current_design $top_module
link_design

source $sdc_file
set_propagated_clock [all_clocks]

if {{[file exists $spef_file]}} {{
    read_parasitics -format spef $spef_file
}}

update_timing -full

report_global_timing > $out_dir/pt_${{corner_tag}}_global.rpt
report_timing -delay_type $check_mode -slack_lesser_than 1000.0 -max_paths 10 -significant_digits 4 -transition_time -capacitance -nets -input_pins > $out_dir/pt_${{corner_tag}}_${{check_mode}}.rpt
report_constraint -all_violators > $out_dir/pt_${{corner_tag}}_violators.rpt
report_analysis_coverage > $out_dir/pt_${{corner_tag}}_coverage.rpt

quit
"""

    freq_mhz = round(1000.0 / fp["clk_period_ns"], 1)
    sdc_txt = f"""# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on {lib_tag}
# Target frequency: {freq_mhz:g} MHz ({fp['clk_period_ns']:.3f} ns clock period)
create_clock -name clk -period {fp['clk_period_ns']:.3f} [get_ports clk]
set_clock_uncertainty -setup {fp['clk_unc_setup_ns']:.3f} [get_clocks clk]
set_clock_uncertainty -hold  {fp['clk_unc_hold_ns']:.3f} [get_clocks clk]
set_clock_transition {fp['clk_trans_ns']:.3f} [get_clocks clk]

set_input_delay  -clock clk -max {fp['in_delay_max_ns']:.3f} [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min {fp['in_delay_min_ns']:.3f} [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max {fp['out_delay_max_ns']:.3f} [all_outputs]
set_output_delay -clock clk -min {fp['out_delay_min_ns']:.3f} [all_outputs]

set_input_transition {fp['in_trans_ns']:.3f} [remove_from_collection [all_inputs] [get_ports clk]]
set_load {fp['out_load_pf']:.5f} [all_outputs]
set_max_transition {fp['max_trans_ns']:.3f} [current_design]
"""

    run_qa_py = f'''#!/usr/bin/env python3
"""Run end-to-end SERV RV32I RTL-to-GDS + Calibre DRC/LVS QA for OpenPDK {tech.name}."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

QA_DIR = Path(__file__).resolve().parent
LIB_DIR = QA_DIR.parent
REPO_ROOT = LIB_DIR.parent.parent
PDK_DIR = REPO_ROOT / "pdks" / "{tech.name}"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sdk.stdcell.flow import run_serv_rtl2gds  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Run SERV RV32I RTL-to-GDS + Calibre DRC/LVS QA for {tech.name}")
    ap.add_argument("--work-dir", default=None, help="Scratch work directory (default: temporary directory)")
    ap.add_argument("--util", type=float, default=0.55, help="ICC2 core utilization")
    args = ap.parse_args()

    if args.work_dir:
        rep = run_serv_rtl2gds(
            pdk_dir=PDK_DIR,
            lib_dir=LIB_DIR,
            qa_dir=QA_DIR,
            work_dir=Path(args.work_dir),
            core_util=args.util,
        )
    else:
        with tempfile.TemporaryDirectory(prefix="openpdk_{tech.name}_flow_") as td:
            rep = run_serv_rtl2gds(
                pdk_dir=PDK_DIR,
                lib_dir=LIB_DIR,
                qa_dir=QA_DIR,
                work_dir=Path(td),
                core_util=args.util,
            )
    return 0 if rep["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

    out_files = {
        "dc_syn.tcl": qdir / "dc_syn.tcl",
        "icc2_pnr.tcl": qdir / "icc2_pnr.tcl",
        "pt_sta.tcl": qdir / "pt_sta.tcl",
        "serv_riscv_core.sdc": qdir / "serv_riscv_core.sdc",
        "run_qa.py": qdir / "run_qa.py",
    }
    out_files["dc_syn.tcl"].write_text(dc_tcl)
    out_files["icc2_pnr.tcl"].write_text(icc2_tcl)
    out_files["pt_sta.tcl"].write_text(pt_tcl)
    out_files["serv_riscv_core.sdc"].write_text(sdc_txt)
    out_files["run_qa.py"].write_text(run_qa_py)
    out_files["run_qa.py"].chmod(0o755)
    return out_files


def _run_cmd(
    cmd: Sequence[str],
    cwd: Path,
    env: Dict[str, str],
    log_path: Path,
    timeout: int = 1200,
) -> Tuple[int, str]:
    cwd.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    out = proc.stdout + "\n" + proc.stderr
    log_path.write_text(out)
    return proc.returncode, out


def _parse_wns(rpt_path: Path) -> Optional[float]:
    if not rpt_path.is_file():
        return None
    txt = rpt_path.read_text(errors="replace")
    vals = [float(m.group(1)) for m in re.finditer(r"slack\s+\((?:MET|VIOLATED)\)\s+([+-]?\d+(?:\.\d+)?)", txt)]
    return min(vals) if vals else None


def _parse_area(rpt_path: Path) -> Optional[float]:
    if not rpt_path.is_file():
        return None
    m = re.search(r"Total cell area:\s+([0-9.]+)", rpt_path.read_text(errors="replace"))
    return float(m.group(1)) if m else None


def _parse_cell_count(rpt_path: Path) -> Optional[int]:
    if not rpt_path.is_file():
        return None
    m = re.search(r"Number of cells:\s+(\d+)", rpt_path.read_text(errors="replace"))
    return int(m.group(1)) if m else None


def _run_vcs_sim(
    verilog_files: Sequence[Path],
    work_dir: Path,
    pass_token: str,
    defines: Sequence[str] = (),
    extra_args: Sequence[str] = (),
    run_args: Sequence[str] = (),
) -> Tuple[bool, str]:
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    cmd = ["vcs", "-full64", "-sverilog", "+v2k", "-timescale=1ns/1ps", "-o", "simv"]
    for d in defines:
        cmd.append(f"+define+{d}")
    cmd.extend(extra_args)
    cmd.extend(str(Path(f).resolve()) for f in verilog_files)
    rc_c, log_c = _run_cmd(cmd, work_dir, env, work_dir / "vcs_compile.log", timeout=300)
    if rc_c != 0 or not (work_dir / "simv").is_file():
        return False, f"VCS compile failed ({rc_c}):\n{log_c[-1500:]}"
    rc_r, log_r = _run_cmd(["./simv", *run_args], work_dir, env, work_dir / "vcs_run.log", timeout=300)
    ok = (rc_r == 0) and (pass_token in log_r) and ("FAIL" not in log_r)
    return ok, log_r


def _run_fullchip_calibre_lvs(
    merged_gds: Path,
    chip_cdl: Path,
    top_module: str,
    pdk_dir: Path,
    work_dir: Path,
) -> dict:
    tech = load_openpdk(pdk_dir)
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(merged_gds, work_dir / "layout.gds")
    shutil.copyfile(chip_cdl, work_dir / "source.cdl")
    if tech.calibre_devices_cdl and Path(tech.calibre_devices_cdl).is_file():
        shutil.copyfile(tech.calibre_devices_cdl, work_dir / "devices.cdl")
    else:
        (work_dir / "devices.cdl").write_text("* empty\n")

    svrf = Path(tech.calibre_lvs).read_text()
    svrf = re.sub(r'LAYOUT\s+PRIMARY\s+"[^"]*"', f'LAYOUT PRIMARY "{top_module}"', svrf)
    svrf = re.sub(r'SOURCE\s+PRIMARY\s+"[^"]*"', f'SOURCE PRIMARY "{top_module}"', svrf)
    deck = work_dir / f"{tech.name}.lvs"
    deck.write_text(svrf)

    rc, log = _run_cmd(
        ["calibre", "-lvs", "-hier", "-spice", "extracted.sp", deck.name],
        work_dir,
        os.environ.copy(),
        work_dir / "lvs.log",
        timeout=600,
    )
    ok = "LVS completed. CORRECT." in log
    rep_txt = (work_dir / "lvs.report").read_text(errors="replace") if (work_dir / "lvs.report").is_file() else ""
    m_inst = re.search(r"TOTAL\s+Netlist\s+Instances.*?$", rep_txt, re.M)
    m_dev = re.search(r"Total\s+Inst:\s+\d+\s+\d+", rep_txt)
    return {
        "passed": ok,
        "status": "CORRECT" if ok else f"INCORRECT(rc={rc})",
        "summary": (m_dev.group(0) if m_dev else (m_inst.group(0) if m_inst else "")),
    }


def _find_corner_db(lib_dir: Path, tech: TechProfile, lib_tag: str, model_key: str) -> Path:
    corners = {c.model_key: c for c in default_corners_for_tech(tech)}
    if model_key in corners:
        cand = lib_dir / "db" / f"{lib_tag}_{corners[model_key].name}.db"
        if cand.is_file():
            return cand
        cand_kit = lib_dir / "kit" / "db" / f"{lib_tag}_{corners[model_key].name}.db"
        if cand_kit.is_file():
            return cand_kit
    for base in (lib_dir / "db", lib_dir / "kit" / "db"):
        hits = sorted(base.glob(f"{lib_tag}_{model_key}_*.db"))
        if hits:
            return hits[0]
    raise FileNotFoundError(f"Missing {model_key} .db library under {lib_dir}")


def run_serv_rtl2gds(
    pdk_dir: str | Path,
    lib_dir: str | Path,
    qa_dir: str | Path,
    work_dir: str | Path,
    core_util: float = 0.55,
    top_module: str = "serv_riscv_core",
    pass_token: str = "ALL RV32I SERV TESTS PASSED",
) -> dict:
    """Run all 7 digital RTL-to-GDS + Calibre signoff stages for `serv_riscv_core` on any OpenPDK."""
    t0 = time.time()
    pdk_p = Path(pdk_dir).resolve()
    lib_p = Path(lib_dir).resolve()
    qa_p = Path(qa_dir).resolve()
    work_p = Path(work_dir).resolve()
    work_p.mkdir(parents=True, exist_ok=True)
    qa_p.mkdir(parents=True, exist_ok=True)

    tech = load_openpdk(pdk_p)
    arch = derive_cell_arch(tech, num_tracks=12, tap_mode="tapless", bwp=True)
    fp = node_flow_profile(tech, arch)
    lib_tag = f"{tech.name}_bwp{arch.num_tracks}t"
    site_name = f"{lib_tag}_site"

    # Ensure PDK-specific Tcl/SDC/runner scripts exist in qa_dir
    if not (qa_p / "icc2_pnr.tcl").is_file() or not (qa_p / "serv_riscv_core.sdc").is_file():
        emit_pdk_qa_scripts(tech, arch, qa_p)

    sdc_file = qa_p / "serv_riscv_core.sdc"
    dc_tcl = qa_p / "dc_syn.tcl"
    icc2_tcl = qa_p / "icc2_pnr.tcl"
    pt_tcl = qa_p / "pt_sta.tcl"

    rtl_files, tb_file, tb_extra, hex_file = default_serv_files()

    db_ss = _find_corner_db(lib_p, tech, lib_tag, "ss")
    db_ff = _find_corner_db(lib_p, tech, lib_tag, "ff")
    db_tt = _find_corner_db(lib_p, tech, lib_tag, "tt")
    ndm = lib_p / "ndm" / f"{lib_tag}.ndm"
    if not ndm.exists():
        ndm = lib_p / "kit" / "ndm" / f"{lib_tag}.ndm"
    tlu = lib_p / "tluplus" / f"{lib_tag}_typ.tluplus"
    if not tlu.exists():
        tlu = lib_p / "kit" / "tluplus" / f"{lib_tag}_typ.tluplus"
    tf = lib_p / f"{lib_tag}.tf"
    lmap = lib_p / f"{lib_tag}.layermap"
    gds_map = lib_p / f"{lib_tag}_gds.map"
    std_gds = lib_p / f"{lib_tag}.gds"
    std_cdl = lib_p / f"{lib_tag}.cdl"
    std_v = lib_p / f"{lib_tag}.v"

    base_defines = [
        f"CLK_HALF_NS={fp['clk_half_ns']}",
        f"TB_IO_DELAY_NS={fp['tb_io_delay_ns']}",
        f'RV32I_HEX_FILE="{hex_file.resolve()}"',
    ]

    report: dict = {
        "tech": tech.name,
        "lib_tag": lib_tag,
        "top_module": top_module,
        "clock_period_ns": fp["clk_period_ns"],
        "target_freq_mhz": round(1000.0 / fp["clk_period_ns"], 2),
        "core_util": core_util,
        "stages": {},
    }

    # --- Stage 1: VCS RTL Functional Simulation ---
    print(f"\n[{tech.name}] [1/7] VCS RTL Simulation ({top_module}) ...")
    ok_rtl, rtl_log = _run_vcs_sim(
        list(rtl_files) + list(tb_extra) + [tb_file],
        work_p / "1_vcs_rtl",
        pass_token,
        defines=base_defines,
    )
    report["stages"]["vcs_rtl"] = {"passed": ok_rtl}
    print(f"      -> {'PASS' if ok_rtl else 'FAIL'}")
    if not ok_rtl:
        print(rtl_log[-1000:])
        raise RuntimeError(f"[{tech.name}] RTL simulation failed")

    # --- Stage 2: Synopsys DC Synthesis ---
    print(f"[{tech.name}] [2/7] Synopsys Design Compiler Synthesis ({top_module} @ {report['target_freq_mhz']} MHz) ...")
    dc_dir = work_p / "2_dc_syn"
    env_dc = os.environ.copy()
    env_dc.update({
        "TOP_MODULE": top_module,
        "RTL_FILES": " ".join(str(p.resolve()) for p in rtl_files),
        "SDC_FILE": str(sdc_file.resolve()),
        "DB_SS": str(db_ss.resolve()),
        "DB_FF": str(db_ff.resolve()),
        "DB_TT": str(db_tt.resolve()),
        "OUT_DIR": str(dc_dir),
    })
    rc_dc, dc_log = _run_cmd(["dc_shell", "-f", str(dc_tcl)], dc_dir, env_dc, dc_dir / "dc.log")
    syn_v = dc_dir / f"{top_module}.syn.v"
    syn_sdc = dc_dir / f"{top_module}.syn.sdc"
    dc_area = _parse_area(dc_dir / "reports" / "area.rpt")
    dc_cells = _parse_cell_count(dc_dir / "reports" / "area.rpt")
    dc_wns = _parse_wns(dc_dir / "reports" / "timing_setup.rpt")
    ok_dc = (rc_dc == 0) and syn_v.is_file() and (dc_wns is not None and dc_wns >= 0.0)
    report["stages"]["dc_syn"] = {
        "passed": ok_dc,
        "cell_count": dc_cells,
        "cell_area_um2": dc_area,
        "setup_wns_ss_ns": dc_wns,
    }
    print(f"      -> {'PASS' if ok_dc else 'FAIL'} (cells={dc_cells}, area={dc_area} um^2, WNS={dc_wns} ns)")
    if not syn_v.is_file():
        print(dc_log[-1200:])
        raise RuntimeError(f"[{tech.name}] DC synthesis failed to emit {syn_v}")

    # --- Stage 3: VCS Post-Synthesis Gate-Level Simulation ---
    print(f"[{tech.name}] [3/7] VCS Post-Synthesis Gate-Level Simulation ({top_module}) ...")
    ok_syn_sim, syn_sim_log = _run_vcs_sim(
        [std_v, syn_v] + list(tb_extra) + [tb_file],
        work_p / "3_vcs_postsyn",
        pass_token,
        defines=base_defines,
    )
    report["stages"]["vcs_postsyn"] = {"passed": ok_syn_sim}
    print(f"      -> {'PASS' if ok_syn_sim else 'FAIL'}")
    if not ok_syn_sim:
        print(syn_sim_log[-1000:])
        raise RuntimeError(f"[{tech.name}] Post-synthesis simulation failed")

    # --- Stage 4: Synopsys ICC2 PnR ---
    print(f"[{tech.name}] [4/7] Synopsys IC Compiler II Full PnR ({top_module}, util={core_util}) ...")
    icc_dir = work_p / "4_icc2_pnr"
    env_icc = os.environ.copy()
    env_icc.update({
        "TOP_MODULE": top_module,
        "SYN_VERILOG": str(syn_v),
        "SDC_FILE": str(syn_sdc if syn_sdc.is_file() else sdc_file.resolve()),
        "STDCELL_NDM": str(ndm.resolve()),
        "TF_FILE": str(tf.resolve()),
        "TLUPLUS_FILE": str(tlu.resolve()),
        "LAYERMAP_FILE": str(lmap.resolve()),
        "GDS_MAP_FILE": str(gds_map.resolve()),
        "OUT_DIR": str(icc_dir),
        "CORE_UTIL": str(core_util),
        "SITE_NAME": site_name,
    })
    rc_icc, icc_log = _run_cmd(["icc2_shell", "-f", str(icc2_tcl)], icc_dir, env_icc, icc_dir / "icc2.log", timeout=1200)
    routed_gds = icc_dir / f"{top_module}.routed.gds"
    pnr_sim_v = icc_dir / f"{top_module}.pnr.sim.v"
    pnr_lvs_v = icc_dir / f"{top_module}.pnr.lvs.v"
    pnr_sdf_ss = icc_dir / f"{top_module}.pnr.ss.sdf"
    spef_cands = sorted(icc_dir.glob(f"{top_module}.pnr*.spef*"))
    spef_p = spef_cands[0] if spef_cands else (icc_dir / f"{top_module}.pnr.spef")

    chk_routes = (icc_dir / "reports" / "check_routes.rpt").read_text(errors="replace") if (icc_dir / "reports" / "check_routes.rpt").is_file() else ""
    chk_lvs = (icc_dir / "reports" / "check_lvs.rpt").read_text(errors="replace") if (icc_dir / "reports" / "check_lvs.rpt").is_file() else ""
    m_drc = re.search(r"Total number of DRCs\s*=\s*(\d+)", chk_routes)
    m_open = re.search(r"Total number of open(?: net)?s\s*=\s*(\d+)", chk_routes)
    m_short = re.search(r"Total number of short violations is\s+(\d+)", chk_lvs)
    m_lvs_open = re.search(r"Total number of open nets is\s+(\d+)", chk_lvs)
    icc_drc = int(m_drc.group(1)) if m_drc else -1
    icc_open = int(m_open.group(1)) if m_open else -1
    icc_lvs_err = (int(m_short.group(1)) if m_short else 0) + (int(m_lvs_open.group(1)) if m_lvs_open else 0)
    icc_setup_wns = _parse_wns(icc_dir / "reports" / "timing_setup_ss.rpt")
    icc_hold_wns = _parse_wns(icc_dir / "reports" / "timing_hold_ff.rpt")
    ok_icc = (rc_icc == 0) and routed_gds.is_file() and pnr_sim_v.is_file() and (icc_drc == 0) and (icc_open == 0) and (icc_lvs_err == 0)
    report["stages"]["icc2_pnr"] = {
        "passed": ok_icc,
        "icc2_drc": icc_drc,
        "icc2_opens": icc_open,
        "icc2_lvs_errors": icc_lvs_err,
        "setup_wns_ss_ns": icc_setup_wns,
        "hold_wns_ff_ns": icc_hold_wns,
    }
    print(f"      -> {'PASS' if ok_icc else 'FAIL'} (ICC2 DRC={icc_drc}, Opens={icc_open}, Setup WNS={icc_setup_wns}ns, Hold WNS={icc_hold_wns}ns)")
    if not routed_gds.is_file():
        print(icc_log[-1800:])
        raise RuntimeError(f"[{tech.name}] ICC2 PnR failed to produce routed GDS")

    # --- Stage 5: Synopsys PrimeTime Signoff STA (SS Setup + FF Hold) ---
    print(f"[{tech.name}] [5/7] Synopsys PrimeTime Signoff STA ({top_module}: SS Setup + FF Hold) ...")
    pt_dir = work_p / "5_pt_sta"
    pt_res: dict = {}
    for ctag, db_p, mode in (("ss", db_ss, "max"), ("ff", db_ff, "min")):
        env_pt = os.environ.copy()
        env_pt.update({
            "TOP_MODULE": top_module,
            "PNR_VERILOG": str(pnr_sim_v),
            "SDC_FILE": str(syn_sdc if syn_sdc.is_file() else sdc_file.resolve()),
            "SPEF_FILE": str(spef_p),
            "DB_FILE": str(db_p.resolve()),
            "CORNER_TAG": ctag,
            "CHECK_MODE": mode,
            "OUT_DIR": str(pt_dir),
        })
        rc_pt, _ = _run_cmd(["pt_shell", "-f", str(pt_tcl)], pt_dir, env_pt, pt_dir / f"pt_{ctag}.log")
        wns = _parse_wns(pt_dir / f"pt_{ctag}_{mode}.rpt")
        pt_res[ctag] = {"rc": rc_pt, "wns_ns": wns, "passed": (rc_pt == 0 and wns is not None and wns >= 0.0)}
    ok_pt = pt_res["ss"]["passed"] and pt_res["ff"]["passed"]
    report["stages"]["pt_sta"] = {"passed": ok_pt, **pt_res}
    print(f"      -> {'PASS' if ok_pt else 'FAIL'} (PT SS Setup WNS={pt_res['ss']['wns_ns']}ns, PT FF Hold WNS={pt_res['ff']['wns_ns']}ns)")

    # --- Stage 6: VCS Post-PnR Gate-Level + SDF Timing Verification ---
    print(f"[{tech.name}] [6/7] VCS Post-PnR Gate-Level + SDF Timing Simulation ({top_module}) ...")
    sdf_def = [f'SDF_FILE="{pnr_sdf_ss}"'] if pnr_sdf_ss.is_file() else []
    ok_pnr_sim, pnr_sim_log = _run_vcs_sim(
        [std_v, pnr_sim_v] + list(tb_extra) + [tb_file],
        work_p / "6_vcs_postpnr_sdf",
        pass_token,
        defines=[*base_defines, *sdf_def],
        extra_args=(["+neg_tchk", "+sdfverbose"] if sdf_def else []),
    )
    report["stages"]["vcs_postpnr_sdf"] = {"passed": ok_pnr_sim, "sdf_annotated": bool(sdf_def)}
    print(f"      -> {'PASS' if ok_pnr_sim else 'FAIL'}")
    if not ok_pnr_sim:
        print(pnr_sim_log[-1000:])

    # --- Stage 7: Full-Chip GDS Merge + Independent Calibre DRC + Calibre LVS + Layout PNG ---
    print(f"[{tech.name}] [7/7] Full-Chip GDS Merge + Calibre DRC + Calibre LVS ({top_module}) ...")
    so_dir = work_p / "7_signoff"
    so_dir.mkdir(parents=True, exist_ok=True)
    merged_gds = merge_chip_gds(routed_gds, std_gds, top_module, tech, so_dir / f"{top_module}_merged.gds")
    chip_cdl = verilog_to_cdl(pnr_lvs_v, std_cdl, top_module, so_dir / f"{top_module}_lvs.cdl")

    drc_rep = run_calibre_drc(merged_gds, top_module, tech, so_dir / "calibre_drc")
    lvs_rep = _run_fullchip_calibre_lvs(merged_gds, chip_cdl, top_module, pdk_p, so_dir / "calibre_lvs")

    import klayout.db as _db
    _lay = _db.Layout()
    _lay.read(str(merged_gds))
    _bb = _lay.cell(top_module).bbox()
    die_w_um = round((_bb.right - _bb.left) * _lay.dbu, 3)
    die_h_um = round((_bb.top - _bb.bottom) * _lay.dbu, 3)

    chip_png = render_chip_png(
        merged_gds, top_module, tech, qa_p / f"{top_module}_layout.png",
        title=f"{tech.name} BWP12T :: {top_module} Full-Chip GDS ({die_w_um:.1f} x {die_h_um:.1f} um)",
    )
    report["stages"]["calibre_signoff"] = {
        "passed": bool(drc_rep.passed and lvs_rep["passed"]),
        "die_width_um": die_w_um,
        "die_height_um": die_h_um,
        "die_area_um2": round(die_w_um * die_h_um, 2),
        "layout_png": chip_png.name,
        "drc": {
            "passed": drc_rep.passed,
            "total_violations": drc_rep.total_violations,
            "rules_checked": drc_rep.rules_checked,
            "violating_rules": drc_rep.violating_rules,
        },
        "lvs": lvs_rep,
    }
    print(f"      -> Die={die_w_um}x{die_h_um} um | Calibre DRC: {'PASS' if drc_rep.passed else 'FAIL'} ({drc_rep.total_violations}/{drc_rep.rules_checked}) | Calibre LVS: {'PASS' if lvs_rep['passed'] else 'FAIL'} ({lvs_rep['status']})")

    report["all_passed"] = all(st["passed"] for st in report["stages"].values())
    report["elapsed_s"] = round(time.time() - t0, 2)
    (qa_p / "flow_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n=== [{tech.name}] RTL-to-GDS Flow ({top_module}): {'ALL PASS' if report['all_passed'] else 'INCOMPLETE'} ({report['elapsed_s']}s) ===\n")
    return report
