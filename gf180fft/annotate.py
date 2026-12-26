"""Prepare a finished netlist for a simulation in Icarus Verilog with the delays in an SDF file.

    python3 -m gf180fft.annotate NETLIST SDF MODELS... --output FOLDER

Icarus can't use these files as they come from LibreLane and the foundry:

- It splits the name of a cell at every dot, also where a dot is part of the name.
- It passes over delays with a condition, and if two lines give delays for the
  same pins, it keeps only the last one.
- For each delay, it searches all cells of a module. A finished layout has them all
  in one, more than half of them only fill the space between the others, and most
  wires have a delay of 0.000 ns. So this takes long.
- If a wire goes to several bits of a cell's bus, or comes from a bit and goes to
  several cells, it adds up the delays of its branches or finds no place for them.
- It doesn't know all the kinds of timing path in the foundry's models.

So this writes copies to FOLDER:

- netlist.v has the same cells and wires, without the cells that have no function.
  Names consist of letters, digits and underscores only. The cells stand in groups,
  each in a module of its own, but the wires stay in the main module. Between a
  wire and a bit of a bus, there is a cell `bus_bit` that only passes the bit on.
- delays.sdf has one line for each path through a cell, with the smallest and the
  largest delay among its lines, and one for each wire with a delay.
- cells.v has the foundry's models with the paths that the SDF file has delays for.
  Their logic stays as it is.

Compile them with -gspecify and -ginterconnect, and with -Tmax for the largest
delays or -Tmin for the smallest. This needs Icarus 13, because older versions
leave out the delays of the wires. Icarus never checks setup and hold times.
"""

import argparse
import math
import re
from pathlib import Path

# An escaped name in an SDF file, such as u_a\.b\[3\], and then perhaps a pin, such as .Z or .A[3]
PLACE = re.compile(r"((?:\\.|[^\\.])+)((?:\.[\w\[\]]+)?)")
# A cell without pins, or an antenna diode
FILLER = re.compile(r"^ *(?:\w+__antenna \\?(\S+) +\([^;]*\)|\w+ \\?(\S+) +\(\));\n", re.M)
CELL = re.compile(r"^ *(?!module )(\w+) (\w+) +\(([^;]*)\);\n", re.M)
WIRE = re.compile(r"(?<![\w'.])[A-Za-z_]\w*")  # in the connections of a cell, such as .A(clk), .B(1'b0)
BUS_BIT = "\nmodule bus_bit(input A, output Z);\n  assign Z = A;\nendmodule\n"
LINE = re.compile(
    r'\(CELLTYPE "(?P<kind>\w+)"\)'
    r"|\(INSTANCE (?P<cell>\S+)\)"
    r"|\(INTERCONNECT (?P<start>\S+) (?P<end>\S+) (?P<wire>[^\n]*)\)"
    r"|\(IOPATH (?:\(\w+ (?P<edge>\w+)\)|(?P<input>\S+)) (?P<output>\S+) \((?P<rise>[^)]*)\) \((?P<fall>[^)]*)\)"
)


def plain_names(netlist):
    """Return a plain name for each escaped one in a netlist, as {r"u_a.b[3]": "u_a_b_3_"}."""
    taken = set(re.findall(r"\w+", netlist))
    names = {}
    for name in dict.fromkeys(re.findall(r"\\(\S+)", netlist)):
        plain = re.sub(r"\W", "_", name)
        while plain in taken:
            plain += "_"
        taken.add(plain)
        names[name] = plain
    return names


def rename(place, names):
    """Return a cell from an SDF file, and perhaps its pin, with the cell's plain name."""
    if "\\" not in place:
        return place
    name, pin = PLACE.fullmatch(place).groups()
    return names[re.sub(r"\\(.)", r"\1", name)] + pin


