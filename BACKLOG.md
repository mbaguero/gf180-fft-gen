# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Fix the antenna errors that keep coming back.** Now and then, one long Metal2 wire on a small gate breaks the antenna rule, and every repair round puts its diode where it doesn't help. Done when a layout that is stuck this way becomes clean without changing its placement.
2. **Shorten the way into the longest delay lines.** At 1024 points and 50 MHz, the slowest path has no logic at all. It is the wire from the first register of the 512-sample line to its latches, through nine buffers. Done when 1024 points have at least 1 ns to spare at 50 MHz in the default order, and no block grows by more than 1%.
3. **Repair weak gates at faster clocks.** With 128 points at 60 MHz, 256 at 55 and 64 in natural order at 60, one or two signals change too slowly. Small gates such as `aoi21_1` drive them, and the last timing repair enlarges the gates behind them. Done when these three layouts are clean, and the layouts at 40 MHz don't change.
4. **Leave time for a slow machine.** The layout job of 1024 points in natural order takes 4.4 of its 5.8 hours. On a slow GitHub machine it took longer and was stopped. Done when it takes 3.5 hours or less with every check still in it, such as with the simulation in a job of its own.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Run the FFT on an FPGA board with a test that checks itself. The plan has it as an optional milestone.
