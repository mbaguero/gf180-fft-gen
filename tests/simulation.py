"""Shared helper that runs a cocotb module in Icarus Verilog."""

from pathlib import Path

from cocotb_tools.runner import get_results, get_runner

TESTS = Path(__file__).resolve().parent


def simulate(sources, toplevel, test_module, build_dir, defines=None, env=None):
    """Return (tests run, tests failed), read from the results file."""
    runner = get_runner("icarus")
    runner.build(
        sources=sources,
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        defines=defines or {},
        timescale=("1ns", "1ps"),
        always=True,
    )
    results = Path(build_dir) / "results.xml"
    try:
        runner.test(
            hdl_toplevel=toplevel,
            test_module=test_module,
            test_dir=TESTS,
            build_dir=build_dir,
            results_xml=str(results),
            extra_env={"PYTHONPATH": f"{TESTS.parent}:{TESTS}", **(env or {})},
        )
    except (SystemExit, RuntimeError):
        # The runner raises when a cocotb test fails. The counts below decide.
        pass
    return get_results(results)