def read_sdf(text, names, fillers):
    """Return the wires, [(start, end, delays)], and {cell: (kind, {(input, output): (rises, falls)})}."""
    if "(TIMESCALE 1ns)" not in text or "(DIVIDER .)" not in text:
        raise ValueError("expected times in ns and names with dots")
    wires, cells = [], {}
    for line in LINE.finditer(text):
        if line["kind"]:
            kind = line["kind"]
        elif line["cell"]:
            paths = {}
            cells[rename(line["cell"], names)] = kind, paths
        elif line["wire"]:
            start, end = rename(line["start"], names), rename(line["end"], names)
            if re.search("[1-9]", line["wire"]) and end.rpartition(".")[0] not in fillers:
                wires.append((start, end, line["wire"]))
        else:
            # The foundry's SRAM macros have the same delay for each bit of an output.
            pins = line["edge"] or line["input"], line["output"].partition("[")[0]
            for values, key in zip(paths.setdefault(pins, ([], [])), ("rise", "fall")):
                values += map(float, filter(None, line[key].split(":")))
    return wires, cells


def bus_bits(bus):
    """Return the parts of a bus such as `a, b[7:6], 2'b00`, one for each bit. The rest of a constant is empty."""
    bits = []
    for part in map(str.strip, bus.split(",")):
        if piece := re.fullmatch(r"(\w+)\[(\d+):(\d+)\]", part):
            bits += [f"{piece[1]}[{index}]" for index in range(int(piece[2]), int(piece[3]) - 1, -1)]
        else:
            constant = re.match(r"(\d+)'", part)
            bits += [part, *[""] * (int(constant[1]) - 1 if constant else 0)]
    return bits


def split_buses(netlist, wires):
    """Give each bit of a cell's bus its own port. Return the new netlist and wires.

    Only SRAM macros have buses. A cell without a delay stands between each bit and its wire.
    """
    starts = {start for start, _, _ in wires}
    bits = {place for start, end, _ in wires for place in (start, end) if "." in place and place.endswith("]")}
    prefix = "bus_bit"
    while prefix in netlist:
        prefix += "_"
    places, added = {}, []

    def split(cell):
        def split_bus(port):
            nets = bus_bits(port[2])
            for index, net in enumerate(reversed(nets)):
                place = f"{cell[2]}.{port[1]}[{index}]"
                if place in bits:
                    name = f"{prefix}{len(added)}"
                    nets[-1 - index] = f"{name}_net"
                    ends = (f"{name}_net", net) if place in starts else (net, f"{name}_net")
                    added.append(f" wire {name}_net;\n bus_bit {name} (.A({ends[0]}), .Z({ends[1]}));\n")
                    places[place] = f"{name}.Z" if place in starts else f"{name}.A"
            return f".{port[1]}({{{', '.join(filter(None, nets))}}})"

        return re.sub(r"\.(\w+) *\(\{([^{}]*)\}\)", split_bus, cell[0])

    body, end, rest = CELL.sub(split, netlist).partition("endmodule")
    if bits - places.keys():
        raise ValueError(f"no single wires at {', '.join(sorted(bits - places.keys()))}")
    wires = [(places.get(start, start), places.get(stop, stop), delays) for start, stop, delays in wires]
    return "".join([body, *added, end, rest]), wires


def group_cells(netlist, design):
    """Put the cells of a netlist with plain names into groups. Return the new netlist and {cell: group}.

    A group has no ports. Its cells name the wires of the main module in full, as in `fft64.clk`.
    """
    cells = CELL.findall(netlist)
    size = math.isqrt(len(cells)) + 1
    prefix = "cells"
    while prefix in netlist:
        prefix += "_"
    groups, modules, instances = {}, [], []
    for start in range(0, len(cells), size):
        group = f"{prefix}{start // size}"
        instances.append(f" {design}_{group} {group} ();\n")
        modules.append(f"\nmodule {design}_{group};\n")
        for kind, cell, connections in cells[start:start + size]:
            groups[cell] = group
            modules.append(f" {kind} {cell} ({WIRE.sub(rf'{design}.\g<0>', connections)});\n")
        modules.append("endmodule\n")
    body, end, rest = CELL.sub("", netlist).partition("endmodule")
    return "".join([body, *instances, end, rest, *modules]), groups


