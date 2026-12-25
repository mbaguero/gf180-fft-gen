# gf180-fft-gen

A generator for streaming FFTs on GlobalFoundries' open 180 nm process, GF180MCU.

It writes synthesizable Verilog for forward and inverse transforms from 16 to 1024 points, taking one complex sample per clock. Generated designs match a bit-exact reference model in simulation. These 16-bit FFTs have clean layouts at 40 MHz with the foundry's 5 V cells:

| Points | Block |
| --- | --- |
| 16 | 0.76 mm² |
| 32 | 1.25 mm² |
| 64 | 1.57 mm² |
| 64, results in natural order | 1.81 mm² |

Other sizes, and designs with SRAM, have no clean layout yet, and nothing has been fabricated.

## Generate an FFT

You need Python 3. The generator has no other dependencies.

```
python3 -m gf180fft --points 64 --width 16 --output build/fft64
```

| Option | Default | Meaning |
| --- | --- | --- |
| `--points` | 64 | Power of two from 16 to 1024 |
| `--width` | 16 | Bits in each real and imaginary part, 8 to 24 |
| `--twiddle-width` | 16 | Bits in each twiddle factor, 8 to 24 |
| `--inverse` | off | Generate the inverse transform |
| `--natural-order` | off | Put results in natural order instead of bit-reversed |
| `--sram` | auto | Which delay lines go into [SRAM](#sram): `auto` for those that take less area there, `off` for none, or a number for those of at least that many samples |
| `--clock-mhz` | 40 | Clock target for layout |
| `--output` | required | New or empty folder to write to |

The folder holds the Verilog, LibreLane settings for the foundry's 7-track cells at 5 V, and `summary.json` with the latency, the scaling and what the design costs:

- `complex_multipliers` counts the complex multipliers. Each one is built from four real multipliers.
- `stage_delay_samples` lists the length of each butterfly stage's delay line in samples, in order from input to output.
- `stage_delay_storage` says for each of these delay lines whether it is in `sram` or `flip-flops`.
- `delay_bits` is the number of bits stored in the delay lines of all the butterfly stages together.
- `reorder_bits` is the number of bits stored to put results in natural order, and `reorder_latency_clocks` is the part of the latency that this adds. Both are 0 without `--natural-order`.
- `reorder_delay_samples` and `reorder_delay_storage` describe the delay lines that put results in natural order, in the same way as those of the stages.
- `sram_macros` counts the SRAM macros in the design by name.

## Use the generated module

[docs/integration.md](docs/integration.md) shows how to place an FFT in a chip: its ports, handshakes, reset, flushing, latency, timing and layout, with [an example](examples/fft_autoflush.v). In short:

- Input and output use ready/valid handshakes. When neither side pauses, the FFT takes one sample per clock.
- The first sample after reset starts a frame. Every following group of N samples is one frame.
- `o_first` marks the first result of each frame. Results come out in bit-reversed order unless you choose natural order.
- The last results of a frame leave only as the next frame arrives. Send N zeros to flush the final frame.
- Results are the DFT divided by N. For the inverse transform, that is the usual inverse DFT.
- Results saturate instead of wrapping. Saturation can occur when an input's magnitude exceeds full scale, which needs both of its parts to be large.

A 64-point, 16-bit transform has a signal-to-noise ratio of about 71 dB for random input at 70% of full scale. [baselines/accuracy.json](baselines/accuracy.json) lists the floor each tested configuration must meet.

### Natural order

With `--natural-order`, one more stage reorders the results, using the same handshakes. Result k of each frame is then frequency k, or sample k for the inverse transform. Everything else above still holds, except for the end of the stream:

- `o_first` still marks the first result of each frame, which is result 0 in both orders.
- The added stage holds (√N − 1)² samples when N is an even power of two, and (√(2N) − 1)(√(N/2) − 1) otherwise. That is 49 samples for 64 points and 961 for 1024. Results leave that many samples later, plus one clock.
- It also holds back the end of the stream, so N zeros no longer flush the final frame. Send N − 1 zeros plus that many more. Two frames of zeros are always enough, and keep the input aligned if more frames follow.

### SRAM

A long delay line can take less area in the foundry's 5 V SRAM macros than in flip-flops. The generator compares the two for each delay line, and [gf180fft/sram.py](gf180fft/sram.py) holds the rule. By default it puts only two into SRAM: the 512-sample delay line of a 1024-point FFT and the 511-sample one that natural order adds to it. Results, handshakes and latency are the same either way.

- No layout with SRAM has been run. The folder's settings place the macros and connect them to power, but take them as a starting point.
- The macros come with the process files, not with the generated folder. To lint, synthesize or simulate without them, add the stand-ins in `stubs/`. In a simulation these store data like the macros do, but don't report wrong use.
- To simulate with the foundry's own model instead, delay the macros' inputs, as [tests/sram_models.v](tests/sram_models.v) does. The model reads them until 0.2 ns after the clock edge, when the design's registers have already changed.

## Run the tests

You need Icarus Verilog, Verilator and Python 3.

```
pip install -r requirements.txt
python3 -m pytest -n auto
```

The tests compare generated FFTs with the reference model bit for bit, with random gaps and stalls on both sides, and compare the model with NumPy. They also run on deliberately broken copies of the design and confirm that each bug is caught. FFTs with SRAM run on strict models of the macros, and fail if a macro is used wrongly even when the results are right.

Three building blocks are also proven correct by a solver, however long they run:

- The handshake register that ends each butterfly stage never loses, repeats or reorders data, whatever the pattern of valid and ready. This is proven for every sample width. [formal/slice_proof.v](formal/slice_proof.v) states exactly what is proven.
- The delay line inside each butterfly stage returns every sample, unchanged, after exactly the set number of accepted samples. This is proven for delays of up to 64 samples at every sample width, and for the longer ones, up to 512, at the default width of 16 bits. The delay lines for natural order have other lengths. Those are proven at the default width up to 127 samples, and the longer ones (254, 255 and 511) are not proven. [formal/delay_proof.v](formal/delay_proof.v) states exactly what is proven.
- The SRAM delay line does the same as the flip-flop one from the moment that, after a reset, as many samples have arrived as it holds. It never reads and writes its memory at once, and never reads what it has not written. This is proven for the seven longest delays an FFT can hold (127, 128, 254, 255, 256, 511 and 512 samples) at every sample width, for any memory that keeps what is written to it. Shorter ones, which `--sram` can ask for, and the wiring to the foundry's macros are tested by simulation. [formal/sram_delay_proof.v](formal/sram_delay_proof.v) states exactly what is proven.

The rest of the design is tested by simulation only.

## Build a layout

You need Docker. LibreLane downloads the process files on the first run. This builds the multiplier:

```
pip install librelane==3.1.0
python3 -m librelane --dockerized --pdk gf180mcuD --run-tag local layout/multiplier/config.yaml
python3 scripts/check_layout.py layout/multiplier/runs/local/final/metrics.json
```

A generated FFT comes with its own `config.yaml`, so it builds the same way. [The integration guide](docs/integration.md#layout) shows how, and what comes out.

## How changes merge

Every pull request runs lint, simulation, layout and a simulation of the finished netlist. A layout also fails when its block or its cells are more than 5% larger than [baselines/area.json](baselines/area.json) records. If a design has a good reason to grow, record its new area there. Changes to the checks themselves, and to recorded values, also need the owner's approval.

Each night, a longer run tests random sizes and widths, and lays out the FFTs in the table above that pull requests don't. To replay the random tests, use the seed they printed:

```
python3 scripts/nightly.py --seed 123 --count 42
```

[BACKLOG.md](BACKLOG.md) lists what comes next, and `agents/` holds the instructions for the agents that work on it.

## License

Apache-2.0. The SRAM models in `tests/vendor` are GlobalFoundries' own, under the same license.
