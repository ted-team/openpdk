# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock180_bwp12t
# Target frequency: 83.3 MHz (12.000 ns clock period)
create_clock -name clk -period 12.000 [get_ports clk]
set_clock_uncertainty -setup 0.480 [get_clocks clk]
set_clock_uncertainty -hold  0.180 [get_clocks clk]
set_clock_transition 0.200 [get_clocks clk]

set_input_delay  -clock clk -max 1.800 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.300 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 1.800 [all_outputs]
set_output_delay -clock clk -min 0.300 [all_outputs]

set_input_transition 0.150 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.04000 [all_outputs]
set_max_transition 1.000 [current_design]
