"""Check the simulation with real delays, and run it on a finished netlist.

For the finished netlist, FFT_NETLIST is its path in LibreLane's results, FFT_FOLDER
is the folder that the generator wrote the FFT to, and PDK_ROOT is the folder that
holds gf180mcuD.
"""

import json
import os
import random
import re
import subprocess
from pathlib import Path

import pytest
from delays import CHECK, LIBRARY, add_delays, read_sdf, simulate, split_paths
from gf180fft.generate import generate
from model.fft import Config
from netlist import cell_models

SDF = """\
(DELAYFILE
 (SDFVERSION "3.0")
 (DIVIDER .)
 (TIMESCALE 1ns)
 (CELL
  (CELLTYPE "test")
  (INSTANCE)
  (DELAY
   (ABSOLUTE
{wires}
   )
  )
 )
{cells}
)
"""


def sdf(wires, cells):
    """Return an SDF file in OpenSTA's style, from {"from to": (rise, fall)} and [(kind, name, lines)]."""
    def times(values):
        return " ".join(f"({value:.3f}:{value:.3f}:{value:.3f})" for value in values)

    return SDF.format(
        wires="\n".join(f"    (INTERCONNECT {ends} {times(delay)})" for ends, delay in wires.items()),
        cells="\n".join(
            f' (CELL\n  (CELLTYPE "{LIBRARY}__{kind}")\n  (INSTANCE {name})\n{lines})' for kind, name, lines in cells
        ),
    )


def run(verilog, testbench, folder, **parameters):
    """Run a testbench called `bench`, and return its output."""
    (folder / "test.v").write_text(verilog + testbench)
    options = [f"-Pbench.{name}={value}" for name, value in parameters.items()]
    subprocess.run(["iverilog", "-g2012", "-o", "test", "-s", "bench", "-s", "timing", *options, "test.v"], cwd=folder, check=True)
    return subprocess.run(["vvp", "-n", "test"], cwd=folder, check=True, capture_output=True, text=True).stdout


def test_read_sdf():
    text = sdf({r"a\.b\[3\].Z u\.v\[7\]\$x.A1": (0.25, 0.5), "clk c.CLK": (0.1, 0.2), "c.Q o_re[3]": (1, 1)}, [
        ("nand2_1", r"u\.v\[7\]\$x", """\
  (DELAY
   (ABSOLUTE
    (IOPATH A1 ZN (0.100:0.150:0.200) (0.300:0.300:0.300))
    (COND A2===1'b1
     (IOPATH A1 ZN () (0.400:0.400:0.400)))
   )
  )
"""),
        ("latq_1", "c", """\
  (TIMINGCHECK
    (SETUP (posedge D) (negedge E) (0.232:0.232:0.232))
    (SETUP (negedge D) (negedge E) (1.019:1.019:1.019))
    (HOLD (posedge D) (negedge E) (-0.075:-0.075:-0.075))
    (HOLD (negedge D) (negedge E) (-0.711:-0.711:-0.711))
    (WIDTH (posedge E) (0.798:0.798:0.798))
  )
"""),
    ])
    wires, paths, limits = read_sdf(text, max)
    assert wires == {("u.v[7]$x", "A1"): (0.25, 0.5), ("c", "CLK"): (0.1, 0.2), ("", "o_re[3]"): (1, 1)}
    assert paths == {"u.v[7]$x": {("A1", "ZN"): (0.2, 0.4)}, "c": {}}
    assert limits == {"u.v[7]$x": {}, "c": {("SETUP", "D"): 1.019, ("HOLD", "D"): -0.075}}
    assert read_sdf(text, min)[1]["u.v[7]$x"] == {("A1", "ZN"): (0.1, 0.3)}
    with pytest.raises(ValueError, match="ns"):
        read_sdf(text.replace("1ns", "1ps"), max)


@pytest.mark.parametrize("pick", [max, min])
def test_paths_are_never_too_short_or_too_long(pick):
    """In a slow corner the split delays may add up to a bit more than in the file, and in a fast one to less."""
    rng = random.Random(1)
    for _ in range(100):
        paths = {
            (pin, output): (rng.uniform(0.1, 2), rng.uniform(0.1, 2)) for pin in ("A", "B", "C") for output in ("CO", "S")
        }
        inputs, outputs = split_paths(paths, pick)
        assert min(inputs.values()) >= 0
        for (pin, output), delay in paths.items():
            for want, given in zip(delay, outputs[output]):
                assert pick(inputs[pin] + given, want) == pytest.approx(inputs[pin] + given)
    assert split_paths({("I", "ZN"): (0.5, 0.7)}, pick) == ({"I": 0}, {"ZN": (0.5, 0.7)})


