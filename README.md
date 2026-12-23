# gf180-fft-gen

A generator for streaming FFTs on GlobalFoundries' open 180 nm process, GF180MCU.

The generator does not exist yet. The repository currently holds one building block, a signed 16×16 multiplier, which proves the path from Verilog to a checked layout. It targets 40 MHz with the foundry's 7-track cells at 5 V.

## Run the tests

You need Icarus Verilog, Verilator and Python 3.

```
pip install -r requirements.txt
verilator --lint-only -Wall rtl/*.v
python3 -m pytest tests
```

The tests also run on deliberately broken copies of the multiplier and confirm that each bug is caught.

## Build the layout

You need Docker. LibreLane downloads the process files on the first run.

```
pip install librelane==3.1.0
python3 -m librelane --dockerized --pdk gf180mcuD --run-tag local layout/multiplier/config.yaml
python3 scripts/check_layout.py layout/multiplier/runs/local/final/metrics.json
```

## How changes merge

Every pull request runs lint, simulation, layout and a simulation of the finished netlist. Changes to the checks themselves also need the owner's approval.

## License

Apache-2.0
