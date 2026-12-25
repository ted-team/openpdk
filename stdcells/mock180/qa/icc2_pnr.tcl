# Parameterized Synopsys IC Compiler II (icc2_shell) Automated PnR Script for OpenPDK mock180 (mock180_bwp12t)
# Node geometry & operating voltages derived from pdks/mock180/pdk.json
# Environment inputs:
#   TOP_MODULE, SYN_VERILOG, SDC_FILE, OUT_DIR
#   TF_FILE, STDCELL_NDM, TLUPLUS_FILE, LAYERMAP_FILE, GDS_MAP_FILE
#   CORE_UTIL (default 0.55), SITE_NAME (default mock180_bwp12t_site)

set top_module    $env(TOP_MODULE)
set syn_verilog   $env(SYN_VERILOG)
set sdc_file      $env(SDC_FILE)
set out_dir       $env(OUT_DIR)
set tf_file       $env(TF_FILE)
set stdcell_ndm   $env(STDCELL_NDM)
set tluplus_file  $env(TLUPLUS_FILE)
set layermap_file $env(LAYERMAP_FILE)
set gds_map_file  $env(GDS_MAP_FILE)
set core_util     [expr {[info exists env(CORE_UTIL)] ? $env(CORE_UTIL) : 0.55}]
set site_name     [expr {[info exists env(SITE_NAME)] ? $env(SITE_NAME) : "mock180_bwp12t_site"}]

file mkdir $out_dir
file mkdir $out_dir/reports
set design_lib $out_dir/${top_module}_ndm
file delete -force $design_lib

set_host_options -max_cores 8

# 1. Create NDM design library & configure 4-metal routing directions/offsets (aligned to mock180_bwp12t)
create_lib $design_lib -technology $tf_file -ref_libs [list $stdcell_ndm]

set_attribute [get_layers M1] routing_direction horizontal
set_attribute [get_layers M2] routing_direction vertical
set_attribute [get_layers M3] routing_direction horizontal
set_attribute [get_layers M4] routing_direction vertical
set_attribute [get_layers M1] track_offset 0.3200
set_attribute [get_layers M2] track_offset 0.3700
set_attribute [get_layers M3] track_offset 0.3200
set_attribute [get_layers M4] track_offset 0.7400

# 2. Read synthesized gate-level Verilog & link
read_verilog -top $top_module $syn_verilog
current_block $top_module
link_block

# 3. Parasitic tech (TLUPlus) & Dual-Corner MCMM (ss setup + ff hold)
read_parasitic_tech -tlup $tluplus_file -layermap $layermap_file -name mock180_bwp12t_typ

remove_scenarios -all
remove_modes -all
remove_corners -all

create_mode func
create_corner ss
set_process_number 1.0 -corner ss
set_temperature 125.0  -corner ss
set_voltage 1.620 -object_list [get_supply_nets VDD] -corner ss
set_voltage 0.000 -object_list [get_supply_nets VSS] -corner ss
set_parasitic_parameters -corners ss -early_spec mock180_bwp12t_typ -late_spec mock180_bwp12t_typ

create_corner ff
set_process_number 1.0 -corner ff
set_temperature -40.0  -corner ff
set_voltage 1.980 -object_list [get_supply_nets VDD] -corner ff
set_voltage 0.000 -object_list [get_supply_nets VSS] -corner ff
set_parasitic_parameters -corners ff -early_spec mock180_bwp12t_typ -late_spec mock180_bwp12t_typ

create_scenario -mode func -corner ss -name func_ss
create_scenario -mode func -corner ff -name func_ff

current_scenario func_ss
source $sdc_file
set_scenario_status func_ss -active true -setup true  -hold false -max_transition true -max_capacitance true -leakage_power false -dynamic_power true

current_scenario func_ff
source $sdc_file
set_scenario_status func_ff -active true -setup false -hold true  -max_transition false -max_capacitance false -leakage_power false -dynamic_power false
# Add hold over-constraint margin during PnR opt so final signoff hold has positive slack under exact SDC
set_clock_uncertainty -hold 0.360 [all_clocks]

