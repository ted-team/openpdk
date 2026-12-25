# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mini_bwp12t
# Target frequency: 40 MHz (25.000 ns clock period)
create_clock -name clk -period 25.000 [get_ports clk]
set_clock_uncertainty -setup 1.000 [get_clocks clk]
set_clock_uncertainty -hold  0.375 [get_clocks clk]
set_clock_transition 0.320 [get_clocks clk]

set_input_delay  -clock clk -max 3.750 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.625 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 3.750 [all_outputs]
set_output_delay -clock clk -min 0.625 [all_outputs]

set_input_transition 0.240 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.04000 [all_outputs]
set_max_transition 1.600 [current_design]
