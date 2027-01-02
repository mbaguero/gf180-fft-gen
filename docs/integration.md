# Use an FFT in your chip

You have a generated folder, such as `build/fft64` from the [README](../README.md#generate-an-fft). This guide shows how to connect the FFT to your own logic, and how to lay it out. N stands for the number of points.

The tests hold the FFT to what this page says about its behavior, and they run the [example](#example). The part about layout is less certain. The [README](../README.md) says which FFTs have a finished layout, and each of them is a block of its own. Steps that this project hasn't tried yet say so.

## Ports

| Port | Direction | Meaning | Registered inside |
| --- | --- | --- | --- |
| `clk` | input | Clock. The ports change on its rising edge. It has to be high for at least 40% of its period | |
| `rst` | input | Reset, active high, in step with the clock | no, gates come first |
| `i_valid` | input | `i_re` and `i_im` hold a sample | yes, after a gate |
| `i_ready` | output | The FFT can take a sample | yes, then gates |
| `i_re`, `i_im` | input | Real and imaginary part of the sample | yes |
| `o_valid` | output | `o_re` and `o_im` hold a result | yes |
| `o_ready` | input | You can take a result | no, gates come first |
| `o_first` | output | This result is the first of its frame | yes, then gates |
| `o_re`, `o_im` | output | Real and imaginary part of the result | yes |

Samples and results are two's complement numbers with `--width` bits in each part. No output depends on an input in the same clock, so you can chain blocks like this without making a loop of gates.

## Handshakes

A sample goes in on each rising clock edge where `i_valid` and `i_ready` are both high. A result comes out on each one where `o_valid` and `o_ready` are both high. Here, sample b has to wait for one clock:

```
rising edge       1    2    3    4    5    6    7
i_valid           0    1    1    1    0    1    1
i_ready           1    1    0    1    1    1    1
i_re, i_im        -    a    b    b    -    c    d
goes in                a         b         c    d
```

- Raise `i_valid` as soon as you have a sample. Don't wait for `i_ready` first.
- Then hold `i_valid`, `i_re` and `i_im` until the sample has gone in.
- Count samples and results only on edges where both signals are high.
- Either side may pause at any time and for any number of clocks. A result that waits for `o_ready` doesn't change.

When neither side pauses, the FFT takes a sample and gives a result on every clock. It stops taking samples only after `o_ready` has been low for a while, and loses nothing. So a sender that can't wait, such as an ADC, needs a receiver that keeps `o_ready` high.

## Frames

The first sample after reset starts a frame, and every N samples make one. No port marks the start of a frame at the input. If your logic drops or repeats one sample, every later frame is wrong until the next reset.

`o_first` marks the first result of each frame. Result k belongs to the frequency that has the bits of k in reverse. For 64 points, the results are frequencies 0, 32, 16, 48, 8, 40 and so on. With `--natural-order`, result k is frequency k. For an inverse transform, read "sample" instead of "frequency". The README says how results are [scaled](../README.md#use-the-generated-module).

This is how frames pass through a 64-point FFT when neither side pauses:

```
clock      0               64   82         128  146        192  210
           |               |    |          |    |          |    |
samples    [--- frame 1 --][--- frame 2 --][---- zeros ---]
results                         [--- frame 1 --][--- frame 2 --]
```

The latency is the number of clocks from the first sample of a frame going in to its first result coming out, when neither side pauses. `summary.json` has it as `latency_clocks`.

| Points | 16 | 32 | 64 | 128 | 256 | 512 | 1024 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Latency | 26 | 49 | 82 | 153 | 282 | 545 | 1058 |
| Latency with `--natural-order` | 36 | 71 | 132 | 259 | 508 | 1011 | 2020 |

## Flush the last frame

New samples push the results out. Once a frame is in, only its first result leaves by itself. The other N − 1 leave one by one as N − 1 more samples go in. With `--natural-order`, the first one waits too. So after the last frame, do one of these:

- **Send frames of zeros.** One is enough, or two with `--natural-order`. Real frames can follow them. The zeros are frames as well, so ignore as many results as you sent zeros.
- **Send zeros, then reset.** Send zeros until the last result has come out, and then reset the FFT for one clock. The next sample starts a frame, and there is nothing to ignore. Your sender has to wait meanwhile.

## Reset

- One rising clock edge with `rst` high is enough, also after power-up. Before it, the outputs are unknown.
- `rst` must change in step with the clock, like every other input. A signal from a pin doesn't, so pass it through two registers first.
- The FFT takes nothing during reset, although `i_ready` is high then. Keep `i_valid` low, or let your sender see `i_ready & ~rst`.
- Results that are still inside are lost.

## Accuracy

`summary.json` gives the signal-to-noise ratio of the results as `snr_db`, for random samples at 70% of full scale. The generator measures it with the reference model, which the Verilog matches bit for bit. The rounding errors hardly depend on the level, so a signal at half of that level gets about 6 dB less.

## Simulate the FFT

Each generated folder holds a testbench with test data from the reference model. It streams frames through the FFT, first at full speed and then with random gaps and stalls, and compares every result. In between, it resets the FFT while that is full of samples. It also checks the rules of the handshakes. This runs it in Icarus Verilog:

```
python3 -m gf180fft --points 64 --output build/fft64
cd build/fft64
iverilog -g2005 -o test/fft64_tb test/fft64_tb.v rtl/*.v
vvp test/fft64_tb
```

The last line that it prints starts with PASS or FAIL. With SRAM, add `stubs/*.v` to the files.

The testbench also takes the netlist of a [finished layout](#what-comes-out), together with the foundry's models of the cells. This checks the logic and ignores the delays. For 64 points it takes about 10 minutes:

```
MODELS=<folder with gf180mcuD>/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/verilog
iverilog -g2005 -DFUNCTIONAL -o test/netlist_tb test/fft64_tb.v runs/local/final/nl/fft64.nl.v \
  $MODELS/primitives.v $MODELS/gf180mcu_fd_sc_mcu7t5v0.v
vvp test/netlist_tb
```

### With real delays

The layout also gives the delay of every cell and wire, as one SDF file for each of the nine corners. The testbench reads such a file with `$sdf_annotate` if you define `SDF`. In Icarus Verilog this needs version 13 or later, because older ones leave out the wires. From the repository's main folder:

```
FFT=build/fft64
CORNER=max_ss_125C_4v50
python3 -m gf180fft.annotate $FFT/runs/local/final/nl/fft64.nl.v \
  $FFT/runs/local/final/sdf/$CORNER/fft64__$CORNER.sdf $MODELS/primitives.v $MODELS/gf180mcu_fd_sc_mcu7t5v0.v \
  --output $FFT/timed
cd $FFT
iverilog -g2005 -gspecify -ginterconnect -Tmax -DSDF='"timed/delays.sdf"' -o test/timed_tb \
  test/fft64_tb.v timed/netlist.v timed/cells.v
vvp test/timed_tb
```

`max_ss_125C_4v50` is the slowest corner. For the fastest one, use `min_ff_n40C_5v50` and `-Tmin`. This takes about half a minute for 64 points, and 10 minutes for 1024.

Icarus can't use the original files as they are. So `gf180fft.annotate` writes copies that it can read:

- **Netlist and SDF file:** names with dots or brackets, such as `u_stage0.g_line[3].u_gate`, get underscores instead. The cells stand in groups, because Icarus searches a large module slowly. Each bit of an SRAM macro gets a helper cell without a delay, because Icarus adds up the delays of a wire that branches to several bits.
- **Models:** the foundry's models get simpler timing paths, with the same delays from the SDF file. If a delay depends on the level of another input, `-Tmax` takes the largest and `-Tmin` the smallest.

With SRAM, also name the foundry's models of the macros, `gf180mcu_fd_ip_sram__*.v`.

To simulate your finished chip with an FFT inside, name the chip's netlist, its SDF file and the models of all its cells, and add `--blocks` with the FFT's netlist. The chip's SDF file has the delays inside the FFT too, if its layout got the FFT's `nl` and `spef` files, as in [the example](../examples/chip/README.md).

Other simulators should take the original files, but this project hasn't tried any.

Icarus doesn't check setup and hold times. This project's own check does. It runs the same testbench in all nine corners and reports data that reaches a register too late or too soon. For 64 points it takes a few minutes:

```
PDK_ROOT=<folder with gf180mcuD> FFT_FOLDER=build/fft64 FFT_NETLIST=build/fft64/runs/local/final/nl/fft64.nl.v \
  python3 -m pytest tests/test_delays.py -k finished
```

## Prove the netlist

A simulation only covers the samples that it sends. A proof covers all of them. This one compares the netlist of a [finished layout](#what-comes-out) with the Verilog it was made from:

```
pip install yowasp-yosys
python3 -m gf180fft.prove build/fft64 build/fft64/runs/local/final/nl/fft64.nl.v \
  <folder with gf180mcuD>/gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/lib/gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib
```

It takes about half a minute for 64 points, and up to 6 minutes for 1024. The last line says that both do the same, or the program names the registers and outputs that differ. It works with latches, clock gates and SRAM, where it checks everything that goes into the macros. All 13 FFTs of release 1.0.0 pass, and so does the example chip.

The proof relies on what the foundry's library says about each cell. It ignores time, so it doesn't replace the timing checks or the simulation with real delays.

## Example

[examples/fft_autoflush.v](../examples/fft_autoflush.v) follows all of these rules. It wraps a 64-point FFT and has the same ports, plus one that says which frequency each result belongs to. When the sender pauses after a frame, it flushes the FFT in the second way, so the last results come out by themselves. It also takes its reset from a pin.

A flush keeps the sender waiting for one clock more than the latency, so for 83 clocks here, and for longer if the receiver pauses.

Its first comment says what to change for another FFT. To check the result:

```
python3 -m gf180fft --points 64 --output build/fft64
verilator --lint-only -Wall --top-module fft_autoflush examples/fft_autoflush.v build/fft64/rtl/*.v
```

## Timing at the ports

When LibreLane lays out the FFT as a block of its own, it has to assume how fast the logic around it is. `config.yaml` sets only the clock period, from `--clock-mhz`. The rest are defaults of LibreLane 3.1.0 for this process:

| Assumption | Value | Setting |
| --- | --- | --- |
| Inputs change this long after a clock edge | 20% of the period | `IO_DELAY_CONSTRAINT` |
| Outputs are ready this long before the next edge | 20% of the period | `IO_DELAY_CONSTRAINT` |
| Clock uncertainty | 0.25 ns | `CLOCK_UNCERTAINTY_CONSTRAINT` |
| Margin on every delay inside | 5%, both ways | `TIME_DERATING_CONSTRAINT` |
| Cell that drives each input | `gf180mcu_fd_sc_mcu7t5v0__inv_1` | `SYNTH_DRIVING_CELL` |
| Load on each output | 0.073 pF | `set_load` in `fft64.sdc` |

At 40 MHz, this leaves your logic 5 ns before each input and 5 ns after each output. The first includes the delay of the flip-flop that the signal comes from, which is 1.4 to 2.8 ns in the slowest corner, depending on the load. The second includes the setup time of the flip-flop that it goes to. So connect the ports to registers, with no more than a gate or two in between.

If your logic needs more time, raise `IO_DELAY_CONSTRAINT` or change the constraints in `fft64.sdc`. The FFT then has less time for itself. Only the defaults have been through layout.

If you lay out the FFT together with your logic, these values apply to the pins of your design, and not to the FFT's ports.

## Layout

### What the folder holds

| File | What it is for |
| --- | --- |
| `rtl/` | The Verilog, for simulation and synthesis |
| `test/` | A testbench and its data, to [simulate the FFT](#simulate-the-fft) |
| `summary.json` | The latency, the scaling, the accuracy and what the design costs, with estimates of its area and power. No tool needs it |
| `config.yaml` | LibreLane settings that lay out the FFT as a block of its own. Its comments give the reasons |
| `fft64.sdc` | The timing constraints. `config.yaml` points to it |
| `synthesis.abc` | How to turn the logic into gates. `config.yaml` points to it |
| `clock_gate.v` | The foundry's cell for the clock gates of the [latches](#latches). `config.yaml` points to it |
| `pdn.tcl` | Only with [SRAM](../README.md#sram): the power grid, joined to the macros. `config.yaml` points to it |
| `stubs/` | Only with SRAM: stand-ins for the macros, for lint, simulation and synthesis. A layout doesn't use them |

The area is an estimate of the finished block, in `estimated_area_mm2`. It holds for the settings in `config.yaml`, and was within 10% of every layout so far.

`estimated_power_mw` is the power at the chosen clock, for a typical chip at 5 V and 25 °C. `busy` is with a random sample on every clock, and `idle` is without samples. Both were within 15% of what [the script for finished layouts](#power) gives, which leaves out glitches, so expect the real power to be somewhat higher.

### Latches

Delay lines of 16 samples or more are made of latches. A flip-flop holds two latches, and the layout has to put a buffer behind nearly every flip-flop of a shift register, so that no sample arrives too soon. These delay lines need little more than one latch for each bit, and no such buffers. `summary.json` says what each delay line is made of.

Two things in the folder belong to them, and your own flow needs both:

- `clock_gate.v` builds their clock gates from the foundry's cell. Synthesis makes such gates for flip-flops, but not for latches.
- The last lines of `fft64.sdc` say how long data may take to reach a latch. The latches are open while the clock is high, but none takes its data from one that opens in the same cycle. Timing analysis can't know that. Without those lines it follows a sample through several latches at once, and reports errors that aren't there. The [simulation with delays](#with-real-delays) needs no such rule. The finished layouts pass it with a clock that is high for only 40% of its period.

`--latches off` uses flip-flops everywhere. Choose it for an FPGA, or if your tools can't handle latches.

### Two FFTs in one chip

If your chip has two different FFTs, add the files that start with `gf180fft_` only once. They are the same in every folder. Two FFTs of the same size and direction also share names such as `fft64`, whatever their other options are. Rename one of them first.

### Run LibreLane

You need Docker. LibreLane downloads the process files on the first run. The 64-point FFT takes about an hour on 4 cores.

```
pip install librelane==3.1.0
python3 -m librelane --dockerized --pdk gf180mcuD --run-tag local build/fft64/config.yaml
python3 scripts/check_layout.py build/fft64/runs/local/final/metrics.json
```

The last command says whether the layout is clean: timing in every corner, design rules, and the match between layout and netlist.

With SRAM, add `--magic build/fft1024/runs/local/*-magic-drc/reports/drc.magic.rpt`. Magic is one of the two tools that check the design rules. Its rules don't fit the inside of the foundry's macros, so it finds thousands of errors there, and this leaves out only those. The other tool, KLayout, uses the foundry's own rules and accepts the macros.

#### Cells that overlap

Now and then LibreLane stops with `detailed placement checks failed`, because a few cells in a crowded spot found no place. Of the clocks and sizes in the table below, only 1024 points in natural order at 50 MHz did so. You don't have to start again:

```
python3 -m gf180fft.nudge build/fft64/runs/local
```

This prints the options for a second run. It starts with the step that stopped and lets it repair a little more than before, so that the cells around the crowded spot end up elsewhere. If it stops there again, repeat this with the new run, `runs/local-nudged`.

#### Antenna errors

About one layout in fifty ends with a message such as `1 KLayout antenna errors found`. A wire on one layer is then so long that it can damage a gate while the chip is made, and LibreLane has no more places for a diode that protects it. You don't have to start again:

```
python3 -m gf180fft.reroute build/fft64/runs/local
```

This blocks a small area on the way of each such wire, near its gate, so that the router has to change to a higher layer there. It prints the options for a second run, which keeps every cell in its place and routes only what the areas touch. All checks run again, in `runs/local-rerouted`.

### Faster clocks

The project's own layouts run at 40 MHz. These clocks gave a clean layout too, with nothing changed but `--clock-mhz`:

| Points | Clock | Slack | Block | Power, busy | Also tried |
| --- | --- | --- | --- | --- | --- |
| 16 | 60 MHz | 1.88 ns | 0.52 mm² | 207 mW | |
| 32 | 60 MHz | 1.10 ns | 0.90 mm² | 327 mW | 65 MHz misses by 0.91 ns |
| 64 | 60 MHz | 1.43 ns | 1.08 mm² | 381 mW | 65 MHz has 0.41 ns left |
| 64, inverse | 60 MHz | 1.36 ns | 1.08 mm² | 383 mW | |
| 64, natural order | 60 MHz | 1.49 ns | 1.26 mm² | 457 mW | |
| 64, words of 8 bits | 60 MHz | 1.89 ns | 0.46 mm² | 168 mW | |
| 64, words of 12 bits | 60 MHz | 1.61 ns | 0.74 mm² | 259 mW | |
| 64, words of 20 bits | 50 MHz | 1.79 ns | 1.47 mm² | 425 mW | 55 MHz has 0.76 ns left |
| 128 | 60 MHz | 1.32 ns | 1.59 mm² | 510 mW | 65 MHz misses by 0.10 ns |
| 256 | 55 MHz | 1.24 ns | 2.02 mm² | 527 mW | 60 MHz misses by 0.09 ns |
| 512 | 55 MHz | 1.21 ns | 3.04 mm² | 668 mW | 60 MHz has 0.12 ns left |
| 1024 | 50 MHz | 0.76 ns | 4.23 mm² | 650 mW | 55 MHz has 0.56 ns left |
| 1024, natural order | 45 MHz | 2.05 ns | 6.88 mm² | 788 mW | 50 MHz has 0.31 ns left, but placement can fail |
| 1024, SRAM | 50 MHz | 0.93 ns | 4.71 mm² | 984 mW | 55 MHz has 0.56 ns left |

Slack is what the slowest path has left in the slowest of the nine corners. It changes by up to 1 ns between two similar layouts, because small differences lead the tools to other gates and wires. So if yours misses its clock by a few tenths of a nanosecond, a slightly different clock may already do. The same can help if placement stops because a few cells still overlap.

Above 40 MHz, the generator chooses faster logic and gives every multiplier a second copy of its input registers. That makes a block 7 to 19% larger. At 1024 points it does so only above 50 MHz, because the slowest paths there are long wires. If a sample and a factor have more than 40 bits together, it does so above 35 MHz at every size. A faster clock takes more power. The project repeats the layouts of this table once a month. For any other clock or option, check your own. The generator warns you if a clock is faster than those in the table.

### What comes out

`build/fft64/runs/local/final/` holds the finished block. Each [release](https://github.com/mbaguero/gf180-fft-gen/releases) has the same files for the layouts that this project builds, so you may not need to run your own.

| File | What it is for |
| --- | --- |
| `gds/fft64.gds` | The layout itself |
| `lef/fft64.lef` | Outline, pins and blocked areas, to place the block in a chip |
| `vh/fft64.vh` | The module's ports, with the power pins |
| `nl/fft64.nl.v` | The netlist, for simulation and timing. `pnl/` holds one with power pins |
| `spef/` | The wires' resistance and capacitance, for timing |
| `sdf/` | The delays of all cells and wires in each corner, to [simulate the netlist](#with-real-delays) |
| `lib/` | Timing at the ports in each corner, for tools that don't use the netlist |
| `metrics.json` | Area, timing and errors, as numbers |
| `power.json` | Only in a release, or after you [estimate the power](#power): the results of that |

### Power

```
PDK_ROOT=<folder with gf180mcuD> python3 scripts/power.py build/fft64/runs/local/final
```

This estimates the power of the finished layout for a typical chip at 5 V and 25 °C, once with a random sample on every clock and once without samples. It simulates the netlist to count how often each pin switches, and includes the wires and the clock tree. The simulation leaves out glitches, which are short extra pulses inside the logic, so expect the real power to be somewhat higher. Weaker signals switch fewer bits and take less.

Without samples, nearly all registers have their clock stopped, so an FFT takes little power while it waits.

The script also checks the block's own power wires. A steady current slowly wears a wire out, so the foundry limits how much each one may carry. The script finds the largest current in the straps, rails and vias while the FFT is busy, and fails if one is over the limit at 125 °C. This assumes that the chip brings power across the block, as [described below](#as-a-finished-block-in-a-chip), and tries several places for the chip's straps. With SRAM it takes 10 minutes or more.

The same check covers the voltage that the wires cost. At 40 MHz, a cell loses at most 5 mV of its 5 V inside the block at every size, so nearly all of the 10% that the slowest corner allows for is left for your chip. The check fails above 50 mV. This is an average over many clocks. The current is much higher right after each clock edge, which the check doesn't show.

### Together with your logic

The [example chip](../examples/chip/README.md) does this. Its core is one layout with an FFT, the logic for the pins and a self-test. Start from a copy of `config.yaml`, `fft64.sdc`, `synthesis.abc` and `clock_gate.v`. Set `DESIGN_NAME` to your top module, add your files to `VERILOG_FILES`, and check `CLOCK_PORT` and `CLOCK_PERIOD`. The other settings were tuned for an FFT alone, so they may not suit your design. With SRAM, also put the FFT's instance name in front of each name under `instances`, as in `u_fft.u_stage0.u_delay`.

### As a finished block in a chip

The [example chip](../examples/chip/README.md#with-a-finished-fft) can take the FFT this way too. Its layout is clean, and it passes wafer.space's precheck. For the general case, see LibreLane's guides to [macros](https://github.com/librelane/librelane/blob/3.1.0/docs/source/usage/using_macros.md) and [power grids](https://github.com/librelane/librelane/blob/3.1.0/docs/source/usage/pdn.md).

1. **Add the block to the chip's settings**, with its files, its place and its power. The block leaves Metal5 free, so the chip's own straps and wires can cross it there.

   ```yaml
   MACROS:
     fft64:
       gds: [dir::fft64/final/gds/fft64.gds]
       lef: [dir::fft64/final/lef/fft64.lef]
       vh: [dir::fft64/final/vh/fft64.vh]
       nl: [dir::fft64/final/nl/fft64.nl.v]
       spef:
         "nom_*": [dir::fft64/final/spef/nom/fft64.nom.spef]
         "min_*": [dir::fft64/final/spef/min/fft64.min.spef]
         "max_*": [dir::fft64/final/spef/max/fft64.max.spef]
       lib:
         "nom_tt_025C_5v00": [dir::fft64/final/lib/nom_tt_025C_5v00/fft64__nom_tt_025C_5v00.lib]
         # and so on for the other eight corners
       instances:
         u_core.u_fft: {location: [500.08, 500.08], orientation: N}
   PDN_MACRO_CONNECTIONS: ["u_core.u_fft VDD VSS VDD VSS"]
   ```

   Move the block by multiples of 0.56 µm, so that its pins stay on the routing tracks.

2. **Bring power across the whole block, not only to its ends.** The block's straps on Metal4 are narrow and need help from straps on Metal5 above them. No part of the block may be farther than 75 µm from a Metal5 strap for VDD, and none farther than that from one for VSS. Straps for each of them every 75 µm, as in wafer.space's template, always do. With power at its two ends only, the straps of a 64-point FFT would carry about twice the foundry's limit at 125 °C.

3. **Give LibreLane both the timing models and the netlist.** Timing repair uses `lib`, and the last check uses `nl` and `spef`. Without them, LibreLane treats the block as a black box and checks no path to or from it.

4. **Ask for more hold margin than usual.** The timing models are a little off. In the example chip, the last check found up to 0.3 ns less slack than the repair had aimed for. So the chip asks for 0.4 ns (`PL_RESIZER_HOLD_SLACK_MARGIN` and `GRT_RESIZER_HOLD_SLACK_MARGIN`).

5. **Hide the block's own clock delay if your outputs are late.** The timing models say how late the FFT's registers get the clock, up to 7 ns. LibreLane then holds back the clock of all other registers by about as much, and those in front of the output pins lose that time. The example chip sets this delay to zero in its copy of the models. [`create.py`](../examples/chip/create.py) shows how. The last check uses the netlist, so it still sees the real delay.

6. **Keep the FFT's signals inside the chip.** At 16 bits it has 71 of them, more than wafer.space's template has pads for. The example chip sends every sample in two halves instead.
