# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Prepare release 1.1.0.** Since 1.0.0, clocks went up by as much as 5 MHz, hold slack grew at every size, and layouts with antenna errors can be cured. Done when the version and the release notes are ready, and the owner only has to publish it.
2. **Get past a placement that stops because a few cells still overlap.** That happened to two layouts of 1024 points in natural order at 50 MHz. The legalizer moves cells only a short way, so a dense spot can stay stuck. Done when such a layout gets clean without another clock, as `gf180fft.reroute` does it for antenna errors, or when the guide says why it can't be.
3. **Say so when a clock is faster than any that was laid out.** The generator takes every `--clock-mhz`, and the user finds out hours later that the layout misses it. Done when it prints a warning for a clock above those in the guide's table, and a test keeps the two in step.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Run the FFT on an FPGA board with a test that checks itself. The plan has it as an optional milestone.
