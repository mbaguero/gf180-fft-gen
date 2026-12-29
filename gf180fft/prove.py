"""Prove that a finished netlist does the same as the Verilog it was made from.

    python3 -m gf180fft.prove FOLDER NETLIST LIBRARY [--blocks FILE ...]

FOLDER is what the generator wrote, NETLIST a netlist of the foundry's cells, such as
`final/nl/fft64.nl.v` of a LibreLane run, and LIBRARY the cells' file for any corner,
such as `gf180mcu_fd_sc_mcu7t5v0__tt_025C_5v00.lib` of the process files. A whole chip
also needs Verilog with the ports of its pads and other blocks.

A simulation only covers the samples that it sends. This covers all of them. The state
of a circuit is what its registers hold: flip-flops and the latches of delay lines. If
each register of the netlist belongs to one of the Verilog, and in every state both get
the same next value and both circuits give the same outputs, then they stay in step
forever. So this comes down to comparing logic without memory, one function for each
register and output, most of which ABC compares.

- Which registers belong together is a guess, first from their names and then from what
  they compute. Synthesis also merges registers that always hold the same value or its
  inverse, leaves out those that never change, and moves the registers in front of a
  table behind it. A wrong guess can only make the proof fail, because the comparison
  covers each of these too.
- A clock gate that stops the clock counts as an enable: without it, the register keeps
  its value. The enable has to arrive in time, which the timing checks cover.
- Functions of a few variables are compared for all of their values. That covers the
  multipliers, which are hard for ABC.
- The Verilog leaves open what a register holds when the power comes on. Registers that
  synthesis merged must then agree, as they do from the first time that they are loaded.
"""

import argparse
import collections
import functools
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

RISING, FALLING, LATCH, GATE_LATCH = "$_DFF_P_", "$_DFF_N_", "$_DLATCH_P_", "$_DLATCH_N_"

# Yosys's logic gates: their inputs, what they compute for many states at a time, and their truth table.
NOT = "$_NOT_"
GATES = {
    NOT: ("A", lambda ones, a: a ^ ones, "0 1"),
    "$_AND_": ("AB", lambda ones, a, b: a & b, "11 1"),
    "$_OR_": ("AB", lambda ones, a, b: a | b, "1- 1\n-1 1"),
    "$_XOR_": ("AB", lambda ones, a, b: a ^ b, "10 1\n01 1"),
    "$_MUX_": ("ABS", lambda ones, a, b, s: (a & ~s) | (b & s), "1-0 1\n-11 1"),
}

MOST_VARIABLES = 20  # to try all of their combinations
STATES = 1024  # random states to compare before the proof
ONES = (1 << STATES) - 1

Register = collections.namedtuple("Register", "kind data enable")  # `enable` is None if it always takes the data


