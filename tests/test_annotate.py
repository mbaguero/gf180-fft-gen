"""Check the files that prepare a finished netlist for `$sdf_annotate`, and run it on one.

ICARUS_13 is the folder that holds iverilog and vvp of version 13. Older versions
can't read the delays of wires. For the finished netlist, FFT_NETLIST is its path in
LibreLane's results, FFT_FOLDER is the folder that the generator wrote the FFT to,
and PDK_ROOT is the folder that holds gf180mcuD.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from gf180fft.annotate import bus_bits, insert, main, plain_names, read_sdf, write_models

CELLS = "gf180mcu_fd_sc_mcu7t5v0"
SRAM = "gf180mcu_fd_ip_sram__sram64x8m8wm1"
VENDOR = Path(__file__).resolve().parent / "vendor"
needs_icarus = pytest.mark.skipif("ICARUS_13" not in os.environ, reason="ICARUS_13 is not set")

# Models with the kinds of timing path that the foundry's have.
MODELS = f"""\
module {CELLS}__xor2_1( A2, A1, Z );
input A1, A2;
output Z;
  xor (Z, A1, A2);
  specify
	// specify_block_begin
	ifnone
	// comb arc posedge A1 --> (Z:A1)
	 (posedge A1 => (Z:A1)) = (1.0,1.0);
	ifnone
	 (negedge A1 => (Z:A1)) = (1.0,1.0);
	if(A1===1'b1)
	 (A2 => Z) = (1.0,1.0);
	ifnone
	 (A2 => Z) = (1.0,1.0);
	// specify_block_end
  endspecify
endmodule

module {CELLS}__dffq_1( CLK, D, Q );
input CLK, D;
output Q;
reg notifier, q;
  always @(posedge CLK) q <= D;
  buf (Q, q);
  specify
	(posedge CLK => (Q : D))  = (1.0,1.0);
	$setup(posedge D,posedge CLK,1.0,notifier);
  endspecify
endmodule

module {CELLS}__antenna( I );
input I;
endmodule

module {CELLS}__nand4_1( A );
input A;
  specify
	$width(posedge A,1.0,0);
  endspecify
endmodule
"""
NETLIST = f"""\
module tiny (clk, d, q, o, p);
 input clk;
 input [3:0] d;
 output q;
 output [7:0] o;
 output p;
 wire \\u_a.next[0] ;
 wire two;
 {CELLS}__xor2_1 \\u_a.u_b[3]  (.A1(d[0]),
    .A2(d[1]),
    .Z(\\u_a.next[0] ));
 {CELLS}__dffq_1 u_a_u_b_3_ (.CLK(clk),
    .D(\\u_a.next[0] ),
    .Q(q));
 {CELLS}__antenna \\ANTENNA_u_a.u_b[3]_A1  (.I(d[0]));
 {CELLS}__fillcap_16 FILLER_0_1 ();
 {SRAM} \\u_mem.u_sram  (.CLK(clk),
    .CEN(d[2]),
    .GWEN(d[3]),
    .WEN(8'h00),
    .A({{\\u_a.next[0] , 1'b0, \\u_a.next[0] , 3'b000}}),
    .D(8'ha5),
    .Q({{o[7:3], two, o[1:0]}}));
 {CELLS}__xor2_1 last (.A1(two),
    .A2(1'b0),
    .Z(o[2]));
 {CELLS}__xor2_1 other (.A1(two),
    .A2(1'b0),
    .Z(p));
endmodule
"""
SDF = f"""\
(DELAYFILE
 (SDFVERSION "3.0")
 (DESIGN "tiny")
 (DIVIDER .)
 (TIMESCALE 1ns)
 (CELL
  (CELLTYPE "tiny")
  (INSTANCE)
  (DELAY
   (ABSOLUTE
    (INTERCONNECT d[0] u_a\\.u_b\\[3\\].A1 (0.100:0.100:0.100) (0.200:0.200:0.200))
    (INTERCONNECT d[1] u_a\\.u_b\\[3\\].A2 (0.000:0.000:0.000))
    (INTERCONNECT d[0] ANTENNA_u_a\\.u_b\\[3\\]_A1.I (0.100:0.100:0.100) (0.200:0.200:0.200))
    (INTERCONNECT u_a\\.u_b\\[3\\].Z u_a_u_b_3_.D (0.010:0.010:0.010) (0.020:0.020:0.020))
    (INTERCONNECT clk u_a_u_b_3_.CLK (0.300:0.300:0.300) (0.400:0.400:0.400))
    (INTERCONNECT clk u_mem\\.u_sram.CLK (0.500:0.500:0.500) (0.600:0.600:0.600))
    (INTERCONNECT u_a\\.u_b\\[3\\].Z u_mem\\.u_sram.A[3] (0.050:0.050:0.050) (0.060:0.060:0.060))
    (INTERCONNECT u_a\\.u_b\\[3\\].Z u_mem\\.u_sram.A[5] (0.150:0.150:0.150) (0.160:0.160:0.160))
    (INTERCONNECT u_mem\\.u_sram.Q[2] last.A1 (0.070:0.070:0.070) (0.080:0.080:0.080))
    (INTERCONNECT u_mem\\.u_sram.Q[2] other.A1 (0.170:0.170:0.170) (0.180:0.180:0.180))
   )
  )
 )
 (CELL
  (CELLTYPE "{CELLS}__xor2_1")
  (INSTANCE u_a\\.u_b\\[3\\])
  (DELAY
   (ABSOLUTE
    (IOPATH A1 Z (1.000:1.100:1.200) (2.000:2.100:2.200))
    (IOPATH A1 Z (1.400:1.500:1.600) (1.800:1.900:2.000))
    (COND A1===1'b1
     (IOPATH A2 Z (0.800:0.800:0.800) (0.900:0.900:0.900)))
    (IOPATH A2 Z (0.700:0.700:0.700) ())
   )
  )
 )
 (CELL
  (CELLTYPE "{CELLS}__xor2_1")
  (INSTANCE last)
  (DELAY
   (ABSOLUTE
    (IOPATH A1 Z (0.700:0.700:0.700) (0.800:0.800:0.800))
   )
  )
 )
 (CELL
  (CELLTYPE "{CELLS}__xor2_1")
  (INSTANCE other)
  (DELAY
   (ABSOLUTE
    (IOPATH A1 Z (0.700:0.700:0.700) (0.800:0.800:0.800))
   )
  )
 )
 (CELL
  (CELLTYPE "{CELLS}__dffq_1")
  (INSTANCE u_a_u_b_3_)
  (DELAY
   (ABSOLUTE
    (IOPATH (posedge CLK) Q (3.000:3.000:3.000) (4.000:4.000:4.000))
   )
  )
  (TIMINGCHECK
    (SETUP (posedge D) (posedge CLK) (0.232:0.232:0.232))
  )
 )
 (CELL
  (CELLTYPE "{SRAM}")
  (INSTANCE u_mem\\.u_sram)
  (DELAY
   (ABSOLUTE
{"".join(f"    (COND CEN== 1'b0 && GWEN== 1'b1{chr(10)}     (IOPATH CLK Q[{bit}] (5.000:5.000:5.000) (6.000:6.000:6.000))){chr(10)}" for bit in range(8))}\
   )
  )
 )
)
"""


def test_plain_names():
    netlist = r"cell \u_a.b[0] (.A(\u_a.b_0 ), .B(u_a_b_0_), .C(\u_a_b.0 ));"
    assert plain_names(netlist) == {"u_a.b[0]": "u_a_b_0__", "u_a.b_0": "u_a_b_0", "u_a_b.0": "u_a_b_0___"}


def test_read_sdf():
    wires, cells = read_sdf(SDF, plain_names(NETLIST), {}, {"ANTENNA_u_a_u_b_3__A1"})
    assert [(start, end) for start, end, _ in wires] == [
        ("d[0]", "u_a_u_b_3__.A1"), ("u_a_u_b_3__.Z", "u_a_u_b_3_.D"), ("clk", "u_a_u_b_3_.CLK"),
        ("clk", "u_mem_u_sram.CLK"), ("u_a_u_b_3__.Z", "u_mem_u_sram.A[3]"),
        ("u_a_u_b_3__.Z", "u_mem_u_sram.A[5]"), ("u_mem_u_sram.Q[2]", "last.A1"), ("u_mem_u_sram.Q[2]", "other.A1"),
    ]
    kind, paths = cells["u_a_u_b_3__"]
    assert kind == f"{CELLS}__xor2_1"
    assert {pins: tuple((min(times), max(times)) for times in delays) for pins, delays in paths.items()} == {
        ("A1", "Z"): ((1.0, 1.6), (1.8, 2.2)), ("A2", "Z"): ((0.7, 0.8), (0.9, 0.9)),
    }
    assert cells["u_a_u_b_3_"][1] == {("CLK", "Q"): ([3, 3, 3], [4, 4, 4])}
    assert list(cells["u_mem_u_sram"][1]) == [("CLK", "Q")]
    with pytest.raises(ValueError, match="ns"):
        read_sdf(SDF.replace("1ns", "1ps"), {}, {}, set())


def test_bus_bits():
    assert bus_bits("a, b[7:6], 2'b01, 4'ha, c[0]") == [
        "a", "b[7]", "b[6]", "1'b0", "1'b1", "1'b1", "1'b0", "1'b1", "1'b0", "c[0]",
    ]


def test_insert():
    chip = """\
module chip (d, q);
 input [1:0] d;
 output q;
 wire u_a_x;
 pair u_a (.d({d[0],
    u_a_x}),
    .q(q),
    .spare());
 pair u_b (.d({1'b0, d[1]}), .q(u_a_x));
endmodule
"""
    block = """\
module pair (d,
    q,
    spare);
 input [1:0] d;
 output q;
 output spare;

 wire x;
 nand x_1 (.A(d[1]),
    .B(d[0]),
    .Z(x));
 inv x_2 (.A(x), .B(1'b1), .Z(q));
 inv x_3 (.A(d[0]), .Z(spare));
endmodule
"""
    netlist, prefixes = insert(chip, block)
    assert prefixes == {"u_a": "u_a__", "u_b": "u_b_"}
    ports = " wire [1:0] {0}d;\n wire {0}q;\n wire {0}spare;\n\n wire {0}x;\n"
    assert netlist == f"""\
module chip (d, q);
 input [1:0] d;
 output q;
 wire u_a_x;
{ports.format("u_a__")}\
 nand u_a__x_1 (.A(d[0]),
    .B(u_a_x),
    .Z(u_a__x));
 inv u_a__x_2 (.A(u_a__x), .B(1'b1), .Z(q));
 inv u_a__x_3 (.A(u_a_x), .Z(u_a__spare));
{ports.format("u_b_")}\
 nand u_b_x_1 (.A(1'b0),
    .B(d[1]),
    .Z(u_b_x));
 inv u_b_x_2 (.A(u_b_x), .B(1'b1), .Z(u_a_x));
 inv u_b_x_3 (.A(d[1]), .Z(u_b_spare));
endmodule
"""


def test_every_cell_needs_a_model():
    _, cells = read_sdf(SDF, plain_names(NETLIST), {}, set())
    with pytest.raises(ValueError, match=f"for {SRAM}$"):
        write_models([MODELS], cells)


# Prints each change of an output, and of two bits of the macro's address, with its
# time. The macro stores a5 and gives it back.
BENCH = """
`timescale 1ns / 1ps
module bench;
    reg clk = 1'b0;
    reg [3:0] d = 4'b1101;
    wire q;
    wire [7:0] o;
    wire p;
    wire [1:0] address = {`MACRO.A[5], `MACRO.A[3]};
    tiny u_tiny (clk, d, q, o, p);
    initial $sdf_annotate("delays.sdf", u_tiny);
    initial begin
        #50 $monitor("%0.3f %b %b %h %b %b", $realtime, u_tiny.u_a_next_0_, q, o, p, address);
        #50 d[0] = 1'b0;
        #100 d[0] = 1'b1;
        #100 clk = 1'b1;
        #50 clk = 1'b0;
        d[3:2] = 2'b00;
        #50 d[1] = 1'b1;
        #100 clk = 1'b1;
        #50 clk = 1'b0;
        d[3] = 1'b1;
        #50 clk = 1'b1;
        #50 $finish(0);
    end
endmodule
"""


def run(prepared, folder, testbench, *options):
    """Run a testbench in a folder, on the files that `main` wrote to another. Return its output."""
    icarus = Path(os.environ["ICARUS_13"]).resolve()
    subprocess.run(
        [icarus / "iverilog", "-g2005", "-gspecify", "-ginterconnect", *options, "-o", "timed",
         testbench, "netlist.v", "cells.v"], cwd=prepared, check=True,
    )
    program = [icarus / "vvp", "-n", (prepared / "timed").resolve()]
    return subprocess.run(program, cwd=folder, check=True, capture_output=True, text=True).stdout


@needs_icarus
@pytest.mark.parametrize("pick,xor_falls,xor_rises", [("max", 2.2, 1.6), ("min", 1.8, 1.0)])
def test_delays_are_exact(tmp_path, pick, xor_falls, xor_rises):
    (tmp_path / "tiny.nl.v").write_text(NETLIST)
    (tmp_path / "tiny.sdf").write_text(SDF)
    (tmp_path / "models.v").write_text(MODELS)
    main(tmp_path / "tiny.nl.v", tmp_path / "tiny.sdf", [tmp_path / "models.v", VENDOR / f"{SRAM}.v"], tmp_path)
    (tmp_path / "bench.v").write_text(BENCH)
    [macro] = re.findall(r"INSTANCE (\S+u_mem_u_sram)\)", (tmp_path / "delays.sdf").read_text())
    output = run(tmp_path, tmp_path, "bench.v", f"-T{pick}", f"-DMACRO=u_tiny.{macro}")
    assert "SDF" not in output
    falls, rises = 100 + 0.2 + xor_falls, 200 + 0.1 + xor_rises  # with the wire's delays
    assert re.findall(r"^([\d.]+) (.*)$", output, re.M) == [
        ("50.000", "1 x 00 0 11"),
        (f"{falls:.3f}", "0 x 00 0 11"),
        (f"{falls + 0.06:.3f}", "0 x 00 0 10"),  # one wire goes to two bits of a bus
        (f"{falls + 0.16:.3f}", "0 x 00 0 00"),
        (f"{rises:.3f}", "1 x 00 0 00"),
        (f"{rises + 0.05:.3f}", "1 x 00 0 01"),
        (f"{rises + 0.15:.3f}", "1 x 00 0 11"),
        ("303.300", "1 1 00 0 11"),
        ("400.900", "0 1 00 0 11"),  # after a delay with a condition
        ("400.960", "0 1 00 0 10"),
        ("401.060", "0 1 00 0 00"),
        ("504.300", "0 0 00 0 00"),
        ("605.500", "0 0 a1 0 00"),
        ("606.270", "0 0 a5 0 00"),  # one bit of the output goes to two cells
        ("606.370", "0 0 a5 1 00"),
    ]


CHIP_BLOCK = f"""\
module pair (d,
    z);
 input [1:0] d;
 output z;

 wire \\u_x.z ;
 {CELLS}__xor2_1 \\u_x.first[0]  (.A1(d[1]),
    .A2(d[0]),
    .Z(\\u_x.z ));
 {CELLS}__xor2_1 last (.A1(\\u_x.z ),
    .A2(1'b0),
    .Z(z));
 {CELLS}__antenna ANTENNA_last (.I(d[1]));
endmodule
"""
CHIP = f"""\
module chip (d, z);
 input [1:0] d;
 output z;
 wire \\u_a.z ;
 pair \\u_a.u_pair  (.z(\\u_a.z ),
    .d({{d[1],
    d[0]}}));
 {CELLS}__xor2_1 last (.A1(\\u_a.z ),
    .A2(1'b0),
    .Z(z));
endmodule
"""
CHIP_SDF = f"""\
(DELAYFILE
 (SDFVERSION "3.0")
 (DESIGN "chip")
 (DIVIDER .)
 (TIMESCALE 1ns)
 (CELL
  (CELLTYPE "chip")
  (INSTANCE)
  (DELAY
   (ABSOLUTE
    (INTERCONNECT d[1] u_a\\.u_pair.u_x\\.first\\[0\\].A1 (0.100:0.100:0.100) (0.200:0.200:0.200))
    (INTERCONNECT d[1] u_a\\.u_pair.ANTENNA_last.I (0.500:0.500:0.500))
    (INTERCONNECT u_a\\.u_pair.u_x\\.first\\[0\\].Z u_a\\.u_pair.last.A1 (0.010:0.010:0.010) (0.020:0.020:0.020))
    (INTERCONNECT u_a\\.u_pair.last.Z last.A1 (0.003:0.003:0.003) (0.004:0.004:0.004))
   )
  )
 )
{"".join(f"""\
 (CELL
  (CELLTYPE "{CELLS}__xor2_1")
  (INSTANCE {cell})
  (DELAY
   (ABSOLUTE
    (IOPATH A1 Z ({rise}:{rise}:{rise}) ({fall}:{fall}:{fall}))
   )
  )
 )
""" for cell, rise, fall in [
    (r"u_a\.u_pair.u_x\.first\[0\]", "1.000", "2.000"), (r"u_a\.u_pair.last", "3.000", "4.000"), ("last", "5.000", "6.000"),
])})
"""
CHIP_BENCH = """
`timescale 1ns / 1ps
module bench;
    reg [1:0] d = 2'b00;
    wire z;
    chip u_chip (d, z);
    initial $sdf_annotate("delays.sdf", u_chip);
    initial begin
        #50 $monitor("%0.3f %b", $realtime, z);
        #50 d[1] = 1'b1;
        #50 d[1] = 1'b0;
        #50 $finish(0);
    end
endmodule
"""


@needs_icarus
def test_delays_inside_a_block_are_exact(tmp_path):
    files = {"chip.nl.v": CHIP, "chip.sdf": CHIP_SDF, "pair.nl.v": CHIP_BLOCK, "models.v": MODELS, "bench.v": CHIP_BENCH}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    main(tmp_path / "chip.nl.v", tmp_path / "chip.sdf", [tmp_path / "models.v"], tmp_path, [tmp_path / "pair.nl.v"])
    output = run(tmp_path, tmp_path, "bench.v")
    assert "SDF" not in output
    rises, falls = 100 + 0.1 + 1 + 0.01 + 3 + 0.003 + 5, 150 + 0.2 + 2 + 0.02 + 4 + 0.004 + 6
    assert re.findall(r"^([\d.]+) (.*)$", output, re.M) == [("50.000", "0"), (f"{rises:.3f}", "1"), (f"{falls:.3f}", "0")]


@pytest.mark.skipif("FFT_NETLIST" not in os.environ, reason="FFT_NETLIST is not set")
@needs_icarus
@pytest.mark.parametrize("corner,pick,speed", [
    ("max_ss_125C_4v50", "max", 1), ("min_ff_n40C_5v50", "min", 1), ("max_ss_125C_4v50", "max", 1.5),
])
def test_finished_netlist_with_sdf(tmp_path, corner, pick, speed):
    """It works in the slowest and the fastest corner, and fails with a clock that is too fast."""
    folder, netlist = (Path(os.environ[name]).resolve() for name in ("FFT_FOLDER", "FFT_NETLIST"))
    summary = json.loads((folder / "summary.json").read_text())
    name = summary["module"]
    models = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / CELLS / "verilog"
    main(
        netlist, netlist.parents[1] / "sdf" / corner / f"{name}__{corner}.sdf",
        [models / "primitives.v", models / f"{CELLS}.v", *VENDOR.glob("*.v")], tmp_path,
    )
    output = run(
        tmp_path, folder, folder / "test" / f"{name}_tb.v", f"-T{pick}", f'-DSDF="{tmp_path / "delays.sdf"}"',
        f"-P{name}_tb.PERIOD={1000 / summary['clock_mhz'] / speed}",
    )
    assert "SDF" not in output, output[-1000:]
    assert ("PASS" in output) == (speed == 1), output[-1000:]
