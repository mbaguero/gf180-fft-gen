"""Run a whole FFT stream through Verilator, fast enough for a finished netlist.

Icarus takes minutes for each frame of a gate-level FFT, because every glitch
is an event. Verilator evaluates each gate once per clock. The version in
Ubuntu can't read the foundry's cell models, so Yosys writes equivalent ones
from the cell functions in the library's timing file.
"""

import random
import shutil
import subprocess
from pathlib import Path

from gf180fft.generate import latency
from model.fft import transform

HARNESS = Path(__file__).resolve().parent / "netlist_main.cpp"


def frames_to_test(config, seed):
    """Impulses, random frames, and frames of extreme values."""
    rng = random.Random(seed)
    top = (1 << (config.width - 1)) - 1
    extremes = (-top - 1, top)
    impulses = []
    for position in range(config.points):
        frame = [(0, 0)] * config.points
        frame[position] = (top, -top - 1)
        impulses.append(frame)
    noise = [
        [(rng.randint(-top - 1, top), rng.randint(-top - 1, top)) for _ in range(config.points)] for _ in range(100)
    ]
    loud = [[(rng.choice(extremes), rng.choice(extremes)) for _ in range(config.points)] for _ in range(100)]
    constant = [[(a, b)] * config.points for a in extremes for b in extremes]
    return impulses + noise + loud + constant


def stimulus(config, seed):
    """Return (one input per clock, the outputs that must follow).

    Inputs are (rst, valid, re, im). The stream restarts in the middle of a
    frame once, and a third of the frames have gaps.
    """
    rng = random.Random(seed + 1)
    frames = frames_to_test(config, seed)
    reset = [(1, 0, 0, 0)] * 10
    clocks = reset + [(0, 1, *sample) for sample in frames[-1][:-5]] + reset
    for number, frame in enumerate([*frames, [(0, 0)] * config.points]):
        for sample in frame:
            while number % 3 == 0 and rng.random() < 0.4:
                clocks.append((0, 0, 0, 0))
            clocks.append((0, 1, *sample))
    clocks += [(0, 0, 0, 0)] * latency(config)
    outputs = [
        (int(index == 0), *value) for frame in frames for index, value in enumerate(transform(frame, config))
    ]
    return clocks, outputs


def run_stream(sources, toplevel, config, build_dir, seed=1):
    """Return the number of outputs that differ from the model, or raise."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["verilator", "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal", "-Wno-lint", "--prefix", "Vdut",
         "--top-module", toplevel, "--Mdir", str(build_dir / "obj"), *map(str, sources), str(HARNESS)],
        check=True, stdout=subprocess.DEVNULL,
    )
    clocks, want = stimulus(config, seed)
    mask = (1 << config.width) - 1
    text = "".join(f"{rst} {valid} {re & mask} {im & mask}\n" for rst, valid, re, im in clocks)
    result = subprocess.run([str(build_dir / "obj" / "Vdut")], input=text, capture_output=True, text=True, check=True)

    def signed(value):
        return value - (mask + 1) if value > mask >> 1 else value

    got = []
    for line in result.stdout.splitlines():
        first, re, im = map(int, line.split())
        got.append((first, signed(re), signed(im)))
    # The last frame of zeros also produces its own first output.
    want.append((1, 0, 0))
    return abs(len(got) - len(want)) + sum(g != w for g, w in zip(got, want))


def cell_models(liberty, build_dir):
    """Write Verilog models of a cell library from its timing file."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(liberty, build_dir / "cells.lib")
    subprocess.run(
        ["yowasp-yosys", "-q", "-p", "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v"],
        cwd=build_dir, check=True,
    )
    return build_dir / "cells.v"
