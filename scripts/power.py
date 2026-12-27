#!/usr/bin/env python3
"""Estimate the power of a finished FFT layout, and check that its power wires are strong enough.

    python3 scripts/power.py FINAL

FINAL holds LibreLane's results, as in build/fft64/runs/ci/final. The files that
the generator wrote must still be around them. PDK_ROOT is the folder that holds
gf180mcuD. This needs Verilator, and Docker for LibreLane's container.

Verilator runs the finished netlist for a whole frame with a random sample on
every clock, and then without samples, and records how often each pin of each
cell switches. OpenROAD turns that into power, with the wires of the layout, for a
typical chip at 5 V and 25 °C. The simulation has no delays, so it misses
glitches. The real power is somewhat higher.

A steady current wears out a wire that is too narrow for it, so the foundry limits
it. OpenROAD finds the current in each wire and via of the block's power grid
while the FFT is busy. This assumes a chip with power straps on Metal5 across the
block, and no part of the block farther than REACH from them. It tries several
places for these straps.

The same runs give the voltage that the wires cost. The current is the average over
many clocks. It is much higher right after each clock edge, which this can't show.
"""

import argparse
import collections
import csv
import itertools
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from netlist import LIBRARY, build, cell_models  # noqa: E402

SRAM = "gf180mcu_fd_ip_sram"
CORNER = "tt_025C_5v00"
SUPPLIES = {"VDD": 5.0, "VSS": 0.0}

REACH = 75  # um along a strap on Metal4, to the nearest one of the same supply on Metal5
# The foundry's limits at 125 °C, from section 14.2 of its design manual.
WIRE_LIMIT = 0.67  # mA for each um of width, on Metal1 to Metal4
CUT_LIMIT = 0.18  # mA for each cut of a via
HIGHEST_SUPPLY = 1.1  # 5.5 V drives that much more current than 5 V
LARGEST_DROP = 0.01  # of the supply. The slowest corner allows for 10% in all, and most of it is for the chip around the block
WORKERS = 3  # copies of OpenROAD at the same time. Each takes up to 3 GB
NEAR = 6  # um, more than a cut can be away from the piece of a via that has it in OpenROAD's report


def record(sources, summary, work):
    """Simulate a design, and write how its pins switch to busy.vcd and idle.vcd in the folder `work`."""
    # Compiling this takes much longer than running it, so the compiler shouldn't optimize.
    program = build(
        sources, summary["module"], work,
        "--trace", "--trace-underscore", "-MAKEFLAGS", "OPT_FAST=-O0 OPT_GLOBAL=-O0",
        harness=Path(__file__).resolve().parent / "power_main.cpp",
    )
    half_period = round(500_000 / summary["clock_mhz"])
    warm_up = summary["latency_clocks"] + summary["points"]
    clocks = max(64, summary["points"])
    subprocess.run([str(program), *map(str, (summary["width"], half_period, warm_up, clocks))], cwd=work, check=True)


def macro_library(text):
    """Correct the power in the library of an SRAM macro.

    It gives the energy of a whole access to both edges of the clock, so an access
    would count twice. The macro's datasheet has that number for the whole access.
    """
    text, edges = re.subn(
        r'(fall_power\(\w+\) *\{\s*index_1 *\([^)]*\);\s*values *\(")([^"]*)',
        lambda match: match[1] + re.sub(r"[\d.]+", "0", match[2]), text,
    )
    if edges != 3:  # for writing, for reading, and for neither
        raise ValueError(f"expected 3 falling edges with power, not {edges}")
    return text


def read_report(text):
    """Return the total power in mW from OpenROAD's reports.

    OpenROAD guesses how often a pin switches if there is no record of it, and the
    guess can be far off. So nearly every pin must have a record.
    """
    [recorded], [missing] = (re.findall(rf"^{word}\s+(\d+)$", text, re.M) for word in ("vcd", "unannotated"))
    if int(missing) > 0.01 * int(recorded):
        raise ValueError(f"OpenROAD found records for {recorded} pins and none for {missing}")
    [total] = re.findall(r"^Total(?:\s+[\d.e+-]+){3}\s+([\d.e+-]+)", text, re.M)
    return float(total) * 1000


