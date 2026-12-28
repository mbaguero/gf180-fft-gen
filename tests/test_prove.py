"""Check that the proof accepts netlists that do the same as their Verilog, and no others."""

import re
import subprocess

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
    ("latq", 6, 'latch(IQ, IQN) { enable : "E"; data_in : "(!D)"; } ' + pins("E", "D", output="Q", function="IQN")),
]) + "\n}\n"
GATE_BOX = f"(* blackbox *) module {CELLS}icgtp_4 (input CLK, input E, input TE, output Q); endmodule\n"


def synthesize(folder, netlist):
    """Build a netlist from a design as LibreLane does, with clock gates for groups of registers."""
    settings = yaml.safe_load((folder / "config.yaml").read_text())
    files = [file.removeprefix("dir::") for file in settings["VERILOG_FILES"] if "clock_gate" not in file]
    (folder / "gate_box.v").write_text(GATE_BOX)
    (folder / "cells.lib").write_text(LIBRARY)
    if (folder / "clock_gate.v").exists():
        files += ["clock_gate.v"]
    prove.yosys(folder, (
        f"read_verilog gate_box.v {' '.join(files)}; synth -flatten -nordff -top {settings['DESIGN_NAME']}; opt_dff; "
        f"clockgate -min_net_size 8 -pos {CELLS}icgtp_4 E:CLK:Q -tie_lo TE; "
        "dfflegalize -cell $_DFF_P_ x -cell $_DLATCH_P_ x; dfflibmap -liberty cells.lib; abc -liberty cells.lib; "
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


def test_rare_faults_are_found_by_the_proof(design, tmp_path, monkeypatch):
    """A difference that random states miss is still found."""
    folder, netlist = design
    broken = tmp_path / "broken.v"
    broken.write_text(FAULTS["another gate"](netlist.read_text()))
    monkeypatch.setattr(prove, "differences", lambda pairing, pairs: [])
    problems, _ = prove.prove(folder, broken, folder / "cells.lib")
    assert problems and all(problem.endswith(" differs.") for problem in problems)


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
