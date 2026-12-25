#!/usr/bin/env python3
"""Put the example chip together in a new folder, ready for LibreLane.

This downloads the wafer.space project template, which brings the pads, the ID
cells and the settings for a whole chip. Then it replaces the core and adds a
64-point FFT. README.md shows how to go on from there.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from gf180fft.generate import generate  # noqa: E402
from model.fft import Config  # noqa: E402

TEMPLATE = "https://github.com/wafer-space/gf180mcu-project-template"
COMMIT = "64d27127cdd64d12468e866a831aa6714f2be50a"
SLOT = "0P5X0P5"


def replace(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, f"{old!r} should be in {path} once"
    path.write_text(text.replace(old, new))


def cut(path, first):
    """Remove everything from the line that starts with `first` to the end of the file."""
    text = path.read_text()
    replace(path, text[text.index("\n" + first) + 1 :], "")


def shared_settings(fft):
    """Return those of the FFT's own settings that suit the chip too. They repair the layout.

    The ones before them give a block its name, size, clock and metal layers.
    """
    return fft[fft.index("# Check every corner") :]


def create(output):
    output = Path(output)
    output.mkdir(parents=True)
    for command in (["init", "-q"], ["fetch", "-q", "--depth", "1", TEMPLATE, COMMIT], ["checkout", "-q", "FETCH_HEAD"]):
        subprocess.run(["git", *command], cwd=output, check=True)
    settings, source = output / "librelane", output / "src"

    # The template's core has two SRAM macros, which need power from the grid.
    # This one has none.
    (source / "chip_core.sv").unlink()
    cut(settings / "macros" / "macros_5v.yaml", "  # 5V SRAM")
    cut(settings / "pdn" / "pdn_cfg.tcl", "define_pdn_grid")
    (source / "generated_defines.svh").write_text(f"`define SLOT_{SLOT}\n")

    cores = [Path(shutil.copy(file, source)) for file in sorted((HERE / "rtl").glob("*.v"))]
    files = [*cores, *generate(Config(64), output / "fft64")]
    lines = [f"- dir::../{file.relative_to(output)}\n" for file in files]
    replace(settings / "config.yaml", "- dir::../src/chip_core.sv\n", "".join(lines))

    (settings / "fft.yaml").write_text(shared_settings((output / "fft64" / "config.yaml").read_text()))
    for file in ("synthesis.abc", "clock_gate.v"):
        shutil.copy(output / "fft64" / file, settings)
    shutil.copy(HERE / "config.yaml", settings / "chip.yaml")
    shutil.copy(HERE / "chip_top.sdc", settings)  # in place of the template's


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, help="new folder to write to")
    create(parser.parse_args().output)
