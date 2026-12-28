"""Compare the estimated power of each design with that of its finished layout."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Results of scripts/power.py in mW, with a random sample on every clock and without samples.
# For 40 MHz, if nothing else is given.
MEASURED = {
    "--points 16": (114, 6.2),
    "--points 32": (181, 9.5),
    "--points 64": (216, 12.3),
    "--points 64 --natural-order": (267, 14.5),
    "--points 64 --latches off": (270, 12.6),
    "--points 64 --width 8 --twiddle-width 8": (99.2, 9.1),
    "--points 64 --width 12 --twiddle-width 12": (152, 11.1),
    "--points 64 --width 20 --twiddle-width 20": (296, 14.3),
    "--points 64 --width 24 --twiddle-width 24": (406, 15.4),
    "--points 128": (290, 16.8),
    "--points 256": (338, 19.9),
    "--points 512": (425, 24.9),
    "--points 1024": (507, 29.6),
    "--points 1024 --natural-order": (696, 43.8),
    "--points 1024 --sram 512": (766, 40.8),
    "--points 1024 --natural-order --sram 480": (1170, 56.6),
    "--points 64 --width 14 --twiddle-width 14 --natural-order --latches off": (295, 13.3),
    "--points 64 --width 20 --twiddle-width 22 --inverse --natural-order --latches off": (503, 16.1),
    "--points 64 --width 24 --twiddle-width 15 --natural-order --latches off": (521, 16.2),
    "--points 16 --width 21 --twiddle-width 22 --inverse --natural-order": (208, 9.0),
    "--points 16 --clock-mhz 60": (203, 11.5),
    "--points 32 --clock-mhz 60": (324, 15.9),
    "--points 64 --clock-mhz 60": (377, 18.6),
    "--points 64 --inverse --clock-mhz 60": (379, 20.2),
    "--points 64 --natural-order --clock-mhz 60": (449, 21.8),
    "--points 64 --width 8 --twiddle-width 8 --clock-mhz 60": (166, 13.9),
    "--points 64 --width 12 --twiddle-width 12 --clock-mhz 60": (256, 16.6),
    "--points 64 --width 20 --twiddle-width 20 --clock-mhz 50": (420, 19.0),
    "--points 64 --width 20 --twiddle-width 20 --clock-mhz 55": (470, 21.3),
    "--points 128 --clock-mhz 60": (505, 25.8),
    "--points 256 --clock-mhz 55": (522, 28.9),
    "--points 512 --clock-mhz 55": (663, 35.9),
    "--points 1024 --clock-mhz 50": (646, 36.9),
    "--points 1024 --sram 512 --clock-mhz 50": (977, 54.5),
}


@pytest.mark.parametrize("options,measured", MEASURED.items())
def test_estimate_is_within_15_percent_of_the_layout(tmp_path, options, measured):
    command = [sys.executable, "-m", "gf180fft", *options.split(), "--output", str(tmp_path / "design")]
    subprocess.run(command, cwd=ROOT, check=True)
    estimate = json.loads((tmp_path / "design" / "summary.json").read_text())["estimated_power_mw"]
    assert (estimate["busy"], estimate["idle"]) == pytest.approx(measured, rel=0.15)
