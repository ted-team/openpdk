# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock130_bwp12t
# Target frequency: 100 MHz (10.000 ns clock period)
create_clock -name clk -period 10.000 [get_ports clk]
set_clock_uncertainty -setup 0.400 [get_clocks clk]
set_clock_uncertainty -hold  0.150 [get_clocks clk]
set_clock_transition 0.160 [get_clocks clk]

set_input_delay  -clock clk -max 1.500 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.250 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 1.500 [all_outputs]
set_output_delay -clock clk -min 0.250 [all_outputs]

set_input_transition 0.120 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.03200 [all_outputs]
set_max_transition 0.800 [current_design]
