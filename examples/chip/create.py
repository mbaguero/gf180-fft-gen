#!/usr/bin/env python3
"""Put the example chip together in a new folder, ready for LibreLane.

This downloads the wafer.space project template, which brings the pads, the ID
cells and the settings for a whole chip. Then it replaces the core and adds a
64-point FFT. README.md shows how to go on from there.

With --block, the chip gets a finished layout of the FFT instead of its logic.
"""

import argparse
import re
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
CORE = (442, 442, 1494)  # left, lower and right edge of that slot's core, in um
TRACKS = 0.56  # um between routing tracks. A block's pins stay on them if it moves by a multiple.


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


def hide_clock_delay(model):
    """Set the delay of the finished FFT's own clock tree to zero in one of its timing models.

    Only the step that builds the chip's clock tree reads it. That step would hold
    back the clock of the chip's own registers by as much as the slowest register
    in the FFT gets it late, up to 7 ns, and the outputs have no time for that. What
    the model says about setup, hold and output delays at the FFT's pins stays.
    """
    text = model.read_text()
    delays = re.findall(r"timing_type : m(?:in|ax)_clock_tree_path;(?:\s+cell_(?:rise|fall)\(scalar\) {[^}]*})+", text)
    if len(delays) != 2:
        raise ValueError(f"expected the shortest and the longest clock delay in {model}")
    for delay in delays:
        text = text.replace(delay, re.sub(r'values\("[^"]*"\)', 'values("0")', delay))
    model.write_text(text)


def add_block(settings, final):
    """Put a finished FFT into the middle of the core's lower edge. `final` is the folder that holds its layout."""
    width = float(re.search(r"SIZE (\S+) BY", (final / "lef" / "fft64.lef").read_text())[1])
    left, lower, right = CORE
    x = TRACKS * round((left + right - width) / 2 / TRACKS)
    y = TRACKS * round((lower + 40) / TRACKS)
    folder = "dir::../fft64/final"
    for model in final.glob("lib/*/*.lib"):
        hide_clock_delay(model)
    wires = "".join(f'      "{kind}_*": [{folder}/spef/{kind}/fft64.{kind}.spef]\n' for kind in ("nom", "min", "max"))
    timing = "".join(
        f'      "{corner.name}": [{folder}/lib/{corner.name}/fft64__{corner.name}.lib]\n'
        for corner in sorted((final / "lib").iterdir())
    )
    with open(settings / "macros" / "macros_5v.yaml", "a") as macros:
        macros.write(f"""
  fft64:
    gds: [{folder}/gds/fft64.gds]
    lef: [{folder}/lef/fft64.lef]
    vh: [{folder}/vh/fft64.vh]
    nl: [{folder}/nl/fft64.nl.v]
    spef:
{wires}    lib:
{timing}    instances:
      i_chip_core.u_fft: {{location: [{x:.2f}, {y:.2f}], orientation: N}}

PDN_MACRO_CONNECTIONS: ["i_chip_core.u_fft VDD VSS VDD VSS"]
""")
    with open(settings / "chip.yaml", "a") as chip:
        chip.write("""
# Timing repair knows the finished FFT only from its timing models. The last
# check uses its netlist and wires instead, and finds up to 0.3 ns less slack.
PL_RESIZER_HOLD_SLACK_MARGIN: 0.4
GRT_RESIZER_HOLD_SLACK_MARGIN: 0.4
""")


def create(output, block=None):
    output = Path(output)
    output.mkdir(parents=True)
    for command in (["init", "-q"], ["fetch", "-q", "--depth", "1", TEMPLATE, COMMIT], ["checkout", "-q", "FETCH_HEAD"]):
        subprocess.run(["git", *command], cwd=output, check=True)
    settings, source = output / "librelane", output / "src"

    # The template's core has two SRAM macros, which need power from the grid.
    # This one has none, but a finished block needs the general part of that.
    (source / "chip_core.sv").unlink()
    cut(settings / "macros" / "macros_5v.yaml", "  # 5V SRAM")
    cut(settings / "pdn" / "pdn_cfg.tcl", 'puts "$::env(SRAM_DEFINE)"' if block else "define_pdn_grid")
    (source / "generated_defines.svh").write_text(f"`define SLOT_{SLOT}\n")

    cores = [Path(shutil.copy(file, source)) for file in sorted((HERE / "rtl").glob("*.v"))]
    files = [*cores, *generate(Config(64), output / "fft64")]
    if block:
        files = [*cores, output / "fft64" / "rtl" / "gf180fft_slice.v"]  # the pins use it too
    lines = [f"- dir::../{file.relative_to(output)}\n" for file in files]
    replace(settings / "config.yaml", "- dir::../src/chip_core.sv\n", "".join(lines))

    (settings / "fft.yaml").write_text(shared_settings((output / "fft64" / "config.yaml").read_text()))
    for file in ("synthesis.abc", "clock_gate.v"):
        shutil.copy(output / "fft64" / file, settings)
    shutil.copy(HERE / "config.yaml", settings / "chip.yaml")
    shutil.copy(HERE / "chip_top.sdc", settings)  # in place of the template's
    if block:
        add_block(settings, Path(shutil.copytree(block, output / "fft64" / "final")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, help="new folder to write to")
    parser.add_argument("--block", metavar="FINAL", help="folder with the finished layout of a 64-point FFT")
    create(**vars(parser.parse_args()))
