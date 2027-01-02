# Changes

The release notes repeat the section of their version. The README has the results of the latest layouts, and the [integration guide](docs/integration.md) the clock of each size.

## Next

- **More free space for FFTs without latches.** With `--latches off`, the cells of large FFTs could overlap at the end of the layout, because the buffers behind their flip-flops filled the block. They now get a larger block from 128 points on. Nothing changes for FFTs with latches.
- **A stronger testbench.** The one that comes with each FFT now also resets the FFT while that is full, and checks the rules of the handshakes. For up to 64 points it has more data. At 16 points it misses about a third fewer random faults than before.

## 1.1.0

The ports, the latency and the results of every FFT are the same as in 1.0.0. At 40 MHz, the blocks keep their size within 1%.

- **Faster clocks.** 128 points and 64 points in natural order now reach 60 MHz, 256 and 512 points 55 MHz, and 1024 points in natural order 45 MHz. Each is 5 MHz more than before. The other sizes keep their clock, and 64 points at 60 MHz have 1.4 ns to spare instead of 0.3. Above 40 MHz, blocks are up to 19% larger than at 40 MHz.
- **More hold slack.** Every layout has at least 0.16 ns in the worst corner. At 40 MHz, the least was 0.11 ns before. The cells take up to 4% more area for it.
- **A power estimate before the layout.** `summary.json` has `estimated_power_mw`, with and without samples.
- **A cure for antenna errors that the layout tools leave behind.** `python3 -m gf180fft.reroute` prints the options for a second run, which routes only the wires in question again.
- **A proof that a finished netlist does the same as its Verilog.** `python3 -m gf180fft.prove` compares every register and output, for all samples. The project runs it on each of its layouts, and all 13 FFTs of release 1.0.0 pass, as does the example chip.
- **A way past placements that stop because cells overlap.** `python3 -m gf180fft.nudge` prints the options for a second run, which starts at that step.
- **A warning for clocks that no layout has met so far.**
- **A test on real hardware.** [examples/icebreaker](examples/icebreaker/README.md) runs a 64-point FFT on the iCEBreaker FPGA board, which checks a million frames by itself.

## 1.0.0

The first release: forward and inverse FFTs of 16 to 1024 points, with ready/valid handshakes, for the 5 V cells of GF180MCU.
