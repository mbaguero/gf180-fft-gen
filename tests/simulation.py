"""Shared helpers that run a cocotb module in Icarus Verilog, with models of the SRAM macros."""

from pathlib import Path

from cocotb_tools.runner import get_results, get_runner

TESTS = Path(__file__).resolve().parent


def sram_models(folder):
    """Return the files that stand in for the foundry's SRAM macros. `sram_models.v` explains them."""
    files = [TESTS / "sram_models.v"]
    for words in (64, 128, 256):
        name = f"gf180mcu_fd_ip_sram__sram{words}x8m8wm1"
        text = (TESTS / "vendor" / f"{name}.v").read_text()
        header = f"module {name} ("
        assert text.count(header) == 1
        files.append(Path(folder) / f"vendor_sram{words}.v")
        files[-1].write_text(text.replace(header, f"module vendor_sram{words} ("))
    return files


def stand_ins(files):
    """Return the stand-ins for the SRAM macros that come with a generated design, given its files."""
    return sorted(files[0].parent.parent.glob("stubs/*.v"))


def complaints(output):
    """Return the lines in which an SRAM model reports a problem."""
    # The vendor's model warns when its first access comes too early.
    return [line for line in output.splitlines() if "ERROR" in line or "WARNING" in line]


def simulate(sources, toplevel, test_module, build_dir, defines=None, env=None, parameters=None):
    """Return (tests run, tests failed). At least one test counts as failed if an SRAM model complains."""
    runner = get_runner("icarus")
    runner.build(
        sources=sources,
        hdl_toplevel=toplevel,
        build_dir=build_dir,
        defines=defines or {},
        parameters=parameters or {},
        timescale=("1ns", "1ps"),
        always=True,
    )
    results, log = Path(build_dir) / "results.xml", Path(build_dir) / "simulation.log"
    try:
        runner.test(
            hdl_toplevel=toplevel,
            test_module=test_module,
            test_dir=TESTS,
            build_dir=build_dir,
            results_xml=str(results),
            log_file=log,
            extra_env={"PYTHONPATH": f"{TESTS.parent}:{TESTS}", **(env or {})},
        )
    except (SystemExit, RuntimeError):
        # The runner raises when a cocotb test fails. The counts below decide.
        pass
    output = log.read_text()
    print(output)
    count, failed = get_results(results)
    return count, max(failed, int(bool(complaints(output))))
