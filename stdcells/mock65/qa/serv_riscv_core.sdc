# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock65_bwp12t
# Target frequency: 250 MHz (4.000 ns clock period)
create_clock -name clk -period 4.000 [get_ports clk]
set_clock_uncertainty -setup 0.160 [get_clocks clk]
set_clock_uncertainty -hold  0.060 [get_clocks clk]
set_clock_transition 0.080 [get_clocks clk]

set_input_delay  -clock clk -max 0.600 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.100 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 0.600 [all_outputs]
set_output_delay -clock clk -min 0.100 [all_outputs]

set_input_transition 0.060 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.01600 [all_outputs]
set_max_transition 0.400 [current_design]
