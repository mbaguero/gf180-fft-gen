# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take a 256-point FFT through layout.** Its longest delay is 128 samples, so it holds no SRAM. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
2. **Take 512 points through layout.** By area, its delay lines stay in flip-flops. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
3. **Take 1024 points with SRAM through layout.** The limits in the generated `.sdc` file now leave room for the macros' clock pins. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.

## Later, needs the owner first

- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
