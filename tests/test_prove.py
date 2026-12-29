"""Check that the proof accepts netlists that do the same as their Verilog, and no others."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from gf180fft import prove
from gf180fft.generate import generate
from model.fft import Config

CELLS = prove.CELLS


def pins(*inputs, output, function):
    return " ".join(f"pin({name}) {{ direction : input; }}" for name in inputs) + (
        f' pin({output}) {{ direction : output; function : "{function}"; }}')


# The least that a netlist needs, with the foundry's names. Like there, latches store the inverse.
LIBRARY = "library(small) {\n" + "\n".join(f"cell({CELLS}{name}_1) {{ area : {area}; {text} }}" for name, area, text in [
    ("clkinv", 1, pins("I", output="ZN", function="(!I)")),
    ("buf", 2, pins("I", output="Z", function="I")),
    ("nand2", 2, pins("A1", "A2", output="ZN", function="(!(A1 & A2))")),
    ("nor2", 2, pins("A1", "A2", output="ZN", function="(!(A1 | A2))")),
    ("xor2", 4, pins("A1", "A2", output="Z", function="(A1 ^ A2)")),
    ("oai21", 3, pins("A1", "A2", "B", output="ZN", function="(!((A1 | A2) & B))")),
    ("tiel", 1, 'pin(ZN) { direction : output; function : "0"; }'),
    ("dffq", 9, 'ff(IQ, IQN) { clocked_on : "CLK"; next_state : "D"; } ' + pins("CLK", "D", output="Q", function="IQ")),
    ("dffnq", 9, 'ff(IQ, IQN) { clocked_on : "(!CLKN)"; next_state : "D"; } ' + pins("CLKN", "D", output="Q", function="IQ")),
    ("latq", 6, 'latch(IQ, IQN) { enable : "E"; data_in : "(!D)"; } ' + pins("E", "D", output="Q", function="IQN")),
]) + "\n}\n"
GATE_BOX = f"(* blackbox *) module {CELLS}icgtp_4 (input CLK, input E, input TE, output Q); endmodule\n"


def synthesize(folder, netlist, blocks=""):
    """Build a netlist from a design as LibreLane does, with clock gates for groups of registers."""
    settings = yaml.safe_load((folder / "config.yaml").read_text())
    files = [file.removeprefix("dir::") for file in settings["VERILOG_FILES"] if "clock_gate" not in file]
    (folder / "gate_box.v").write_text(GATE_BOX)
    (folder / "blocks.v").write_text(blocks)
    (folder / "cells.lib").write_text(LIBRARY)
    if (folder / "clock_gate.v").exists():
        files += ["clock_gate.v"]
    prove.yosys(folder, (
        f"read_verilog blocks.v gate_box.v {' '.join(files)}; blackbox gf180mcu_fd_io__*; synth -flatten -top {settings['DESIGN_NAME']}; opt_dff; "
        f"clockgate -min_net_size 8 -pos {CELLS}icgtp_4 E:CLK:Q -tie_lo TE; "
        "dfflegalize -cell $_DFF_P_ x -cell $_DFF_N_ x -cell $_DLATCH_P_ x; dfflibmap -liberty cells.lib; abc -liberty cells.lib; "
        f"hilomap -locell {CELLS}tiel_1 ZN; opt_clean -purge; splitnets; write_verilog -noattr -noexpr {netlist.name}"
    ))
    (folder / netlist.name).rename(netlist)


@pytest.fixture(scope="module")
def design(tmp_path_factory):
    folder = tmp_path_factory.mktemp("prove") / "fft32"
    generate(Config(32, width=8, twiddle_width=8), folder)
    netlist = folder / "fft32.nl.v"
    synthesize(folder, netlist)
    return folder, netlist


def test_a_netlist_does_the_same_as_its_verilog(design, capsys, monkeypatch):
    folder, netlist = design
    text = netlist.read_text()
    assert all(f"{CELLS}{cell} " in text for cell in ("dffq_1", "latq_1", "icgtp_4"))
    monkeypatch.setattr("sys.argv", ["prove", str(folder), str(netlist), str(folder / "cells.lib")])
    prove.main()
    assert re.fullmatch(r"The netlist does the same as the Verilog. All \d{4} functions are equal.\n", capsys.readouterr().out)


def cells(text, kind):
    return list(re.finditer(rf"{CELLS}{kind}_\d+ \S+ \(.*?\);", text, re.S))


def change(text, cell, old, new):
    """Replace something in one cell."""
    changed, count = re.subn(old, lambda match: new, cell[0], count=1)
    assert count
    return text[:cell.start()] + changed + text[cell.end():]


def middle(text, kind):
    found = cells(text, kind)
    return found[len(found) // 2]


def pin(cell, name):
    return re.search(rf"\.{name}\((.*?)\)[,\n]", cell[0])[1]


FAULTS = {
    "another gate": lambda text: change(text, middle(text, "nand2"), "nand2", "nor2"),
    "a gate at the end": lambda text: change(text, cells(text, "nor2")[-1], "nor2", "nand2"),
    "a wire on another gate": lambda text: change(text, middle(text, "nor2"), r"\.A1\(.*?\)(?=[,\n])", f".A1({pin(cells(text, 'nor2')[1], 'A1')})"),
    "a flip-flop without its clock gate": lambda text: change(text, next(
        cell for cell in cells(text, "dffq") if pin(cell, "CLK") != "clk"), r"\.CLK\(.*?\)", ".CLK(clk)"),
    "a flip-flop behind a clock gate": lambda text: change(text, next(
        cell for cell in cells(text, "dffq") if pin(cell, "CLK") == "clk"), r"\.CLK\(.*?\)", f".CLK({pin(cells(text, 'icgtp')[0], 'Q')})"),
    "a latch that opens at another time": lambda text: change(text, cells(text, "latq")[0], r"\.E\(.*?\)(?=[,\n])", next(
        f".E({pin(cell, 'E')})" for cell in cells(text, "latq") if pin(cell, "E") != pin(cells(text, "latq")[0], "E"))),
    "a latch with another bit": lambda text: change(text, cells(text, "latq")[3], r"\.D\(.*?\)(?=[,\n])", f".D({pin(cells(text, 'latq')[4], 'D')})"),
    "a clock gate that stays open in tests": lambda text: change(text, middle(text, "icgtp"), r"\.TE\(.*?\)", ".TE(rst)"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_faults_are_found(design, tmp_path, fault):
    folder, netlist = design
    broken = tmp_path / "broken.v"
    broken.write_text(FAULTS[fault](netlist.read_text()))
    problems, _ = prove.prove(folder, broken, folder / "cells.lib")
    assert problems and all(problem.endswith(" differs.") for problem in problems)


def test_abc_finds_faults_that_random_states_miss(design, tmp_path, monkeypatch):
    folder, netlist = design
    broken = tmp_path / "broken.v"
    broken.write_text(FAULTS["another gate"](netlist.read_text()))
    monkeypatch.setattr(prove, "differs", lambda *values: lambda first, second: False)
    monkeypatch.setattr(prove, "MOST_VARIABLES", -1)
    problems, _ = prove.prove(folder, broken, folder / "cells.lib")
    assert problems and all(problem.endswith(" differs.") for problem in problems)


SMALL = """
module small (input clk, input [15:0] i, output reg rare, output never, output reg twin, output other, output [3:0] value);
    localparam [31:0] TABLE = 32'h9c3e_61d7;
    always @(posedge clk) begin
        rare <= &i;  // for one of 65,536 values
        twin <= ^i;
    end
