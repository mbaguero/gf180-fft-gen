"""Prove that a finished netlist does the same as the Verilog it was made from.

    python3 -m gf180fft.prove FOLDER NETLIST LIBRARY

FOLDER is what the generator wrote, NETLIST a netlist of the foundry's cells, such as
`final/nl/fft64.nl.v` of a LibreLane run, and LIBRARY the cells' file for any corner,
such as `gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib` of the process files.

A simulation only covers the samples that it sends. This covers all of them. The state
of a circuit is what its registers hold: flip-flops and the latches of delay lines. If
each register of the netlist belongs to one of the Verilog, and in every state both get
the same next value and both circuits give the same outputs, then they stay in step
forever. So this comes down to comparing logic without memory, one function for each
register and output, which ABC does.

- Which registers belong together is a guess, first from their names and then from what
  they compute. Synthesis also merges registers that always hold the same value or its
  inverse, and leaves out those that never change. A wrong guess can only make the
  proof fail, because the comparison covers each of these too.
- A clock gate that stops the clock counts as part of a register's next value: it keeps
  the old one. Its enable has to arrive in time, which the timing checks cover.
- The Verilog leaves open what a register holds when the power comes on. Registers that
  synthesis merged must then agree, as they do from the first time that they are loaded.
"""

import argparse
import collections
import itertools
import json
import random
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

CELLS = "gf180mcu_fd_sc_mcu7t5v0__"

# The library describes its clock gates in a way that Yosys doesn't read.
CLOCK_GATE = """
module {name} (input CLK, input E, input TE, output Q);
    reg open;
    always @* if (~CLK) open = E | TE;
    assign Q = CLK & open;
endmodule
"""

FLIP_FLOP, LATCH, GATE_LATCH = "$_DFF_P_", "$_DLATCH_P_", "$_DLATCH_N_"

# Yosys's logic gates: their inputs, what they compute for many states at a time, and their truth table.
NOT = "$_NOT_"
GATES = {
    NOT: ("A", lambda ones, a: a ^ ones, "0 1"),
    "$_AND_": ("AB", lambda ones, a, b: a & b, "11 1"),
    "$_OR_": ("AB", lambda ones, a, b: a | b, "1- 1\n-1 1"),
    "$_XOR_": ("AB", lambda ones, a, b: a ^ b, "10 1\n01 1"),
    "$_MUX_": ("ABS", lambda ones, a, b, s: (a & ~s) | (b & s), "1-0 1\n-11 1"),
}

STATES = 256  # random states to compare before the proof
ONES = (1 << STATES) - 1

Register = collections.namedtuple("Register", "kind data enable")  # without a clock gate, `enable` is None


