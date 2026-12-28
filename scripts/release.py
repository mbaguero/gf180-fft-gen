#!/usr/bin/env python3
"""Pack finished layouts for a release, and write the release's notes.

    python3 scripts/release.py LAYOUTS OUTPUT

LAYOUTS holds a folder NAME-layout for each design, as the layout jobs upload
them. OUTPUT gets a NAME.zip for each, with the files that docs/integration.md
describes under "What comes out", and notes.md with a table of the results and
the changes since the last release, from CHANGELOG.md.
"""

import argparse
import json
import re
import tomllib
import zipfile
from pathlib import Path

PACKED = ("gds", "lef", "vh", "nl", "pnl", "spef", "sdf", "lib", "metrics.json", "power.json")
# Only a block inside a chip needs an outline with pins, and scripts/power.py takes only an FFT.
CHIP_LACKS = ("lef", "power.json")
ROOT = Path(__file__).parents[1]
LICENSE = ROOT / "LICENSE"
COLUMNS = {
    "Area (mm²)": ("design__die__area", 1e-6),
    "Cells (mm²)": ("design__instance__area__stdcell", 1e-6),
    "Setup slack (ns)": ("timing__setup__ws", 1),
    "Hold slack (ns)": ("timing__hold__ws", 1),
    "Busy (mW)": ("busy_mw", 1),
    "Idle (mW)": ("idle_mw", 1),
}


def pack(final, archive):
    """Zip the files of one finished layout. A kind of file that is missing is an error."""
    kinds = [kind for kind in PACKED if archive.stem != "chip" or kind not in CHIP_LACKS]
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as packed:
        for kind in kinds:
            files = [final / kind] if (final / kind).is_file() else sorted((final / kind).rglob("*"))
            if not files:
                raise FileNotFoundError(final / kind)
            for file in files:
                packed.write(file, Path(archive.stem) / file.relative_to(final))
        packed.write(LICENSE, Path(archive.stem) / "LICENSE")


def changes():
    """Return what CHANGELOG.md says about the generator's version. A version without a section is an error."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    sections = re.split(r"^## (.+)\n", (ROOT / "CHANGELOG.md").read_text(), flags=re.M)
    return dict(zip(sections[1::2], sections[2::2]))[version].strip()


def notes(results):
    """Return Markdown with one row for each design in {name: metrics and power}, the smallest first."""
    rows = [("Design", *COLUMNS), ("---",) * (1 + len(COLUMNS))]
    for name, values in sorted(results.items(), key=lambda item: item[1]["design__die__area"]):
        rows.append((name, *(f"{values[key] * scale:.2f}" if key in values else "" for key, scale in COLUMNS.values())))
    table = "\n".join(f"| {' | '.join(row)} |" for row in rows)
    return f"""\
## What's new

{changes()}

## What's in it

The `.whl` file is the generator. `pip install` it to get the `gf180fft` command.
Each `.zip` file holds one of these layouts.

Every layout below is clean: timing at 40 MHz in all nine corners, design rules,
antennas, and the match between layout and netlist. Each finished netlist also
gives the reference model's results in simulation, with the real delays of its
cells and wires. Those delays are in the `sdf` folders. The power wires of the
FFTs carry no more current than the foundry allows.

Two tools check the design rules. The rules of one, Magic, don't fit the inside of
the foundry's own bond pads and SRAM macros. KLayout, with the foundry's rules,
accepts them. So Magic's errors inside those are left out.

In the table, a slack is the time left over in the worst corner. The power is an
estimate at 5 V and 25 °C, with a random sample on every clock and without
samples. It leaves out glitches, so expect somewhat more.

{table}

The layouts contain cells of GlobalFoundries' open GF180MCU kit, and the chip also
contains parts of wafer.space's template. All of them come under the same license
as this project, Apache-2.0. Each `.zip` file holds a copy of it.
"""


def main(layouts, output):
    output.mkdir(parents=True, exist_ok=True)
    results = {}
    for folder in sorted(layouts.glob("*-layout")):
        name = folder.name.removesuffix("-layout")
        # Each upload holds one run of LibreLane, whose results are in "final".
        [final] = [path for path in folder.rglob("final") if path.is_dir()]
        pack(final, output / f"{name}.zip")
        numbers = [final / file for file in ("metrics.json", "power.json") if (final / file).exists()]
        results[name] = {key: value for file in numbers for key, value in json.loads(file.read_text()).items()}
    if not results:
        raise FileNotFoundError(f"no layouts in {layouts}")
    (output / "notes.md").write_text(notes(results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("layouts", type=Path)
    parser.add_argument("output", type=Path)
    main(**vars(parser.parse_args()))
