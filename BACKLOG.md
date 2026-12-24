# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Report the design's cost in `summary.json`.** Add the number of complex multipliers, the delay of each stage in samples and the bits stored in delay lines. Done when a test checks all three for 16, 64 and 1024 points.
2. **Prove the handshake register.** Add a formal proof that `gf180fft_slice` never loses, repeats or reorders data, for any pattern of valid and ready. Done when the proof runs in the checks and fails on a seeded bug.
3. **Prove the delay line.** Add a formal proof that `gf180fft_delay` returns each sample after exactly the set number of accepted samples.
4. **Offer natural output order.** Add an option that reorders results with a buffer, using the same handshakes. Bit-reversed order stays the default.

## Later, needs the owner first

- Store long delays in the 5 V foundry SRAM.
- Take a 256-point FFT through layout, then 1024 points.
- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
