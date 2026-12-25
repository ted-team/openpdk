# Parameterized Synopsys Design Compiler (dc_shell) Synthesis Script for OpenPDK mock180 (mock180_bwp12t)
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
set_app_var bus_naming_style {%s[%d]}
set_app_var bus_inference_style {%s[%d]}

# Keep physical-only cells out of logic synthesis; allow TIEH/TIEL & DLY1D1 if needed
set_dont_use [get_lib_cells */FILL*]
set_dont_use [get_lib_cells */TAPCELL]

# Analyze & Elaborate RTL
foreach f $rtl_files {
    set f [string trim $f]
    if {$f ne ""} {
        analyze -format verilog $f
    }
}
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

if {[sizeof_collection [get_cells -quiet -hierarchical -filter "is_hierarchical == true"]] > 0} {
    ungroup -all -flatten
    set_fix_multiple_port_nets -all -buffer_constants
    compile_ultra -incremental
}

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
write -format verilog -hierarchy -output $out_dir/${top_module}.syn.v
write_sdc -nosplit                       $out_dir/${top_module}.syn.sdc
write -format ddc     -hierarchy -output $out_dir/${top_module}.syn.ddc
write_sdf                                $out_dir/${top_module}.syn.sdf

quit
