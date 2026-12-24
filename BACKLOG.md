# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take a 256-point FFT through layout.** Its longest delay is 128 samples, so it holds no SRAM. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
2. **Take a 128-point FFT through layout.** Add it to the nightly layouts. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area.
3. **Take 512 points through layout.** By area, its delay lines stay in flip-flops. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.

## Later, needs the owner first

- Take a 1024-point FFT with SRAM through layout.
- Try latches instead of flip-flops for long delay lines. A latch takes about a third less area and needs fewer hold buffers, but reading it takes multiplexers, and the delay line has to be proven again.
- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
