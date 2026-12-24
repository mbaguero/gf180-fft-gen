# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take a 256-point FFT through layout.** Its longest delay is 128 samples, so it holds no SRAM. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
2. **Widen the hold margin of the 64-point layout.** Its worst corner has only 0.03 ns. Done when every corner has at least 0.1 ns of hold slack, setup is still met at 40 MHz, the layout is clean and the block is at most 2% larger.
3. **Take natural order through layout.** Use 64 points. Done when the layout is clean at 40 MHz and its finished netlist matches the model.
4. **Check area against a baseline.** Let the layout job compare the cell and block area with recorded values, and fail when either grows by more than 5%. Done when it catches a seeded increase.
5. **Write an integration guide.** Show how to place a generated FFT in a larger chip: ports, handshake timing, reset, flushing the last frame, latency, clock constraints and what the layout files are for. Done when it covers each of these and the tests lint and simulate its example.

## Later, needs the owner first

- Take a 1024-point FFT with SRAM through layout.
- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
