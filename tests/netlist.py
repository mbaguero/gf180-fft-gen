"""Run a whole FFT stream through Verilator, fast enough for a finished netlist.

Icarus takes minutes for each frame of a gate-level FFT, because every glitch
is an event. Verilator evaluates each gate once per clock. The version in
Ubuntu can't read the foundry's cell models, so Yosys writes equivalent ones
from the cell functions in the library's timing file.
"""

import os
import random
import re
import shutil
import subprocess
from pathlib import Path

from gf180fft.generate import latency, reorder_delays
from model.fft import transform

HARNESS = Path(__file__).resolve().parent / "netlist_main.cpp"
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"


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
    # Frames of zeros push the real ones out, and then their own first results.
    held = config.points - 1 + sum(reorder_delays(config))
    flush = [[(0, 0)] * config.points] * (held // config.points + 1)
    lines = ["reset"]
    lines += [f"{re & mask} {im & mask}" for re, im in frames[-1][:-5]]
    lines += ["reset"]
    lines += [f"{re & mask} {im & mask}" for frame in [*frames, *flush] for re, im in frame]
    outputs = [
        (int(index == 0), *value) for frame in [*frames, *flush] for index, value in enumerate(transform(frame, config))
    ]
    return lines, outputs[:-held]


def build(sources, toplevel, build_dir, *options, harness=HARNESS):
    """Compile a design into a program that `stream` can run, or another harness, and return the program's path."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["verilator", "--cc", "--exe", "--build", "-j", "2", "-Wno-fatal", "-Wno-lint", "--prefix", "Vdut", *options,
         "--top-module", toplevel, "--Mdir", str(build_dir / "obj"), *map(str, sources), str(harness)],
        check=True, stdout=subprocess.DEVNULL,
    )
    return build_dir / "obj" / "Vdut"


def stream(program, lines, drain, seed=1):
    """Return the results (first, re, im) after the last reset. The parts are unsigned."""
    result = subprocess.run(
        [str(program), str(seed), str(drain)],
        input="\n".join(lines) + "\n", capture_output=True, text=True, check=True,
    )
    return [tuple(map(int, line.split())) for line in result.stdout.splitlines()]


def run_stream(sources, toplevel, config, build_dir, seed=1):
    """Return the number of outputs that differ from the model, or raise."""
    lines, want = stimulus(config, seed)
    got = stream(build(sources, toplevel, build_dir), lines, 2 * latency(config), seed)
    mask = (1 << config.width) - 1
    want = [(first, re & mask, im & mask) for first, re, im in want]
    return abs(len(got) - len(want)) + sum(g != w for g, w in zip(got, want))


# Yosys can't translate the latch inside a clock gate, so it is written out here.
# The enable passes while the clock is low and holds while it is high.
CLOCK_GATE = """
module {name} (input wire TE, input wire E, input wire CLK, output wire Q);
    reg enable;
    always_latch if (!CLK) enable = E | TE;
    assign Q = CLK & enable;
endmodule
"""


def cell_models(build_dir):
    """Write Verilog models of the foundry's cells from their timing file under PDK_ROOT."""
    liberty = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / LIBRARY / "lib" / f"{LIBRARY}__tt_025C_5v00.lib"
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(liberty, build_dir / "cells.lib")
    subprocess.run(
        ["yowasp-yosys", "-q", "-p", "read_liberty -ignore_miss_func cells.lib; "
         "delete *__icgtp_*; write_verilog -noattr cells.v"],
        cwd=build_dir, check=True,
    )
    gates = re.findall(r'cell ?\("?(\w+__icgtp_\d+)"?\)', liberty.read_text())
    with open(build_dir / "cells.v", "a") as models:
        models.writelines(CLOCK_GATE.format(name=name) for name in gates)
    return build_dir / "cells.v"
