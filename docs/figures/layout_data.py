#!/usr/bin/env python3
"""Carry the results of a finished layout from GitHub into docs/figures/data.

A finished layout can only be read on the machine that built it. So the layout
job ends with

    python3 docs/figures/layout_data.py print FOLDER

which prints what the figures need into the job's log. This reads it back:

    python3 docs/figures/layout_data.py fetch JOB...

`fetch` needs GitHub's command line tool, `gh`. JOB is the number at the end of
the address of a layout job. For each one, `fetch` writes two files, named after
the design:

- NAME.json holds the results, and the job and commit that they come from.
- NAME.png shows where each part of the design lies. Each pixel is one site of
  one row of cells, and its value is 16 * part + kind. The parts count the
  stages of the pipeline from 1. KINDS lists the kinds.

For a whole chip, NAME.json also says where its core and its pads lie, and for a
design with SRAM where its core and its macros lie.
"""

import argparse
import base64
import json
import re
import struct
import subprocess
import sys
import zlib
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from gf180fft.sram import MACRO_HEIGHTS, MACRO_WIDTH  # noqa: E402

DATA = HERE / "data"
MARK = "figure data"

# What a cell is for. "none" is filler, and cells that hold no logic.
KINDS = ("none", "delay line", "register", "gate", "clock", "repair")

# Width and depth in um of all the foundry's pad cells (gf180mcu_fd_io), from their LEF files.
PAD_UM = 75, 350

METRICS = {
    "block_um2": "design__die__area",
    "cells_um2": "design__instance__area__stdcell",
    "utilization": "design__instance__utilization",
    "wire_um": "route__wirelength",
}


def read_netlist(text):
    """Return {instance: (cell type, {pin: net})} of a netlist of library cells."""
    cells = {}
    for kind, name, pins in re.findall(r"^\s*(gf180mcu_\w+)\s+(\S+)\s*\((.*?)\);", text, re.S | re.M):
        cells[name.lstrip("\\")] = kind, dict(re.findall(r"\.(\w+)\s*\(\s*\\?([^\s()]+)\s*\)", pins))
    return cells


def is_register(kind):
    return re.search(r"__(s?dff|lat)", kind) is not None


def is_output(kind, pin):
    return pin in ("Z", "ZN", "Q", "QN", "CO") or (pin == "S" and "__add" in kind)


def stage_of(net, blocks=()):
    """Return the number of the pipeline stage that a net's name puts it in, counted from 1, or 0.

    `blocks` lists how many samples the blocks of each rotator have, from input to
    output. The logic that finds a rotator's factors has that number in its name.
    It counts as part of the rotator, and every third stage is one.
    """
    if match := re.search(r"(?:^|\.)u_stage(\d+)\.", net):
        return int(match[1]) + 1
    match = re.search(r"(?:^|\.)u_twiddle(\d+)\.", net)
    return 3 * blocks.index(int(match[1])) + 3 if match else 0


