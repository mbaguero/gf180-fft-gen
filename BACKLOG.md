# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Find the fastest clock for each size.** Every layout so far runs at 40 MHz. Lay out 16, 64, 256 and 1024 points with faster clocks. Done when the guide says which clocks gave a clean layout, and what they cost in area and power.
2. **Take 1024 points in natural order with SRAM through layout.** It has two long delay lines, so twice as many macros. Done when its layout is clean at 40 MHz and its finished netlist matches the model.
3. **Make 24-bit multipliers faster.** With 24-bit samples and factors, the slowest paths start the timing repair 5 ns too slow. It still gets the layout clean at 40 MHz, but with little slack. Done when such a design starts the repair no slower than one with 16 bits.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