"""
WRITTEN = SMALL + """
    reg constant, inverse;
    reg [2:0] place;
    assign never = constant, other = ~inverse, value = TABLE >> {place, 2'b00};
    always @(posedge clk) begin
        constant <= 1'b0;
        inverse <= ~^i;
        place <= i[2:0];
    end
endmodule
"""
SYNTHESIZED = SMALL + """
    reg [3:0] stored;
    assign never = 1'b0, other = twin, value = stored;
    always @(posedge clk) stored <= TABLE >> {i[2:0], 2'b00};
endmodule
"""


@pytest.fixture
def small(tmp_path):
    """A small design, and a netlist that does the same with other registers."""
    (tmp_path / "config.yaml").write_text("DESIGN_NAME: small\nCLOCK_PORT: clk\nVERILOG_FILES:\n- dir::small.v\n")
    (tmp_path / "small.v").write_text(SYNTHESIZED)
    synthesize(tmp_path, tmp_path / "small.nl.v")
    (tmp_path / "small.v").write_text(WRITTEN)
    return tmp_path


def test_synthesis_may_merge_and_move_registers(small):
    problems, number = prove.prove(small, small / "small.nl.v", small / "cells.lib")
    assert not problems and number == 16


def test_a_register_that_seldom_changes_is_not_taken_for_a_constant(small):
    netlist = small / "small.nl.v"
    text = netlist.read_text()
    register = next(cell for cell in cells(text, "dffq") if pin(cell, "Q") == "rare")
    netlist.write_text(change(text, register, r"\.D\(.*?\)(?=[,\n])", ".D(never)"))
    assert prove.prove(small, netlist, small / "cells.lib")[0] == ["The register rare differs."]


CHIP = """
module chip (inout clk_PAD, inout [2:0] in_PAD, inout out_PAD);
    wire clk;
    wire [2:0] in;
    reg early, out;
    (* keep *) gf180mcu_fd_io__in_s clk_pad (.PAD(clk_PAD), .PU(1'b0), .PD(1'b0), .Y(clk));
    (* keep *) gf180mcu_fd_io__in_c in_pad [2:0] (.PAD(in_PAD), .PU(1'b0), .PD(1'b1), .Y(in));
    (* keep *) gf180mcu_fd_io__bi_24t out_pad (
        .PAD(out_PAD), .A(out), .OE(1'b1), .IE(1'b0), .CS(1'b0), .SL(1'b0), .PU(1'b0), .PD(1'b0), .Y());
    always @(negedge clk) early <= in[0];
    always @(posedge clk) out <= early ^ in[1];
endmodule
"""
PADS = Path(__file__).parent / "chip_pads.v"


@pytest.fixture
def chip(tmp_path):
    """A chip whose clock comes from a pad, and a pad that nothing depends on."""
    (tmp_path / "config.yaml").write_text(
        "DESIGN_NAME: chip\nCLOCK_PORT: clk_PAD\nCLOCK_NET: clk_pad/Y\nVERILOG_FILES:\n- dir::chip.v\n")
    (tmp_path / "chip.v").write_text(CHIP)
    synthesize(tmp_path, tmp_path / "chip.nl.v", PADS.read_text())
    return tmp_path


CHIP_FAULTS = {
    "none": (r"", "", []),
    "a register that takes its data at the other edge": (r"dffnq_1( .*?)\.CLKN", r"dffq_1\1.CLK", ["register out"]),
    "a pad with other settings": (r"(in_c \S*in_pad\[2\].*?)\.PU\(.*?\)", r"\1.PU(1'b1)", ["output in_pad[2].PU[0]"]),
    "a pad without its wire": (r"(in_c \S*in_pad\[2\].*?)\.PAD\(.*?\)", r"\1.PAD(in_PAD[1])", ["output in_pad[2].PAD[0]"]),
}


@pytest.mark.parametrize("fault", CHIP_FAULTS)
def test_a_chip_does_the_same_as_its_verilog(chip, fault):
    old, new, different = CHIP_FAULTS[fault]
    netlist = chip / "chip.nl.v"
    text, count = re.subn(old, new, netlist.read_text(), count=1, flags=re.S)
    assert count
    netlist.write_text(text)
    problems, _ = prove.prove(chip, netlist, chip / "cells.lib", [PADS])
    assert problems == [f"The {name} differs." for name in different]


def test_a_missing_pad_is_found(chip):
    netlist = chip / "chip.nl.v"
    text, count = re.subn(r"\S*in_c \S*in_pad\[2\] .*?;", "", netlist.read_text(), count=1, flags=re.S)
    assert count
    netlist.write_text(text)
    with pytest.raises(SystemExit, match=r"Only one of the two has in_pad\[2\]"):
        prove.prove(chip, netlist, chip / "cells.lib", [PADS])


@pytest.mark.parametrize("old,new,message", [
    (r"clk", "rst", "neither the clock nor comes from a clock gate"),
    (r"\.D\(.*?\)(?=[,\n])", ".D(nothing)", "has no driver"),
])
def test_broken_netlists_are_refused(design, tmp_path, old, new, message):
    folder, netlist = design
    text = netlist.read_text()
    broken = tmp_path / "broken.v"
    broken.write_text(change(text, next(cell for cell in cells(text, "dffq") if pin(cell, "CLK") == "clk"), old, new))
    with pytest.raises(SystemExit, match=message):
        prove.prove(folder, broken, folder / "cells.lib")