def classify(cells):
    """Return {instance: (part, kind)}.

    Synthesis keeps the names of registers, but not those of gates. A gate
    belongs to the stage that most of what it drives belongs to.
    """
    names = {net for _, pins in cells.values() for net in pins.values()}
    blocks = sorted({int(size) for size in re.findall(r"\bu_twiddle(\d+)\.", "\n".join(names))}, reverse=True)
    readers = defaultdict(list)
    for name, (kind, pins) in cells.items():
        for pin, net in pins.items():
            if not is_output(kind, pin):
                readers[net].append(name)

    def outputs(name):
        kind, pins = cells[name]
        return [net for pin, net in pins.items() if is_output(kind, pin)]

    def register_net(name):
        """The register's own net. A buffer that repair put behind it may have taken over the name."""
        nets, seen = outputs(name), set()
        while nets:
            net = nets.pop(0)
            if stage_of(net, blocks):
                return net
            seen.add(net)
            for reader in readers[net]:
                if re.search(r"__(clk)?(buf|inv)_", cells[reader][0]):
                    nets += [out for out in outputs(reader) if out not in seen]
        return ""

    parts = {name: stage_of(register_net(name), blocks) for name, (kind, _) in cells.items() if is_register(kind)}

    # Follow each gate to the registers it leads to, without recursion.
    for start in cells:
        stack = [start]
        while stack:
            name = stack[-1]
            if name in parts:
                stack.pop()
                continue
            after = {reader for net in outputs(name) for reader in readers[net]}
            waiting = [reader for reader in after if reader not in parts]
            if waiting:
                stack += waiting
                continue
            votes = Counter(parts[reader] for reader in after if parts[reader])
            parts[name] = min(votes, key=lambda part: (-votes[part], part)) if votes else 0
            stack.pop()

    result = {}
    for name, (kind, _) in cells.items():
        if re.search(r"__(fill|endcap|antenna|tie|filltie)", kind):
            result[name] = 0, "none"
        elif re.match(r"(clkbuf|delaybuf|clkload)", name) or "__icg" in kind:
            result[name] = 0, "clock"
        elif is_register(kind):
            in_delay = ".u_delay." in register_net(name)
            result[name] = parts[name], "delay line" if in_delay else "register"
        elif re.search(r"__(clk)?(buf|inv)_", kind) and not re.fullmatch(r"_\d+_", name):
            result[name] = parts[name], "repair"
        else:
            result[name] = parts[name], "gate"
    return result


