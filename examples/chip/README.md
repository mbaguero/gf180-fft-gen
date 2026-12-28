# Example chip

A whole chip around a 64-point FFT, for a quarter-size slot at [wafer.space](https://github.com/wafer-space/gf180mcu-project-template). Another chip can stream samples through its pins, and it can test itself at full speed.

The layout is clean at 40 MHz in all nine timing corners and passes wafer.space's precheck. Nobody has made the chip yet.

The pads, the ID cells and most of the settings come from wafer.space's project template. This folder holds the rest:

| File | What it is for |
| --- | --- |
| `rtl/` | The chip's core: the reset, the streams at the pins and the self-test. It uses a generated FFT |
| `chip_top.sdc` | The clock, and the timing at the pins |
| `config.yaml` | LibreLane settings that differ from the template's and the FFT's |
| `create.py` | Downloads the template and puts everything together |

## Pins

| Pins | Signal | Direction | Level if left open |
| --- | --- | --- | --- |
| `clk_PAD` | clock, up to 40 MHz | input | |
| `rst_n_PAD` | reset, active low | input | |
| `input_PAD[0]` | `test` | input | 0 |
| `input_PAD[3:1]` | unused | input | 0 |
| `bidir_PAD[15:0]` | `i_data` | input | 0 |
| `bidir_PAD[16]` | `i_valid` | input | 0 |
| `bidir_PAD[17]` | `i_ready` | output | |
| `bidir_PAD[33:18]` | `o_data` | output | |
| `bidir_PAD[34]` | `o_valid` | output | |
| `bidir_PAD[35]` | `o_ready` | input | 1 |
| `bidir_PAD[36]` | `o_first` | output | |
| `bidir_PAD[37]` | unused | input | 0 |

The four `analog_PAD` pins aren't connected inside.

## Stream samples through the pins

A 16-bit FFT has 64 data pins and five for handshakes, and none of the template's slots has more than 52 pins for signals. So every sample goes in as two halves, first the real part and then the imaginary part, and every result comes out the same way. At 40 MHz that makes 20 million samples per second, half of what the FFT can do.

- Hold `rst_n` low for at least 3 clocks. The first half after that is the real part of a frame's first sample.
- A half moves on each rising clock edge where valid and ready are both high. The rules are those of [the FFT's own handshakes](../../docs/integration.md#handshakes).
- `o_first` marks the real part of the first result of each frame. Ignore it while `o_valid` is low.
- Number format, order of the results, scaling and [flushing](../../docs/integration.md#flush-the-last-frame) are those of the FFT.

At the pins, inputs may change from 0 to 10 ns after a rising clock edge. Outputs are stable from 5 ns before the next one, as long as none of them drives more than 10 pF.

## Test at full speed

Hold `test` high during reset, and until 3 clocks after `rst_n` rises. The chip then tests itself, and its other inputs don't matter until the result is there. The FFT gets a pseudorandom sample on every clock, for 256 frames. In the second half, the receiver of the results pauses at times, to test the handshakes between the FFT's stages too.

The chip condenses all results into a signature of 32 bits. It raises `o_valid` within 18,900 clocks and then repeats the signature until the next reset, the upper half first and marked by `o_first`. If the chip works, this is the signature:

    F7B737C5

After the test the FFT keeps running at full speed, so this is also a way to measure its power. To find out how fast a chip is, raise the clock until the signature changes.

## Build the chip

You need Docker. From the root of this repository:

```
pip install librelane==3.1.0
python3 examples/chip/create.py --output build/chip
cd build/chip
python3 -m librelane --dockerized --pdk gf180mcuD --pad gf180mcu_fd_io --run-tag local \
  librelane/slots/slot_0p5x0p5.yaml librelane/macros/macros_5v.yaml \
  librelane/config.yaml librelane/fft.yaml librelane/chip.yaml
cd ../..
python3 scripts/check_layout.py build/chip/librelane/runs/local/final/metrics.json \
  --magic build/chip/librelane/runs/local/*-magic-drc/reports/drc.magic.rpt
```

The layout takes about an hour on four cores. The last command says whether it is clean. Magic, one of the two tools that check the design rules, finds thousands of errors in the foundry's own bond pads, because their wide metal has no slots. Only those are left out. KLayout uses the foundry's rules and accepts the pads.

The finished layout is `build/chip/librelane/runs/local/final/gds/chip_top.gds`. wafer.space's precheck says whether it can be submitted, and takes about 45 minutes:

```
docker run --rm -v "$PWD/build/chip/librelane/runs/local/final/gds:/data" ghcr.io/wafer-space/gf180mcu-precheck:1.8.3 \
  python3 precheck.py --input /data/chip_top.gds --top chip_top --slot 0p5x0p5 --cob --dir /data
```

### With a finished FFT

The chip above is a single layout, with the FFT's logic in it. The FFT can also be a finished block that is laid out first. That takes longer in total, but the block stays the same however often the rest of the chip changes. Lay out the FFT, and then name the folder with the result:

```
python3 -m gf180fft --points 64 --output build/fft64
python3 -m librelane --dockerized --pdk gf180mcuD --run-tag local build/fft64/config.yaml
python3 examples/chip/create.py --block build/fft64/runs/local/final --output build/chip
```

The other commands stay the same. This chip has the same pins and gives the same signature. Its layout is also clean and passes the precheck.

## Tests

The tests use the chip through its pins and hold it to what this page says. They compare its results with the FFT's reference model, with random gaps and stalls on both sides, and confirm that each of 23 deliberately broken copies is caught.

These tests run on the chip's core, together with the project's others. Two more run on the whole chip, and need to know where it is:

```
CHIP_FOLDER=build/chip python3 -m pytest tests/test_chip.py -k whole_chip
CHIP_NETLIST=build/chip/librelane/runs/local/final/nl/chip_top.nl.v PDK_ROOT=<folder with gf180mcuD> \
  python3 -m pytest tests/test_chip.py -k finished
```

The first takes the folder that `create.py` wrote, without a finished FFT. The second takes the netlist of a finished layout, and simulates it with the foundry's own models of the gates. With a finished FFT, also name `build/chip/fft64/final/nl/fft64.nl.v`, after a space and inside quotes.

If `ICARUS_13` names the folder that holds `iverilog` and `vvp` of version 13 or later, the second also runs the netlist with the [real delays](../../docs/integration.md#with-real-delays) of its pads, cells and wires, in the slowest and the fastest corner. The inputs then change as early and as late as [the pins allow](#stream-samples-through-the-pins), and the board reads the outputs 5 ns before each clock edge.

A [proof](../../docs/integration.md#prove-the-netlist) that the finished netlist does the same as the Verilog takes about half a minute:

```
python3 -m gf180fft.prove build/chip/librelane build/chip/librelane/runs/local/final/nl/chip_top.nl.v \
  <folder with gf180mcuD>/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/lib/gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib \
  --blocks tests/chip_pads.v
```

It covers everything between the pads. With a finished FFT, add `build/chip/fft64/final/vh/fft64.vh` at the end. Then the FFT's own netlist needs its own proof.

The self-test was tried on a synthesized FFT with one stuck gate at a time. It caught 472 of 480 random faults. The other gates matter only for rare values, or not at all.
