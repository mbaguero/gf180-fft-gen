# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Make 24-bit multipliers faster.** With 24-bit samples and factors, the slowest paths start the timing repair 5 ns too slow. It still gets the layout clean at 40 MHz, but with little slack. Done when such a design starts the repair no slower than one with 16 bits.
2. **Find out why slack varies so much.** At 128 points, 48 MHz has 1.94 ns to spare and 50 MHz misses by 0.12 ns. Find what the tools do differently, and a setting that makes the result steadier. Done when neighboring clocks give slacks within 1 ns of what the period explains.
3. **Try the router settings of the SRAM layouts for every FFT.** There, planning with 90% of the tracks on Metal3 and Metal4 instead of 70% made wires shorter. Done when the layouts of 64, 256 and 1024 points show whether it helps without SRAM too, and the generator uses the better setting.
4. **Lay out FFTs with other word lengths each month.** Only 16 and 24 bits have regular layouts. Done when a scheduled job lays out 64 points with 8, 12 and 20 bits and compares their areas with `baselines/area.json`.
5. **Simulate the chip with a finished FFT with its real delays.** `tests/test_chip.py` does this only for the chip whose FFT is part of its own layout. The other one has two netlists and two SDF files, and the chip's file also holds paths through the FFT that must be left out. Done when both chips pass in the slowest and the fastest corner.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
