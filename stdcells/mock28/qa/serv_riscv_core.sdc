# SDC timing constraints for serv_riscv_core (olofk/serv RV32I+Zicsr) on mock28_bwp12t
# Target frequency: 500 MHz (2.000 ns clock period)
create_clock -name clk -period 2.000 [get_ports clk]
set_clock_uncertainty -setup 0.080 [get_clocks clk]
set_clock_uncertainty -hold  0.030 [get_clocks clk]
set_clock_transition 0.040 [get_clocks clk]

set_input_delay  -clock clk -max 0.300 [remove_from_collection [all_inputs] [get_ports clk]]
set_input_delay  -clock clk -min 0.050 [remove_from_collection [all_inputs] [get_ports clk]]
set_output_delay -clock clk -max 0.300 [all_outputs]
set_output_delay -clock clk -min 0.050 [all_outputs]

set_input_transition 0.030 [remove_from_collection [all_inputs] [get_ports clk]]
set_load 0.00800 [all_outputs]
set_max_transition 0.200 [current_design]
