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
    """Return (input lines, the outputs that must follow).

    The stream restarts once in the middle of a frame.
    """
    mask = (1 << config.width) - 1
    frames = frames_to_test(config, seed)
    zeros = [(0, 0)] * config.points
    lines = ["reset"]
    lines += [f"{re & mask} {im & mask}" for re, im in frames[-1][:-5]]
    lines += ["reset"]
    lines += [f"{re & mask} {im & mask}" for frame in [*frames, zeros] for re, im in frame]
    outputs = [(int(index == 0), *value) for frame in frames for index, value in enumerate(transform(frame, config))]
    # The last frame of zeros pushes the real ones out, and then its own first result.
    return lines, [*outputs, (1, 0, 0)]


def run_stream(sources, toplevel, config, build_dir, seed=1):
    """Return the number of outputs that differ from the model, or raise."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["verilator", "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal", "-Wno-lint", "--prefix", "Vdut",
         "--top-module", toplevel, "--Mdir", str(build_dir / "obj"), *map(str, sources), str(HARNESS)],
        check=True, stdout=subprocess.DEVNULL,
    )
    lines, want = stimulus(config, seed)
    result = subprocess.run(
        [str(build_dir / "obj" / "Vdut"), str(seed), str(2 * latency(config))],
        input="\n".join(lines) + "\n", capture_output=True, text=True, check=True,
    )
    mask = (1 << config.width) - 1

    def signed(value):
        return value - (mask + 1) if value > mask >> 1 else value

    got = []
    for line in result.stdout.splitlines():
        first, re, im = map(int, line.split())
        got.append((first, signed(re), signed(im)))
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
