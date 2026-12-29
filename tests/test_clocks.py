"""Check the warning about clocks that no layout has met so far."""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from gf180fft.clocks import fastest, warning
from model.fft import Config

ROOT = Path(__file__).resolve().parent.parent


def guide():
    """Return {design: clock in MHz} from the table of the integration guide."""
    table = (ROOT / "docs" / "integration.md").read_text().split("| Points | Clock |")[1].split("\n\n")[0]
    return {name: int(clock) for name, clock in re.findall(r"^\| (\d[^|]*?) \| (\d+) MHz \|", table, re.M)}


def design(name):
    points, *option = name.split(", ")
    bits = int(re.findall(r"\d+", option[0])[0]) if option and "bits" in option[0] else 16
    return Config(int(points), bits, bits, option == ["inverse"], option == ["natural order"])


def test_guide_lists_every_size():
    assert {design(name).points for name in guide()} == {16, 32, 64, 128, 256, 512, 1024}


@pytest.mark.parametrize("name,clock", guide().items())
def test_clocks_are_those_of_the_guide(name, clock):
    assert fastest(design(name)) == clock


@pytest.mark.parametrize("config,latches,clock", [
    (Config(64, width=24, twiddle_width=24), "auto", 40),
    (Config(64), "off", 40),
    (Config(1024, width=20, natural_order=True), "auto", 45),
])
def test_other_designs_are_slower(config, latches, clock):
    assert warning(config, clock, latches) is None
    assert f"up to {clock} MHz" in warning(config, clock + 0.5, latches)


@pytest.mark.parametrize("clock,warned", [("60", False), ("62.5", True)])
def test_generator_prints_it(tmp_path, clock, warned):
    command = [sys.executable, "-m", "gf180fft", "--clock-mhz", clock, "--output", str(tmp_path / "fft")]
    result = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    assert result.stdout == f"Wrote fft64 to {tmp_path / 'fft'}\n"
    assert result.stderr.startswith("gf180fft: 62.5 MHz may be too fast") == warned
    assert bool(result.stderr) == warned
