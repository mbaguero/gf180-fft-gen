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
    "--points 16": (116, 6.3),
    "--points 32": (183, 9.5),
    "--points 64": (219, 12.2),
    "--points 64 --natural-order": (272, 14.6),
    "--points 64 --latches off": (278, 12.6),
    "--points 64 --width 8 --twiddle-width 8": (101, 9.2),
    "--points 64 --width 12 --twiddle-width 12": (154, 11.1),
    "--points 64 --width 20 --twiddle-width 20": (300, 14.3),
    "--points 64 --width 24 --twiddle-width 24": (409, 15.3),
    "--points 128": (293, 16.9),
    "--points 256": (341, 19.9),
    "--points 512": (428, 24.9),
    "--points 1024": (512, 29.6),
    "--points 1024 --natural-order": (701, 43.8),
    "--points 1024 --sram 512": (770, 40.9),
    "--points 1024 --natural-order --sram 480": (1180, 56.8),
    "--points 64 --width 14 --twiddle-width 14 --natural-order --latches off": (295, 13.3),
    "--points 64 --width 20 --twiddle-width 22 --inverse --natural-order --latches off": (503, 16.1),
    "--points 64 --width 24 --twiddle-width 15 --natural-order --latches off": (521, 16.2),
    "--points 16 --width 21 --twiddle-width 22 --inverse --natural-order": (208, 9.0),
    "--points 16 --clock-mhz 60": (207, 11.6),
    "--points 32 --clock-mhz 60": (327, 16.0),
    "--points 64 --clock-mhz 60": (381, 18.8),
    "--points 64 --inverse --clock-mhz 60": (383, 20.3),
    "--points 64 --natural-order --clock-mhz 60": (457, 21.8),
    "--points 64 --width 8 --twiddle-width 8 --clock-mhz 60": (168, 13.9),
    "--points 64 --width 12 --twiddle-width 12 --clock-mhz 60": (259, 16.7),
    "--points 64 --width 20 --twiddle-width 20 --clock-mhz 50": (425, 19.2),
    "--points 64 --width 20 --twiddle-width 20 --clock-mhz 55": (470, 21.3),
    "--points 128 --clock-mhz 60": (510, 26.0),
    "--points 256 --clock-mhz 55": (527, 29.0),
    "--points 512 --clock-mhz 55": (668, 36.1),
    "--points 1024 --clock-mhz 50": (650, 36.9),
    "--points 1024 --natural-order --clock-mhz 45": (788, 47.7),
    "--points 1024 --sram 512 --clock-mhz 50": (984, 54.6),
}


@pytest.mark.parametrize("options,measured", MEASURED.items())
def test_estimate_is_within_15_percent_of_the_layout(tmp_path, options, measured):
    command = [sys.executable, "-m", "gf180fft", *options.split(), "--output", str(tmp_path / "design")]
    subprocess.run(command, cwd=ROOT, check=True)
    estimate = json.loads((tmp_path / "design" / "summary.json").read_text())["estimated_power_mw"]
    assert (estimate["busy"], estimate["idle"]) == pytest.approx(measured, rel=0.15)
