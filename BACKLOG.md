# Backlog

The builder agent takes the first item under "Ready". Reorder the list to change what happens next.

## Ready

1. **Take 1024 points with SRAM through layout.** The limits in the generated `.sdc` file leave room for the macros' clock pins. Done when its layout is clean at 40 MHz and its finished netlist matches the model. Report the area and run time.
2. **Take 1024 points in natural order through layout.** The delay lines that put the results in order need more SRAM. Done when its layout is clean at 40 MHz and its finished netlist matches the model.
3. **Install the generator with pip.** Today it runs only from a copy of this repository. Done when `pip install` from GitHub gives a `gf180fft` command that works in any folder, and a test shows that it writes the same files as the repository's copy.
4. **Leave the top metal free with SRAM too.** Straps over the macros use Metal5, so a chip can't run its own across the block there. Done when 1024 points are clean without Metal5, or when it is clear and written down why that can't work.

## Later, needs the owner first

- Add options for the scaling and rounding of each stage. This changes the reference model.
- Rotate by multiples of 45° without a full multiplier (radix-2³). That saves about a tenth of the area, but changes the last bits of the results.
- Leave out registers that a 40 MHz clock doesn't need. That saves about 5% at 64 points, but leaves less slack.
- Add a mode with one butterfly and one memory, for slow signals. It takes far less area and many more clocks.
