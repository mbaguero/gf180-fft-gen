# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Make 24-bit multipliers faster.** With 24-bit samples and factors, the slowest paths start the timing repair 5 ns too slow. It still gets the layout clean at 40 MHz, but with little slack. Done when such a design starts the repair no slower than one with 16 bits.
2. **Stream many more frames.** Each test runs a handful of frames through the FFT, because the simulation is slow. Compile the Verilog with Verilator and compare a million frames of the 64-point FFT with the reference model, with random gaps and stalls. Done when a nightly job does this in less than an hour.
3. **Find out why slack varies so much.** At 128 points, 48 MHz has 1.94 ns to spare and 50 MHz misses by 0.12 ns. Find what the tools do differently, and a setting that makes the result steadier. Done when neighboring clocks give slacks within 1 ns of what the period explains.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
