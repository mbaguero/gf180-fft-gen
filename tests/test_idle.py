"""Check that an FFT that gets no samples stops the clock of its registers.

Synthesis puts a clock gate in front of each group of 8 or more bits with the
same enable, and delay lines made of latches bring their own. So all these enables
must stay low while there is nothing to do. No group may be too large, or its clock
would come later than all the others.
"""

import json
import re
import subprocess
from pathlib import Path

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config

BENCH = Path(__file__).resolve().parent / "idle_bench.v"

# The smallest FFT with a delay line made of latches.
CONFIG = Config(32)

# Flags and counters need no clock gate. The FFT has 2,500 registers and latches.
MOST_UNGATED = 80

# Each entry is (name, file, text in that file, replacement). Every one keeps the
# results right, but lets a register load again and again.
SEEDED_BUGS = [
    ("input", "fft32", "if (i_valid & i_ready) begin", "if (i_ready) begin"),
    ("spare", "gf180fft_slice", "if (take & ~step)", "if (i_ready)"),
    ("slice", "gf180fft_slice", "if (step & (full | take))", "if (step)"),
    ("factors", "gf180fft_mul", "load = step & i_valid", "load = step"),
    ("parts", "gf180fft_mul", "if (step & valid_q[0])", "if (step)"),
    ("halves", "gf180fft_mul", "if (step & valid_q[1])", "if (step)"),
    ("product", "gf180fft_mul", "if (step & valid_q[2])", "if (step)"),
    ("sum", "gf180fft_rotator", "if (sum_ready & (&product_valid))", "if (sum_ready)"),
    ("result", "gf180fft_rotator", "if (clamp_ready & sum_valid)", "if (clamp_ready)"),
    ("latches", "gf180fft_latch_delay", ".i_en (en & turn[lane])", ".i_en (turn[lane])"),
    ("latches_input", "gf180fft_latch_delay", "if (copy_en) latest", "latest"),
]


def run(folder, files):
    """Return the clock gates that pass a clock while the FFT is (busy, idle), and the number of bits without a gate."""
    gate = "gf180mcu_fd_sc_mcu7t5v0__icgtp_4"
    # The layout takes the latches' clock gates from the other file too.
    names = " ".join(
        "clock_gate.v" if file.stem == "gf180fft_clock_gate" else str(file.relative_to(folder)) for file in files
    )
    (folder / "cell.v").write_text(f"(* blackbox *) module {gate} (input TE, input E, input CLK, output Q); endmodule\n")
    log = subprocess.run(
        ["yowasp-yosys", "-p", f"read_verilog cell.v {names}; synth -flatten -top {module_name(CONFIG)}; "
         f"clockgate -pos {gate} E:CLK:Q -tie_lo TE -min_net_size 8; "
         "select -count w:clk %co1:+[CLK,C] t:$_*DFF* %i; write_verilog -noattr netlist.v"],
        cwd=folder, check=True, capture_output=True, text=True,
    ).stdout
    subprocess.run(
        ["iverilog", "-g2005", "-D", f"FFT={module_name(CONFIG)}", "-o", "bench", "netlist.v", str(BENCH)],
        cwd=folder, check=True,
    )
    lines = subprocess.run(["vvp", "-n", "bench"], cwd=folder, check=True, capture_output=True, text=True).stdout.split("\n")
    busy, idle = ({line for line in lines if line.startswith(state)} for state in ("busy", "idle"))
    return busy, idle, int(re.findall(r"^(\d+) objects", log, re.M)[-1])


@pytest.mark.parametrize("clock_mhz", [40, 60])
def test_registers_rest(tmp_path, clock_mhz):
    busy, idle, ungated = run(tmp_path, generate(CONFIG, tmp_path, clock_mhz))
    assert len(busy) > 20
    assert not idle
    assert ungated < MOST_UNGATED


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_needless_load_is_caught(tmp_path, name, module, old, new):
    files = generate(CONFIG, tmp_path)
    path = next(file for file in files if file.stem == module)
    source = path.read_text()
    assert source.count(old) == 1
    path.write_text(source.replace(old, new))
    _, idle, ungated = run(tmp_path, files)
    assert idle or ungated >= MOST_UNGATED


def test_clock_groups_are_small(tmp_path):
    """A long shift register must be split into parts that have a clock gate each.

    Like LibreLane, this keeps the modules that the settings name.
    """
    files = generate(Config(256), tmp_path, latches="off")
    names = " ".join(str(file.relative_to(tmp_path)) for file in files)
    settings = (tmp_path / "config.yaml").read_text()
    kept = re.search(r"^SYNTH_KEEP_HIERARCHY_MODULES:\n((?:- .*\n)+)", settings, re.M)[1].replace("- ", "").split()
    subprocess.run(
        ["yowasp-yosys", "-q", "-p", f"read_verilog {names}; hierarchy -top fft256; "
         f"setattr -mod -set keep_hierarchy 1 {' '.join(kept)}; proc; flatten; opt; techmap; opt -fast; "
         "clockgate -pos GATE E:CLK:Q -min_net_size 8; opt_clean; write_json design.json"],
        cwd=tmp_path, check=True,
    )
    cells = json.loads((tmp_path / "design.json").read_text())["modules"]["fft256"]["cells"].values()
    registers = {cell["connections"]["Q"][0]: 0 for cell in cells if cell["type"] == "GATE"}
    for cell in cells:
        if cell["type"] == "$_DFF_P_" and cell["connections"]["C"][0] in registers:
            registers[cell["connections"]["C"][0]] += 1
    assert sum(registers.values()) > 255 * 32  # all the delay lines
    assert max(registers.values()) <= 64 * 32
