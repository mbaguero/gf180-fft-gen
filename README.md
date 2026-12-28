# gf180-fft-gen

A generator for streaming FFTs on GlobalFoundries' open 180 nm process, GF180MCU.

It writes synthesizable Verilog for forward and inverse transforms from 16 to 1024 points, taking one complex sample per clock. Version 1.0.0 is [released](#finished-layouts-to-download), with the finished layouts. Generated designs match a bit-exact reference model in simulation. These FFTs have clean layouts at 40 MHz with the foundry's 5 V cells. They work with 16 bits unless the table says otherwise:

<!-- table: layouts -->
| Points | Block (mm²) | Size (mm) | Setup slack (ns) | Hold slack (ns) |
| --- | --- | --- | --- | --- |
| 16 | 0.44 | 0.54 × 0.82 | 2.35 | 0.28 |
| 32 | 0.76 | 0.71 × 1.07 | 2.31 | 0.26 |
| 64 | 0.94 | 0.79 × 1.19 | 2.87 | 0.27 |
| 64, 24 bits | 1.80 | 1.09 × 1.65 | 1.14 | 0.21 |
| 64, natural order | 1.13 | 0.86 × 1.30 | 2.56 | 0.25 |
| 128 | 1.39 | 0.96 × 1.45 | 2.15 | 0.23 |
| 256 | 1.82 | 1.10 × 1.66 | 2.37 | 0.26 |
| 512 | 2.77 | 1.36 × 2.05 | 2.36 | 0.23 |
| 1024 | 4.21 | 1.67 × 2.52 | 2.25 | 0.21 |
| 1024, SRAM | 4.71 | 1.84 × 2.56 | 2.44 | 0.23 |
| 1024, natural order | 6.87 | 2.14 × 3.22 | 2.16 | 0.18 |
| 1024, natural order, SRAM | 7.71 | 1.84 × 4.19 | 2.36 | 0.16 |
<!-- end -->

Clean means that a layout passed every [check](#how-designs-are-checked). Slack is the time it has to spare in the worst of [nine corners](#layout-results). Those marked SRAM keep their longest delay lines in the foundry's [SRAM macros](#sram), and all others use only cells. [Faster clocks](docs/integration.md#faster-clocks) are possible too. An [example chip](#an-example-chip) around the 64-point FFT is clean too. Nothing has been fabricated yet.

<p align="center"><img src="docs/figures/layout.svg" width="640" alt="Two maps of the finished 64-point FFT. The first colors each cell by its pipeline stage: two large areas for the rotators R1 and R2, and six smaller ones for the butterfly stages B1 to B6. The second colors each cell by its function."></p>

**Figure 1.** The finished layout of the 64-point FFT, with every cell in its place. (a) The cells of each stage of the [pipeline](#the-pipeline). A gate counts to the stage that it drives. (b) What the cells are for. Filler is left blank.

**Contents:** [Generate an FFT](#generate-an-fft) · [Use the generated module](#use-the-generated-module) · [How it works](#how-it-works) · [How designs are checked](#how-designs-are-checked) · [Layout results](#layout-results) · [An example chip](#an-example-chip) · [Milestones](#milestones) · [How changes merge](#how-changes-merge) · [Figures and tables](#figures-and-tables) · [References](#references) · [License](#license)

## Generate an FFT

You need Python 3.11 or newer. The generator has no other dependencies. This installs [version 1.0.0](https://github.com/mbaguero/gf180-fft-gen/releases/tag/v1.0.0) and generates a 64-point FFT:

```
pip install https://github.com/mbaguero/gf180-fft-gen/releases/download/v1.0.0/gf180fft-1.0.0-py3-none-any.whl
gf180fft --points 64 --width 16 --output build/fft64
```

For the latest state of the generator, which this page describes, install `git+https://github.com/mbaguero/gf180-fft-gen` instead. In a copy of this repository, `python3 -m gf180fft` does the same without installing anything.

| Option | Default | Meaning |
| --- | --- | --- |
| `--points` | 64 | Power of two from 16 to 1024 |
| `--width` | 16 | Bits in each real and imaginary part, 8 to 24 |
| `--twiddle-width` | 16 | Bits in each twiddle factor, 8 to 24 |
| `--inverse` | off | Generate the inverse transform |
| `--natural-order` | off | Put results in natural order instead of bit-reversed |
| `--sram` | auto | Which delay lines go into [SRAM](#sram): `auto` for those that take less area there, `off` for none, or a number from 5 up for those of at least that many samples |
| `--latches` | auto | What the other long delay lines are made of: `auto` for [latches](#a-delay-line), or `off` for flip-flops, which suit an FPGA |
| `--clock-mhz` | 40 | Clock target for layout. Faster clocks need [faster, larger logic](#word-length-and-clock), and the generator warns about those that no layout has met so far |
| `--output` | required | New or empty folder to write to |

The folder holds the Verilog, a testbench, LibreLane settings and timing constraints for the foundry's 7-track cells at 5 V, and `summary.json` with the latency, the scaling, the accuracy and what the design costs:

- `snr_db` is the signal-to-noise ratio of the results in dB, [measured](#accuracy) with the reference model.
- `estimated_area_mm2` is an estimate of the finished layout's area with the folder's settings. It was within 10% of every layout so far.
- `estimated_power_mw` is an estimate of the power at the chosen clock, with a random sample on every clock (`busy`) and without samples (`idle`). Both were within 15% of the [results for finished layouts](#power).
- `complex_multipliers` counts the complex multipliers. Each one is built from [three real multipliers](#a-rotator).
- `stage_delay_samples` lists the length of each butterfly stage's delay line in samples, in order from input to output.
- `stage_delay_storage` says what each of these delay lines is made of: `latches`, `flip-flops` or `sram`.
- `delay_bits` is the number of bits stored in the delay lines of all the butterfly stages together.
- `reorder_bits` is the number of bits stored to put results in natural order, and `reorder_latency_clocks` is the part of the latency that this adds. Both are 0 without `--natural-order`.
- `reorder_delay_samples` and `reorder_delay_storage` describe the delay lines that put results in natural order, in the same way as those of the stages.
- `sram_macros` counts the SRAM macros in the design by name.

## Use the generated module

[docs/integration.md](docs/integration.md) shows how to place an FFT in a chip: its ports, handshakes, reset, flushing, latency, timing and layout, with [an example](examples/fft_autoflush.v). The [example chip](#an-example-chip) is a whole design around one. In short:

- Input and output use ready/valid handshakes. When neither side pauses, the FFT takes one sample per clock.
- The first sample after reset starts a frame. Every following group of N samples is one frame.
- `o_first` marks the first result of each frame. Results come out in bit-reversed order unless you choose natural order.
- The last results of a frame leave only as the next frame arrives. Send N zeros to flush the final frame.
- Results are the DFT divided by N. For the inverse transform, that is the usual inverse DFT.
- Results saturate instead of wrapping. Saturation can occur when an input's magnitude exceeds full scale, which needs both of its parts to be large.
- Long delay lines are made of [latches](#a-delay-line). If you lay out the FFT with your own scripts, they need [two more files](docs/integration.md#latches) from the generated folder.
- The testbench in `test/` checks the FFT against results of the reference model. [Two commands](docs/integration.md#simulate-the-fft) run it in Icarus Verilog.

[How it works](#how-it-works) explains the stages behind these rules, and how [accurate](#accuracy) the results are.

### Natural order

With `--natural-order`, one more stage reorders the results, using the same handshakes. Result k of each frame is then frequency k, or sample k for the inverse transform. Everything else above still holds, except for the end of the stream:

- `o_first` still marks the first result of each frame, which is result 0 in both orders.
- The added stage holds (√N − 1)² samples when N is an even power of two, and (√(2N) − 1)(√(N/2) − 1) otherwise. That is 49 samples for 64 points and 961 for 1024. Results leave that many samples later, plus one clock.
- It also holds back the end of the stream, so N zeros no longer flush the final frame. Send N − 1 zeros plus that many more. Two frames of zeros are always enough, and keep the input aligned if more frames follow.

### SRAM

Delay lines can also go into the foundry's 5 V SRAM macros. The generator does that for each one that takes less area there, and [gf180fft/sram.py](gf180fft/sram.py) holds the rule. Up to 1024 points, [latches](#a-delay-line) always take less area, so you only get SRAM if you ask for it. For example, `--sram 512` puts the longest delay line of a 1024-point FFT into SRAM. With `--latches off`, the generator chooses that by itself. Results, handshakes and latency are the same either way.

- That 1024-point FFT has a clean layout, which passes the same [checks](#how-designs-are-checked) as all others. It is 12% larger than the one with latches and takes 50% more power. [Latches or SRAM](#latches-or-sram) shows both.
- In natural order, `--sram 480` puts two delay lines into SRAM, of 512 and 511 samples. That layout is clean too. It is also 12% larger than the one with latches, and takes 68% more power.
- No other design with SRAM has been laid out regularly. For those, take the folder's settings as a starting point.
- The macros come with the process files, not with the generated folder. To lint, synthesize or simulate without them, add the stand-ins in `stubs/`. In a simulation these store data like the macros do, but don't report wrong use.
- To simulate with the foundry's own model instead, delay the macros' inputs, as [tests/sram_models.v](tests/sram_models.v) does. The model reads them until 0.2 ns after the clock edge, when the design's registers have already changed.

## How it works

### The algorithm

An FFT of N points turns every frame of N samples x into N results X:

```math
X[k] = \frac{1}{N} \sum_{n=0}^{N-1} x[n] \, W_N^{nk}, \qquad W_N = e^{-2\pi j/N}
```

The generator uses the radix-2² algorithm of He and Torkelson [[1]](#references). One step of it turns a transform of N points into four of N/4 points. Write k as k₁ + 2k₂ + 4k₃, where k₁ and k₂ are 0 or 1. Then

```math
\begin{aligned}
X[k] &= \frac{1}{N} \sum_{n=0}^{N/4-1} c[n] \, W_N^{n(k_1+2k_2)} \, W_{N/4}^{nk_3} \\
c[n] &= a[n] + (-1)^{k_2} (-j)^{k_1} \, b[n] \\
a[n] &= x[n] + (-1)^{k_1} \, x[n + N/2] \\
b[n] &= x[n + N/4] + (-1)^{k_1} \, x[n + 3N/4]
\end{aligned}
```

Computing a and b takes one column of butterflies, which only add and subtract. Computing c from them takes a second one. The −j in between needs no multiplier, because it only swaps the real and imaginary parts and changes a sign. That leaves one true multiplication after every two columns, as in a radix-4 FFT, but with the simpler butterflies of radix 2.

<p align="center"><img src="docs/figures/signal-flow.svg" width="640" alt="Signal-flow graph of a 16-point FFT with four columns of butterflies, minus-j factors before the second and fourth, and nine twiddle factors between the second and third."></p>

**Figure 2.** Every step of a 16-point FFT. B1 to B4 are columns of butterflies. Each one takes two lines, and puts the sum on the upper one and the difference on the lower one. The boxes multiply by −j, or by a power of W = W₁₆. The results come out in bit-reversed order.

### The pipeline

Samples arrive one at a time, so each column of Figure 2 becomes one stage of a pipeline that all samples pass through. This arrangement is known as single-path delay feedback.

<p align="center"><img src="docs/figures/pipeline.svg" width="640" alt="Block diagram of the 64-point pipeline in three rows: an input register, B1, B2 and R1, then B3, B4 and R2, then B5, B6 and an optional stage for natural order. Delay lines of 32, 16, 8, 4, 2 and 1 samples feed back around the butterflies."></p>

**Figure 3.** The 64-point pipeline. Each row is one radix-2² step, and the colors are those of Figure 1a. On top of each stage is its delay line, or the [table](#a-rotator) that its factors come from. Below it are the clocks that it adds to the latency.

- **A register** takes in each sample. In a layout, inputs need buffers that keep them steady until after the clock edge, and the first stage would leave no time for those.
- **Butterfly stages** (B1 to B6) keep the first sample of each pair in a delay line until the second one arrives. All delay lines together hold N − 1 samples.
- **Rotators** (R1 and R2) are the complex multipliers. Each one gets its factors from [a small table](#a-rotator).
- **Natural order** is an optional last stage. It sorts the results with the smallest possible memory [[2]](#references).

<!-- table: sizes -->
| Points | Rotators | Latency (clocks) | In natural order |
| --- | --- | --- | --- |
| 16 | 1 | 26 | 36 |
| 32 | 2 | 49 | 71 |
| 64 | 2 | 82 | 132 |
| 128 | 3 | 153 | 259 |
| 256 | 3 | 282 | 508 |
| 512 | 4 | 545 | 1011 |
| 1024 | 4 | 1058 | 2020 |
<!-- end -->

The latency counts from a frame's first sample going in to its first result coming out. It is N − 1 clocks for the delay lines, plus all the clocks in Figure 3. After that, a frame takes N clocks, so the 64-point FFT finishes one every 1.6 µs at 40 MHz.

### A butterfly stage

<p align="center"><img src="docs/figures/butterfly.svg" width="640" alt="Data flow of a butterfly stage. In the first half of a block, new samples enter the delay line and old differences leave. In the second half, sums leave and differences enter the delay line."></p>

**Figure 4.** One butterfly stage. Its delay line of D samples splits the stream into blocks of 2D. (a) In the first half, the samples a go into the delay line, and the differences of the last block leave it. (b) In the second half, each b meets its a. The sum leaves at once, and the difference takes the place of a. Stages B2, B4 and B6 also multiply b by −j, in every second block. The second register at the output is a spare one for [stalls](#handshakes).

Sums and differences are halved and rounded before they are stored or sent, so the delay line is no wider than the samples. Rounding half to even takes no extra adder. The one that forms the sum also adds 1 before the last bit is dropped, which rounds a half up. If there was a half, clearing the last bit of the result then gives the even neighbor. Only the largest possible difference doesn't fit after that, and it saturates.

### A delay line

The simplest delay line is a shift register, in which every sample moves on at every step. Each bit then takes a flip-flop, which consists of two latches. In a layout, nearly every one of these flip-flops also needs a buffer, so that data doesn't arrive too soon.

A single latch can hold a bit too, but it passes on its input for as long as it is open. So it can take a new sample only once its own has moved on. Delay lines of 16 samples or more work that way: they are made of latches, and a few of those are always free. Yang [[3]](#references) builds shift registers on a similar idea.

<p align="center"><img src="docs/figures/delay.svg" width="640" alt="Two snapshots of a delay line with six rows and three columns of latches between two registers. Each time a sample comes in, one latch in each column takes a sample from the column before it, and the latch that this sample leaves becomes free. The free latches move down by one row."></p>

**Figure 5.** A delay line of 16 samples. Each box stands for one latch per bit of a sample, and the numbers count the samples. (a) Sample 19 comes in, 14 and 9 move on by one stage, and 4 leaves. That frees one box in each stage. (b) Samples 20, 15 and 10 take those boxes, and 5 leaves. All other samples stay where they are.

Only the latches that take a sample open, in the first half of a clock cycle, and none of them takes it from another open one. So no sample can slip through two latches at once, and the buffers aren't needed. The number of rows is the one that takes the least area. For 256 samples, that is 18 rows in 15 stages. Besides the registers at both ends, each bit then takes 270 latches instead of the 512 in a shift register, and each sample moves 15 times instead of 256. A line of more than 256 samples has four copies of the register at its input, each for a quarter of the rows. A single one would need many buffers to reach them all.

At 512 points, this takes 18% off the area of all cells. The delay lines become 24% smaller, and the buffers that repair adds to the layout 63%. The FFT also takes less than half the [power](#power). Shorter delay lines stay shift registers, because the rows would cost more than they save.

### A rotator

A rotator multiplies each sample x by a twiddle factor W. Written out, this takes four real multiplications, but the two results can share one of them [[4]](#references). With x = xᵣ + jxᵢ and W = wᵣ + jwᵢ:

```math
\begin{aligned}
\mathrm{Re}(xW) &= (x_r + x_i) \, w_r - x_i \, (w_i + w_r) \\
\mathrm{Im}(xW) &= (x_r + x_i) \, w_r + x_r \, (w_i - w_r)
\end{aligned}
```

<p align="center"><img src="docs/figures/rotator.svg" width="640" alt="Data flow of a rotator. The sum of the two parts of x is multiplied by the real part of W. The two parts of x are also multiplied by the difference and the sum of W's parts. Two adders combine the three products, and both results are rounded and saturated."></p>

**Figure 6.** One rotator, with the clocks that each step takes. The shaded values are made from the two parts of W, and the product in the middle goes into both results.

A multiplier takes far more area than an adder, so this saves more than the added adders cost. Each multiplier cuts one operand into two pieces and the other into four, multiplies every pair of pieces in one clock, and adds the eight products in two more. No step then takes longer than a clock, even with slow transistors. All bits are kept until the end, so the results are exactly those of the four-multiplier form.

A table could hold the factor of each sample. But factors are cosines and sines, and every eighth of the circle has the same ones as the first, in another order or with other signs. So for blocks of N samples, a rotator stores the cosine and sine of only N/8 + 1 angles, and makes all its factors from these. Hasan and Arslan [[5]](#references) describe such a method.

<p align="center"><img src="docs/figures/twiddle.svg" width="640" alt="On the left, the factors of a 64-sample block as points on the unit circle. The nine points of the first eighth are marked as stored. Lines lead to the factor with exponent 6 among them, and to those with exponents 10, 22, 26 and 42, which have the same cosine and sine in another order or with other signs. On the right, the three steps of finding a factor."></p>

**Figure 7.** Where the factors come from. (a) All factors that a rotator needs for blocks of 64 samples, as powers of W = W₆₄. Only the dark ones are stored. The lines show five that share one entry of the table, where c and s are the cosine and the sine of 6/64 of a turn. (b) How to find a factor, with one clock for each box. Sample n in the four quarters of a block needs a turn by 0, 2n, n and 3n steps, and 64 steps make a full turn.

The rotator starts on a factor two samples before it needs it, so these steps add nothing to the latency. Compared with a full table, this saves 1 to 3% of the cells from 128 points up. Below that, the added logic takes as much area as the smaller table saves.

### Handshakes

The links between the stages use the same `valid` and `ready` signals as the FFT's own input and output. A sample moves on at each clock edge where both are high. Stages count samples and not clocks, so pauses on either side can't mix up a frame.

<p align="center"><img src="docs/figures/handshake.svg" width="640" alt="Chart of ten links over 64 clocks. A gap of 4 clocks moves from the input down to the output with the data. A stall of 12 clocks starts at the output and reaches the input 6 clocks later."></p>

**Figure 8.** A simulation of the 64-point FFT in full flow. The sender pauses for 4 clocks from clock 4, and the receiver for 12 clocks from clock 36. The gap moves on with the data. The stall moves the other way, one clock later at each butterfly stage, and reaches the input after 6 clocks. No sample is lost.

Each butterfly stage ends in a register with room for one more sample, so its `ready` depends only on its own flip-flops. A rotator has no such register, but passes `ready` on through a single gate. A stall therefore never has to cross the whole pipeline within one clock, and the pipeline still takes a sample on every clock. Carloni et al. [[6]](#references) call such a register a relay station, and show that a smaller one would halve the speed.

### Accuracy

Every butterfly halves its result, so samples never outgrow their word, and the output is the transform divided by N. Halving and multiplying both round half to even, and then saturate. Factors have two integer bits, so that 1.0 is exact.

<p align="center"><img src="docs/figures/accuracy.svg" width="640" alt="Line chart of signal-to-noise ratio against transform size for 8, 12, 16, 20 and 24 bits. All lines fall by 3 dB per doubling. At 16 bits they go from 77 dB at 16 points to 59 dB at 1024."></p>

**Figure 9.** Signal-to-noise ratio of the reference model against NumPy's floating-point FFT, for random samples at 70% of full scale. The factors are as wide as the samples.

A 64-point FFT with 16 bits reaches about 71 dB. Doubling the size costs 3 dB, because each stage halves the power of such a signal but adds as much rounding noise as the others. Each extra bit gains 6 dB, but only if the factors grow as well: with the default 16-bit factors, a 24-bit FFT reaches 89 to 98 dB instead of 107 to 125 dB. So raise `--twiddle-width` together with `--width`. Oppenheim and Weinstein [[7]](#references) review these effects.

`summary.json` gives this ratio for each generated FFT. [baselines/accuracy.json](baselines/accuracy.json) lists the floor that each tested configuration must meet.

## How designs are checked

<p align="center"><img src="docs/figures/checks.svg" width="640" alt="Flow from the generator to Verilog, LibreLane and the layout. Proofs and simulation check the Verilog. Sign-off and a second simulation check the layout. One more proof compares the layout's netlist with the Verilog. Both simulations compare with the reference model, which NumPy checks."></p>

**Figure 10.** The way from the generator to a finished layout, with the checks (blue) that every pull request runs.

- **The reference model** ([model/fft.py](model/fft.py)) computes with the same integers as the hardware, but works on whole frames and shares no structure with the Verilog. Tests hold its accuracy to that of NumPy.
- **Simulations** compare every result with the model, bit for bit, with random gaps and stalls on both sides. They also run on deliberately broken copies of the design and confirm that each bug is caught. FFTs with SRAM run on strict models of the macros, and fail if a macro is used wrongly even when the results are right.
- **Long streams** look for errors that only a rare value or a rare pattern of pauses would show. Each night, two designs of every size get 64 million samples each, which is a million frames at 64 points. One has the generator's defaults, and the other random options. A third of the frames hold noise, a third only the largest and smallest values, and a third a single tone. Every result must match the model.
- **Sign-off** accepts a layout only without a single violation of timing, slew or capacitance in any corner, of the design rules, or of the antenna rules. Its wiring must also match the netlist, and its area must stay close to [the recorded one](#how-changes-merge). The capacitance limit is 0.2 pF, far below what the foundry allows. Only clock buffers and clock gates may go up to the foundry's limits, so that the clock tree needs few buffers. There is one exception: Magic, one of the two tools that check the design rules, reports errors inside the foundry's own bond pads and SRAM macros. KLayout, with the foundry's rules, accepts both, so these errors are left out.
- **The power wires** have a check of their own. A steady current slowly carries away the metal of a wire that is too thin for it, which is called electromigration [[8]](#references). So no strap, rail or via may carry more current than the foundry allows at 125 °C, even with a new sample on every clock. The current depends on where the chip's own straps [cross the block](docs/integration.md#as-a-finished-block-in-a-chip), so the check tries 5 positions for them, or 15 with SRAM, and counts the worst. The largest current is then 31 to 49% of the limit in the layouts without SRAM, and 61% in those with it. The wires also have some resistance, so the cells get a little less than the 5 V outside. On average over many clocks, no cell may lose more than 50 mV that way, and in all these layouts none loses more than 5 mV.
- **The finished netlist** is simulated as well, on an impulse at each position, 100 random frames and 100 frames of extreme values, with random pauses. Again, every bit must match the model.
- **A proof** covers what a simulation can't, which is all possible samples. The netlist and the Verilog both consist of registers with logic between them. [gf180fft/prove.py](gf180fft/prove.py) first finds out which registers of the two belong together. Then it shows that from every state in which these agree, they get the same next values, and that all outputs are the same too. So the two stay in step however long they run. Van Eijk [[9]](#references) describes this principle. In the 64-point FFT of release 1.0.0, it takes 4,474 comparisons and half a minute. The other 12 FFTs of that release passed as well, and so did the example chip. The proof knows nothing of time, which the next two checks look at. [The integration guide](docs/integration.md#prove-the-netlist) shows how to repeat it.
- **Real delays** come on top in two more simulations of the finished netlist, which take the delay of every cell and wire from the layout. The first one runs in all [nine corners](#layout-results). Data that reaches a register, a latch or a clock gate too late or too soon counts as an error. Sign-off trusts the design's own timing rules, such as the one for the latches, and this check doesn't need them.
- **The standard way to simulate delays** is the second one. It uses the foundry's own models of the cells, and `$sdf_annotate`, the Verilog command that reads delays from a file in the Standard Delay Format (SDF) [[10]](#references). It runs in the slowest and the fastest corner, and [the integration guide](docs/integration.md#with-real-delays) shows how to repeat it. To show that both simulations notice errors, the same netlist must fail in each of them with a clock 1.5 times as fast.

<p align="center"><img src="docs/figures/arrivals.svg" width="640" alt="Two bar charts of when data changes between two clock edges, 25 nanoseconds apart. In the slowest corner, the changes spread from 1.49 to 20.0 nanoseconds after the edge, most of them before 10 nanoseconds, and leave 5.0 to spare. In the fastest corner, they lie between 0.63 and 6.2 nanoseconds, and leave 18.8 to spare."></p>

**Figure 11.** When data reaches the 2,604 flip-flops of the finished 64-point FFT, in a simulation with real delays at 40 MHz. The bars show the share of all changes at their data inputs in each quarter of a nanosecond, over two frames without pauses.

Figure 11 shows what such a simulation sees. Data must stay for a moment after the clock edge that stores it, and the next data must arrive before the next edge. In the slowest corner, the last change comes 5.0 ns before that edge. Sign-off counts only 2.87 ns of slack there, because it goes further than any simulation: it takes the slowest path through the gates, even if no data in these frames uses it. It also adds the time that the flip-flop itself needs, and margins for the clock and for every delay. In the fastest corner, data arrives about three times as fast, so the danger there is a change that comes too soon. The first one comes 0.63 ns after the edge, and sign-off, again stricter, finds 0.27 ns of slack.

A solver also proves that the building blocks do what they should. It covers every possible input, with any pattern of pauses and resets, and it must find the mistake in deliberately broken copies too. The file behind each link states exactly what is proven. Four blocks are proven correct however long they run:

- **The [handshake register](formal/slice_proof.v)** that ends each butterfly stage never loses, repeats or reorders data. This is proven for every sample width.
- **A delay line** of [flip-flops](formal/delay_proof.v) or [latches](formal/latch_delay_proof.v) returns every sample, unchanged, after exactly the set number of accepted samples. In butterfly stages, this is proven at every sample width for up to 64 samples, and at the default width of 16 bits for the longer ones, up to 512. The delay lines for natural order have other lengths. Those are proven at 16 bits, but the ones of 254, 255 and 511 samples only with latches. No latch opens together with the one that it takes its sample from.
- **The [SRAM delay line](formal/sram_delay_proof.v)** does the same from the moment that, after a reset, as many samples have arrived as it holds. It never reads and writes its memory at once, and never reads what it has not written. This is proven for the seven longest delays an FFT can hold (127, 128, 254, 255, 256, 511 and 512 samples) at every sample width, for any memory that keeps what is written to it. Shorter ones, which `--sram` can ask for, and the wiring to the foundry's macros are tested by simulation.
- **The stage for [natural order](formal/reorder_proof.v)** puts every result in its right place. This is proven for every size of FFT, and for any delay line that does what the proofs above say.

The parts that calculate are proven for the first 8 to 20 clocks after power-up:

- **A [butterfly stage](formal/butterfly_proof.v)** gives the right sums and differences in the right order. This is proven for a delay of one sample at every sample width, and for a delay of two samples of 3 bits.
- **A [rotator](formal/rotator_proof.v)** gives the exact products, rounded, in the right order. Large multipliers are too much for the solver, so this is proven for samples of 3 bits and any factors of 4 bits, with and without the second registers for [faster clocks](#word-length-and-clock). The [rounding](formal/round_proof.v) after them is also proven on its own, for every sample width.

Everything else is tested by simulation only, such as multipliers at full width and the way the stages are connected. For the factors, [this test](tests/test_twiddle.py) is complete: it compares each one that a rotator can use with the model, for every size of block and every width.

### Run the tests

You need Icarus Verilog, Verilator and Python 3.

```
pip install -r requirements.txt
python3 -m pytest -n auto
```

## Layout results

LibreLane [[11]](#references) turns the Verilog into a finished block of cells from the open process files [[12]](#references), with no manual steps. It checks timing in nine corners: slow, typical and fast transistors, each with slow, typical and fast wires. The slow transistors are at 125 °C and 4.5 V, and they limit the clock. The fast ones are at −40 °C and 5.5 V.

<p align="center"><img src="docs/figures/area.svg" width="640" alt="Bars for each finished layout that divide the cells' area into delay lines, other registers, logic gates, clock tree and repair buffers. The share of the delay lines grows from 8% at 16 points to 57% at 1024 points, and to 66% with natural order. Logic gates take the most up to 256 points. In the two layouts with SRAM, the macros take 38 and 45%, and the other delay lines 25 and 29%. More bars show the total, from 0.29 to 5.24 square millimeters."></p>

**Figure 12.** What the cells and SRAM macros of each finished layout are for. Cells without a function in the circuit, such as filler, are left out, so the areas are smaller than those of the blocks above.

Up to 256 points, logic takes the most area. In the 64-point FFT, the two rotators alone fill about half of the area in Figure 12, and all delay lines together about a sixth. But the delay lines double with the size, while the logic mostly follows the number of stages. From 16 to 1024 points, the area of the delay lines becomes 69 times as large, and that of the logic gates only 4 times. At 1024 points, the delay lines take more than half of the area, and natural order nearly doubles them. [Figure 14](#word-length-and-clock) shows what the word length does.

<p align="center"><img src="docs/figures/progress.svg" width="640" alt="Bars for each version of the 64-point layout. The block shrinks from 2.07 to 0.94 square millimeters. Setup slack was minus 0.72 nanoseconds in the first try and is positive in all others."></p>

**Figure 13.** The 64-point layout after each pull request that set out to improve it, with the slack of the worst corner. The first try missed its timing (gray). All others are clean.

- [#5](https://github.com/mbaguero/gf180-fft-gen/pull/5) gave timing repair and the clock tree more margin, which made the first layout clean.
- [#8](https://github.com/mbaguero/gf180-fft-gen/pull/8) stopped the clock of registers that hold their value, instead of using a multiplexer for each bit. The block became 24% smaller.
- [#18](https://github.com/mbaguero/gf180-fft-gen/pull/18) widened the hold margin, and repeats the antenna repair on the final routes.
- [#19](https://github.com/mbaguero/gf180-fft-gen/pull/19) gave layout repair the real resistance of the wires in each corner. The process files give all corners the values of the fastest wires.
- [#22](https://github.com/mbaguero/gf180-fft-gen/pull/22) took a real multiplier out of each rotator, and a register and a clock out of each butterfly stage. It also sized the gates for 40 MHz instead of for the highest speed. The block became 32% smaller.
- [#24](https://github.com/mbaguero/gf180-fft-gen/pull/24) stops the clock of idle registers, which [saves power](#power).
- [#29](https://github.com/mbaguero/gf180-fft-gen/pull/29) shortened the slowest paths, and keeps about a third of each clock free for the wires, which synthesis can't see. That made 512 points and 24 bits possible at 40 MHz. This block became 1.5% larger.
- [#32](https://github.com/mbaguero/gf180-fft-gen/pull/32) spreads the wires over more metal layers, so that fewer of them take detours. It also leaves out weak gates and uses smaller clock buffers. This makes clean layouts more reliable.
- [#33](https://github.com/mbaguero/gf180-fft-gen/pull/33) makes long delay lines of [latches](#a-delay-line), and packs the cells more densely. The block became 14% smaller.
- [#39](https://github.com/mbaguero/gf180-fft-gen/pull/39) stores fewer [factors](#a-rotator), which helps only larger FFTs. It also asks the timing repair for more slack, because the final wires use some of it up. At 1024 points in natural order, 1.67 ns are left instead of 0.66. With 24 bits, the multipliers were too slow for that until [#47](https://github.com/mbaguero/gf180-fft-gen/pull/47).
- [#43](https://github.com/mbaguero/gf180-fft-gen/pull/43) makes the block's power straps twice as wide, because the stricter check of the [power wires](#how-designs-are-checked) found 95% of the allowed current in them. Now it is 48%. It also shortens paths in the butterflies and rotators, so that faster clocks have a clean layout.
- [#50](https://github.com/mbaguero/gf180-fft-gen/pull/50) aims for more hold slack, because data that comes too soon is an error at any clock. It rose from 0.13 to 0.19 ns here, and the cells became 1% larger.
- [#57](https://github.com/mbaguero/gf180-fft-gen/pull/57) does so once more, for 0.27 ns here and another 1% of cells. No FFT on this page has less than 0.16 ns of hold slack now.

### Power

An FFT takes most of its power while samples arrive. Without them, it takes only a small part of that:

<!-- table: power -->
| Points | Busy (mW) | Idle (mW) | Energy per frame (nJ) |
| --- | --- | --- | --- |
| 16 | 116 | 6 | 46 |
| 32 | 183 | 10 | 146 |
| 64 | 219 | 12 | 350 |
| 64, 24 bits | 409 | 15 | 654 |
| 64, natural order | 272 | 15 | 435 |
| 128 | 293 | 17 | 938 |
| 256 | 341 | 20 | 2182 |
| 512 | 428 | 25 | 5478 |
| 1024 | 512 | 30 | 13107 |
| 1024, SRAM | 770 | 41 | 19712 |
| 1024, natural order | 701 | 44 | 17946 |
| 1024, natural order, SRAM | 1180 | 57 | 30208 |
<!-- end -->

These are estimates for a typical chip at 40 MHz, 5 V and 25 °C, and not measurements. Busy means a random sample on every clock, and idle means none. [scripts/power.py](scripts/power.py) simulates the finished netlist to count how often each pin switches. OpenSTA turns that into power, with the wires and the clock tree of the layout. The simulation leaves out glitches, which are short extra pulses inside the logic, so the real power is somewhat higher.

An idle FFT saves power because nearly every register loads only when a new sample arrives. Synthesis puts a clock gate in front of such registers, which stops their clock the rest of the time. [A test](tests/test_idle.py) makes sure that these clocks really stand still. Before [#24](https://github.com/mbaguero/gf180-fft-gen/pull/24), the delay lines already worked this way, but most other registers loaded on every clock. By an estimate before layout, that change took an idle 64-point FFT from 49 to 7 mW.

A busy FFT saves power because long delay lines are made of [latches](#a-delay-line), in which each sample moves only a few times. When [#33](https://github.com/mbaguero/gf180-fft-gen/pull/33) introduced them, 256 points went from 603 to 332 mW, and 512 points from 1030 to 435 mW.

### Word length and clock

<p align="center"><img src="docs/figures/word-length.svg" width="640" alt="Two bar charts of the 64-point FFT with 8, 12, 16, 20 and 24 bits, whose signal-to-noise ratios are 23, 47, 71, 95 and 119 dB. The area of the cells grows from 0.27 to 1.20 square millimeters, and most of the growth is in the logic gates. The power grows from 101 to 409 milliwatts."></p>

**Figure 14.** The finished 64-point FFT with samples and factors of 8 to 24 bits, at 40 MHz. (a) What its cells are for. (b) Its estimated power, with a random sample on every clock. Below each word length is the signal-to-noise ratio, measured as in Figure 9.

Each extra bit gains 6 dB of accuracy, but it costs more the longer the word already is. From 8 to 24 bits, the delay lines and the other registers become 3 times as large, just like the word. The logic gates become 7 times as large, because a multiplier grows almost with the square of its width. So between 8 and 12 bits, each bit adds 0.04 mm² of cells, and between 20 and 24 bits twice as much. All five layouts are clean, with 1.1 to 4.4 ns of slack.

Wide multipliers are also slow. If a sample and a factor have more than 40 bits together, the generator therefore asks for faster logic. ABC [[13]](#references), the program that turns the design into gates, then looks for short paths first, and saves area only where there is time left. The slowest path becomes about a fifth shorter, and the logic about a tenth larger. With 24 bits, this change ([#47](https://github.com/mbaguero/gf180-fft-gen/pull/47)) raised the slack from 0.18 to 1.13 ns, and made the block 9% larger.

The same logic allows faster clocks, so the generator also chooses it above 40 MHz. At 1024 points, it does so only above 50 MHz, because the slowest paths there are long wires, and larger logic makes them even longer. The multipliers then also get a second set of input registers ([#56](https://github.com/mbaguero/gf180-fft-gen/pull/56)). Each bit of an operand takes part in four partial products, and driving all of them makes a single register slow.

Layouts of up to 128 points are clean at 60 MHz this way, and those of 256 and 512 points at 55 MHz. 1024 points reach 50 MHz, or 45 MHz in natural order. Speed costs area and power: at 60 MHz, the 64-point FFT takes 1.08 mm² instead of 0.94 mm², and 381 mW instead of 219 mW. [The integration guide](docs/integration.md#faster-clocks) lists the slack, area and power of all these layouts.

### Latches or SRAM

SRAM is known as a dense way to store many bits, but even the longest delay line doesn't have enough of them. Its 512 samples take eight of the foundry's macros, each with 256 words of 8 bits. In macros this small, more than half of the area belongs to the logic around the words.

<p align="center"><img src="docs/figures/sram.svg" width="640" alt="Two layouts of the 1024-point FFT at the same scale, with each cell colored by its function. In the first, latches of the delay lines fill more than half of the layout. In the second, two rows of four SRAM macros stand along the lower edge, and the cells fill the area above them."></p>

**Figure 15.** Two layouts of the 1024-point FFT, at the same scale. The longest delay line is made (a) of latches, which is the default, and (b) of SRAM, with `--sram 512`.

The macros take 1.18 mm², and the gaps around them, which the wires need, another 0.35 mm². They replace 0.80 mm² of cells, which fill about 1.2 mm² of the layout in (a). The generator also leaves more space between the other cells, for the wires to the macros. So the block becomes 12% larger.

A busy FFT takes 770 mW instead of 512 mW. The macros alone take 285 mW of that, because all eight of them read or write on every clock. In the latches, only 27 of the 512 samples move at a time. So up to 1024 points, latches are the better choice, and the generator's default.

Where the macros stand decides whether such a layout gets clean. They fill whole rows along the lower edge, with their pins toward the cells. In an earlier arrangement, some cells stood in a strip beside the macros. That strip had too little room for its wires, so some took long detours and became too slow. The wires to the macros are still long. That is why samples wait in a register on both sides of them.

The macros also need more power straps, because each one takes most of its current at a few points. In the first clean layout, one strap carried 133% of the current that the foundry allows, if the chip's own straps crossed the block in an unlucky place. [#43](https://github.com/mbaguero/gf180-fft-gen/pull/43) doubled the number of straps, which brought the worst case down to 61%.

### Finished layouts to download

If one of the FFTs in the [table at the top](#gf180-fft-gen) suits you, you don't need to run the tools. [Release 1.0.0](https://github.com/mbaguero/gf180-fft-gen/releases/tag/v1.0.0) holds a `.zip` file for each of them, one for a 64-point FFT with flip-flops instead of latches, and one for the [example chip](#an-example-chip) with the FFT as logic. Each has the layout (GDS), the outline with its pins (LEF, only for the FFTs), the netlist, the timing models, the delays (SDF) and the measured results. [The integration guide](docs/integration.md#what-comes-out) says what each file is for. All of them passed the [checks](#how-designs-are-checked) on this page in [one run](https://github.com/mbaguero/gf180-fft-gen/actions/runs/52120980903) on the released version. They are older than the layouts on this page, which have more hold slack. The table on the release's page has their own results.

### Build a layout

You need Docker. LibreLane downloads the process files on the first run. This builds the multiplier:

```
pip install librelane==3.1.0
python3 -m librelane --dockerized --pdk gf180mcuD --run-tag local layout/multiplier/config.yaml
python3 scripts/check_layout.py layout/multiplier/runs/local/final/metrics.json
```

A generated FFT comes with its own `config.yaml`, so it builds the same way. [The integration guide](docs/integration.md#layout) shows how, and what comes out. Every block leaves the top metal free, so a chip can run its own power straps and wires across it.

About one layout in fifty ends with an antenna error. A wire is then so long that it can collect enough charge to damage a gate while the chip is made. [One more command](docs/integration.md#antenna-errors) finds new routes for such wires, and leaves every cell in its place. It is rarer that placement stops because a few cells still overlap. Then [another one](docs/integration.md#cells-that-overlap) repeats that step with slightly different settings.

## An example chip

[examples/chip](examples/chip/README.md) builds a whole chip around the 64-point FFT. It measures 1.9 × 2.5 mm, which is the quarter-size slot of [wafer.space](https://github.com/wafer-space/gf180mcu-project-template). Its layout is clean at 40 MHz and passes wafer.space's precheck. Its finished netlist also matches the model with the real delays of its pads, cells and wires.

<p align="center"><img src="docs/figures/chip.svg" width="640" alt="Map of the example chip. Pads for data, handshakes, clock, reset and power surround the core. In it, each stage of the FFT fills an area of its own."></p>

**Figure 16.** The finished layout of the example chip, and what its pads are for. The stages of the FFT have the colors of Figure 1a. Gray cells connect the stages, take in the samples, send out the results or test the chip. Filler and the clock tree are left blank.

**Pins.** Besides clock and reset, the FFT has 69 signals, but the slot has only 42 pins for them. So each sample crosses the pins in two halves, first the real part and then the imaginary part. At 40 MHz, that makes 20 million samples per second, half of what the FFT can do.

**Self-test.** The pins are too slow to try the FFT at full speed, so the chip can also test itself. Shift registers with feedback do most of the work, as in many chips [[14]](#references). One of them makes a pseudorandom sample on every clock, for 256 frames. The other condenses all results into a signature of 32 bits. If that isn't the expected one, the chip is broken or its clock is too fast. In simulations of the FFT with one stuck gate each, the test caught 472 of 480 faults.

**A finished FFT.** The chip above is laid out in one piece, with the FFT as logic. It can also take the FFT as a [finished block](examples/chip/README.md#with-a-finished-fft), which stays the same however often the rest of the chip changes. That layout is clean too, passes the precheck, and matches the model with its real delays. The block takes 0.94 mm² of the chip's core of 1.73 mm², and the chip's own logic only 0.05 mm².

<p align="center"><img src="docs/figures/chip-cores.svg" width="640" alt="Maps of the cores of two chips. In the first, each stage of the FFT fills an area of its own, with irregular edges, and the stages spread over most of the core. In the second, the same stages fill a rectangle in the lower part, with a few other cells around it."></p>

**Figure 17.** The core of the example chip, with the FFT (a) as logic and (b) as a finished block, which is the layout of Figure 1. Gray cells belong to no stage. In (b), the ones outside the block are all that the chip itself adds.

While LibreLane lays out such a chip, it knows the block only from its timing models. These are a little off, so the chip asks for more hold slack than usual. The last timing check goes through the block's own gates and wires instead. It leaves 2.00 ns of setup slack in the slowest corner, against 2.44 ns with the FFT as logic. [The integration guide](docs/integration.md#as-a-finished-block-in-a-chip) explains how to do the same in another chip.

## Milestones

| Milestone | Done when | Done |
| --- | --- | --- |
| 1. Flow proof | A 16 × 16 multiplier goes from Verilog to a clean layout | 2026-12-23, [#1](https://github.com/mbaguero/gf180-fft-gen/pull/1) and [#3](https://github.com/mbaguero/gf180-fft-gen/pull/3) |
| 2. First FFT | The 64-point FFT matches the model bit for bit, and the tests catch every seeded bug | 2026-12-23, [#4](https://github.com/mbaguero/gf180-fft-gen/pull/4) |
| 3. First layout | The 64-point FFT is clean at 40 MHz, and its finished netlist matches the model | 2026-12-23, [#5](https://github.com/mbaguero/gf180-fft-gen/pull/5) |
| 4. Agents | Agents land three backlog items without fixes by the owner | 2026-12-24, [#10](https://github.com/mbaguero/gf180-fft-gen/pull/10), [#12](https://github.com/mbaguero/gf180-fft-gen/pull/12) and [#13](https://github.com/mbaguero/gf180-fft-gen/pull/13) |
| 5. SRAM and larger sizes | An FFT with SRAM passes the same checks as the 64-point one | 2026-12-26, [#40](https://github.com/mbaguero/gf180-fft-gen/pull/40) and [#43](https://github.com/mbaguero/gf180-fft-gen/pull/43) |
| 6. SDF annotation | Every finished netlist matches the model with [real delays](#how-designs-are-checked) in all nine corners, the example chip passes too, and releases hold the SDF files | 2026-12-26, [#45](https://github.com/mbaguero/gf180-fft-gen/pull/45) |
| 7. First release | 16 to 1024 points, documentation, and a full chip that passes the precheck of [wafer.space](https://github.com/wafer-space/gf180mcu-project-template) | 2026-12-27, [version 1.0.0](https://github.com/mbaguero/gf180-fft-gen/releases/tag/v1.0.0) |

## How changes merge

Every pull request runs lint, simulation, layout and a simulation of the finished netlist. A layout also fails when its block or its cells are more than 5% larger than [baselines/area.json](baselines/area.json) records. If a design has a good reason to grow, record its new area there. Changes to the checks themselves, and to recorded values, also need the owner's approval.

Each night, a longer run tests random sizes and widths, sends [long streams](#how-designs-are-checked) through every size, and lays out all the other FFTs on this page. It also lays out a random one, which has to pass the same checks. And it builds both versions of the [example chip](#an-example-chip) and runs wafer.space's precheck on them. Once a month, another run lays out 64 points with [other word lengths](#word-length-and-clock), and 14 designs at [faster clocks](docs/integration.md#faster-clocks). To replay the random tests, use the seed they printed:

```
python3 scripts/nightly.py --seed 123 --count 42
```

For a release, the owner starts the Release workflow by hand. It runs all of this on one commit and drafts a release with the finished layouts, their SDF files, and the generator as a Python package. [CHANGELOG.md](CHANGELOG.md) says what is new in it. The owner then publishes it.

[BACKLOG.md](BACKLOG.md) lists what comes next, and `agents/` holds the instructions for the agents that work on it. One of them updates this page and its figures at each milestone.

## Figures and tables

The figures and the tables of results come from the generator, the reference model, a simulation and the finished layouts. After a change to any of them, this brings them up to date:

```
pip install -r requirements.txt -r docs/figures/requirements.txt
python3 docs/figures/draw.py
```

You also need Icarus Verilog.

`docs/figures/data` holds the layout results and the arrival times of Figure 11, and each file names the run on GitHub that it comes from. The arrival times come from [docs/figures/arrivals.py](docs/figures/arrivals.py), which needs a finished layout and Icarus Verilog 13. To add the results of a newer layout, pass the number at the end of its job's address:

```
python3 docs/figures/layout_data.py fetch JOB
```

## References

1. S. He and M. Torkelson, "A new approach to pipeline FFT processor", *International Parallel Processing Symposium (IPPS)*, 1996, pp. 766–770. [doi:10.1109/IPPS.1996.508145](https://doi.org/10.1109/IPPS.1996.508145)
2. M. Garrido, J. Grajal and O. Gustafsson, "Optimum circuits for bit reversal", *IEEE Transactions on Circuits and Systems II*, vol. 58, no. 10, 2011, pp. 657–661. [doi:10.1109/TCSII.2011.2164141](https://doi.org/10.1109/TCSII.2011.2164141)
3. B.-D. Yang, "Low-power and area-efficient shift register using pulsed latches", *IEEE Transactions on Circuits and Systems I*, vol. 62, no. 6, 2015, pp. 1564–1571. [doi:10.1109/TCSI.2015.2418837](https://doi.org/10.1109/TCSI.2015.2418837)
4. A. Wenzler and E. Lüder, "New structures for complex multipliers and their noise analysis", *IEEE International Symposium on Circuits and Systems (ISCAS)*, 1995, vol. 2, pp. 1432–1435. [doi:10.1109/ISCAS.1995.521402](https://doi.org/10.1109/ISCAS.1995.521402)
5. M. Hasan and T. Arslan, "FFT coefficient memory reduction technique for OFDM applications", *IEEE International Conference on Acoustics, Speech, and Signal Processing (ICASSP)*, 2002, vol. 1, pp. 1085–1088. [doi:10.1109/ICASSP.2002.5743984](https://doi.org/10.1109/ICASSP.2002.5743984)
6. L. P. Carloni, K. L. McMillan and A. L. Sangiovanni-Vincentelli, "Theory of latency-insensitive design", *IEEE Transactions on Computer-Aided Design of Integrated Circuits and Systems*, vol. 20, no. 9, 2001, pp. 1059–1076. [doi:10.1109/43.945302](https://doi.org/10.1109/43.945302)
7. A. V. Oppenheim and C. J. Weinstein, "Effects of finite register length in digital filtering and the fast Fourier transform", *Proceedings of the IEEE*, vol. 60, no. 8, 1972, pp. 957–976. [doi:10.1109/PROC.1972.8820](https://doi.org/10.1109/PROC.1972.8820)
8. J. R. Black, "Electromigration—A brief survey and some recent results", *IEEE Transactions on Electron Devices*, vol. 16, no. 4, 1969, pp. 338–347. [doi:10.1109/T-ED.1969.16754](https://doi.org/10.1109/T-ED.1969.16754)
9. C. A. J. van Eijk, "Sequential equivalence checking based on structural similarities", *IEEE Transactions on Computer-Aided Design of Integrated Circuits and Systems*, vol. 19, no. 7, 2000, pp. 814–819. [doi:10.1109/43.851997](https://doi.org/10.1109/43.851997)
10. *IEEE Standard for Standard Delay Format (SDF) for the Electronic Design Process*, IEEE Std 1497-2001, 2001. [doi:10.1109/IEEESTD.2001.93359](https://doi.org/10.1109/IEEESTD.2001.93359)
11. M. Shalan and T. Edwards, "Building OpenLANE: a 130nm OpenROAD-based tapeout-proven flow", *International Conference on Computer-Aided Design (ICCAD)*, 2020. [doi:10.1145/3400302.3415735](https://doi.org/10.1145/3400302.3415735). [LibreLane](https://github.com/librelane/librelane) is OpenLane's successor.
12. GlobalFoundries and Google, [GF180MCU process design kit](https://github.com/google/gf180mcu-pdk).
13. R. K. Brayton and A. Mishchenko, "ABC: an academic industrial-strength verification tool", *Computer Aided Verification (CAV)*, 2010, pp. 24–40. [doi:10.1007/978-3-642-14295-6_5](https://doi.org/10.1007/978-3-642-14295-6_5)
14. E. J. McCluskey, "Built-in self-test structures", *IEEE Design & Test of Computers*, vol. 2, no. 2, 1985, pp. 29–36. [doi:10.1109/MDT.1985.294857](https://doi.org/10.1109/MDT.1985.294857)

## License

Apache-2.0. The SRAM models in `tests/vendor` are GlobalFoundries' own, under the same license.