current_scenario func_ss
set_app_options -name time.remove_clock_reconvergence_pessimism -value true

# 4. Floorplan & IO Pin Placement
initialize_floorplan \
    -core_utilization $core_util \
    -side_ratio {1 1} \
    -core_offset {15.3600 15.3600} \
    -flip_first_row true \
    -site_def $site_name

# Place IO pins cleanly on M2/M3 with comfortable spacing
set_block_pin_constraints -self -allowed_layers {M2 M3} -pin_spacing 2
place_pins -self

# 5. Physical Tapcell Insertion (guarantees physical well/substrate ties for zero-VIRTUAL-CONNECT LVS!)
create_tap_cells -lib_cell [get_lib_cells */TAPCELL] -distance 44.4000 -pattern stagger

# 6. Power & Ground Network (PG Ring on M3/M4 + Vertical M4 Stripes + M1 Standard-Cell Follow-Pin)
create_net -power VDD
create_net -ground VSS
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]

create_pg_ring_pattern pg_ring_pat \
    -horizontal_layer M3 -horizontal_width 2.6150 -horizontal_spacing 1.6900 \
    -vertical_layer   M4 -vertical_width   2.6150 -vertical_spacing   1.6900
set_pg_strategy strat_ring -core \
    -pattern {{name: pg_ring_pat} {nets: {VDD VSS}} {offset: {3.3800 3.3800}}} \
    -extension {{stop: outermost_ring}}

create_pg_mesh_pattern pg_mesh_pat \
    -layers {{{vertical_layer: M4} {width: 1.4800} {spacing: interleaving} {pitch: 44.4000}}}
set_pg_strategy strat_mesh -core \
    -pattern {{name: pg_mesh_pat} {nets: {VDD VSS}}} \
    -extension {{stop: outermost_ring}}

create_pg_std_cell_conn_pattern pg_rail_pat \
    -layers {M1} -rail_width 0.7000
set_pg_strategy strat_rails -core \
    -pattern {{name: pg_rail_pat} {nets: {VDD VSS}}} \
    -extension {{stop: outermost_ring}}

compile_pg -strategies {strat_ring strat_mesh strat_rails}

# Create top-level VDD and VSS ports + M4 ring terminals for full-chip Calibre LVS!
if {[sizeof_collection [get_ports -quiet VDD]] == 0} {
    create_port -direction inout VDD
    connect_net [get_nets VDD] [get_ports VDD]
}
if {[sizeof_collection [get_ports -quiet VSS]] == 0} {
    create_port -direction inout VSS
    connect_net [get_nets VSS] [get_ports VSS]
}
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
set_lib_cell_purpose -include cts [get_lib_cells {*/CKBD2 */CKBD4 */INVD2 */INVD4 */BUFFD2 */BUFFD4}]
set_lib_cell_purpose -include hold [get_lib_cells {*/DLY1D1 */BUFFD1 */BUFFD2 */INVD1 */INVD2}]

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
create_stdcell_fillers -lib_cells [get_lib_cells {*/FILL8 */FILL4 */FILL2 */FILL1}]
connect_pg_net -net VDD [get_pins -hierarchical "*/VDD"]
connect_pg_net -net VSS [get_pins -hierarchical "*/VSS"]
remove_stdcell_fillers_with_violation
route_detail -incremental true
create_stdcell_fillers -lib_cells [get_lib_cells {*/FILL8 */FILL4 */FILL2 */FILL1}]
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
write_gds \
    -design $top_module \
    -keep_data_type \
    -output_pin all \
    -allow_design_mismatch \
    $out_dir/${top_module}.routed.gds

write_verilog \
    -exclude {all_physical_cells leaf_module_declarations pg_objects} \
    $out_dir/${top_module}.pnr.sim.v

write_verilog \
    -include {pg_netlist} \
    $out_dir/${top_module}.pnr.lvs.v

write_def $out_dir/${top_module}.pnr.def
write_parasitics -output $out_dir/${top_module}.pnr
write_sdf -corner ss $out_dir/${top_module}.pnr.ss.sdf
write_sdf -corner ff $out_dir/${top_module}.pnr.ff.sdf

save_block
save_lib
quit
