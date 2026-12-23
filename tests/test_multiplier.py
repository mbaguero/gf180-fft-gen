"""Run the multiplier testbench on the Verilog, on broken copies, and on the netlist.

Set GL_NETLIST to a post-layout netlist and PDK_ROOT to the installed PDK to
enable the gate-level run.
"""

import os
from pathlib import Path

import pytest
from cocotb_tools.runner import get_results, get_runner

ROOT = Path(__file__).resolve().parent.parent
RTL = ROOT / "rtl" / "gf180fft_mul.v"
TEST_COUNT = 4

# Each entry is (name, text in the Verilog, replacement). Every one must be caught.
SEEDED_BUGS = [
    ("high_half_unsigned", "$signed(b_q[B_WIDTH-1:LOW])", "$signed({1'b0, b_q[B_WIDTH-1:LOW]})"),
    ("low_half_signed", "$signed({1'b0, b_q[LOW-1:0]})", "$signed(b_q[LOW-1:0])"),
    ("low_half_not_extended", "{HIGH{low_q[A_WIDTH+LOW-1]}}", "{HIGH{1'b0}}"),
    ("dropped_bit", "<= {high_q, {LOW{1'b0}}}", "<= ~1 & {high_q, {LOW{1'b0}}}"),
    ("valid_too_early", "o_valid <= valid_q[1]", "o_valid <= valid_q[0]"),
    ("valid_ignores_reset", "o_valid <= 1'b0", "o_valid <= valid_q[1]"),
]


def simulate(sources, build_dir, defines=None):
    """Return (tests run, tests failed), read from the results file."""
    runner = get_runner("icarus")
    runner.build(
        sources=sources,
        hdl_toplevel="gf180fft_mul",
        build_dir=build_dir,
        defines=defines or {},
        timescale=("1ns", "1ps"),
        always=True,
    )
    results = build_dir / "results.xml"
    try:
        runner.test(
            hdl_toplevel="gf180fft_mul",
            test_module="multiplier_cocotb",
            test_dir=ROOT / "tests",
            build_dir=build_dir,
            results_xml=str(results),
        )
    except (SystemExit, RuntimeError):
        # The runner raises when a cocotb test fails. The counts below decide.
        pass
    return get_results(results)


def test_verilog(tmp_path):
    assert simulate([RTL], tmp_path) == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, old, new):
    source = RTL.read_text()
    assert source.count(old) == 1
    broken = tmp_path / f"{name}.v"
    broken.write_text(source.replace(old, new))
    count, failed = simulate([broken], tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


@pytest.mark.skipif("GL_NETLIST" not in os.environ, reason="GL_NETLIST is not set")
def test_gate_level(tmp_path):
    library = "gf180mcu_fd_sc_mcu7t5v0"
    models = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / library / "verilog"
    sources = [models / "primitives.v", models / f"{library}.v", Path(os.environ["GL_NETLIST"]).resolve()]
    assert simulate(sources, tmp_path, {"FUNCTIONAL": 1}) == (TEST_COUNT, 0)