# A register, an inverter and a register. From one to the other, data that rises takes
# 1.0 + 0.2 + 0.7 + 0.05 ns, and data that falls takes 1.3 + 0.25 + 0.5 + 0.05 ns.
PIPE = rf"""
module pipe (clk, d, q);
 input clk, d;
 output q;
 wire middle;
 wire \next[0] ;
 {LIBRARY}__dffq_1 first (.CLK(clk),
    .D(d),
    .Q(middle));
 {LIBRARY}__inv_1 \u_a.inv[3]  (.I(middle),
    .ZN(\next[0] ));
 {LIBRARY}__dffq_1 last (.CLK(clk),
    .D(\next[0] ),
    .Q(q));
 {LIBRARY}__fill_1 FILLER_0_1 ();
endmodule
"""
INVERTER = f"""\
module {LIBRARY}__inv_1(I, ZN);
  input I;
  wire I;
  output ZN;
  wire ZN;
  assign ZN = ~I;
endmodule
"""
REGISTER = """\
  (DELAY
   (ABSOLUTE
    (IOPATH CLK Q (1.000:1.000:1.000) (1.300:1.300:1.300))
   )
  )
  (TIMINGCHECK
    (SETUP (posedge D) (posedge CLK) (0.400:0.400:0.400))
    (SETUP (negedge D) (posedge CLK) (0.450:0.450:0.450))
    (HOLD (posedge D) (posedge CLK) (0.100:0.100:0.100))
    (HOLD (negedge D) (posedge CLK) (0.120:0.120:0.120))
  )
"""
PIPE_BENCH = """
module bench;
    parameter PERIOD = 10;
    reg        clk = 1'b0, d = 1'b0;
    wire       q;
    reg  [1:0] sent = 2'b00;
    integer    n, wrong = 0;
    pipe u_pipe (clk, d, q);
    initial begin
        for (n = 0; n < 40; n = n + 1) begin
            if (n == 5) timing.watch = 1'b1;
            #(PERIOD / 2.0) clk = 1'b1;
            if (n > 5 && q !== ~sent[1]) wrong = wrong + 1;
            sent = {sent[0], d};
            #(PERIOD / 2.0) clk = 1'b0;
            d = $random;
        end
        $display("%0d wrong, %0d violations", wrong, timing.violations);
    end
endmodule
"""


def pipe(skew):
    """Return the pipe with its delays. The second register gets the clock `skew` ns after the first."""
    wires = {
        "clk first.CLK": (0.1, 0.1), "clk last.CLK": (0.1 + skew, 0.1 + skew),
        r"first.Q u_a\.inv\[3\].I": (0.2, 0.25), r"u_a\.inv\[3\].ZN last.D": (0.05, 0.05),
    }
    inverter = "  (DELAY\n   (ABSOLUTE\n    (IOPATH I ZN (0.500:0.500:0.500) (0.700:0.700:0.700))\n   )\n  )\n"
    return PIPE, sdf(wires, [
        ("dffq_1", "first", REGISTER), ("inv_1", r"u_a\.inv\[3\]", inverter), ("dffq_1", "last", REGISTER),
    ]), INVERTER


@pytest.mark.parametrize("skew,period,clean", [
    (0.2, 2.351, True), (0.2, 2.349, False),  # 2.1 ns for data that falls, and 0.45 ns of setup time, less the skew
    (1.829, 10, True), (1.831, 10, False),  # 1.95 ns for data that rises, less 0.12 ns of hold time
])
def test_violations_start_where_they_should(tmp_path, skew, period, clean):
    result = run(add_delays(*pipe(skew), max), PIPE_BENCH, tmp_path, PERIOD=period).splitlines()[-1]
    assert (result == "0 wrong, 0 violations") == clean


def test_every_cell_needs_its_delays():
    netlist, delays, logic = pipe(0)
    with pytest.raises(KeyError, match="another"):
        add_delays(netlist.replace(" first ", " another "), delays, logic, max)
    with pytest.raises(ValueError, match="another"):
        add_delays(netlist, delays + "(INSTANCE another)", logic, max)