def yosys(folder, script):
    """Run Yosys in the folder, which holds all files that the script needs."""
    program = shutil.which("yowasp-yosys") or shutil.which("yosys")
    if program is None:
        raise SystemExit("This needs Yosys: pip install yowasp-yosys")
    done = subprocess.run([program, "-p", script], cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit("\n".join((done.stdout + done.stderr).splitlines()[-9:]))
    return done.stdout


class Unknown(Exception):
    """A function depends on something that isn't known."""


class Values(dict):
    """What the wires of a circuit hold in many states at a time, one bit for each.

    `source` works out the wires that don't come from a gate, when something needs them.
    """

    def __init__(self, ones, source):
        super().__init__({"0": 0, "1": ones})
        self.source = source


class Circuit:
    """A design as simple gates, registers and blocks, such as pads and SRAM macros."""

    def __init__(self, path, clock):
        modules = json.loads(path.read_text())["modules"].values()
        design = next(module for module in modules if module["attributes"].get("top"))
        self.names = collections.defaultdict(list)  # wire -> its names
        self.wires = {}  # name -> wire
        for name, net in design["netnames"].items():
            for wire, bit in zip(net["bits"], itertools.count(net.get("offset", 0))):
                full = name if len(net["bits"]) == 1 else f"{name}[{bit}]"
                self.wires[full] = wire
                self.names[wire].append(full)
        cell, _, pin = clock.partition("/")  # a port, or the pin of a pad
        self.clock = (design["cells"][cell]["connections"][pin] if pin else design["ports"][clock]["bits"])[0]
        self.inputs, self.outputs = {}, {}  # wire -> name, name -> wire
        for port, value in design["ports"].items():
            for bit, wire in enumerate(value["bits"]):
                if value["direction"] == "output":
                    self.outputs[f"{port}[{bit}]"] = wire
                elif wire != self.clock:
                    self.inputs[wire] = f"{port}[{bit}]"

        self.gates, cells = {}, {}  # wire -> what drives it
        blocks = []
        for name, cell in design["cells"].items():
            kind, pins = cell["type"], cell["connections"]
            if kind in GATES:
                self.gates[pins["Y"][0]] = (kind, [pins[pin][0] for pin in GATES[kind][0]])
            elif kind in (RISING, FALLING):
                cells[pins["Q"][0]] = (kind, pins["D"][0], pins["C"][0])
            elif kind in (LATCH, GATE_LATCH):
                cells[pins["Q"][0]] = (kind, pins["D"][0], pins["E"][0])
            elif kind.startswith("$"):
                raise SystemExit(f"{name} is a {kind}, which this can't handle.")
            else:
                blocks.append((name, pins, cell["port_directions"]))

        self.registers = {}
        for wire, (kind, data, clock) in cells.items():
            if kind == LATCH:
                self.registers[wire] = Register(kind, data, self.enable(cells, clock)[0])
            elif kind != GATE_LATCH:
                source, inverted = self.behind_inverters(clock)
                if source == self.clock:
                    kind, enable = (FALLING if inverted ^ (kind == FALLING) else RISING), None
                elif kind == RISING:
                    enable, _ = self.enable(cells, clock)
                else:
                    raise SystemExit(f"{self.names[wire][0]} has a gated clock and takes its data at the falling edge.")
                self.registers[wire] = self.split_enable(wire, kind, data, enable)
        self.unknown = {self.clock, *cells, *self.inputs}  # what `evaluate` can't compute from gates
        # Whatever a block holds, it behaves the same if all that goes into it is the same.
        for name, pins, directions in blocks:
            for pin, wires in pins.items():
                for bit, wire in enumerate(wires):
                    place = f"{name}.{pin}[{bit}]"
                    if directions[pin] == "output":
                        if wire != self.clock:
                            self.inputs[wire] = place
                            self.unknown.add(wire)
                    elif pin.lower() == "clk":
                        enable, stopped = self.enable(cells, wire)
                        self.outputs[place] = enable if stopped else "1"
                    else:
                        self.outputs[place] = wire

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

    def split_enable(self, wire, kind, data, enable):
        """Find out when a flip-flop keeps its value because a multiplexer feeds it back."""
        while self.gates.get(data, (None,))[0] == "$_MUX_" and wire in self.gates[data][1][:2]:
            kept, taken, select = self.gates[data][1]
            if kept != wire:
                kept, taken = taken, kept
                self.gates[f"not_{select}"] = (NOT, [select])
                select = f"not_{select}"
            if enable is not None:
                self.gates[f"{enable}_and_{select}"] = ("$_AND_", [enable, select])
                select = f"{enable}_and_{select}"
            data, enable = taken, select
        return Register(kind, data, enable)

    def evaluate(self, wire, known, more=None):
        """Compute a wire. New results go to `more`, or else to `known`."""
        more = known if more is None else more
        todo = [wire]
        while todo:
            wire = todo[-1]
            if wire in more or wire in known:
                todo.pop()
            elif wire not in self.gates:
                known[wire] = known.source(wire)
            else:
                kind, inputs = self.gates[wire]
                missing = [i for i in inputs if i not in more and i not in known]
                if missing:
                    todo += missing
                else:
                    more[wire] = GATES[kind][1](known["1"], *[more[i] if i in more else known[i] for i in inputs])
        return more[wire] if wire in more else known[wire]

    def next_value(self, wire, known, held=None):
        """Compute what a flip-flop holds after the next clock edge."""
        kind, data, enable = self.registers[wire]
        if kind == LATCH:
            raise Unknown
        taken = self.evaluate(data, known, held)
        if enable is None:
            return taken
        loaded = self.evaluate(enable, known, held)
        return (taken & loaded) | (self.evaluate(wire, known, held) & ~loaded)

    def function(self, wire, known, held=()):
        """Return what a register does, in a form that doesn't depend on what it holds now.

        For a flip-flop, this is its next value if it holds 0 and if it holds 1, together
        with the registers in `held`. For a latch, it is when it opens and what it takes.
        """
        kind, data, enable = self.registers[wire]
        if kind == LATCH:
            return self.evaluate(enable, known), self.evaluate(data, known)
        return tuple(
            self.next_value(wire, known, dict.fromkeys([wire, *held], value)) for value in (0, known["1"]))

    def behind(self, wire):
        """Return the registers and inputs that a wire depends on."""
        todo, seen = [wire], set()
        while todo:
            wire = todo.pop()
            if wire not in seen:
                seen.add(wire)
                todo += self.gates[wire][1] if wire in self.gates else []
        return seen & (self.registers.keys() | self.inputs.keys())


class Pairing:
    """What each register of the netlist holds, in terms of the Verilog.

    A wire is written as (0, wire) in the Verilog and (1, wire) in the netlist. `same` maps
    a register to the wire that it follows and whether it is inverted. Those that never
    change follow None. Most registers follow one of the Verilog. But synthesis may also
    move the register in front of a table behind it. That one follows the table's output.
    """

    def __init__(self, circuits):
        self.circuits = verilog, netlist = circuits
        self.same = {}
        self.values = {}  # what the inputs and registers hold in many random states
        numbers = random.Random(1)
        for name in sorted({*verilog.inputs.values(), *netlist.inputs.values()}):
            self.values[name] = numbers.getrandbits(STATES)
        for register in [(side, wire) for side, circuit in enumerate(circuits) for wire in circuit.registers]:
            self.values[register] = random_state(numbers)

        inverters = collections.defaultdict(list)
        for output, (kind, inputs) in netlist.gates.items():
            if kind == NOT:
                inverters[inputs[0]].append(output)
        for wire in netlist.registers:
            partner = self.partner_by_name(wire, inverters)
            if partner:
                self.same[1, wire] = partner
        self.paired = {partner for partner, _ in self.same.values()}  # the netlist has these as well
        while self.join_equals() or self.pair_by_function():
            pass

    def partner_by_name(self, wire, inverters):
        """Look for a register of the Verilog with a name that a register's wire has, or one behind it."""
        verilog, netlist = self.circuits
        kind = netlist.registers[wire].kind
        todo, seen = collections.deque([(wire, False)]), set()
        while todo:
            wire, inverted = todo.popleft()
            if wire in seen:
                continue
            seen.add(wire)
            for name in netlist.names[wire]:
                partner = verilog.registers.get(verilog.wires.get(name))
                if partner and partner.kind == kind:
                    return (0, verilog.wires[name]), inverted
            todo += [(output, not inverted) for output in inverters[wire]]
        return None

    def follow(self, register):
        """Return the wire at the end of the chain, and whether this register is inverted."""
        inverted = False
        while register in self.same:
            register, flipped = self.same[register]
            inverted ^= flipped
        return register, inverted

    def values_now(self, ones, values):
        """Return what the wires of both circuits hold, given the values of the inputs and followed registers."""
        def source(side, wire):
            circuit = self.circuits[side]
            if wire in circuit.inputs:
                return values[circuit.inputs[wire]]
            if wire in circuit.registers:
                following, inverted = self.follow((side, wire))
                if following is None:
                    value = 0
                elif following in values:
                    value = values[following]
                else:
                    value = self.circuits[following[0]].evaluate(following[1], now[following[0]])
                return value ^ (ones if inverted else 0)
            if wire in circuit.unknown:
                raise Unknown
            if side == 0 and wire == "x":
                return 0  # the Verilog leaves this open
            raise SystemExit(f"{(circuit.names.get(wire) or ['A wire'])[0]} has no driver.")

        now = [Values(ones, functools.partial(source, side)) for side in (0, 1)]
        return now

    def values_next(self, now):
        """Return what they hold after the next clock edge, if they don't depend on the inputs."""
        def source(side, wire):
            if wire in self.circuits[side].registers:
                return self.circuits[side].next_value(wire, now[side])
            if wire == "x":
                return 0
            raise Unknown

        return [Values(now[side]["1"], functools.partial(source, side)) for side in (0, 1)]

    def variables(self, when, side, wire):
        """Return the inputs and followed registers that a wire depends on, now or after the next clock edge."""
        circuit = self.circuits[side]
        found = set()
        for end in circuit.behind(wire):
            if end in circuit.inputs:
                found.add(circuit.inputs[end])
                continue
            following, _ = self.follow((side, end))
            if when == "next":
                _, data, enable = circuit.registers[end]
                found |= self.variables("now", side, data)
                if enable is not None:
                    found |= self.variables("now", side, enable) | self.variables("now", side, end)
            elif following and self.is_register(following):
                found.add(following)
            elif following:
                found |= self.variables("now", *following)
        return found

    def is_register(self, place):
        side, wire = place
        return wire in self.circuits[side].registers

    def join_equals(self):
        """Join registers of the Verilog that always hold the same. Return whether there were any."""
        verilog = self.circuits[0]
        known = self.values_now(ONES, self.values)[0]
        first = {}
        found = False
        for wire, register in verilog.registers.items():
            if (0, wire) in self.same:
                continue
            function = verilog.function(wire, known)
            if register.kind != LATCH and (function[0] == 0 or function[1] == ONES):
                partner = None, function[0] != 0
            else:
                partner = first.get((register.kind, *function))
            if partner and self.always_equal(wire, *partner):
                self.same[0, wire] = partner
                found = True
            else:
                first.setdefault((register.kind, *function), ((0, wire), False))
                first.setdefault((register.kind, *inverse(register.kind, function, ONES)), ((0, wire), True))
        return found

    def always_equal(self, wire, source, inverted):
        """Try all states for two registers that seem to do the same, or for one that seems not to change.

        Some functions differ in very few states. If there are too many states to try, let
        the proof find that out, but only for a register that the netlist doesn't have.
        """
        verilog = self.circuits[0]
        wires = [wire] if source is None else [wire, source[1]]
        held = {(0, one) for one in wires}
        ends = {end for one in wires for end in verilog.registers[one][1:] if end is not None}
        variables = set().union(*(self.variables("now", 0, end) for end in ends)) - held
        if len(variables) > MOST_VARIABLES:
            return source is not None and (0, wire) not in self.paired
        ones, values = truth_table(variables)
        known = self.values_now(ones, {**values, **dict.fromkeys(held, 0)})[0]
        first, *others = (verilog.function(one, known, wires) for one in wires)
        if source is None:
            return first[1] == ones if inverted else first[0] == 0
        kind = verilog.registers[wire].kind
        return first == (inverse(kind, others[0], ones) if inverted else others[0])

    def pair_by_function(self):
        """Pair the netlist's registers without a partner by what they do. Return whether there were any."""
        verilog, netlist = self.circuits
        alone = [wire for wire, register in netlist.registers.items()
                 if register.kind != LATCH and (1, wire) not in self.same]
        if not alone:
            return False
        now = self.values_now(ONES, self.values)
        later = self.values_next(now)
        candidates = []
        for wire in itertools.chain(verilog.registers, verilog.gates):
            try:
                candidates.append((wire, verilog.evaluate(wire, now[0]), verilog.evaluate(wire, later[0])))
            except Unknown:
                pass
        found = False
        for wire in alone:
            low, high = netlist.function(wire, now[1])
            for candidate, held, taken in candidates:
                same = ((low & ~held) | (high & held)) == taken
                if not same and ((low & held) | (high & ~held)) != taken ^ ONES:
                    continue
                if all(verilog.registers[end].kind == netlist.registers[wire].kind for end in verilog.behind(candidate)):
                    self.same[1, wire] = (0, candidate), not same
                    found = True
                    break
        return found


def truth_table(variables):
    """Return ones for all combinations of the variables, and a column for each."""
    size = 1 << len(variables)
    columns = {}
    for number, variable in enumerate(sorted(variables, key=str)):
        period = 2 << number
        bits = (1 << (period // 2)) - 1
        while period < size:
            bits |= bits << period
            period *= 2
        columns[variable] = bits
    return (1 << size) - 1, columns


def inverse(kind, function, ones):
    """Return the function of a register that holds the inverse."""
    low, high = function
    return (low, high ^ ones) if kind == LATCH else (high ^ ones, low ^ ones)


def random_state(numbers):
    """Return random bits for many states. In half of the states, most registers hold the same."""
    low, high = (numbers.getrandbits(STATES // 4) for _ in range(2))
    for _ in range(2):
        low &= numbers.getrandbits(STATES // 4)
        high |= numbers.getrandbits(STATES // 4)
    return low | high << STATES // 4 | numbers.getrandbits(STATES // 2) << STATES // 2


def functions(pairing):
    """List what has to be equal: (what it is, Verilog's side, netlist's side).

    A side is (when, which circuit, wire, inverted). `when` is "now", or "next" for the
    value after the next clock edge.
    """
    verilog, netlist = pairing.circuits
    lonely = sorted(set(verilog.outputs) ^ set(netlist.outputs))
    if lonely:
        raise SystemExit(f"Only one of the two has {lonely[0]}, and {len(lonely) - 1} more ports or pins of blocks.")
    pairs = {
        (("now", 0, wire, False), ("now", 1, netlist.outputs[name], False)): f"output {name}"
        for name, wire in verilog.outputs.items()
    }
    differ = differs(pairing, ONES, pairing.values)
    for side, circuit in enumerate(pairing.circuits):
        for wire, register in circuit.registers.items():
            source, inverted = pairing.follow((side, wire))
            if source == (side, wire):
                continue
            name = f"register {circuit.names[wire][-1]}"
            first = verilog.registers.get(source[1]) if source else None
            data = enable = None
            if first and first.enable is not None and register.enable is not None:
                data = ("now", 0, first.data, False), ("now", side, register.data, inverted)
                enable = ("now", 0, first.enable, False), ("now", side, register.enable, False)
            if register.kind == LATCH:
                if data is None or first.kind != LATCH:
                    raise SystemExit(f"The {name} is a latch, but not in the Verilog.")
            elif source is None:
                pairs[("now", 0, "0", False), ("next", side, wire, inverted)] = name
                continue
            elif data is None or differ(*data) or differ(*enable):
                pairs[("next", *source, False), ("next", side, wire, inverted)] = name
                continue
            # Two short questions are easier to answer than one about what the register holds next.
            pairs[data] = name
            pairs.setdefault(enable, f"enable of {name}")
    return [(name, *sides) for sides, name in pairs.items()]


def differs(pairing, ones, values):
    """Return a function that says whether two sides differ for any of these values."""
    now = pairing.values_now(ones, values)
    known = {"now": now, "next": pairing.values_next(now)}

    def value(when, side, wire, inverted):
        return pairing.circuits[side].evaluate(wire, known[when][side]) ^ (ones if inverted else 0)

    return lambda first, second: value(*first) != value(*second)


def write_blif(path, pairing, sides):
    """Write one side of all functions as logic for ABC."""
    circuits = pairing.circuits
    inputs = sorted({*circuits[0].inputs.values(), *circuits[1].inputs.values()})
    names = {name: f"i{number}" for number, name in enumerate(inputs)}
    states = {}  # the wires that others follow
    lines, written = [], set()

    def node(when, side, wire):
        return {"0": "zero", "1": "one", "x": "zero"}.get(wire) or f"{when}{side}_{wire}"

    def write(*start):
        todo = [start]
        while todo:
            when, side, wire = place = todo.pop()
            if wire in ("0", "1", "x") or place in written:
                continue
            written.add(place)
            circuit = circuits[side]
            if wire in circuit.gates:
                kind, inputs = circuit.gates[wire]
                needed, table = [(when, side, i) for i in inputs], GATES[kind][2]
            elif when == "next":
                _, data, enable = circuit.registers[wire]
                needed, table = [("now", side, data)], "1 1"
                if enable is not None:
                    needed, table = needed + [("now", side, enable), ("now", side, wire)], "11- 1\n-01 1"
            elif wire in circuit.inputs:
                lines.append(f".names {names[circuit.inputs[wire]]} {node(*place)}\n1 1")
                continue
            else:
                source, inverted = pairing.follow((side, wire))
                table = "0 1" if inverted else "1 1"
                if source is None:
                    needed = [("now", 0, "0")]
                elif source[1] in circuits[source[0]].registers:
                    lines.append(f".names {states.setdefault(source, f's{len(states)}')} {node(*place)}\n{table}")
                    continue
                else:
                    needed = [("now", *source)]
            lines.append(f".names {' '.join(node(*other) for other in needed)} {node(*place)}\n{table}")
            todo += needed

    for side, circuit in enumerate(circuits):  # both files need the same inputs in the same order
        for wire in circuit.registers:
            source, _ = pairing.follow((side, wire))
            if source and source[1] in circuits[source[0]].registers:
                states.setdefault(source, f"s{len(states)}")
    for number, (when, side, wire, inverted) in enumerate(sides):
        write(when, side, wire)
        lines.append(f".names {node(when, side, wire)} f{number}\n{'0' if inverted else '1'} 1")
    path.write_text("\n".join([
        f".model {path.stem}", f".inputs {' '.join([*names.values(), *states.values()])}",
        f".outputs {' '.join(f'f{number}' for number in range(len(sides)))}",
        ".names zero", ".names one\n1", *lines, ".end\n",
    ]))


def read_circuits(folder, netlist, library, blocks, work):
    """Turn the Verilog and the netlist into simple gates."""
    settings = (folder / "config.yaml").read_text()
    top = re.search(r"^DESIGN_NAME: (\S+)", settings, re.M)[1]
    clock = (re.search(r"^CLOCK_NET: (\S+)", settings, re.M) or re.search(r"^CLOCK_PORT: (\S+)", settings, re.M))[1]
    files = re.search(r"^VERILOG_FILES:\n((?:- .*\n)+)", settings, re.M)[1]
    sources = [folder / file for file in re.findall(r"^- dir::(\S+)", files, re.M)]
    for header in {header for source in sources for header in source.parent.glob("*.svh")}:
        shutil.copy(header, work)

    def read(name, files, options=""):
        for number, file in enumerate(files):
            shutil.copy(file, work / f"{name}{number}.v")
        return "".join(f"read_verilog -sv {options} {name}{number}.v; " for number in range(len(files)))

    # Keep the blocks that nothing in the design depends on.
    ports = read("block", [*sorted((folder / "stubs").glob("*.v")), *blocks], "-lib") + "setattr -mod -set keep 1 =*; "
    shutil.copy(library, work / "cells.lib")
    gates = sorted(set(re.findall(rf"{CELLS}icgtp_\d+", netlist.read_text())))
    (work / "clock_gates.v").write_text("".join(CLOCK_GATE.format(name=name) for name in gates))
    simplify = "techmap; dffunmap; simplemap; setattr -unset src; clean"
    yosys(work, f"{ports}{read('source', sources)}"
                f"hierarchy -check -top {top}; proc -norom; flatten -noscopeinfo; {simplify}; write_json verilog.json")
    # Hiding the names of the cells leaves only names that come from the Verilog.
    yosys(work, f"{ports}read_verilog clock_gates.v; read_liberty -ignore_miss_func -nooverwrite cells.lib; "
                f"{read('netlist', [netlist])}hierarchy -check -top {top}; rename -hide {top}/t:{CELLS}*; "
                f"proc; flatten -noscopeinfo; {simplify}; write_json netlist.json")
    return Circuit(work / "verilog.json", clock), Circuit(work / "netlist.json", clock)


def prove(folder, netlist, library, blocks=()):
    """Compare the netlist with the Verilog in the folder. Return a sentence for each problem, and the number of functions."""
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        pairing = Pairing(read_circuits(folder, netlist, library, blocks, work))
        pairs = functions(pairing)
        # Trying all values takes little time for a few variables, even for the multipliers,
        # which are hard for ABC.
        small, large = collections.defaultdict(list), []
        for pair in pairs:
            variables = frozenset().union(*(pairing.variables(*side[:3]) for side in pair[1:]))
            if len(variables) <= MOST_VARIABLES:
                small[variables].append(pair)
            else:
                large.append(pair)
        small["random"] = large
        different = []
        for variables, group in small.items():
            differ = differs(pairing, *((ONES, pairing.values) if variables == "random" else truth_table(variables)))
            different += [name for name, *sides in group if differ(*sides)]
        if large and not different:
            different = compare(work, pairing, large)
    return [f"The {name} differs." for name in different], len(pairs)


def compare(work, pairing, pairs):
    """Let ABC prove that all of these functions are equal, or else name some that aren't."""
    write_blif(work / "verilog.blif", pairing, [first for _, first, _ in pairs])
    write_blif(work / "netlist.blif", pairing, [second for _, _, second in pairs])
    # Yosys starts ABC only for a design with logic, so give it a gate.
    (work / "gate.v").write_text("module gate (input a, input b, output y); assign y = a & b; endmodule\n")
    log = yosys(work, "read_verilog gate.v; techmap; abc -script +cec,verilog.blif,netlist.blif")
    if "Networks are equivalent" in log:
        return []
    failed = {int(number) for line in re.findall(r"failed for at least.*", log) for number in re.findall(r"\bf(\d+)", line)}
    if not failed:
        raise SystemExit("ABC could not decide whether the two are the same.")
    return [pairs[number][0] for number in sorted(failed)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path, help="folder of the design, with its config.yaml")
    parser.add_argument("netlist", type=Path)
    parser.add_argument("library", type=Path)
    parser.add_argument("--blocks", type=Path, nargs="+", default=[], metavar="FILE",
                        help="Verilog with the ports of other blocks in the design, such as pads")
    arguments = parser.parse_args()
    problems, count = prove(arguments.folder, arguments.netlist, arguments.library, arguments.blocks)
    if problems:
        raise SystemExit("\n".join([*problems[:20], f"{len(problems)} of {count} functions differ, or more."]))
    print(f"The netlist does the same as the Verilog. All {count} functions are equal.")


if __name__ == "__main__":
    main()
