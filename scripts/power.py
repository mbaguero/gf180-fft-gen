#!/usr/bin/env python3
"""Estimate the power of a finished FFT layout.

    python3 scripts/power.py FINAL

FINAL holds LibreLane's results, as in build/fft64/runs/ci/final. The files that
the generator wrote must still be around them. PDK_ROOT is the folder that holds
gf180mcuD. This needs Verilator, and Docker for LibreLane's container.

Verilator runs the finished netlist for a whole frame with a random sample on
every clock, and then without samples, and records how often each pin of each
cell switches. OpenSTA turns that into power, with the wires of the layout, for a
typical chip at 5 V and 25 °C. The simulation has no delays, so it misses
glitches. The real power is somewhat higher.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from netlist import LIBRARY, build, cell_models  # noqa: E402

SRAM = "gf180mcu_fd_ip_sram"
CORNER = "tt_025C_5v00"


def record(sources, summary, work):
    """Simulate a design, and write how its pins switch to busy.vcd and idle.vcd in the folder `work`."""
    # Compiling this takes much longer than running it, so the compiler shouldn't optimize.
    program = build(
        sources, summary["module"], work,
        "--trace", "--trace-underscore", "-MAKEFLAGS", "OPT_FAST=-O0 OPT_GLOBAL=-O0",
        harness=Path(__file__).resolve().parent / "power_main.cpp",
    )
    half_period = round(500_000 / summary["clock_mhz"])
    warm_up = summary["latency_clocks"] + summary["points"]
    clocks = max(64, summary["points"])
    subprocess.run([str(program), *map(str, (summary["width"], half_period, warm_up, clocks))], cwd=work, check=True)


def read_report(text):
    """Return the total power in mW from OpenSTA's reports.

    OpenSTA guesses how often a pin switches if there is no record of it, and the
    guess can be far off. So nearly every pin must have a record.
    """
    [recorded], [missing] = (re.findall(rf"^{word}\s+(\d+)$", text, re.M) for word in ("vcd", "unannotated"))
    if int(missing) > 0.01 * int(recorded):
        raise ValueError(f"OpenSTA found records for {recorded} pins and none for {missing}")
    [total] = re.findall(r"^Total(?:\s+\S+){3}\s+(\S+)", text, re.M)
    return float(total) * 1000


def in_container(folders):
    """Return the command that runs OpenSTA in LibreLane's container, where it can see these folders."""
    mounts = [word for folder in folders for word in ("-v", f"{folder}:{folder}")]
    return ["docker", "run", "--rm", *mounts, f"ghcr.io/librelane/librelane:{version('librelane')}", "sta"]


def estimate(final, folder, summary, sta=None):
    """Return {"busy": mW, "idle": mW} for a finished layout of the FFT in `folder`."""
    top = summary["module"]
    netlist = final / "nl" / f"{top}.nl.v"
    process = Path(os.environ["PDK_ROOT"]).resolve() / "gf180mcuD" / "libs.ref"
    libraries = [process / LIBRARY / "lib" / f"{LIBRARY}__{CORNER}.lib"]
    for macro in sorted(set(re.findall(rf"{SRAM}__\w+", netlist.read_text()))):
        libraries.append(process / SRAM / "lib" / f"{macro}__{CORNER}.lib")

    power = {}
    with tempfile.TemporaryDirectory() as work:
        work = Path(work).resolve()
        record([cell_models(work), netlist, *folder.glob("stubs/*.v")], summary, work)
        for state in ("busy", "idle"):
            (work / "power.tcl").write_text("\n".join([
                *(f"read_liberty {library}" for library in libraries),
                f"read_verilog {netlist}",
                f"link_design {top}",
                f"read_spef {final}/spef/nom/{top}.nom.spef",
                f"create_clock -period {1000 / summary['clock_mhz']} [get_ports clk]",
                "set_propagated_clock [all_clocks]",
                f"read_vcd -scope TOP/{top} {work}/{state}.vcd",
                "report_activity_annotation",
                "report_power",
            ]))
            command = [*(sta or in_container([final, process, work])), "-no_splash", "-exit", str(work / "power.tcl")]
            result = subprocess.run(command, stdout=subprocess.PIPE, text=True)
            print(result.stdout, file=sys.stderr)
            result.check_returncode()
            power[state] = read_report(result.stdout)
    return power


def main(final, sta=None):
    final = final.resolve()
    folder = final.parents[2]
    summary = json.loads((folder / "summary.json").read_text())
    power = estimate(final, folder, summary, sta)
    energy = power["busy"] * summary["points"] / summary["clock_mhz"]
    results = {"busy_mw": round(power["busy"], 1), "idle_mw": round(power["idle"], 1), "frame_nj": round(energy)}
    (final / "power.json").write_text(json.dumps(results) + "\n")
    print(f"""
| Estimated power at {summary["clock_mhz"]:g} MHz and 5 V | |
| --- | --- |
| With a sample on every clock (mW) | {results["busy_mw"]} |
| Without samples (mW) | {results["idle_mw"]} |
| Energy for each frame (nJ) | {results["frame_nj"]} |""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("final", type=Path)
    parser.add_argument("--sta", nargs=1, help="OpenSTA's program, instead of the one in LibreLane's container")
    main(**vars(parser.parse_args()))
