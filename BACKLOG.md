# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Give 1024 points in natural order more hold slack.** Their layouts are clean, but only 0.04 to 0.05 ns are left in the worst corner, while every other size has at least 0.07 ns. Done when both have at least 0.1 ns, with and without SRAM, and no block grows by more than 1%.
2. **Lay out 1024 points in natural order at 50 MHz.** Placement stops there with a few cells that still overlap after the last timing repair. Done when the layout is clean, or when the guide says why it can't be.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Run the FFT on an FPGA board with a test that checks itself. The plan has it as an optional milestone.
