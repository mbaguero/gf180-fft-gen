#!/usr/bin/env python3
"""Measure when data arrives at the flip-flops of a finished FFT, for a figure of README.md.

    python3 docs/figures/arrivals.py FOLDER NETLIST

FOLDER is what the generator wrote, and NETLIST is LibreLane's finished netlist,
as in build/fft64/runs/ci/final/nl/fft64.nl.v. PDK_ROOT is the folder that holds
gf180mcuD, and ICARUS_13 the one with iverilog and vvp of version 13 or later.

This runs the FFT's own testbench with the delays of the slowest and the fastest
corner, as docs/integration.md describes. It records the clock and data pins of
all flip-flops for two frames, while the FFT takes a sample on every clock. For
each change of a data pin, it counts the time since the last clock edge at the
same flip-flop. The result is one line of JSON, which goes into data/arrivals.json.
"""

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from gf180fft.annotate import main as annotate  # noqa: E402

CELLS = "gf180mcu_fd_sc_mcu7t5v0"
CORNERS = {"slowest": ("max_ss_125C_4v50", "max"), "fastest": ("min_ff_n40C_5v50", "min")}
STEP = 0.25  # ns, for the counts


def flip_flops(netlist):
    """Return the full names of all flip-flops in a netlist from gf180fft.annotate, below its main module."""
    names = []
    for group, body in re.findall(r"^module \w+?_(cells_*\d+);\n(.*?)^endmodule", netlist, re.M | re.S):
        names += [f"{group}.{cell}" for cell in re.findall(rf"^ {CELLS}__s?dff\w+ (\w+) ", body, re.M)]
    return names


def read_changes(lines, clock, data):
    """Return {scope: (times when the clock pin rises, times when the data pin changes)} in ps from a VCD file."""
    scope, pins, changes, now, listing = [], {}, {}, 0, False
    for line in lines:
        words = line.split()
        if not words:
            continue
        if words[0] in ("$dumpvars", "$dumpon", "$dumpoff"):
            listing = True  # what follows are the values of all pins, and no changes
        elif words[0] == "$end":
            listing = False
        elif listing:
            continue
        elif words[0] == "$scope":
            scope.append(words[2])
        elif words[0] == "$upscope":
            scope.pop()
        elif words[0] == "$var" and words[4] in (clock, data):
            pins.setdefault(words[3], []).append((".".join(scope), words[4] == data))
        elif line[0] == "#":
            now = int(line[1:])
        elif line[0] in "01xz" and line[1:].strip() in pins:
            for cell, is_data in pins[line[1:].strip()]:
                rises, changed = changes.setdefault(cell, ([], []))
                if is_data:
                    changed.append(now)
                elif line[0] == "1":
                    rises.append(now)
    return changes


def arrivals(changes, period):
    """Return the time in ps from the last clock edge of its flip-flop to each change of data.

    A flip-flop with a stopped clock has no edge for a while. The next one still
    comes a whole number of periods after the last one.
    """
    return [(change - rises[0]) % period for rises, changed in changes.values() if rises for change in changed]


def measure(folder, netlist, corner, pick):
    summary = json.loads((folder / "summary.json").read_text())
    name, period = summary["module"], round(1_000_000 / summary["clock_mhz"])
    models = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / CELLS / "verilog"
    icarus = Path(os.environ["ICARUS_13"]).resolve()
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        annotate(
            netlist, netlist.parents[1] / "sdf" / corner / f"{name}__{corner}.sdf",
            [models / "primitives.v", models / f"{CELLS}.v"], work,
        )
        cells = flip_flops((work / "netlist.v").read_text())
        start = 3 + summary["latency_clocks"]
        (work / "record.v").write_text(
            "`timescale 1ns / 1ps\nmodule record;\n  initial begin\n    $dumpfile(\"record.vcd\");\n"
            + "".join(f"    $dumpvars(1, {name}_tb.u_fft.{cell});\n" for cell in cells)
            + f"    $dumpoff;\n    #({start} * {period / 1000}) $dumpon;\n"
            + f"    #({2 * summary['points']} * {period / 1000}) $dumpoff;\n    $dumpflush;\n    $finish(0);\n  end\nendmodule\n"
        )
        subprocess.run(
            [icarus / "iverilog", "-g2005", "-gspecify", "-ginterconnect", f"-T{pick}", f'-DSDF="{work / "delays.sdf"}"',
             f'-P{name}_tb.FOLDER="{folder / "test"}"', "-s", f"{name}_tb", "-s", "record", "-o", "timed",
             folder / "test" / f"{name}_tb.v", "record.v", "netlist.v", "cells.v"], cwd=work, check=True,
        )
        output = subprocess.run([icarus / "vvp", "-n", "timed"], cwd=work, check=True, capture_output=True, text=True).stdout
        if re.search("SDF|differ|should be", output):
            raise SystemExit(output[-2000:])
        with (work / "record.vcd").open() as lines:
            times = arrivals(read_changes(lines, "CLK", "D"), period)
    counts = Counter(math.floor(time / 1000 / STEP) for time in times)
    return {
        "corner": corner,
        "flip_flops": len(cells),
        "first_ns": min(times) / 1000,
        "last_ns": max(times) / 1000,
        "changes": [counts[index] for index in range(math.ceil(period / 1000 / STEP))],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("netlist", type=Path)
    args = parser.parse_args()
    folder, netlist = args.folder.resolve(), args.netlist.resolve()
    result = {name: measure(folder, netlist, *corner) for name, corner in CORNERS.items()}
    print("arrivals", json.dumps({"step_ns": STEP, **result}))


if __name__ == "__main__":
    main()