# Each cell with a memory, and what stores its data
CELLS = {
    "dffq_1 u_cell (.CLK(store), .D(d), .Q(q));": "posedge CLK",
    "latq_1 u_cell (.E(open), .D(d), .Q(q));": "negedge E",
    "icgtp_1 u_cell (.CLK(store), .E(d), .TE(1'b0), .Q(q));": "posedge CLK",
    "icgtp_1 u_cell (.CLK(store), .E(1'b0), .TE(d), .Q(q));": "posedge CLK",
}
CELL_BENCH = """
module bench;
    parameter CHANGE = 0; // when the data changes, in ns after the edge that stores it
    reg store = 1'b0, d = 1'b0;
    wire q;
    one u_one (store, ~store, d, q);
    initial begin
        #10 store = 1'b1;
        #5 store = 1'b0;
        timing.watch = 1'b1;
        #5 store = 1'b1;
        #4 $display("holds %b", q);
        $finish(0);
    end
    initial #(20 + CHANGE) d = 1'b1;
endmodule
"""


@pytest.mark.parametrize("setup,hold", [(0.4, 0.1), (1, -0.5)])
@pytest.mark.parametrize("cell", CELLS)
def test_what_a_cell_stores(tmp_path, cell, setup, hold):
    """New data must come before the setup time or after the hold time. What the cell holds is unknown otherwise."""
    kind, edge = cell.split()[0], CELLS[cell]
    limits = "".join(
        f"    ({limit} (posedge {pin}) ({edge}) ({time}:{time}:{time}))\n"
        for pin in re.findall(r"\.(D|E|TE)\(", cell) if pin not in edge for limit, time in (("SETUP", setup), ("HOLD", hold))
    )
    lines = f"  (DELAY\n   (ABSOLUTE\n    (IOPATH {edge.split()[1]} Q (0.1:0.1:0.1) (0.1:0.1:0.1))\n   )\n  )\n  (TIMINGCHECK\n{limits}  )\n"
    netlist = f"module one (store, open, d, q);\n input store, open, d;\n output q;\n {LIBRARY}__{cell}\nendmodule\n"
    verilog = add_delays(netlist, sdf({}, [(kind, "u_cell", lines)]), "", max)
    for change, holds in ((-setup - 0.001, "1"), (-setup + 0.001, "x"), (hold - 0.001, "x"), (hold + 0.001, "0")):
        output = run(verilog, CELL_BENCH, tmp_path, CHANGE=change)
        assert output.endswith(f"holds {holds}\n")
        assert ("violation" in output) == (holds == "x")


def test_testbench_runs_around_a_netlist(tmp_path):
    files = generate(Config(16), tmp_path / "fft16")
    verilog = "\n".join([CHECK, *(file.read_text() for file in files)])
    assert "PASS" in simulate(verilog, tmp_path / "fft16", "fft16", 16, tmp_path / "build", 25)
    fault = verilog.replace("assign o_first = ", "assign o_first = ~")
    assert fault != verilog
    assert "FAIL" in simulate(fault, tmp_path / "fft16", "fft16", 16, tmp_path / "build", 25)


@pytest.mark.skipif("FFT_NETLIST" not in os.environ, reason="FFT_NETLIST is not set")
@pytest.mark.parametrize("corner,pick,speed", [
    ("max_ss_125C_4v50", max, 1), ("min_ff_n40C_5v50", min, 1), ("max_ss_125C_4v50", max, 1.5),
])
def test_finished_netlist_with_delays(tmp_path, corner, pick, speed):
    """It works in the slowest and the fastest corner, and fails with a clock that is too fast.

    The clock is high for 40% of its period, the least that the timing rule for the latches allows.
    """
    folder, netlist = (Path(os.environ[name]).resolve() for name in ("FFT_FOLDER", "FFT_NETLIST"))
    summary = json.loads((folder / "summary.json").read_text())
    if summary["sram_macros"]:
        pytest.skip("the SRAM macros have no model with delays yet")
    name = summary["module"]
    delays = netlist.parents[1] / "sdf" / corner / f"{name}__{corner}.sdf"
    verilog = add_delays(netlist.read_text(), delays.read_text(), cell_models(tmp_path).read_text(), pick)
    output = simulate(verilog, folder, name, summary["width"], tmp_path, 1000 / summary["clock_mhz"] / speed, 0.4)
    passed = "PASS" in output and "violation" not in output
    assert passed == (speed == 1), output[-1000:]
