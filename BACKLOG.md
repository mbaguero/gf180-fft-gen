# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Choose SRAM for long delays.** Let the generator use `gf180fft_sram_delay` where it takes less area than flip-flops, with an option to turn it off. Connect its `rst` to the reset of the stage around it. By the sizes of the macros and cells alone, SRAM takes about twice the area at 128 samples, slightly more at 256 and less at 512, so measure the crossover with clock gating included. Done when 512 and 1024 points match the model with SRAM.
2. **Take a 256-point FFT through layout.** Its longest delay is 128 samples, so expect flip-flops only. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.

## Later, needs the owner first

- Take a 1024-point FFT with SRAM through layout.
- Add a narrower interface, because a chip has too few pins for full-speed streaming.
- Build a full-chip example that passes the wafer.space precheck.
