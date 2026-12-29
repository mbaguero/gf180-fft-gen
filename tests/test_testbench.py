"""Run the testbench that comes with each generated FFT, and check that it finds bugs."""

import re
import subprocess
from pathlib import Path

import pytest
from gf180fft.generate import generate
from model.fft import Config

GUIDE = Path(__file__).resolve().parent.parent / "docs" / "integration.md"

# Each entry is (configuration, `sram` option).
DESIGNS = [
    (Config(64), "auto"),
    (Config(16, width=9, natural_order=True), "auto"),
    (Config(32, width=24, twiddle_width=8, inverse=True), 8),
    (Config(1024, natural_order=True), "auto"),
]

# Each entry is (name, file, text in that file, replacement).
SEEDED_BUGS = [
    ("wrong_result", "gf180fft_butterfly", "straight ? plus_im : minus_im", "straight ? minus_im : plus_im"),
    ("marks_every_result", "fft16", "o_valid & starts", "o_valid"),
    ("ignores_gaps", "gf180fft_butterfly", ".en    (take)", ".en    (1'b1)"),
    ("ignores_receiver", "gf180fft_slice", "~o_valid | o_ready", "1'b1"),
    ("takes_nothing", "fft16", "i_ready = ~in_valid | ready[0]", "i_ready = 1'b0"),
    ("gives_nothing", "gf180fft_slice", "o_valid <= full | take", "o_valid <= 1'b0"),
    ("takes_every_other_clock", "gf180fft_slice", "i_ready <= ~next_full", "i_ready <= ~next_full & ~i_ready"),
    ("changes_a_waiting_result", "fft16", "o_re = re[5]", "o_re = re[5] ^ {16{~o_ready}}"),
    ("marks_a_gap", "fft16", "o_valid & starts", "starts"),
    ("keeps_a_result_in_a_reset", "gf180fft_rotator", "            sum_valid <= 1'b0;\n", ""),
]


def commands(folder):
    """Return the commands that the testbench gives for running it."""
    [testbench] = folder.glob("test/*_tb.v")
    return re.findall(r"^//   (.*)$", testbench.read_text(), re.M)


def run(folder):
    """Run the testbench as it says, and return the last line."""
    compile_it, run_it = commands(folder)
    subprocess.run(compile_it, shell=True, cwd=folder, check=True)
    result = subprocess.run(run_it, shell=True, cwd=folder, check=True, capture_output=True, text=True)
    return result.stdout.splitlines()[-1]


@pytest.mark.parametrize("config,sram", DESIGNS, ids=str)
def test_design_passes(tmp_path, config, sram):
    generate(config, tmp_path, sram=sram)
    assert run(tmp_path).startswith("PASS")


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    generate(Config(16), tmp_path)
    path = tmp_path / "rtl" / f"{module}.v"
    assert path.read_text().count(old) == 1
    path.write_text(path.read_text().replace(old, new))
    assert run(tmp_path).startswith("FAIL")


def test_guide_has_the_same_commands(tmp_path):
    generate(Config(64), tmp_path)
    assert "\n".join(commands(tmp_path)) in GUIDE.read_text()