def read_drops(text):
    """Return the largest voltage drop in V from each of OpenROAD's analyses of the power grid."""
    return [float(drop) for drop in re.findall(r"^Worstcase IR drop *: *([\d.e+-]+) V", text, re.M)]


class Grid(NamedTuple):
    """The power grid of a finished block. Sizes are in um."""

    height: float  # of the block
    straps: dict  # {supply: x of each of its straps on Metal4}
    widths: dict  # {layer: width of its narrowest wire}
    cuts: dict  # {(supply, lower layer): (x, y) of each cut of a via}


def read_grid(layout):
    """Read the power grid from the text of a DEF file."""
    def section(name):
        return re.search(rf"^{name}.*?^END {name}", layout, re.M | re.S)[0]

    units = int(re.search(r"^UNITS DISTANCE MICRONS (\d+)", layout, re.M)[1])
    height = int(re.search(r"^DIEAREA \( 0 0 \) \( \d+ (\d+) \)", layout, re.M)[1]) / units
    kinds = {}  # {name of a via: (lower layer, (x, y) of each cut from its middle)}
    for name, body in re.findall(r"^\s*- (\w+)([^;]*);", section("VIAS"), re.M):
        numbers = {word: (int(a), int(b)) for word, a, b in re.findall(r"\+ (\w+) (\d+) (\d+)", body)}
        (width, depth), (space_x, space_y) = numbers["CUTSIZE"], numbers["CUTSPACING"]
        rows, columns = numbers.get("ROWCOL", (1, 1))  # a via with a single cut leaves it out
        kinds[name] = re.search(r"\+ LAYERS (\w+)", body)[1], [
            ((column - (columns - 1) / 2) * (width + space_x), (row - (rows - 1) / 2) * (depth + space_y))
            for row in range(rows) for column in range(columns)
        ]
    straps, widths, cuts = {supply: set() for supply in SUPPLIES}, collections.defaultdict(list), collections.defaultdict(list)
    for net in re.split(r"^\s*- ", section("SPECIALNETS"), flags=re.M)[1:]:
        for x, y, name in re.findall(r"\( (\d+) (\d+) \) (\w+)", net):
            lower, offsets = kinds[name]
            cuts[net.split()[0], lower] += [((int(x) + dx) / units, (int(y) + dy) / units) for dx, dy in offsets]
        for layer, width, x, end in re.findall(r"(Metal\d) (\d+) \+ SHAPE \w+ \( (\d+) \d+ \) \( (\S+) \S+ \)", net):
            widths[layer].append(int(width) / units)
            if layer == "Metal4" and end in ("*", x):
                straps[net.split()[0]].add(int(x) / units)
    if set(widths) != {"Metal1", "Metal4"}:
        raise ValueError(f"expected power wires on Metal1 and Metal4, not on {sorted(widths)}")
    return Grid(
        height, {supply: sorted(places) for supply, places in straps.items()},
        {layer: min(found) for layer, found in widths.items()}, cuts,
    )


def feeds(grid, supply, first):
    """Return the points where a chip's straps on Metal5 feed the block.

    The straps are as far apart as REACH allows, and one of them is `first` um above
    the lower edge.
    """
    rows = list(range(first, math.ceil(grid.height), 2 * REACH))
    if first > REACH:
        rows.insert(0, first - REACH)
    if grid.height - rows[-1] > REACH:
        rows.append(rows[-1] + REACH)
    return [(x, y) for x in grid.straps[supply] for y in rows]


