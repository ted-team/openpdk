# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock40_bwp12t
# Target frequency: 333.3 MHz (3.000 ns clock period)
create_clock -name clk -period 3.000 [get_ports clk]
set_clock_uncertainty -setup 0.120 [get_clocks clk]
set_clock_uncertainty -hold  0.045 [get_clocks clk]
set_clock_transition 0.060 [get_clocks clk]

set_input_delay  -clock clk -max 0.450 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.075 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 0.450 [all_outputs]
set_output_delay -clock clk -min 0.075 [all_outputs]

set_input_transition 0.045 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.01200 [all_outputs]
set_max_transition 0.300 [current_design]
