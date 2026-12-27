#!/usr/bin/env python3
"""Fill in the tables of README.md that hold results.

README.md marks each one with `<!-- table: NAME -->` and `<!-- end -->`. The
numbers come from the generator and from the layout results in `data`, so after a
change to either, `git diff` shows what README.md had out of date.
"""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
README = ROOT / "README.md"
sys.path.insert(0, str(ROOT))

from gf180fft.generate import latency, plan_stages
from model.fft import Config

# How a design differs from the default one, by the end of its name.
VARIANTS = {
    "": "", "-natural": ", natural order", "-24bit": ", 24 bits", "-sram": ", SRAM", "-natural-sram": ", natural order, SRAM",
}

# The layouts of 64 points by their word length. The tables leave out those that VARIANTS doesn't have.
WORD_LENGTHS = {8: "fft64-8bit", 12: "fft64-12bit", 16: "fft64", 20: "fft64-20bit", 24: "fft64-24bit"}


def markdown(header, rows):
    lines = [header, ["---"] * len(header), *rows]
    return "".join(f"| {' | '.join(map(str, line))} |\n" for line in lines)


def fft_layouts():
    """Return {(points, variant): results} of the finished layouts in the tables."""
    layouts = {}
    for path in (HERE / "data").glob("fft*.json"):
        points, end = re.fullmatch(r"fft(\d+)(.*)", path.stem).groups()
        if end in VARIANTS or path.stem not in WORD_LENGTHS.values():
            layouts[int(points), VARIANTS[end]] = json.loads(path.read_text())
    return dict(sorted(layouts.items()))


def layouts():
    return markdown(
        ["Points", "Block (mm²)", "Size (mm)", "Setup slack (ns)", "Hold slack (ns)"],
        [
            [
                f"{points}{variant}",
                f"{layout['block_um2'] / 1e6:.2f}",
                "\N{NO-BREAK SPACE}×\N{NO-BREAK SPACE}".join(f"{side / 1000:.2f}" for side in layout["block_um"]),
                *(f"{min(layout[check].values()):.2f}" for check in ("setup_ns", "hold_ns")),
            ]
            for (points, variant), layout in fft_layouts().items()
        ],
    )


def power():
    return markdown(
        ["Points", "Busy (mW)", "Idle (mW)", "Energy per frame (nJ)"],
        [
            [f"{points}{variant}", *(f"{layout['power'][value]:.0f}" for value in ("busy_mw", "idle_mw", "frame_nj"))]
            for (points, variant), layout in fft_layouts().items()
        ],
    )


def sizes():
    rows = []
    for points in (16 << step for step in range(7)):
        rows.append([
            points,
            sum(stage[0] == "rotator" for stage in plan_stages(points)),
            latency(Config(points)),
            latency(Config(points, natural_order=True)),
        ])
    return markdown(["Points", "Rotators", "Latency (clocks)", "In natural order"], rows)


def fill():
    text = README.read_text()
    for table in (layouts, sizes, power):
        place = rf"(?<=<!-- table: {table.__name__} -->\n).*?(?=<!-- end -->)"
        text, count = re.subn(place, table(), text, flags=re.S)
        if count != 1:
            raise SystemExit(f"README.md must have one table named {table.__name__}, not {count}")
    README.write_text(text)
    print("Filled in the tables of README.md")


if __name__ == "__main__":
    fill()
