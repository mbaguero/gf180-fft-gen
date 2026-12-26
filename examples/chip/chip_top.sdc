# Timing constraints of the example chip, for the layout and for signoff.

create_clock -name clk -period $::env(CLOCK_PERIOD) [get_pins clk_pad/Y]
set_clock_uncertainty $::env(CLOCK_UNCERTAINTY_CONSTRAINT) [get_clocks clk]
set_clock_transition $::env(CLOCK_TRANSITION_CONSTRAINT) [get_clocks clk]
set_timing_derate -early [expr 1 - $::env(TIME_DERATING_CONSTRAINT) / 100.0]
set_timing_derate -late [expr 1 + $::env(TIME_DERATING_CONSTRAINT) / 100.0]

# The clock tree starts behind the clock's pad, so the clock is defined there.
# The pad itself takes up to 2.5 ns. The core therefore sees an input change that
# much earlier, and has that much less time for an output.
set pad_delay 2.5

# Inputs may change from 0 to 10 ns after a clock edge at the pin.
set inputs [get_ports {input_PAD[*] bidir_PAD[*]}]
set_input_delay -clock clk -min [expr -$pad_delay] $inputs
set_input_delay -clock clk -max 10 $inputs
set_input_transition 1 $inputs

# Outputs are stable from 5 ns before the next clock edge at the pin.
set outputs [get_ports bidir_PAD[*]]
set_output_delay -clock clk -min 0 $outputs
set_output_delay -clock clk -max [expr 5 + $pad_delay] $outputs
# Each one drives 10 pF: another chip over a short trace. OUTPUT_CAP_LOAD can't
# say so, because synthesis would size the logic in front of every register for it.
set_load 10 $outputs

# The reset may change at any time, because it passes a synchronizer.
set_false_path -from [get_ports rst_n_PAD]

set_max_fanout $::env(MAX_FANOUT_CONSTRAINT) [current_design]
set_max_transition $::env(MAX_TRANSITION_CONSTRAINT) [current_design]
# LibreLane's limit on the load of each cell. The names match all cells but
# those with larger limits in the foundry's libraries: the pads, and as for the
# FFT alone, the clock buffers and clock gates (clkbuf_*, icgt*).
foreach kind {a b clkinv d f h inv l m n o s t x} {
    set_max_capacitance $::env(MAX_CAPACITANCE_CONSTRAINT) gf180mcu_fd_sc_mcu7t5v0__${kind}*
}

# The latches in the FFT's delay lines, as in fft64.sdc.
set latches [get_cells -hierarchical -filter "ref_name=~gf180mcu_fd_sc_mcu7t5v0__latq_*"]
set_max_delay [expr {0.3 * $::env(CLOCK_PERIOD)}] -to $latches
