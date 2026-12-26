"""Simulate a finished netlist with the delays of its cells and wires.

LibreLane writes these delays to an SDF file for each corner. Icarus reads only
some of that, and checks no setup or hold times. So this puts the delays into the
netlist, as parameters of cell models that it writes itself.

A register, latch or clock gate reports data that changes too close to the edge
that stores it. What it then holds is unknown, as in the real cell.
"""

import collections
import re
import subprocess
from pathlib import Path

LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"
IO_DELAY = 0.2  # of a clock period, as in LibreLane's timing rules for the inputs and outputs

CHECK = """\
`timescale 1ns / 1ps

module timing;
    reg     watch      = 1'b0;
    integer violations = 0;
endmodule

// Reports data that changes less than SETUP before `store` rises, or less than
// HOLD after it. `violated` then changes.
module timing_check #(parameter SETUP = 0, HOLD = 0) (input wire data, input wire store, output reg violated);
    realtime changed = 0, stored = 0;

    task report(input [8*5-1:0] kind);
        if (timing.watch) begin
            $display("%0s violation in %m at %0.3f ns", kind, $realtime);
            timing.violations = timing.violations + 1;
            violated = ~violated;
            if (timing.violations == 100) $finish(0);
        end
    endtask

    initial violated = 1'b0;

    always @(data) begin
        changed = $realtime;
        if (changed - stored < HOLD) report("Hold");
    end

    always @(posedge store) begin
        stored = $realtime;
        if (stored - changed < SETUP) report("Setup");
    end
endmodule
"""


class Memory(collections.namedtuple("Memory", "clock store data logic")):
    """A cell that stores data: its clock pin, what rises to store the data, the pins with data, and its logic.

    Names in lower case are signals inside the cell, after the delays of its pins.
    """


MEMORIES = {
    "dffq": Memory("CLK", "clk", ["D"], """\
    reg stored;
    always @(posedge clk) stored <= d;
    always @(violated_d) stored <= 1'bx;
    assign q = stored;
"""),
    "latq": Memory("E", "~e", ["D"], """\
    reg stored;
    always @* if (e) stored = d;
    always @(violated_d) stored = 1'bx;
    assign q = stored;
"""),
    "icgtp": Memory("CLK", "clk", ["E", "TE"], """\
    reg stored;
    always @* if (~clk) stored = e | te;
    always @(violated_e or violated_te) stored = 1'bx;
    assign q = clk & stored;
"""),
}


def read_sdf(text, pick):
    """Read the text of an SDF file. `pick` chooses among several values for one delay.

    Return the delays of the wires as {(cell, pin): (rise, fall)}, those of the
    cells as {cell: {(input, output): (rise, fall)}}, and the setup and hold times
    as {cell: {("SETUP" or "HOLD", pin): time}}. All are in ns.
    """
    if "(TIMESCALE 1ns)" not in text:
        raise ValueError("expected times in ns")
    wires, paths, limits = {}, {}, {}
    for match in re.finditer(
        r"\(INSTANCE (?P<cell>\S+)\)"
        r"|\(INTERCONNECT \S+ (?P<to>\S+) \((?P<to_rise>[^)]*)\) \((?P<to_fall>[^)]*)\)"
        r"|\(IOPATH (?P<input>\S+) (?P<output>\S+) \((?P<rise>[^)]*)\) \((?P<fall>[^)]*)\)"
        r"|\((?P<limit>SETUP|HOLD) \(\w+ (?P<pin>\w+)\) \(\w+ \w+\) \((?P<time>[^)]*)\)",
        text,
    ):
        if match["cell"]:
            cell = match["cell"].replace("\\", "")
            paths[cell], limits[cell] = collections.defaultdict(lambda: ([], [])), collections.defaultdict(list)
        elif match["to"]:
            name, _, pin = match["to"].replace("\\", "").rpartition(".")
            wires[name, pin] = tuple(pick(map(float, match[key].split(":"))) for key in ("to_rise", "to_fall"))
        elif match["input"]:
            for values, key in zip(paths[cell][match["input"], match["output"]], ("rise", "fall")):
                values += map(float, filter(None, match[key].split(":")))
        else:
            limits[cell][match["limit"], match["pin"]] += map(float, match["time"].split(":"))
    paths = {
        cell: {path: (pick(rises), pick(falls)) for path, (rises, falls) in found.items()} for cell, found in paths.items()
    }
    return wires, paths, {cell: {key: max(times) for key, times in found.items()} for cell, found in limits.items()}


