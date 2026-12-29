# A test on the iCEBreaker board

This runs a 64-point FFT on a real chip, the FPGA of an [iCEBreaker](https://github.com/icebreaker-fpga/icebreaker). The FFT has 8 bits and is made by the generator. The board tests it by itself, so you need nothing but the board and a USB cable.

## Run it

1. Get `icebreaker.bin`. Every run of the [checks](https://github.com/mbaguero/gf180-fft-gen/actions/workflows/checks.yml) has it under Artifacts, in `icebreaker`. Or build it, which takes about a minute and needs no other tools:

   ```
   pip install -r requirements.txt -r examples/icebreaker/requirements.txt
   python3 examples/icebreaker/build.py
   ```

2. Get `iceprog`, which comes with the [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build#installation). Its page shows how to unpack and start it on Windows, macOS and Linux.

   On Windows, the board also needs another USB driver, [once](https://gist.github.com/esden/1ea86bdc2e03e06894264cc6a891c073): plug it in, start [Zadig](https://zadig.akeo.ie/), choose **Options > List All Devices**, pick the iCEBreaker's interface 0, and install WinUSB.

3. Plug in the board and load the file:

   ```
   iceprog icebreaker.bin
   ```

   If this doesn't find the board on Linux, try it with `sudo`.

The test starts right away and takes 9 seconds:

| LEDs | Meaning |
| --- | --- |
| Green blinks | The test is running |
| Green stays on | Passed |
| Red | Failed, or it took more than 22 seconds |

Press the button for the next test. To see the test fail, press the button again while green blinks. This changes one bit of one result, and red must come on at the end.

## What it does

The board makes 1,048,576 frames of random numbers. Half of them are noise from full scale down to a single bit, and the other half hold only the largest and smallest values. The FFT gets and returns them without a pause, with random gaps in the input, with random stalls at the output, or with both, in turn. The board adds up all results, and also adds up the sums, so that the order counts too. In the end, both sums must match those of the reference model, which `build.py` computes and puts into the file.

## What it shows, and what not

It shows that the FFT's Verilog works in real hardware, with a real clock and reset, for 67 million samples in a row. It says nothing about a chip made in GF180MCU:

- The FPGA has its own cells, wires and timing. Only the [layout checks](../../docs/integration.md) and the simulation with real delays cover those of a chip.
- The delay lines are made of flip-flops here (`--latches off`), because this FPGA has no latches. Formal proofs and simulations cover the ones made of latches.
- 64 points with 8 bits take 74% of the FPGA's logic cells, so 12 bits don't fit.
