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
    "--points 16": (114, 6.0),
    "--points 32": (180, 9.7),
    "--points 64": (217, 12.4),
    "--points 64 --natural-order": (263, 13.7),
    "--points 64 --latches off": (268, 13.1),
    "--points 64 --width 8 --twiddle-width 8": (99.5, 9.1),
    "--points 64 --width 12 --twiddle-width 12": (151, 10.5),
    "--points 64 --width 20 --twiddle-width 20": (301, 14.7),
    "--points 64 --width 24 --twiddle-width 24": (407, 15.6),
    "--points 128": (290, 16.7),
    "--points 256": (333, 19.2),
    "--points 512": (426, 26.0),
    "--points 1024": (495, 28.4),
    "--points 1024 --natural-order": (660, 40.7),
    "--points 1024 --sram 512": (766, 42.4),
    "--points 1024 --natural-order --sram 480": (1170, 58.4),
    "--points 64 --width 14 --twiddle-width 14 --natural-order --latches off": (295, 13.3),
    "--points 64 --width 20 --twiddle-width 22 --inverse --natural-order --latches off": (503, 16.1),
    "--points 64 --width 24 --twiddle-width 15 --natural-order --latches off": (521, 16.2),
    "--points 16 --width 21 --twiddle-width 22 --inverse --natural-order": (208, 9.0),
    "--points 16 --clock-mhz 60": (199, 10.3),
    "--points 32 --clock-mhz 60": (315, 15.9),
    "--points 64 --clock-mhz 60": (376, 20.4),
    "--points 64 --inverse --clock-mhz 60": (372, 19.6),
    "--points 64 --natural-order --clock-mhz 60": (447, 21.9),
    "--points 64 --width 8 --twiddle-width 8 --clock-mhz 60": (160, 13.6),
    "--points 64 --width 12 --twiddle-width 12 --clock-mhz 60": (248, 17.0),
    "--points 64 --width 20 --twiddle-width 20 --clock-mhz 50": (412, 17.4),
    "--points 128 --clock-mhz 60": (493, 25.4),
    "--points 256 --clock-mhz 55": (514, 29.3),
    "--points 512 --clock-mhz 50": (585, 32.5),
    "--points 1024 --clock-mhz 50": (637, 36.2),
    "--points 1024 --sram 512 --clock-mhz 50": (974, 53.1),
}


@pytest.mark.parametrize("options,measured", MEASURED.items())
def test_estimate_is_within_15_percent_of_the_layout(tmp_path, options, measured):
    command = [sys.executable, "-m", "gf180fft", *options.split(), "--output", str(tmp_path / "design")]
    subprocess.run(command, cwd=ROOT, check=True)
    estimate = json.loads((tmp_path / "design" / "summary.json").read_text())["estimated_power_mw"]
    assert (estimate["busy"], estimate["idle"]) == pytest.approx(measured, rel=0.15)