def yosys(folder, script):
    """Run Yosys in the folder, which holds all files that the script needs."""
    program = shutil.which("yowasp-yosys") or shutil.which("yosys")
    if program is None:
        raise SystemExit("This needs Yosys: pip install yowasp-yosys")
    done = subprocess.run([program, "-p", script], cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit("\n".join((done.stdout + done.stderr).splitlines()[-9:]))
    return done.stdout


class Unpaired(Exception):
    """A function depends on a register that has no partner yet."""


class Circuit:
    """A design as simple gates, registers and SRAM macros."""

    def __init__(self, path, clock="clk"):
        modules = json.loads(path.read_text())["modules"].values()
        design = next(module for module in modules if module["attributes"].get("top"))
        self.names = collections.defaultdict(list)  # wire -> its names
        self.wires = {}  # name -> wire
        for name, net in design["netnames"].items():
            for wire, bit in zip(net["bits"], itertools.count(net.get("offset", 0))):
                full = name if len(net["bits"]) == 1 else f"{name}[{bit}]"
                self.wires[full] = wire
                self.names[wire].append(full)
        self.clock = design["ports"][clock]["bits"][0]
        self.inputs, self.outputs = {}, {}  # wire -> name, name -> wire
        for port, value in design["ports"].items():
            for bit, wire in enumerate(value["bits"]):
                if value["direction"] == "output":
                    self.outputs[f"{port}[{bit}]"] = wire
                elif port != clock:
                    self.inputs[wire] = f"{port}[{bit}]"

        self.gates, cells = {}, {}  # wire -> what drives it
        macros = []
        for name, cell in design["cells"].items():
            kind, pins = cell["type"], cell["connections"]
            if kind in GATES:
                self.gates[pins["Y"][0]] = (kind, [pins[pin][0] for pin in GATES[kind][0]])
            elif kind == FLIP_FLOP:
                cells[pins["Q"][0]] = (kind, pins["D"][0], pins["C"][0])
            elif kind in (LATCH, GATE_LATCH):
                cells[pins["Q"][0]] = (kind, pins["D"][0], pins["E"][0])
            elif "_sram__" in kind:
                macros.append((name, pins))
            else:
                raise SystemExit(f"{name} is a {kind}, which this can't handle.")

        self.registers = {
            wire: Register(kind, data, self.enable(cells, clock)[0])
            for wire, (kind, data, clock) in cells.items() if kind != GATE_LATCH
        }
        # A macro keeps its contents. It behaves the same if all that goes into it is the same.
        for name, pins in macros:
            enable, stopped = self.enable(cells, pins.pop("CLK")[0])
            self.outputs[f"{name}.CLK"] = enable if stopped else "1"
            for pin, wires in pins.items():
                for bit, wire in enumerate(wires):
                    if pin == "Q":
                        self.inputs[wire] = f"{name}.Q[{bit}]"
                    else:
                        self.outputs[f"{name}.{pin}[{bit}]"] = wire

    def behind_inverters(self, wire):
        """Follow a wire back to where it comes from. The flag tells whether it is inverted there."""
        inverted = False
        while wire in self.gates and self.gates[wire][0] == NOT:
            wire, inverted = self.gates[wire][1][0], not inverted
        return wire, inverted

    def enable(self, cells, wire):
        """Return the enable of the clock gate that drives a clock wire, and whether there is one."""
        source, inverted = self.behind_inverters(wire)
        if (source, inverted) == (self.clock, False):
            return None, False
        if not inverted and self.gates.get(source, (None,))[0] == "$_AND_":
            ends = [self.behind_inverters(end) for end in self.gates[source][1]]
            if (self.clock, False) in ends:
                latch, inverted = ends[ends[0] == (self.clock, False)]
                kind, enable, gate_clock = cells.get(latch, (None, None, None))
                if kind == GATE_LATCH and not inverted and self.enable(cells, gate_clock) == (None, False):
                    return enable, True
        raise SystemExit(f"{self.names[wire][0]} is neither the clock nor comes from a clock gate.")

    def evaluate(self, wire, known, more=None):
        """Compute a wire in many states at a time. New results go to `more`, or else to `known`."""
        more = known if more is None else more
        todo = [wire]
        while todo:
            wire = todo[-1]
            if wire in more or wire in known:
                todo.pop()
                continue
            if wire not in self.gates:
                if wire in self.registers:
                    raise Unpaired
                raise SystemExit(f"{(self.names.get(wire) or ['A wire'])[0]} has no driver.")
            kind, inputs = self.gates[wire]
            missing = [i for i in inputs if i not in more and i not in known]
            if missing:
                todo += missing
                continue
            more[wire] = GATES[kind][1](ONES, *[more[i] if i in more else known[i] for i in inputs])
            todo.pop()
        return more[wire] if wire in more else known[wire]


class Pairing:
    """Which registers of both circuits hold the same value.

    A register is written as (0, wire) in the Verilog and (1, wire) in the netlist. `same`
    maps it to the one that it follows and whether it is inverted. Those that never change
    follow None.
    """

    def __init__(self, circuits):
        self.circuits = verilog, netlist = circuits
        self.same = {(0, wire): ((0, wire), False) for wire in verilog.registers}
        self.nameless = []
        inverters = collections.defaultdict(list)
        for output, (kind, inputs) in netlist.gates.items():
            if kind == NOT:
                inverters[inputs[0]].append(output)
        named = set()
        for wire in netlist.registers:
            partner = self.partner_by_name(wire, inverters)
            if partner:
                self.same[1, wire] = partner
                named.add(partner[0])
            else:
                self.nameless.append((1, wire))
        self.leaders = [register for register in self.same if register in named]
        self.nameless = [(0, wire) for wire in verilog.registers if (0, wire) not in named] + self.nameless
        self.pair_by_function()

    def partner_by_name(self, wire, inverters):
        """Look for a register of the Verilog with a name that a register's wire has, or one behind it."""
        verilog, netlist = self.circuits
        todo, seen = collections.deque([(wire, False)]), set()
        while todo:
            wire, inverted = todo.popleft()
            if wire in seen:
                continue
            seen.add(wire)
            for name in netlist.names[wire]:
                if verilog.wires.get(name) in verilog.registers:
                    return (0, verilog.wires[name]), inverted
            todo += [(output, not inverted) for output in inverters[wire]]
        return None

    def leader(self, register):
        """Return the register at the end of the chain, and whether this one is inverted."""
        inverted = False
        while register in self.same and self.same[register][0] != register:
            register, flipped = self.same[register]
            inverted ^= flipped
        return register, inverted

    def known(self, values):
        """Return what each circuit's registers and inputs hold, if the leaders hold these values."""
        known = []
        for side, circuit in enumerate(self.circuits):
            wires = {"0": 0, "1": ONES, **{wire: values[name] for wire, name in circuit.inputs.items()}}
            if side == 0:
                wires["x"] = 0  # left open by the Verilog
            for wire in circuit.registers:
                leader, inverted = self.leader((side, wire))
                if leader is None or leader in values:
                    wires[wire] = (values[leader] if leader else 0) ^ (ONES if inverted else 0)
            known.append(wires)
        return known

    def pair_by_function(self):
        """Pair the registers without a name, by what they compute from the others."""
        numbers = random.Random(1)
        values = {key: numbers.getrandbits(STATES) for key in [
            *((0, wire) for wire in self.circuits[0].registers), *self.circuits[0].inputs.values(),
        ]}
        found = True
        while found and self.nameless:
            known = self.known(values)
            leaders = {}
            for register in self.leaders:
                self.add(leaders, register, known)
            found = False
            for register in list(self.nameless):
                side, wire = register
                try:
                    function = self.function(register, known)
                except Unpaired:
                    continue
                kind, low, high = function
                if kind == FLIP_FLOP and low == 0:
                    self.same[register] = None, False
                elif kind == FLIP_FLOP and high == ONES:
                    self.same[register] = None, True
                elif function in leaders:
                    self.same[register] = leaders[function]
                else:
                    if side == 0:
                        self.add(leaders, register, known)
                    continue
                self.nameless.remove(register)
                found = True

    def add(self, leaders, register, known):
        """List a register's function and that of its inverse."""
        kind, low, high = self.function(register, known)
        leaders.setdefault((kind, low, high), (register, False))
        inverse = (kind, high ^ ONES, low ^ ONES) if kind == FLIP_FLOP else (kind, low, high ^ ONES)
        leaders.setdefault(inverse, (register, True))

    def function(self, register, known):
        """Return what a register does, in a form that doesn't depend on what it holds now.

        For a flip-flop, this is its next value if it holds 0 and if it holds 1. For a latch,
        it is when it opens and what it then takes.
        """
        side, wire = register
        circuit, known = self.circuits[side], known[side]
        kind, data, enable = circuit.registers[wire]
        if kind == LATCH:
            return kind, circuit.evaluate(enable, known, {}), circuit.evaluate(data, known, {})
        results = []
        for held in (0, ONES):
            more = {wire: held}
            taken = circuit.evaluate(data, known, more)
            loaded = ONES if enable is None else circuit.evaluate(enable, known, more)
            results.append((taken & loaded) | (held & ~loaded))
        return kind, *results


def functions(pairing):
    """List what has to be equal: (what it is, Verilog's side, netlist's side).

    A side is (which circuit, wire, inverted, enable, held). Without an enable, it is just
    the wire. With one, it is the wire if the enable is high, and else what is held.
    """
    verilog, netlist = pairing.circuits
    if set(verilog.outputs) != set(netlist.outputs) or set(verilog.inputs.values()) != set(netlist.inputs.values()):
        raise SystemExit("The two have different ports or SRAM macros.")
    pairs = [
        (f"output {name}", (0, wire, False, None, None), (1, netlist.outputs[name], False, None, None))
        for name, wire in verilog.outputs.items()
    ]
    for register in [(side, wire) for side, circuit in enumerate(pairing.circuits) for wire in circuit.registers]:
        leader, inverted = pairing.leader(register)
        if leader == register:
            continue
        side, wire = register
        circuit = pairing.circuits[side]
        name = f"register {circuit.names[wire][-1]}"
        kind, data, enable = circuit.registers[wire]
        if leader is None:
            pairs.append((name, (0, "1" if inverted else "0", False, None, None), (side, data, False, enable, wire)))
            continue
        first = pairing.circuits[leader[0]].registers[leader[1]]
        if first.kind != kind:
            raise SystemExit(f"{name} is a flip-flop on one side and a latch on the other.")
        if kind == FLIP_FLOP:
            pairs.append((name, (*leader[:1], first.data, False, first.enable, leader[1]), (side, data, inverted, enable, wire)))
        else:
            pairs.append((name, (leader[0], first.data, False, None, None), (side, data, inverted, None, None)))
            pairs.append((f"enable of {name}", (leader[0], first.enable, False, None, None), (side, enable, False, None, None)))
    return pairs


def differences(pairing, pairs):
    """Name the functions that differ in one of many random states."""
    numbers = random.Random(2)
    leaders = {pairing.leader((side, wire))[0] for side, circuit in enumerate(pairing.circuits) for wire in circuit.registers}
    keys = sorted(leaders - {None}) + sorted(pairing.circuits[0].inputs.values())
    known = pairing.known({key: numbers.getrandbits(STATES) for key in keys})

    def value(side):
        circuit, wire, inverted, enable, held = side
        result = pairing.circuits[circuit].evaluate(wire, known[circuit])
        if enable is not None:
            loaded = pairing.circuits[circuit].evaluate(enable, known[circuit])
            result = (result & loaded) | (known[circuit][held] & ~loaded)
        return result ^ (ONES if inverted else 0)

    return [name for name, first, second in pairs if value(first) != value(second)]


def write_blif(path, pairing, sides):
    """Write one side of all functions as logic for ABC."""
    circuits = pairing.circuits
    names = {name: f"i{number}" for number, name in enumerate(circuits[0].inputs.values())}
    sources = [{wire: (names[name], False) for wire, name in circuit.inputs.items()} for circuit in circuits]
    states = {}
    for side, circuit in enumerate(circuits):
        for wire in circuit.registers:
            leader, inverted = pairing.leader((side, wire))
            source = "zero" if leader is None else states.setdefault(leader, f"s{len(states)}")
            sources[side][wire] = source, inverted
    constants = {"0": "zero", "1": "one", "x": "zero"}
    lines, written = [], set()

    def node(side, wire):
        return constants.get(wire) or f"n{side}_{wire}"

    def write(side, wire):
        todo = [wire]
        while todo:
            wire = todo.pop()
            if wire in constants or (side, wire) in written:
                continue
            written.add((side, wire))
            if wire in sources[side]:
                source, inverted = sources[side][wire]
                lines.append(f".names {source} {node(side, wire)}\n{'0' if inverted else '1'} 1")
            else:
                kind, inputs = circuits[side].gates[wire]
                lines.append(f".names {' '.join(node(side, i) for i in inputs)} {node(side, wire)}\n{GATES[kind][2]}")
                todo += inputs

    for number, (side, wire, inverted, enable, held) in enumerate(sides):
        write(side, wire)
        if enable is None:
            lines.append(f".names {node(side, wire)} f{number}\n{'0' if inverted else '1'} 1")
        else:
            write(side, enable)
            write(side, held)
            table = "01- 1\n-00 1" if inverted else "11- 1\n-01 1"
            lines.append(f".names {node(side, wire)} {node(side, enable)} {node(side, held)} f{number}\n{table}")
    path.write_text("\n".join([
        f".model {path.stem}", f".inputs {' '.join([*names.values(), *states.values()])}",
        f".outputs {' '.join(f'f{number}' for number in range(len(sides)))}",
        ".names zero", ".names one\n1", *lines, ".end\n",
    ]))


def read_circuits(folder, netlist, library, work):
    """Turn the Verilog and the netlist into simple gates."""
    settings = (folder / "config.yaml").read_text()
    top = re.search(r"^DESIGN_NAME: (\S+)", settings, re.M)[1]
    files = re.search(r"^VERILOG_FILES:\n((?:- .*\n)+)", settings, re.M)[1]
    sources = [folder / file for file in re.findall(r"^- dir::(\S+)", files, re.M)]
    macros = sorted((folder / "stubs").glob("*.v"))
    for number, source in enumerate([*sources, *macros]):
        shutil.copy(source, work / f"source{number}.v")
    shutil.copy(netlist, work / "netlist.v")
    shutil.copy(library, work / "cells.lib")
    gates = sorted(set(re.findall(rf"{CELLS}icgtp_\d+", netlist.read_text())))
    (work / "clock_gates.v").write_text("".join(CLOCK_GATE.format(name=name) for name in gates))
    stubs = "".join(f"read_verilog source{len(sources) + number}.v; " for number in range(len(macros)))
    simplify = "techmap; dffunmap; simplemap; setattr -unset src; clean"
    yosys(work, f"{stubs}read_verilog {' '.join(f'source{number}.v' for number in range(len(sources)))}; "
                f"hierarchy -check -top {top}; proc -norom; flatten -noscopeinfo; {simplify}; write_json verilog.json")
    # Hiding the names of the cells leaves only names that come from the Verilog.
    yosys(work, f"{stubs}read_verilog clock_gates.v; read_liberty -ignore_miss_func -nooverwrite cells.lib; "
                f"read_verilog netlist.v; hierarchy -check -top {top}; rename -hide {top}/t:{CELLS}*; "
                f"proc; flatten -noscopeinfo; {simplify}; write_json netlist.json")
    return Circuit(work / "verilog.json"), Circuit(work / "netlist.json")


def prove(folder, netlist, library):
    """Compare the netlist with the Verilog in the folder. Return a sentence for each problem, and the number of functions."""
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        pairing = Pairing(read_circuits(folder, netlist, library, work))
        pairs = functions(pairing)
        different = differences(pairing, pairs)
        if different:
            return [f"The {name} differs." for name in different], len(pairs)
        write_blif(work / "verilog.blif", pairing, [first for _, first, _ in pairs])
        write_blif(work / "netlist.blif", pairing, [second for _, _, second in pairs])
        # Yosys starts ABC only for a design with logic, so give it a gate.
        (work / "gate.v").write_text("module gate (input a, input b, output y); assign y = a & b; endmodule\n")
        log = yosys(work, "read_verilog gate.v; techmap; abc -script +cec,verilog.blif,netlist.blif")
    if "Networks are equivalent" in log:
        return [], len(pairs)
    failed = {int(number) for line in re.findall(r"failed for at least.*", log) for number in re.findall(r"\bf(\d+)", line)}
    return [f"The {pairs[number][0]} differs." for number in sorted(failed)] or ["ABC could not decide."], len(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="folder of the design, with its config.yaml")
    parser.add_argument("netlist", type=Path)
    parser.add_argument("library", type=Path)
    arguments = parser.parse_args()
    problems, count = prove(arguments.folder, arguments.netlist, arguments.library)
    if problems:
        raise SystemExit("\n".join([*problems[:20], f"{len(problems)} of {count} functions differ, or more."]))
    print(f"The netlist does the same as the Verilog. All {count} functions are equal.")


if __name__ == "__main__":
    main()
