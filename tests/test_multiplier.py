"""Run the multiplier testbench on the Verilog, on broken copies, and on the netlist.

Set GL_NETLIST to a post-layout netlist and PDK_ROOT to the installed PDK to
enable the gate-level run.
"""

import os
from pathlib import Path

import pytest
from simulation import simulate

ROOT = Path(__file__).resolve().parent.parent
RTL = ROOT / "rtl" / "gf180fft_mul.v"
TEST_COUNT = 5

# Each entry is (name, text in the Verilog, replacement). Every one must be caught.
SEEDED_BUGS = [
    ("top_half_unsigned", "$signed(a_copy[A_WIDTH-1:A0]) * $signed(b_copy", "$signed({1'b0, a_copy[A_WIDTH-1:A0]}) * $signed(b_copy"),
    ("top_quarter_unsigned", "$signed({1'b0, a_copy[A0-1:0]}) * $signed(b_q", "a_copy[A0-1:0] * (b_q"),
    ("low_half_signed", "$signed({1'b0, a_copy[A0-1:0]})", "$signed(a_copy[A0-1:0])"),
    ("low_quarter_signed", "$signed({1'b0, b_copy[LOW-1:B0]})", "$signed(b_copy[LOW-1:B0])"),
    ("part_not_extended", "{B3{part12_q[A1+B2-1]}}", "{B3{1'b0}}"),
    ("last_part_not_extended", "{A1{part03_q[A0+B3-1]}}", "{A1{1'b0}}"),
    ("low_half_not_extended", "{HIGH{low_q[A_WIDTH+LOW-1]}}", "{HIGH{1'b0}}"),
    ("dropped_bit", "<= {high_q, {LOW{1'b0}}}", "<= ~1 & {high_q, {LOW{1'b0}}}"),
    ("valid_too_early", "o_valid <= valid_q[2]", "o_valid <= valid_q[1]"),
    ("ignores_receiver", "~o_valid | o_ready", "1'b1"),
    ("ready_ignores_stall", "assign i_ready = step", "assign i_ready = 1'b1"),
    ("valid_ignores_reset", "o_valid <= 1'b0", "o_valid <= valid_q[2]"),
]


def run(sources, build_dir, defines=None):
    return simulate(sources, "gf180fft_mul", "multiplier_cocotb", build_dir, defines)


# Operands get a second copy of their registers for a fast clock, or with more than 40 bits together.
@pytest.mark.parametrize("a_width,b_width,fast", [(16, 16, 0), (16, 16, 1), (24, 16, 0), (25, 24, 0)])
def test_verilog(tmp_path, a_width, b_width, fast):
    parameters = {"A_WIDTH": a_width, "B_WIDTH": b_width, "FAST": fast}
    env = {f"TEST_{name}": str(width) for name, width in parameters.items()}
    result = simulate([RTL], "gf180fft_mul", "multiplier_cocotb", tmp_path, env=env, parameters=parameters)
    assert result == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, old, new):
    source = RTL.read_text()
    assert source.count(old) == 1
    broken = tmp_path / f"{name}.v"
    broken.write_text(source.replace(old, new))
    count, failed = run([broken], tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


@pytest.mark.skipif("GL_NETLIST" not in os.environ, reason="GL_NETLIST is not set")
def test_gate_level(tmp_path):
    library = "gf180mcu_fd_sc_mcu7t5v0"
    models = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / library / "verilog"
    sources = [models / "primitives.v", models / f"{library}.v", Path(os.environ["GL_NETLIST"]).resolve()]
    assert run(sources, tmp_path, {"FUNCTIONAL": 1}) == (TEST_COUNT, 0)