def split_paths(paths, pick):
    """Split a cell's delays, {(input, output): (rise, fall)}, into {input: delay} and {output: (rise, fall)}.

    An output gets the smallest delay of its paths, and the inputs add the rest.
    """
    outputs = {
        output: tuple(min(delay[edge] for (_, end), delay in paths.items() if end == output) for edge in (0, 1))
        for output in {output for _, output in paths}
    }
    inputs = {
        pin: pick(each - least for (start, output), delay in paths.items() if start == pin
                  for each, least in zip(delay, outputs[output]))
        for pin in {pin for pin, _ in paths}
    }
    return inputs, outputs


def memory_of(kind):
    return MEMORIES.get(kind.removeprefix(f"{LIBRARY}__").rpartition("_")[0])


def parameters(kind, cell, wires, paths, limits, pick):
    """Return the parameters {name: ns} of one cell's model."""
    memory = memory_of(kind)
    if memory:
        # If the hold time is negative, the cell sees its data that much later than its clock.
        inputs = {pin: max(0, -limits["HOLD", pin]) for pin in memory.data} | {memory.clock: 0}
        outputs = {"Q": tuple(map(pick, zip(*paths.values())))}
        checks = {f"{pin}_SETUP": limits["SETUP", pin] - inputs[pin] for pin in memory.data}
        checks |= {f"{pin}_HOLD": max(0, limits["HOLD", pin]) for pin in memory.data}
    else:
        inputs, outputs = split_paths(paths, pick)
        checks = {}
    delays = {pin: [more + wire for wire in wires.get((cell, pin), (0, 0))] for pin, more in inputs.items()} | outputs
    return {f"{pin}_{edge}": delay for pin, pair in delays.items() for edge, delay in zip(("RISE", "FALL"), pair)} | checks


def model(kind, logic):
    """Return the model of a kind of cell. `logic` has models without delays of the cells that store nothing."""
    memory = memory_of(kind)
    if memory:
        inputs, outputs, extra = [memory.clock, *memory.data], ["Q"], ""
        names = [f"{pin}_{limit}" for pin in memory.data for limit in ("SETUP", "HOLD")]
        body = memory.logic + "".join(
            f"    wire violated_{pin.lower()};\n"
            f"    timing_check #({pin}_SETUP, {pin}_HOLD) check_{pin.lower()} ({pin.lower()}, {memory.store}, violated_{pin.lower()});\n"
            for pin in memory.data
        )
    else:
        [plain] = re.findall(rf"^module {kind}\(.*?^endmodule\n", logic, re.M | re.S)
        inputs, outputs = (re.findall(rf"^  {way} (\w+);", plain, re.M) for way in ("input", "output"))
        names, extra = [], plain.replace(kind, f"{kind}_logic")
        body = f"    {kind}_logic u_logic ({', '.join(f'.{pin}({pin.lower()})' for pin in inputs + outputs)});\n"
    names += [f"{pin}_{edge}" for pin in inputs + outputs for edge in ("RISE", "FALL")]
    ports = [f"input wire {pin}" for pin in inputs] + [f"output wire {pin}" for pin in outputs]
    wires = [f"    wire #({pin}_RISE, {pin}_FALL) {pin.lower()} = {pin};\n" for pin in inputs]
    wires += [f"    wire {pin.lower()};\n    assign #({pin}_RISE, {pin}_FALL) {pin} = {pin.lower()};\n" for pin in outputs]
    return f"""\
{extra}
module {kind} #(parameter {", ".join(f"{name} = 0" for name in names)}) ({", ".join(ports)});
{"".join(wires)}{body}endmodule
"""


