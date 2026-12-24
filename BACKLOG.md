# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Prove the handshake register.** Add a formal proof that `gf180fft_slice` never loses, repeats or reorders data, for any pattern of valid and ready. Done when the proof runs in the checks and fails on a seeded bug.
2. **Prove the delay line.** Add a formal proof that `gf180fft_delay` returns each sample after exactly the set number of accepted samples.
3. **Offer natural output order.** Add an option that reorders results with a buffer, using the same handshakes. Bit-reversed order stays the default.
4. **Add an SRAM delay line.** Write a delay line with the same ready/valid behavior as `gf180fft_delay`, stored in the foundry's 5 V SRAM macros. Each macro is 8 bits wide and does one read or one write per clock, so pack two samples per word and alternate. Done when it matches the flip-flop version in simulation with random gaps and stalls, never reads and writes at once, and seeded bugs are caught. Don't use it in generated FFTs yet.
5. **Choose SRAM for long delays.** Let the generator use the SRAM delay line where it takes less area than flip-flops, with an option to turn it off. The estimated crossover is about 200 samples, so measure it with clock gating included. Done when 512 and 1024 points match the model with SRAM.
6. **Take a 256-point FFT through layout.** Its longest delay is 128 samples, so expect flip-flops only. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.

## Later, needs the owner first

- Take a 1024-point FFT with SRAM through layout.
- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
