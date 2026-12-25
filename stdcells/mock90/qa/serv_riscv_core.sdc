# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock90_bwp12t
# Target frequency: 166.7 MHz (6.000 ns clock period)
create_clock -name clk -period 6.000 [get_ports clk]
set_clock_uncertainty -setup 0.240 [get_clocks clk]
set_clock_uncertainty -hold  0.090 [get_clocks clk]
set_clock_transition 0.120 [get_clocks clk]

set_input_delay  -clock clk -max 0.900 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.150 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 0.900 [all_outputs]
set_output_delay -clock clk -min 0.150 [all_outputs]

set_input_transition 0.090 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.02400 [all_outputs]
set_max_transition 0.600 [current_design]