def add_delays(netlist, sdf, logic, pick):
    """Return Verilog of a netlist and its cells, with the delays from the text of an SDF file.

    `logic` has models of the cells without delays. `pick` is `max` for a slow
    corner, or `min` for a fast one.
    """
    wires, paths, limits = read_sdf(sdf, pick)
    kinds, unused = set(), set(paths)

    def with_delays(match):
        kind, name = match["kind"], match["name"]
        if re.search("__(fill|endcap|antenna)", kind):
            return ""
        kinds.add(kind)
        cell = name.strip().removeprefix("\\")
        if re.search("__tie[hl]$", kind):
            return match[0]
        unused.remove(cell)
        values = parameters(kind, cell, wires, paths[cell], limits[cell], pick)
        return f"{kind} #({', '.join(f'.{key}({value:.3f})' for key, value in values.items())}) {name} ({match['pins']});"

    text = re.sub(rf"(?P<kind>{LIBRARY}__\w+) (?P<name>\\\S+ |\w+) ?\((?P<pins>[^;]*)\);", with_delays, netlist)
    if unused:
        raise ValueError(f"the netlist has no cells {sorted(unused)[:5]}")
    return "\n".join([CHECK, *(model(kind, logic) for kind in sorted(kinds)), text])


def top_level(name, width, period, high):
    """Return a module that takes the place of an FFT in its testbench, around the netlist {name}_netlist.

    The testbench changes the inputs 1 ns after a clock edge, and reads the outputs
    1 ns before the next. The timing rules leave less time than that on both sides.
    `high` is for how much of its period the clock is high, up to one half.
    """
    inputs = {"rst": 1, "i_valid": 1, "o_ready": 1, "i_re": width, "i_im": width}
    outputs = {"i_ready": 1, "o_valid": 1, "o_first": 1, "o_re": width, "o_im": width}
    ports = [f"input wire [{bits - 1}:0] {port}" for port, bits in inputs.items()]
    ports += [f"output wire [{bits - 1}:0] {port}" for port, bits in outputs.items()]
    wait = IO_DELAY * period - 1
    wires = [f"    wire [{bits - 1}:0] inner_{port};\n" for port, bits in {**inputs, **outputs}.items()]
    wires += [f"    assign #({wait}) inner_{port} = {port};\n" for port in inputs]
    wires += [f"    assign #({wait}) {port} = inner_{port};\n" for port in outputs]
    return f"""\
module {name} (input wire clk, {", ".join(ports)});
    wire late;
    assign #({high * period}) late = clk;
{"".join(wires)}\
    {name}_netlist u_netlist (.clk(clk & ~late), {", ".join(f".{port}(inner_{port})" for port in [*inputs, *outputs])});
    always @(negedge inner_rst) timing.watch = 1'b1;
endmodule
"""


def simulate(verilog, folder, name, width, build_dir, period, high=0.5):
    """Run the testbench that the generator wrote into a folder on Verilog from `add_delays`. Return its output."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    verilog = verilog.replace(f"module {name} (", f"module {name}_netlist (")
    (build_dir / "timed.v").write_text(verilog + top_level(name, width, period, high))
    subprocess.run(
        ["iverilog", "-g2012", "-o", "timed", "-s", f"{name}_tb", "-s", "timing", f"-P{name}_tb.PERIOD={period}",
         "timed.v", str(Path(folder).resolve() / "test" / f"{name}_tb.v")],
        cwd=build_dir, check=True,
    )
    program = (build_dir / "timed").resolve()
    return subprocess.run(["vvp", "-n", str(program)], cwd=folder, check=True, capture_output=True, text=True).stdout