def png(width, lines):
    """Return a PNG file with these lines of gray pixels. This way, the layout job needs no picture library."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, len(lines), 8, 0, 0, 0, 0)
    pixels = zlib.compress(b"".join(b"\0" + line for line in lines), 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


def placed(design, library):
    """Return (instance, cell type, x, y, orientation) of each cell of a library. `design` is the text of a DEF file."""
    cells = rf"^\s*- (\S+) ({library}__\w+)[^;]*?\+ (?:PLACED|FIXED) \( (-?\d+) (-?\d+) \) (\w+)"
    return [
        (name.replace("\\", ""), kind, int(x), int(y), turn)
        for name, kind, x, y, turn in re.findall(cells, design, re.M)
    ]


def draw_placement(design, classes):
    """Return a picture of the placed cells. `design` is the text of a DEF file."""
    rows = [
        tuple(map(int, row)) for row in
        re.findall(r"^ROW \S+ \S+ (-?\d+) (-?\d+) \S+ DO (\d+) BY 1 STEP (\d+) 0", design, re.M)
    ]
    site = rows[0][3]
    heights = sorted({y for _, y, _, _ in rows})
    heights = range(heights[0], heights[-1] + 1, heights[1] - heights[0])  # SRAM macros interrupt the rows
    left = min(x for x, _, _, _ in rows)
    width = max((x - left) // site + count for x, _, count, _ in rows)
    in_row = defaultdict(list)
    for name, _, x, y, _ in placed(design, r"gf180mcu_fd_sc_\w+"):
        in_row[y].append((x, name))
    # Filler cells leave no gaps, so each cell reaches as far as the next one.
    lines = []
    for bottom in reversed(heights):
        line = bytearray(width)
        ends = [x + count * step for x, y, count, step in rows if y == bottom]
        cells = sorted(in_row[bottom])
        for (x, name), (after, _) in zip(cells, [*cells[1:], (max(ends, default=0), "")]):
            part, kind = classes.get(name, (0, "none"))
            first, last = (x - left) // site, (min([after] + [end for end in ends if end > x]) - left) // site
            line[first:last] = bytes([16 * part + KINDS.index(kind)]) * (last - first)
        lines.append(bytes(line))
    return png(width, lines)


def find_pads(design, cells, units):
    """Return "NAME X Y WIDTH HEIGHT" in um for each pad of a chip. NAME is that of its pin, or dvdd or dvss."""
    pads = []
    for name, kind, x, y, turn in placed(design, "gf180mcu_fd_io"):
        kind = kind.split("__")[1]
        if not re.match("fill|cor", kind):
            pins = {} if kind in ("dvdd", "dvss") else cells[name][1]
            width, height = PAD_UM if turn.strip("F") in "NS" else PAD_UM[::-1]
            pads.append(f"{pins.get('PAD') or pins.get('ASIG5V') or kind} {x / units:g} {y / units:g} {width} {height}")
    return pads


def find_macros(design, units):
    """Return "X Y WIDTH HEIGHT" in um for each SRAM macro."""
    macros = []
    for _, kind, x, y, _ in placed(design, "gf180mcu_fd_ip_sram"):
        words = int(re.search(r"__sram(\d+)x", kind)[1])
        macros.append(f"{x / units:g} {y / units:g} {MACRO_WIDTH} {MACRO_HEIGHTS[words]}")
    return macros


def print_layout(folder):
    folder = Path(folder)
    metrics = json.loads((folder / "metrics.json").read_text())
    definition = next(folder.glob("def/*.def")).read_text()
    result = {name: metrics.get(key) for name, key in METRICS.items()}
    for check in ("setup", "hold"):
        start = f"timing__{check}__ws__corner:"
        result[f"{check}_ns"] = {key[len(start):]: value for key, value in metrics.items() if key.startswith(start)}
    units = int(re.search(r"^UNITS DISTANCE MICRONS (\d+)", definition, re.M)[1])
    step = int(re.search(r"^ROW .* STEP (\d+) 0", definition, re.M)[1])
    heights = sorted({int(y) for y in re.findall(r"^ROW \S+ \S+ -?\d+ (-?\d+) ", definition, re.M)})
    result["site_um"] = [step / units, (heights[1] - heights[0]) / units]
    corners = re.findall(r"\( (-?\d+) (-?\d+) \)", re.search(r"^DIEAREA (.*);", definition, re.M)[1])
    result["block_um"] = [abs(int(b) - int(a)) / units for a, b in zip(corners[0], corners[-1])]
    power = folder / "power.json"
    if power.exists():  # only FFTs have one
        result["power"] = json.loads(power.read_text())
    cells = read_netlist(next(folder.glob("nl/*.nl.v")).read_text())
    # Only chips have pads, and only designs with SRAM have macros.
    blocks = {"pads_um": find_pads(definition, cells, units), "macros_um": find_macros(definition, units)}
    if any(blocks.values()):
        result["core_um"] = [float(side) for side in metrics["design__core__bbox"].split()]
        result |= {name: found for name, found in blocks.items() if found}
    print(f"{MARK} json {json.dumps(result)}")

    text = base64.b64encode(draw_placement(definition, classify(cells))).decode()
    for start in range(0, len(text), 1000):
        print(f"{MARK} png {text[start:start + 1000]}")


def github(address, *options):
    return subprocess.run(["gh", "api", address, *options], check=True, capture_output=True, text=True).stdout


def fetch(job):
    address = f"repos/{{owner}}/{{repo}}/actions/jobs/{job}"
    about = json.loads(github(address))
    lines = re.findall(rf"{MARK} (json|png) (.*)", github(f"{address}/logs"))
    results = [json.loads(text) for kind, text in lines if kind == "json"]
    if not results:
        raise SystemExit(f"job {job} printed no figure data")
    name = "chip-block" if about["name"].endswith("chip with a finished FFT") else about["name"].split()[-1]
    source = {"job": about["html_url"], "commit": about["head_sha"], "finished": about["completed_at"]}
    DATA.mkdir(exist_ok=True)
    (DATA / f"{name}.json").write_text(json.dumps({"design": name, **source, **results[0]}, indent=2) + "\n")
    (DATA / f"{name}.png").write_bytes(base64.b64decode("".join(text.strip() for kind, text in lines if kind == "png")))
    print(f"Wrote {name}.json and {name}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("print").add_argument("folder", help="the finished layout, such as build/fft64/runs/ci/final")
    commands.add_parser("fetch").add_argument("jobs", nargs="+", metavar="JOB")
    args = parser.parse_args()
    if args.command == "print":
        print_layout(args.folder)
    else:
        for job in args.jobs:
            fetch(job)


if __name__ == "__main__":
    main()
