# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Try natural order with SRAM above 40 MHz.** It is the only design in the guide without a faster clock. Done when the guide's table has its fastest clean clock and the monthly run builds it.

2. **Move to LibreLane 3.1.1.** It fixes errors in the router and has a newer OpenROAD. Done when every layout of the nightly and monthly runs is clean with it, and the areas in `baselines/` still hold.
3. **Plant random faults every month.** Yosys can change one gate at a time. Today the tests only look for bugs that somebody thought of. Done when the monthly run reports the share of random faults that the testbench of each size misses, and fails if it grows.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Add scan chains, so that a tester can find chips with a broken gate. That takes extra pins and some area.
