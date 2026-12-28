# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Prove that a finished netlist does the same as its Verilog.** Today each finished netlist is simulated with real delays, which covers only the frames that are sent. LibreLane can compare the two with a proof instead (its step `Yosys.EQY`). Clock gates and latches may be a problem, so start with the multiplier and 16 points of 8 bits. Done when the nightly run proves at least one FFT, or when the guide says why that can't be done.
2. **Try natural order with SRAM above 40 MHz.** It is the only design in the guide without a faster clock. Done when the guide's table has its fastest clean clock and the monthly run builds it.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
- Generate FFTs of 2048 and 4096 points. There, SRAM should take less area than latches.
- Run the FFT on an FPGA board with a test that checks itself. The plan has it as an optional milestone.
- Add scan chains, so that a tester can find chips with a broken gate. That takes extra pins and some area.
