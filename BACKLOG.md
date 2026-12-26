# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take 1024 points with SRAM through layout.** The release waits for this. Wires crowd beside the macros and take detours, which makes a few signals too slow. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area, power and run time.
2. **Give the timing repair more margin.** It stops at 0.5 ns, and detailed routing takes up to 0.9 ns away afterwards. With 1.5 ns, 64 points in natural order and with 24 bits gained 0.4 and 0.2 ns at the same block size. Done when every nightly layout is clean with it and none has grown by more than 1%, or when it is written down why not.
3. **Leave the top metal free with SRAM too.** Straps over the macros use Metal5, so a chip can't run its own across the block there. Done when 1024 points are clean without Metal5, or when it is clear and written down why that can't work.
4. **Take 1024 points in natural order with SRAM through layout.** It has two long delay lines, so twice as many macros. Done when its layout is clean at 40 MHz and its finished netlist matches the model.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
