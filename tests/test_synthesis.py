"""Check what a design gets for a fast clock: another synthesis script, and more registers."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml
from gf180fft.generate import generate, module_name
from model.fft import Config

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("config,clock_mhz,fast", [
    (Config(16), 40, False),
    (Config(16), 45, True),
    (Config(1024), 50, False),
    (Config(1024), 55, True),
    (Config(16, width=24, twiddle_width=16), 40, False),
    (Config(16, width=24, twiddle_width=24), 40, True),
    (Config(16, width=24, twiddle_width=24), 30, False),
])
def test_script_suits_the_design(tmp_path, config, clock_mhz, fast):
    generate(config, tmp_path / "fft", clock_mhz)
    script = (tmp_path / "fft" / "synthesis.abc").read_text()
    assert ("&synch2" in script) == fast
    top = (tmp_path / "fft" / "rtl" / f"{module_name(config)}.v").read_text()
    assert top.count(".FAST(1)") == (top.count("gf180fft_rotator #(") if fast else 0)
    # Both leave the same share of the clock period to the wires.
    assert f"upsize -D {0.64e6 / clock_mhz:.0f}\n" in script


@pytest.mark.parametrize("config,clock_mhz,left_out", [
    (Config(16), 40, False),
    (Config(16), 45, True),
    (Config(16, width=24, twiddle_width=24), 40, False),
    (Config(1024), 50, False),
])
def test_faster_clocks_leave_out_weak_gates(tmp_path, config, clock_mhz, left_out):
    generate(config, tmp_path / "fft", clock_mhz)
    settings = yaml.safe_load((tmp_path / "fft" / "config.yaml").read_text())
    assert ("gf180mcu_fd_sc_mcu7t5v0__aoi21_1" in settings["EXTRA_EXCLUDED_CELLS"]) == left_out


@pytest.mark.parametrize("points,clock_mhz,first", [(64, 40, False), (64, 60, True), (1024, 50, True)])
def test_faster_clocks_repair_hold_times_first(tmp_path, points, clock_mhz, first):
    generate(Config(points), tmp_path / "fft", clock_mhz)
    settings = yaml.safe_load((tmp_path / "fft" / "config.yaml").read_text())
    for step in ("PL", "GRT"):
        assert settings.get(f"{step}_RESIZER_ALLOW_SETUP_VIOS", False) == first


@pytest.mark.parametrize("fast,copies", [(0, 0), (1, 32)])
def test_synthesis_keeps_the_copies(fast, copies):
    """For a fast clock, a multiplier keeps both operands twice. Synthesis must not merge the two."""
    log = subprocess.run(
        ["yowasp-yosys", "-p", f"read_verilog rtl/gf180fft_mul.v; chparam -set FAST {fast} gf180fft_mul; "
         "synth -flatten -top gf180fft_mul; select -count w:*a_q w:*b_q w:*a_n w:*b_n %u %u %u %ci:+[Q] t:$_*DFF* %i"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    assert int(re.findall(r"^(\d+) objects", log, re.M)[-1]) == 32 + copies
