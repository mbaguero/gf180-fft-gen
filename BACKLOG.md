# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take 512 points through layout.** By area, its delay lines stay in flip-flops. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
2. **Take 1024 points with SRAM through layout.** The limits in the generated `.sdc` file leave room for the macros' clock pins. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
3. **Reach 40 MHz with 20 and 24-bit samples.** At 20 bits, a trial layout of 64 points missed it by 0.09 ns in the sums after the multipliers. Done when layouts of 64 points at both widths are clean at 40 MHz, with the same results as before.
4. **Take 1024 points in natural order through layout.** The delay lines that put the results in order need more SRAM. Done when its layout is clean at 40 MHz and its finished netlist matches the model.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
