# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Find out why slack varies so much.** At 128 points, 48 MHz has 1.94 ns to spare and 50 MHz misses by 0.12 ns. Find what the tools do differently, and a setting that makes the result steadier. Done when neighboring clocks give slacks within 1 ns of what the period explains.
2. **Try the router settings of the SRAM layouts for every FFT.** There, planning with 90% of the tracks on Metal3 and Metal4 instead of 70% made wires shorter. Done when the layouts of 64, 256 and 1024 points show whether it helps without SRAM too, and the generator uses the better setting.
3. **Fix the antenna errors that keep coming back.** Now and then, one long Metal2 wire on a small gate breaks the antenna rule, and every repair round puts its diode where it doesn't help. Done when a layout that is stuck this way becomes clean without changing its placement.
4. **Leave more hold slack at large sizes.** At 1024 points only 0.05 to 0.09 ns are left. Done when every nightly layout has at least 0.1 ns, and no block grows by more than 1%.
5. **Measure the voltage drop inside a block.** LibreLane's report assumes a perfect supply along each whole power strap. Feed the block only where a chip's own straps cross it, as `scripts/power.py` does for the current. Done when the guide lists the largest drop for each size, and a layout fails if the drop is larger than the timing corners allow for.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Run the FFT on an FPGA board with a test that checks itself. The plan has it as an optional milestone.