def write_sdf(design, wires, cells, groups):
    def span(values):
        return f"({min(values)}:{min(values)}:{max(values)})" if values else "()"

    def path(place):
        cell = place.partition(".")[0]
        return f"{groups[cell]}.{place}" if cell in groups else place

    lines = [
        "(DELAYFILE", ' (SDFVERSION "3.0")', " (DIVIDER .)", " (TIMESCALE 1ns)",
        " (CELL", f'  (CELLTYPE "{design}")', "  (INSTANCE)", "  (DELAY (ABSOLUTE",
        *(f"   (INTERCONNECT {path(start)} {path(end)} {delays})" for start, end, delays in wires), "  ))", " )",
    ]
    for cell, (kind, paths) in cells.items():
        if paths:
            lines += [" (CELL", f'  (CELLTYPE "{kind}")', f"  (INSTANCE {path(cell)})", "  (DELAY (ABSOLUTE"]
            lines += [f"   (IOPATH {start} {end} {span(rises)} {span(falls)})" for (start, end), (rises, falls) in paths.items()]
            lines += ["  ))", " )"]
    return "\n".join([*lines, ")\n"])


def in_ns(model):
    """Return the text of a model file with all times in ns.

    Icarus takes each delay in an SDF file as a multiple of the time unit of some
    model. The foundry's SRAM macros have ps, so their own delays need a new unit.
    """
    if re.search(r"^`timescale 1 ?ps", model, re.M):
        model = re.sub(r"#(\w+)", r"#(\1 / 1000.0)", model)
    if "`delay_mode_path" in model:
        # Only timing paths count, not the delays of the gates inside. Icarus doesn't know that.
        model = re.sub(r"#1 ", "", model)
    return "`timescale 1ns / 1ps\n" + re.sub(r"^`timescale.*", "", model, flags=re.M)


def write_models(models, cells):
    """Return the foundry's models with one timing path for each input and output that have delays."""
    paths = {}
    for kind, found in cells.values():
        paths.setdefault(kind, {}).update(found)

    def with_paths(model):
        lines = [f"({start} *> {end}) = 0;" for start, end in paths.get(model[1], {})]

        def replace(specify):
            paths.pop(model[1], None)
            # The model of an SRAM macro uses some of these constants for its logic.
            kept = re.findall(r"\bspecparam\b[^;]*;", specify[0])
            return "\n    ".join(["specify", *kept, *lines]) + "\n  endspecify"

        return re.sub(r"\bspecify\b.*?\bendspecify\b", replace, model[0], flags=re.S)

    text = re.sub(r"^module (\w+).*?^endmodule\b", with_paths, "\n".join(map(in_ns, models)), flags=re.M | re.S)
    missing = [kind for kind, found in paths.items() if found]
    if missing:
        raise ValueError(f"no models with timing paths for {', '.join(sorted(missing))}")
    return text


def main(netlist, sdf, models, output):
    netlist, sdf = netlist.read_text(), sdf.read_text()
    names = plain_names(netlist)
    fillers = {names.get(cell, cell) for found in FILLER.findall(netlist) for cell in found if cell}
    wires, cells = read_sdf(sdf, names, fillers)
    design = re.search(r'\(DESIGN "(\w+)"\)', sdf)[1]
    netlist = re.sub(r"\\(\S+)", lambda name: names[name[1]], FILLER.sub("", netlist))
    netlist, wires = split_buses(netlist, wires)
    netlist, groups = group_cells(netlist, design)
    files = {
        "netlist.v": netlist,
        "cells.v": write_models([file.read_text() for file in models], cells) + BUS_BIT,
        "delays.sdf": write_sdf(design, wires, cells, groups),
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (output / name).write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("netlist", type=Path)
    parser.add_argument("sdf", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    main(**vars(parser.parse_args()))