def nearest_of(places):
    """Return a function that finds the place nearest to another one, or None if all are farther than NEAR."""
    cells = collections.defaultdict(list)
    for x, y in places:
        cells[x // NEAR, y // NEAR].append((x, y))

    def nearest(place):
        around = itertools.product(*([number // NEAR + step for step in (-1, 0, 1)] for number in place))
        close = [(math.dist(place, other), other) for cell in around for other in cells.get(cell, ())]
        distance, other = min(close, default=(math.inf, None))
        return other if distance <= NEAR else None

    return nearest


def heaviest_via(pieces, cuts):
    """Return the largest load of a via, as a share of its limit.

    `pieces` has the current in mA of each via in OpenROAD's report and the place where
    it meets the upper wire, and `cuts` has the places of all cuts. The report splits a
    large via into pieces and doesn't say how many cuts each has. So each cut counts for
    the piece nearest to it, and a piece without any joins the one with the nearest cut.
    """
    nearest_piece = nearest_of({place for _, place in pieces})
    counts = collections.Counter(map(nearest_piece, cuts))
    if None in counts:
        raise ValueError(f"no current for {counts[None]} cuts of vias")
    nearest_with_cuts = nearest_of(counts)
    currents = collections.Counter()
    for current, place in pieces:
        currents[nearest_with_cuts(place)] += current
    if None in currents:
        raise ValueError(f"no cuts for {currents[None]:.2g} mA in the vias")
    return max(current / (CUT_LIMIT * counts[place]) for place, current in currents.items())


def loads(grid, currents):
    """Return {part of the grid: its largest current, as a share of the foundry's limit}.

    `currents` is {supply: OpenROAD's report}, with a row for each piece of a wire or via.
    """
    largest = {**dict.fromkeys(grid.widths, 0), "vias": 0}
    for supply, rows in currents.items():
        vias = collections.defaultdict(list)  # {lower layer: [(current in mA, (x, y) of the upper end)]}
        for row in rows:
            current = HIGHEST_SUPPLY * 1000 * abs(float(row["Current"]))
            (lower, _), (upper, end) = sorted((row[f"{node} Layer"], node) for node in ("Node0", "Node1"))
            if lower != upper:
                vias[lower].append((current, (float(row[f"{end} X location"]), float(row[f"{end} Y location"]))))
            elif lower in grid.widths:  # and not a short piece of Metal2 or Metal3 between two vias, or a macro's own wire
                largest[lower] = max(largest[lower], current / (WIRE_LIMIT * grid.widths[lower]))
        for lower, pieces in vias.items():
            largest["vias"] = max(largest["vias"], heaviest_via(pieces, grid.cuts.get((supply, lower), [])))
    return largest


def in_container(folders):
    """Return the command that runs OpenROAD in LibreLane's container, where it can see these folders."""
    mounts = [word for folder in folders for word in ("-v", f"{folder}:{folder}")]
    return ["docker", "run", "--rm", *mounts, f"ghcr.io/librelane/librelane:{version('librelane')}", "openroad"]


def estimate(final, folder, summary, openroad=None):
    """Return ({"busy": mW, "idle": mW}, {part of the power grid: share of its limit}, V) for a finished layout.

    The last one is the voltage that a cell loses on both supplies together. It and
    the shares are the largest ones for all places of the chip's straps that this
    tries. `folder` is the one that the generator wrote.
    """
    top = summary["module"]
    netlist = final / "nl" / f"{top}.nl.v"
    process = Path(os.environ["PDK_ROOT"]).resolve() / "gf180mcuD" / "libs.ref"
    grid = read_grid((final / "def" / f"{top}.def").read_text())

    with tempfile.TemporaryDirectory() as work:
        work = Path(work).resolve()
        libraries = [process / LIBRARY / "lib" / f"{LIBRARY}__{CORNER}.lib"]
        for macro in sorted(set(re.findall(rf"{SRAM}__\w+", netlist.read_text()))):
            library = work / f"{macro}.lib"
            library.write_text(macro_library((process / SRAM / "lib" / f"{macro}__{CORNER}.lib").read_text()))
            libraries.append(library)
        record([cell_models(work), netlist, *folder.glob("stubs/*.v")], summary, work)

        def analyze(state, name, firsts):
            """Let OpenROAD find the power, and the currents for chips whose straps start at each of `firsts`.

            Return the power, and {first: the largest voltage drops of both supplies together}.
            """
            analysis = [f"set_pdnsim_net_voltage -net {supply} -voltage {volts}" for supply, volts in SUPPLIES.items()]
            cases = list(itertools.product(SUPPLIES, firsts))
            for supply, first in cases:
                volts = SUPPLIES[supply]
                files = f"{work}/{supply}_{first}"
                points = "".join(f"{x:.3f},{y:.3f},1.0,{volts}\n" for x, y in feeds(grid, supply, first))
                Path(f"{files}.feeds").write_text(points)
                analysis.append(f"analyze_power_grid -net {supply} -vsrc {files}.feeds -enable_em -em_outfile {files}.csv")
            (work / f"{name}.tcl").write_text("\n".join([
                *(f"read_liberty {library}" for library in libraries),
                f"read_db {final}/odb/{top}.odb",
                f"read_spef {final}/spef/nom/{top}.nom.spef",
                f"create_clock -period {1000 / summary['clock_mhz']} [get_ports clk]",
                "set_propagated_clock [all_clocks]",
                f"read_vcd -scope TOP/{top} {work}/{state}.vcd",
                "report_activity_annotation",
                "report_power",
                *analysis,
            ]))
            command = [*(openroad or in_container([final, process, work])), "-no_splash", "-exit", f"{work}/{name}.tcl"]
            result = subprocess.run(command, stdout=subprocess.PIPE, text=True)
            print(result.stdout, file=sys.stderr)
            result.check_returncode()
            drops = collections.Counter()
            for (_, first), drop in zip(cases, read_drops(result.stdout), strict=True):
                drops[first] += drop
            return read_report(result.stdout), drops

        # An SRAM macro takes most of its current at a few places. So the largest
        # current depends more on where the chip's straps cross it.
        firsts = range(0, 2 * REACH, 10 if len(libraries) > 1 else 30)
        power = {"idle": analyze("idle", "idle", [])[0]}
        with ThreadPoolExecutor(WORKERS) as pool:
            runs = [pool.submit(analyze, "busy", f"busy{n}", firsts[n::WORKERS]) for n in range(WORKERS)]
            [power["busy"]] = {run.result()[0] for run in runs}
            drop = max(max(run.result()[1].values()) for run in runs)
        shares = collections.Counter()
        for first in firsts:
            reports = {supply: (work / f"{supply}_{first}.csv").read_text().splitlines() for supply in SUPPLIES}
            shares |= loads(grid, {supply: list(csv.DictReader(lines)) for supply, lines in reports.items()})
    return power, shares, drop


def main(final, openroad=None):
    final = final.resolve()
    folder = final.parents[2]
    summary = json.loads((folder / "summary.json").read_text())
    power, shares, drop = estimate(final, folder, summary, openroad)
    energy = power["busy"] * summary["points"] / summary["clock_mhz"]
    results = {"busy_mw": round(power["busy"], 1), "idle_mw": round(power["idle"], 1), "frame_nj": round(energy)}
    allowed = LARGEST_DROP * SUPPLIES["VDD"]
    strong = max(shares.values()) <= 1 and drop <= allowed
    (final / "power.json").write_text(json.dumps(results) + "\n")
    print(f"""
| Estimated power at {summary["clock_mhz"]:g} MHz and 5 V | |
| --- | --- |
| With a sample on every clock (mW) | {results["busy_mw"]} |
| Without samples (mW) | {results["idle_mw"]} |
| Energy for each frame (nJ) | {results["frame_nj"]} |

| Largest current in the power grid | Share of the foundry's limit |
| --- | --- |
| Straps on Metal4 | {shares["Metal4"]:.0%} |
| Rails on Metal1 | {shares["Metal1"]:.0%} |
| Vias | {shares["vias"]:.0%} |

A cell loses at most {1000 * drop:.1f} mV in the power grid, and {1000 * allowed:.0f} mV are allowed.

The power grid is {"strong enough." if strong else "too weak."}""")
    return 0 if strong else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("final", type=Path)
    parser.add_argument("--openroad", nargs=1, help="OpenROAD's program, instead of the one in LibreLane's container")
    sys.exit(main(**vars(parser.parse_args())))
