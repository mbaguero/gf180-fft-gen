"""Compare the estimated area of each design with its layout."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Clean layouts that no workflow repeats, in um2. For 40 MHz, if nothing else is given.
TRIALS = {
    "--points 64 --width 8 --twiddle-width 8": 404562,
    "--points 64 --width 12 --twiddle-width 12": 640893,
    "--points 64 --width 20 --twiddle-width 20": 1277310,
    "--points 256 --latches off": 2262080,
    "--points 64 --width 24 --twiddle-width 24 --latches off": 2118450,
    "--points 16 --clock-mhz 60": 484831,
    "--points 32 --clock-mhz 60": 835816,
    "--points 64 --clock-mhz 60": 1004630,
    "--points 128 --clock-mhz 60": 1494160,
    "--points 64 --natural-order --clock-mhz 60": 1198760,
}


def finished_layouts():
    """Return {generator options: area in um2} for every FFT with a recorded layout."""
    recorded = json.loads((ROOT / "baselines" / "area.json").read_text())
    workflows = "".join(
        (ROOT / ".github" / "workflows" / f"{name}.yml").read_text() for name in ("checks", "nightly")
    )
    designs = re.findall(r'"name": "([^"]+)", "options": "([^"]+)"', workflows)
    return {options: recorded[name]["design__die__area"] for name, options in designs} | TRIALS


@pytest.mark.parametrize("options,area", finished_layouts().items())
def test_estimate_is_within_10_percent_of_the_layout(tmp_path, options, area):
    command = [sys.executable, "-m", "gf180fft", *options.split(), "--output", str(tmp_path / "design")]
    subprocess.run(command, cwd=ROOT, check=True)
    summary = json.loads((tmp_path / "design" / "summary.json").read_text())
    assert summary["estimated_area_mm2"] == pytest.approx(area / 1e6, rel=0.1)
