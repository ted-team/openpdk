# Parameterized Synopsys PrimeTime (pt_shell) Signoff STA Script for OpenPDK mock130 (mock130_bwp12t)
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

if {[file exists $spef_file]} {
    read_parasitics -format spef $spef_file
}

update_timing -full

report_global_timing > $out_dir/pt_${corner_tag}_global.rpt
report_timing -delay_type $check_mode -slack_lesser_than 1000.0 -max_paths 10 -significant_digits 4 -transition_time -capacitance -nets -input_pins > $out_dir/pt_${corner_tag}_${check_mode}.rpt
report_constraint -all_violators > $out_dir/pt_${corner_tag}_violators.rpt
report_analysis_coverage > $out_dir/pt_${corner_tag}_coverage.rpt

quit
