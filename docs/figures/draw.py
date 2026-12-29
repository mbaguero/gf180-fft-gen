#!/usr/bin/env python3
"""Draw the figures of README.md, and fill in its tables of results.

    pip install -r requirements.txt -r docs/figures/requirements.txt
    python3 docs/figures/draw.py [NAME...]

With names, this only draws those figures. Each one becomes an SVG file next to
this script. They come from the generator, the reference model, a simulation
with Icarus Verilog and the layout results in `data`, so none of the results are
typed in here.
"""

import argparse
import json
import re
import runpy
import subprocess
import sys
import tempfile
from itertools import groupby
from pathlib import Path

import matplotlib

matplotlib.use("svg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.patches import Circle, Rectangle

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
sys.path[:0] = [str(HERE), str(HERE.parent.parent)]

import tables
from gf180fft.accuracy import signal_to_noise_db
from gf180fft.generate import BUTTERFLY_LATENCY, INPUT_LATENCY, ROTATOR_LATENCY, generate, plan_stages, reorder_delays
from gf180fft.latches import lanes_and_stages
from layout_data import KINDS
from model.fft import Config, bit_reverse, natural_order, transform, twiddle_table

WIDTH = 5  # inches, of every figure
INK, MUTED, GRID, EMPTY = "#191919", "#666666", "#d9d9d9", "#f1f1f1"
BLUE = "#257de0"

# The stages of the 64-point pipeline. Each radix-2^2 step has a hue, and each stage in it a shade.
STAGES = {
    "B1": "#1757ac", "B2": "#519ced", "R1": "#b6d5f8",
    "B3": "#b84a12", "B4": "#f47230", "R2": "#fbc3a5",
    "B5": "#007a62", "B6": "#00b894",
}
# What a cell is for, in the order of the bars.
FUNCTIONS = {
    "delay line": ("delay lines", "#6a4ce2"),
    "register": ("other registers", "#9a6400"),
    "gate": ("logic gates", "#f2a600"),
    "clock": ("clock tree", "#9e1f20"),
    "repair": ("repair buffers", "#ec4647"),
}
SRAM = "SRAM", "#b3a5f1"

plt.rcParams.update({
    "font.family": "STIXGeneral",
    "mathtext.fontset": "stix",
    "font.size": 9,
    "axes.edgecolor": MUTED,
    "axes.linewidth": 0.6,
    "axes.labelcolor": INK,
    "text.color": INK,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "xtick.labelcolor": INK,
    "ytick.labelcolor": INK,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "svg.hashsalt": "gf180fft",  # the same figure gives the same file
})


def canvas(height):
    """Return axes for a diagram. They measure in inches from the lower left corner."""
    axes = plt.figure(figsize=(WIDTH, height)).add_axes((0, 0, 1, 1), xlim=(0, WIDTH), ylim=(0, height))
    axes.axis("off")
    return axes


def ink_on(fill):
    red, green, blue = to_rgb(fill)
    return INK if 0.3 * red + 0.59 * green + 0.11 * blue > 0.45 else "white"


def box(axes, x, y, width, height, text="", fill="white", edge=INK, line="-", **style):
    """Draw a box around the point (x, y), on top of any lines."""
    corner = x - width / 2, y - height / 2
    axes.add_patch(Rectangle(
        corner, width, height, facecolor=fill, edgecolor=edge, linewidth=0.8, linestyle=line, zorder=4))
    axes.text(x, y, text, ha="center", va="center_baseline", color=ink_on(fill), zorder=5, **style)


def arrow(axes, *points, color=INK, width=0.9, head=6):
    """Draw a line through the points, with a head at the last one."""
    if len(points) > 2:
        axes.plot(*zip(*points[:-1]), color=color, linewidth=width, solid_joinstyle="miter", solid_capstyle="butt")
    axes.annotate("", points[-1], points[-2], arrowprops={
        "arrowstyle": "-|>", "color": color, "linewidth": width, "mutation_scale": head, "shrinkA": 0, "shrinkB": 0,
        "joinstyle": "miter",
    })


def label(axes, x, y, text, **style):
    return axes.text(x, y, text, **{"ha": "center", "va": "center_baseline", "zorder": 5, **style})


def register(axes, x, y):
    """Draw a register: a narrow box with the triangle of a clock input."""
    box(axes, x, y, 0.1, 0.27)
    axes.plot((x - 0.05, x, x + 0.05), (y - 0.135, y - 0.075, y - 0.135), color=INK, linewidth=0.6, zorder=5)


def adder(axes, x, y, sign="+", edge=INK, width=0.9):
    axes.add_patch(Circle((x, y), 0.08, facecolor="white", edgecolor=edge, linewidth=width, zorder=6))
    label(axes, x, y, {"+": "$+$", "-": "$-$"}[sign], fontsize=8, zorder=7)


def counted(number, unit):
    return f"{number} {unit}{'s' * (number != 1)}"


def add_legend(figure, entries, space=1.2):
    """Name the colors at the bottom of a figure, from (name, color) pairs."""
    names, colors = zip(*entries)
    figure.legend(
        [Rectangle((0, 0), 1, 1, facecolor=color) for color in colors], names, loc="lower center", ncols=len(names),
        frameon=False, handlelength=0.9, handleheight=0.9, handletextpad=0.5, columnspacing=space, borderaxespad=0.2,
    )


def draw_pipeline():
    """The stages of a 64-point FFT, one radix-2^2 step in each row."""
    axes = canvas(4.12)
    columns, rows = (1.2, 2.67, 4.12), (3.4, 2.08, 0.76)
    half_width, half_height, above = 0.48, 0.2, 0.52  # of a stage, and from its middle to its delay line
    after, before = half_width + 0.03, -half_width - 0.03  # where links start and end

    def link(*points):
        """Data and valid go one way. Ready comes back beside them, on their right."""
        arrow(axes, *points, width=1.3, head=8)
        points = np.array(points)
        right = np.sign(np.diff(points, axis=0))[:, ::-1] * (1, -1)
        beside = np.vstack([right[0], right[:-1] + right[1:], right[-1]])
        arrow(axes, *(points + 0.11 * beside)[::-1], color=MUTED, width=0.7, head=5)

    def feedback(x, y, samples, color, line="-"):
        box(axes, x, y + above, 0.68, 0.25, counted(samples, "sample"), edge=color, line=line, fontsize=8)
        ink = INK if line == "-" else MUTED
        arrow(axes, (x + 0.42, y + half_height), (x + 0.42, y + above), (x + 0.34, y + above), color=ink)
        arrow(axes, (x - 0.34, y + above), (x - 0.42, y + above), (x - 0.42, y + half_height), color=ink)

    for index, (stage, (name, color)) in enumerate(zip(plan_stages(64), STAGES.items())):
        x, y = columns[index % 3], rows[index // 3]
        if stage[0] == "butterfly":
            kind, latency = "butterfly" + r", $\times\,{-j}$" * stage[2], BUTTERFLY_LATENCY
            feedback(x, y, 1 << stage[1], color)
        else:
            kind, latency = rf"$\times\,W_{{{stage[1]}}}^{{\,nk}}$", ROTATOR_LATENCY
            box(axes, x, y + above, 0.68, 0.25, f"{stage[1] // 8 + 1} angles", edge=color, fontsize=8)
            arrow(axes, (x, y + above - 0.125), (x, y + half_height))
        box(axes, x, y, 2 * half_width, 2 * half_height, fill=color, edge=color)
        label(axes, x, y + 0.085, name, color=ink_on(color), fontweight="bold")
        label(axes, x, y - 0.1, kind, color=ink_on(color), fontsize=8)
        label(axes, x, y - 0.31, counted(latency, "clock"), color=MUTED, fontsize=8)
    x, y = columns[-1], rows[-1]
    feedback(x, y, sum(reorder_delays(Config(64, natural_order=True))), MUTED, line="--")
    box(axes, x, y, 2 * half_width, 2 * half_height, "natural order\n(optional)", edge=MUTED, line="--", fontsize=8,
        linespacing=1)

    for y in np.array(rows) + 0.05:
        for left, right in zip(columns, columns[1:]):
            link((left + after, y), (right + before, y))
    for y, below in zip(np.array(rows) + 0.05, np.array(rows[1:]) + 0.05):
        between = y - 0.555
        link((x + after, y), (4.9, y), (4.9, between), (0.16, between), (0.16, below), (columns[0] + before, below))
    link((0.02, rows[0] + 0.05), (0.3, rows[0] + 0.05))
    register(axes, 0.37, rows[0])
    label(axes, 0.37, rows[0] - 0.31, counted(INPUT_LATENCY, "clock"), color=MUTED, fontsize=8)
    link((0.44, rows[0] + 0.05), (columns[0] + before, rows[0] + 0.05))
    link((x + after, rows[-1] + 0.05), (WIDTH - 0.02, rows[-1] + 0.05))
    label(axes, 0.02, rows[0] + 0.2, "input", ha="left")
    label(axes, WIDTH - 0.02, rows[-1] + 0.2, "output", ha="right")

    arrow(axes, (1.2, 0.12), (1.55, 0.12), width=1.3, head=8)
    label(axes, 1.62, 0.12, "data and valid", ha="left")
    arrow(axes, (3.15, 0.12), (2.8, 0.12), color=MUTED, width=0.7, head=5)
    label(axes, 3.22, 0.12, "ready", ha="left")
    return axes.figure


def draw_signal_flow():
    """Every addition and multiplication of a 16-point FFT, in the order of the pipeline."""
    points, pitch, height = 16, 0.205, 3.72
    axes = canvas(height)
    # Where each butterfly stage starts and ends. The multipliers sit in between.
    spans = {"B1": (0.6, 1.25), "B2": (1.72, 2.22), "B3": (3.02, 3.42), "B4": (3.86, 4.22)}

    def row(n):
        return height - 0.42 - n * pitch

    def factor(x, n, text, name):
        box(axes, x, row(n), 0.3, 0.155, text, edge=STAGES[name], fontsize=8)

    half = points // 2
    for name, (start, end) in spans.items():
        for n in range(points):
            partner = n ^ half
            axes.plot((start, end), (row(n), row(n)), color=STAGES[name], linewidth=0.8)
            axes.plot((start, end), (row(n), row(partner)), color=STAGES[name], linewidth=0.8)
            axes.plot((start, end), (row(n), row(n)), ".", color=INK, markersize=3)
        label(axes, (start + end) / 2, height - 0.12, name, fontweight="bold")
        half //= 2
    for n in range(points):
        ends = [0.45, *(x for span in spans.values() for x in span), 4.4]
        for start, end in zip(ends[::2], ends[1::2]):
            axes.plot((start, end), (row(n), row(n)), color=INK, linewidth=0.6, zorder=0)
        label(axes, 0.4, row(n), f"$x[{n}]$", ha="right")
        label(axes, 4.45, row(n), f"$X[{bit_reverse(n, 4)}]$", ha="left")
        # As in the reference model: every second block, in its second half.
        if n % 16 >= 12:
            factor(1.485, n, "$-j$", "B2")
        if n % 4 == 3:
            factor(3.64, n, "$-j$", "B4")
        exponent = (0, 2, 1, 3)[n // 4] * (n % 4)
        if exponent:
            factor(2.62, n, f"$W^{exponent}$", "R1")
    label(axes, 2.62, height - 0.12, "R1", fontweight="bold")
    return axes.figure


def draw_butterfly():
    """What one butterfly stage does in the two halves of a block."""
    axes = canvas(2.25)
    delay, high, low = 1.72, 1.17, 0.77  # heights of the delay line, and of the ports
    samples, results = STAGES["B1"], STAGES["B4"]

    def path(*points, color):
        arrow(axes, *points, color=color, width=1.3, head=7)

    def stage(left, title, stored, leaving):
        """Draw a stage whose delay line gives `stored` and takes `leaving`."""
        near, far = left + 0.62, left + 1.5
        middle = (near + far) / 2
        label(axes, left, 2.12, title, ha="left", fontweight="bold")
        box(axes, middle, (high + low) / 2, far - near, 0.76)
        path((middle - 0.33, delay), (near - 0.16, delay), (near - 0.16, high), (near, high), color=stored)
        path((far, high), (far + 0.16, high), (far + 0.16, delay), (middle + 0.33, delay), color=leaving)
        box(axes, middle, delay, 0.66, 0.27, "delay line")
        path((left, low), (near, low), color=samples)
        path((far, low), (far + 0.44, low), color=results)
        register(axes, far + 0.49, low)
        register(axes, far + 0.59, low)
        arrow(axes, (far + 0.64, low), (far + 0.83, low), color=results, width=1.3, head=7)
        return near, far

    near, far = stage(0.03, "(a) First half of a block", results, samples)
    axes.plot((near, far), (low, high), color=samples, linewidth=1.3, zorder=5)
    axes.plot((near, far), (high, low), color=results, linewidth=1.3, zorder=5)
    label(axes, near - 0.45, low + 0.12, "$a$")
    label(axes, near - 0.21, 1.58, "last", ha="right")
    label(axes, near - 0.21, 1.4, r"$\frac{a-b}{2}$", ha="right", fontsize=11)
    label(axes, far + 0.21, 1.44, "$a$", ha="left")

    near, far = stage(2.59, "(b) Second half of the block", samples, results)
    for y, sign in ((high, "-"), (low, "+")):
        for start in (high, low):
            axes.plot((near, near + 0.42), (start, y), color=samples, linewidth=1.3, zorder=5)
        for start, end in ((near + 0.42, near + 0.58), (near + 0.76, far)):
            axes.plot((start, end), (y, y), color=results, linewidth=1.3, solid_capstyle="butt", zorder=5)
        adder(axes, near + 0.42, y, sign, edge=results, width=1.3)
        box(axes, near + 0.67, y, 0.18, 0.25, r"$\frac{1}{2}$")
    box(axes, near - 0.3, low, 0.2, 0.2, "$-j$", edge=MUTED, line="--", fontsize=8)
    label(axes, near - 0.53, low + 0.12, "$b$")
    label(axes, near - 0.21, 1.44, "$a$", ha="right")
    label(axes, far + 0.21, 1.44, r"$\frac{a-b}{2}$", ha="left", fontsize=11)
    label(axes, far + 0.21, low + 0.18, r"$\frac{a+b}{2}$", fontsize=11)

    for y, color, text in ((0.31, samples, "samples"), (0.1, results, "halved sums and differences")):
        axes.plot((0.05, 0.3), (y, y), color=color, linewidth=1.3)
        label(axes, 0.38, y, text, ha="left")
    box(axes, 2.45, 0.2, 0.18, 0.25, r"$\frac{1}{2}$")
    label(axes, 2.62, 0.2, "halve, round half to even, saturate", ha="left")
    return axes.figure


def draw_delay():
    """Where a delay line made of latches keeps its samples, before and after one more comes in."""
    axes = canvas(2.55)
    samples, newest = 16, 19  # the shortest line made of latches, and the first sample shown to come in
    lanes, stages = lanes_and_stages(samples)
    moving, resting = FUNCTIONS["delay line"][1], "#e4defb"
    width, height = 0.33, 0.2

    def panel(left, title, newest):
        """Draw the line just after a sample came in. Each stage holds LANES - 1 samples in LANES latches."""
        columns = [left + 0.66 + 0.5 * stage for stage in range(stages)]
        rows = [1.86 - 0.26 * lane for lane in range(lanes)]
        enter, leave = left + 0.14, columns[-1] + 0.52
        label(axes, left, 2.42, title, ha="left", fontweight="bold")
        for stage, x in enumerate(columns):
            label(axes, x, 2.13, f"stage {stage + 1}", color=MUTED, fontsize=8)
        held = {}
        for sample in range(newest - samples + 2, newest + 1):
            stage, waited = divmod(newest - sample, lanes - 1)
            held[sample % lanes, stage] = sample, waited == 0
        leaving = newest - samples + 1
        for lane, y in enumerate(rows):
            for stage, x in enumerate(columns):
                sample, moved = held.get((lane, stage), ("", False))
                if sample == "":
                    box(axes, x, y, width, height, edge=MUTED, line="--")
                else:
                    box(axes, x, y, width, height, str(sample), fill=moving if moved else resting,
                        edge=moving if moved else MUTED)
                if moved:
                    start = enter + 0.05 if stage == 0 else columns[stage - 1] + width / 2
                    bend = [] if stage else [(start, rows[0]), (x - 0.27, rows[0]), (x - 0.27, y)]
                    arrow(axes, *(bend or [(start, y)]), (x - width / 2, y), color=moving, width=1.3, head=7)
        y = rows[leaving % lanes]
        bend = columns[-1] + 0.3
        arrow(axes, (columns[-1] + width / 2, y), (bend, y), (bend, rows[0]), (leave - 0.05, rows[0]),
              color=moving, width=1.3, head=7)
        register(axes, enter, rows[0])
        register(axes, leave, rows[0])
        label(axes, enter, rows[0] + 0.24, str(newest))
        label(axes, leave, rows[0] + 0.24, str(leaving))

    panel(0.03, f"(a) Sample {newest} comes in", newest)
    panel(2.63, f"(b) Sample {newest + 1} comes in", newest + 1)
    for x, fill, edge, line, text in (
        (0.35, moving, moving, "-", "opens and takes a sample"), (2.25, resting, MUTED, "-", "keeps its sample"),
        (3.65, "white", MUTED, "--", "free"),
    ):
        box(axes, x, 0.13, 0.18, 0.13, fill=fill, edge=edge, line=line)
        label(axes, x + 0.15, 0.13, text, ha="left")
    return axes.figure


def draw_rotator():
    """How a rotator multiplies complex numbers with three real multipliers."""
    axes = canvas(2.45)
    rows = high, middle, low = 1.95, 1.3, 0.65  # one for each multiplier
    adding, times, combine, finish = 0.8, 1.95, 3.05, 3.75
    for y in (high, low):
        arrow(axes, (0.32, y), (times - 0.14, y))
        arrow(axes, (adding, y), (adding, middle + np.sign(y - middle) * 0.08))
    adder(axes, adding, middle)
    arrow(axes, (adding + 0.08, middle), (times - 0.14, middle))
    for y, factor in zip(rows, ("$w_i-w_r$", "$w_r$", "$w_i+w_r$")):
        box(axes, times, y + 0.32, 0.62, 0.18, factor, fill=STAGES["R1"], edge=STAGES["R1"])
        arrow(axes, (times, y + 0.23), (times, y + 0.13))
        box(axes, times, y, 0.28, 0.26, r"$\times$", fontsize=11)
    axes.plot((times + 0.14, combine), (middle, middle), color=INK, linewidth=0.9)
    for y, sign, part in ((high, "+", "Im"), (low, "-", "Re")):
        arrow(axes, (times + 0.14, y), (combine - 0.08, y))
        arrow(axes, (combine, middle), (combine, y + np.sign(middle - y) * 0.08))
        adder(axes, combine, y, sign)
        arrow(axes, (combine + 0.08, y), (finish - 0.27, y))
        box(axes, finish, y, 0.54, 0.3, "round,\nsaturate", fontsize=8, linespacing=1)
        arrow(axes, (finish + 0.27, y), (4.35, y))
        label(axes, 4.4, y, rf"$\mathrm{{{part}}}(xW)$", ha="left")
    axes.plot((adding, adding, combine), (high, low, middle), "o", color=INK, markersize=2.5)
    label(axes, 0.28, high, "$x_r$", ha="right")
    label(axes, 0.28, low, "$x_i$", ha="right")
    for x, clocks in ((times, 4), (combine, 1), (finish, 1)):
        label(axes, x, 0.2, counted(clocks, "clock"), color=MUTED, fontsize=8)
    return axes.figure


def draw_twiddle():
    """How a rotator gets all its factors from the cosine and sine of an eighth of a turn."""
    axes = canvas(2.62)
    size, example = 64, 6  # samples in a block, and an entry of the table
    stored, used = STAGES["B1"], STAGES["B2"]
    x, y, radius = 1.62, 1.19, 0.8

    def spot(steps, away=1):
        angle = -2 * np.pi * steps / size
        return x + away * radius * np.cos(angle), y + away * radius * np.sin(angle)

    label(axes, 0.03, 2.49, "(a) The factors of a block", ha="left", fontweight="bold")
    around = np.linspace(0, size, 200)
    axes.fill(*zip((x, y), *map(spot, np.linspace(0, size / 8, 30))), color=STAGES["R1"], linewidth=0)
    axes.plot(*spot(around), color=GRID, linewidth=0.8)
    for steps in range(0, size, size // 4):
        axes.plot(*zip((x, y), spot(steps, 1.1)), color=GRID, linewidth=0.8)
    scale = 1 << (Config(size).twiddle_width - 2)
    factors = np.array(sorted(set(twiddle_table(size, Config(size).twiddle_width)))) / scale
    axes.plot(x + radius * factors[:, 0], y + radius * factors[:, 1], "o", color=used, markersize=3, linewidth=0, zorder=3)
    axes.plot(*spot(np.arange(size // 8 + 1)), "o", color=stored, markersize=4.5, zorder=4)
    quarter = size // 4
    for steps, factor in (
        (example, "c-js"), (quarter - example, "s-jc"), (quarter + example, "-s-jc"),
        (2 * quarter - example, "-c-js"), (3 * quarter - example, "-s+jc"),
    ):
        assert np.isclose(factors, np.subtract(spot(steps), (x, y)) / radius, atol=1 / scale).all(1).any()
        axes.plot(*zip((x, y), spot(steps)), color=MUTED, linewidth=0.7, zorder=2)
        side = np.sign(spot(steps)[0] - x)
        place = np.add(spot(steps), (0.08 * side, 0.09 * np.sign(spot(steps)[1] - y)))
        label(axes, *place, f"$W^{{{steps}}}={factor}$", ha="left" if side > 0 else "right")
    label(axes, *spot(0, 1.17), "1")
    label(axes, *spot(quarter, 1.2), "$-j$")

    label(axes, 3.3, 2.49, "(b) How to find one", ha="left", fontweight="bold")
    middle, rows = 4.13, (1.95, 1.28, 0.61)
    for place, fill, text in zip(rows, ("white", STAGES["R1"], "white"), (
        "find the angle:\n0, $2n$, $n$ or $3n$ steps",
        "look up its cosine and sine,\nand swap them if needed",
        "change their signs\nif needed",
    )):
        box(axes, middle, place, 1.66, 0.42, text, fill=fill, edge=INK if fill == "white" else fill, linespacing=1.15)
        arrow(axes, (middle, place - 0.21), (middle, place - 0.47))
    arrow(axes, (middle, rows[0] + 0.38), (middle, rows[0] + 0.21))
    label(axes, middle + 0.08, rows[0] + 0.32, "$n$", ha="left")
    label(axes, middle + 0.08, rows[-1] - 0.4, "$W$", ha="left")
    return axes.figure


def draw_handshake():
    """What each link between the stages does, clock by clock, when the sender and then the receiver pause."""
    with tempfile.TemporaryDirectory() as folder:
        sources = generate(Config(64), Path(folder) / "fft")
        program = Path(folder) / "bench"
        subprocess.run(["iverilog", "-g2005", "-o", program, HERE / "handshake_bench.v", *sources], check=True)
        output = subprocess.run(["vvp", program], check=True, capture_output=True, text=True).stdout
    clocks = re.findall(r"^([01]+) ([01]+)$", output, re.M)
    states = {
        "11": ("a sample moves on", BLUE),
        "10": ("a sample waits", STAGES["B4"]),
        "01": ("no sample", "#dcdcdc"),
    }
    axes = plt.figure(figsize=(WIDTH, 3)).add_axes((0.13, 0.215, 0.86, 0.775))
    names = ["input", *(f"into {name}" for name in STAGES), "output"]
    for link in range(len(names)):
        for state, (_, color) in states.items():
            cells = [(clock, 1) for clock, (valid, ready) in enumerate(clocks) if valid[~link] + ready[~link] == state]
            axes.broken_barh(cells, (link + 0.09, 0.82), facecolor=color, edgecolor="white", linewidth=0.4)
    axes.set(xlim=(0, len(clocks)), ylim=(len(names), 0), xlabel="clock")
    axes.set_yticks([link + 0.5 for link in range(len(names))], names)
    axes.tick_params(axis="y", length=0)
    axes.spines[:].set_visible(False)
    add_legend(axes.figure, states.values())
    return axes.figure


def draw_accuracy():
    """The model's signal-to-noise ratio against NumPy, for random samples at 70% of full scale."""
    def ratio(config):
        limit = int(0.7 * (1 << (config.width - 1)))
        rng = np.random.default_rng(1)
        signal = noise = 0
        for _ in range(max(4, 4096 // config.points)):
            samples = rng.integers(-limit, limit, (config.points, 2))
            exact = np.fft.fft(samples @ (1, 1j)) / config.points
            results = np.array(natural_order(transform([tuple(map(int, pair)) for pair in samples], config)))
            signal += np.sum(np.abs(exact) ** 2)
            noise += np.sum(np.abs(results @ (1, 1j) - exact) ** 2)
        return 10 * np.log10(signal / noise)

    axes = plt.figure(figsize=(WIDTH, 2.7)).add_axes((0.1, 0.17, 0.72, 0.8))
    sizes = [16 << step for step in range(7)]
    for width in (24, 20, 16, 12, 8):
        color, thickness = (BLUE, 1.6) if width == 16 else ("#8f8f8f", 1.2)
        ratios = [ratio(Config(points, width, width)) for points in sizes]
        axes.plot(sizes, ratios, "o-", color=color, linewidth=thickness, markersize=4.5, markeredgecolor="white", zorder=3)
        text = f"{width} bits" + " (default)" * (width == 16)
        axes.annotate(text, (sizes[-1], ratios[-1]), (8, 0), textcoords="offset points", va="center")
    axes.set_xscale("log", base=2)
    axes.set_xticks(sizes, sizes)
    axes.set(xlim=(14, 1100), ylim=(0, 130), xlabel="points in the transform", ylabel="signal-to-noise ratio (dB)")
    axes.minorticks_off()
    axes.grid(axis="y", color=GRID, linewidth=0.5)
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.tick_params(axis="y", length=0)
    return axes.figure


def read_layout(name):
    """Return a layout's results, and the part and the kind of cell at each place on it."""
    picture = np.rint(255 * plt.imread(DATA / f"{name}.png")).astype(int)
    return json.loads((DATA / f"{name}.json").read_text()), picture // 16, picture % 16


def macros(results):
    """Return the place and size in um of each SRAM macro in a layout, as (x, y, width, height)."""
    return [tuple(map(float, macro.split())) for macro in results.get("macros_um", [])]


def densest(cells, height=30, width=200):
    """Return the row and column at the middle of the window that holds the most cells."""
    sums = np.pad(cells, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    inside = sums[height:, width:] - sums[:-height, width:] - sums[height:, :-width] + sums[:-height, :-width]
    row, column = np.unravel_index(inside.argmax(), inside.shape)
    return row + height / 2, column + width / 2


def draw_layout():
    """Where the cells of the 64-point FFT lie, by stage and by function."""
    results, part, kind = read_layout("fft64")
    site, row = results["site_um"]
    size = part.shape[1] * site, part.shape[0] * row
    stages = np.array([to_rgb(color) for color in (EMPTY, *STAGES.values())])
    functions = np.array([to_rgb(FUNCTIONS[kind][1] if kind in FUNCTIONS else EMPTY) for kind in KINDS])
    figure = plt.figure(figsize=(WIDTH, 4.32))
    panels = [figure.add_axes((left, 0.115, 0.485, 0.84)) for left in (0.005, 0.51)]
    for axes, title, picture in zip(panels, ("(a) By stage", "(b) By function"), (stages[part], functions[kind])):
        axes.imshow(picture, extent=(0, size[0], 0, size[1]), interpolation="none")
        axes.set_title(title, loc="left", fontsize=9, fontweight="bold", pad=4)
        axes.axis("off")
        axes.autoscale(False)
    for index, name in enumerate(STAGES, 1):
        y, x = densest(part == index)
        panels[0].text(x * site, size[1] - y * row, name, ha="center", va="center", fontweight="bold",
                       bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "edgecolor": "none"})
    panels[0].plot((0, 200), (-40, -40), color=INK, linewidth=1.5, clip_on=False, solid_capstyle="butt")
    panels[0].text(220, -40, "200 µm", va="center")
    add_legend(figure, FUNCTIONS.values())
    return figure


def draw_area():
    """How the area of each finished layout's cells and macros is divided between their functions, and how large it is."""
    designs = tables.fft_layouts()
    above, bars, below = 0.27, 0.36 * len(designs), 0.52
    height = above + bars + below
    figure = plt.figure(figsize=(WIDTH, height))
    shares, sizes = (
        figure.add_axes((left, below / height, width, bars / height), ylim=(len(designs) - 0.5, -0.5))
        for left, width in ((0.19, 0.51), (0.76, 0.16))
    )
    for place, design in enumerate(designs.values()):
        results, _, kind = read_layout(design["design"])
        site = results["site_um"][0] * results["site_um"][1] / 1e6
        areas = [(sum(width * high for _, _, width, high in macros(results)) / 1e6, SRAM[1])]
        areas += [(np.count_nonzero(kind == KINDS.index(name)) * site, color) for name, (_, color) in FUNCTIONS.items()]
        size, left = sum(area for area, _ in areas), 0
        for area, color in areas:
            if area:
                shares.barh(place, 100 * area / size, left=left, height=0.62, color=color, edgecolor="white", linewidth=1)
                left += 100 * area / size
        sizes.barh(place, size, height=0.62, color="#a8a8a8")
        sizes.annotate(f"{size:.2f}", (size, place), (3, 0), textcoords="offset points", va="center")
    names = [f"{points} points{variant}".replace(" order, ", ", ").replace(", ", ",\n", 1) for points, variant in designs]
    shares.set_yticks(range(len(designs)), names, linespacing=1)
    shares.set(xlim=(0, 100))
    shares.set_xticks(range(0, 101, 25), [f"{share}%" for share in range(0, 101, 25)])
    shares.grid(axis="x", color=GRID, linewidth=0.5)
    shares.set_axisbelow(True)
    shares.set_title("share of the area", fontsize=9, pad=5)
    sizes.margins(x=0)
    sizes.set(xticks=[], yticks=[])
    sizes.set_title("area (mm²)", fontsize=9, pad=5)
    sizes.axvline(0, color=MUTED, linewidth=0.8)
    for axes in (shares, sizes):
        axes.spines[:].set_visible(False)
        axes.tick_params(length=0)
    add_legend(figure, (SRAM, *FUNCTIONS.values()), space=0.8)
    return figure


def draw_word_length():
    """What an FFT of 64 points takes with each word length, and how accurate it is."""
    figure = plt.figure(figsize=(WIDTH, 2.75))
    left, right = (figure.add_axes((x, 0.3, 0.4, 0.6)) for x in (0.08, 0.59))
    places, sizes, powers = range(len(tables.WORD_LENGTHS)), [], []
    for place, name in zip(places, tables.WORD_LENGTHS.values()):
        results, _, kind = read_layout(name)
        site, bottom = results["site_um"][0] * results["site_um"][1] / 1e6, 0
        for function, (_, color) in FUNCTIONS.items():
            area = np.count_nonzero(kind == KINDS.index(function)) * site
            left.bar(place, area, bottom=bottom, width=0.62, color=color, edgecolor="white", linewidth=0.8)
            bottom += area
        right.bar(place, results["power"]["busy_mw"], width=0.62, color=BLUE)
        sizes.append(f"{bottom:.2f}")
        powers.append(f"{results['power']['busy_mw']:.0f}")
    for axes, values, title in ((left, sizes, "(a) Area of the cells (mm²)"), (right, powers, "(b) Power, busy (mW)")):
        for place, value in zip(places, values):
            axes.annotate(value, (place, float(value)), (0, 3), textcoords="offset points", ha="center")
        axes.set_title(title, loc="left", fontsize=9, fontweight="bold", pad=8)
        axes.set_xticks(places, [f"{bits} bits\n{signal_to_noise_db(Config(64, bits, bits)):.0f} dB" for bits in tables.WORD_LENGTHS])
        axes.set(yticks=[])
        axes.margins(x=0.03, y=0.08)
        axes.spines[["top", "right", "left"]].set_visible(False)
        axes.tick_params(length=0)
    add_legend(figure, FUNCTIONS.values())
    return figure


def draw_sram():
    """The same FFT twice, with its longest delay line in latches and in SRAM."""
    designs = [read_layout(name) for name in ("fft1024", "fft1024-sram")]
    functions = np.array([to_rgb(FUNCTIONS[kind][1] if kind in FUNCTIONS else EMPTY) for kind in KINDS])
    gap, above, below = 0.16, 0.26, 0.62  # inches
    inch = sum(results["block_um"][0] for results, _, _ in designs) / (WIDTH - 0.02 - gap)  # um in an inch
    height = max(results["block_um"][1] for results, _, _ in designs) / inch + above + below
    figure, left = plt.figure(figsize=(WIDTH, height)), 0.01
    for title, (results, part, kind) in zip(("(a) In latches", "(b) In SRAM"), designs):
        width, high = results["block_um"]
        axes = figure.add_axes((left / WIDTH, 1 - (above + high / inch) / height, width / inch / WIDTH, high / inch / height),
                               xlim=(0, width), ylim=(0, high), autoscale_on=False)
        axes.set_title(title, loc="left", fontsize=9, fontweight="bold", pad=4)
        axes.set(xticks=[], yticks=[])
        site, row = results["site_um"]
        wide, tall = kind.shape[1] * site, kind.shape[0] * row
        x, y = (width - wide) / 2, (high - tall) / 2
        axes.imshow(functions[kind], extent=(x, x + wide, y, y + tall), interpolation="none", aspect="auto")
        for x, y, wide, tall in macros(results):
            axes.add_patch(Rectangle((x, y), wide, tall, facecolor=SRAM[1], edgecolor=FUNCTIONS["delay line"][1], linewidth=0.6))
            axes.text(x + wide / 2, y + tall / 2, "SRAM", ha="center", va="center_baseline", fontsize=8)
        if not macros(results):
            axes.plot((0, 500), (-0.13 * inch,) * 2, color=INK, linewidth=1.5, clip_on=False, solid_capstyle="butt")
            axes.text(500 + 0.08 * inch, -0.13 * inch, "500 µm", va="center_baseline")
        left += width / inch + gap
    add_legend(figure, FUNCTIONS.values())
    return figure


def draw_checks():
    """What a design has to pass on its way from the generator to a finished layout."""
    axes = canvas(3.85)
    made, tool, check = "white", "#e6e6e6", "#cce3fd"
    first, second, third, fourth = columns = (0.62, 1.87, 3.13, 4.38)
    half_width, half_height = 0.56, 0.26
    above, top, middle, bottom = 3.54, 2.72, 1.62, 0.42

    def step(x, y, fill, name, *details, width=2 * half_width):
        box(axes, x, y, width, 2 * half_height, fill=fill)
        spread = 0.13 * len(details) / 2
        label(axes, x, y + spread + 0.01, name, fontweight="bold")
        for number, line in enumerate(details):
            label(axes, x, y + spread - 0.15 - 0.13 * number, line, fontsize=8)

    step(first, top, tool, "Generator", "points, width, order")
    step(second, top, made, "Verilog", "and layout settings")
    step(third, top, tool, "LibreLane", "synthesis to routing")
    step(fourth, top, made, "Layout", "and its netlist")
    step(first, middle, check, "Proofs", "each stage,", "whatever the stalls")
    step(second, middle, check, "Simulation", "random data,", "gaps and stalls")
    step(third, middle, check, "Sign-off", "timing, DRC, LVS,", "antennas, current")
    step(fourth, middle, check, "Simulation", "of the finished", "netlist, with delays")
    step(first, bottom, check, "NumPy", "judges the accuracy")
    wide = fourth - second + 2 * half_width
    step(third, bottom, made, "Reference model", "the same integers as the hardware", width=wide)
    step(third, above, check, "Proof", "the netlist does the same as the Verilog, for all samples", width=wide)
    for left, right in zip(columns, columns[1:]):
        arrow(axes, (left + half_width, top), (right - half_width, top))
    for x, beside in ((second, first), (fourth, third)):
        arrow(axes, (x, top + half_height), (x, above - half_height))
        arrow(axes, (x, top - half_height), (x, middle + half_height))
        arrow(axes, (x - 0.3, top - half_height), (x - 0.3, 2.17), (beside, 2.17), (beside, middle + half_height))
        arrow(axes, (x, bottom + half_height), (x, middle - half_height))
        label(axes, x - 0.07, (bottom + middle) / 2, "every bit equal", ha="right", fontsize=8)
    arrow(axes, (second - half_width, bottom), (first + half_width, bottom))
    return axes.figure


def draw_arrivals():
    """When the inputs of the flip-flops change in a simulation with real delays."""
    results = json.loads((DATA / "arrivals.json").read_text())
    step, period = results["step_ns"], results["step_ns"] * len(results["slowest"]["changes"])
    figure, panels = plt.subplots(2, 1, figsize=(WIDTH, 2.7), sharex=True)
    figure.subplots_adjust(left=0.1, right=0.98, top=0.92, bottom=0.17, hspace=0.42)
    shares = {name: np.array(results[name]["changes"]) for name in ("slowest", "fastest")}
    shares = {name: 100 * counts / counts.sum() for name, counts in shares.items()}
    for axes, letter, (name, share) in zip(panels, "ab", shares.items()):
        first, last = results[name]["first_ns"], results[name]["last_ns"]
        axes.stairs(share, np.arange(len(share) + 1) * step, fill=True, color=BLUE, linewidth=0)
        axes.set(xlim=(-0.4, period + 0.4), ylim=(0, 17), yticks=(0, 5, 10), yticklabels=("0%", "5%", "10%"))
        axes.set_xticks(range(0, round(period) + 1, 5))
        axes.set_title(f"({letter}) In the {name} corner", loc="left", fontsize=9, fontweight="bold", pad=4)
        axes.spines[["top", "right", "left"]].set_visible(False)
        axes.tick_params(length=0)
        axes.grid(axis="y", color=GRID, linewidth=0.6)
        axes.set_axisbelow(True)
        for edge in (0, period):
            axes.axvline(edge, color=INK, linewidth=1.2)
        ends = {"arrowstyle": "<->", "color": INK, "linewidth": 0.8, "shrinkA": 0, "shrinkB": 0}
        axes.annotate("", (last, 6), (period, 6), arrowprops=ends)
        axes.plot((last, last), (0, 7), color=INK, linewidth=0.8)
        axes.text((last + period) / 2, 6.6, f"{period - last:.1f} ns to spare", ha="center", va="bottom")
        axes.plot((first, first, first + 0.6), (0, 15, 15), color=INK, linewidth=0.8)
        axes.text(first + 0.8, 15, f"first change after {first:.2f} ns", va="center_baseline")
    panels[-1].set_xlabel("time since the last clock edge at the same flip-flop (ns)")
    return figure


def draw_progress():
    """How the layout of the 64-point FFT changed from one pull request to the next."""
    history = json.loads((DATA / "history.json").read_text())
    bars, above = 0.35 * len(history), 0.3
    figure = plt.figure(figsize=(WIDTH, bars + above))
    panels = (
        ("block (mm²)", lambda layout: layout["block_um2"] / 1e6, "{:.2f}", (0, 2.9), 0.325),
        ("setup slack (ns)", lambda layout: layout["setup_ns"], "{:+.2f}", (-1.5, 3.8), 0.56),
        ("hold slack (ns)", lambda layout: layout["hold_ns"], "{:+.2f}", (0, 0.42), 0.8),
    )
    for title, value, form, limits, left in panels:
        axes = figure.add_axes((left, 0, 0.18, bars / (bars + above)), xlim=limits, ylim=(len(history) - 0.5, -0.5))
        axes.set_title(title, fontsize=9, pad=5)
        for place, layout in enumerate(history):
            number = value(layout)
            axes.barh(place, number, height=0.55, color=BLUE if layout["clean"] else "#a8a8a8")
            axes.annotate(form.format(number).replace("-", "\N{MINUS SIGN}"), (number, place), (3 if number > 0 else -3, 0),
                          textcoords="offset points", va="center", ha="left" if number > 0 else "right")
        axes.axvline(0, color=MUTED, linewidth=0.8)
        axes.spines[:].set_visible(False)
        axes.set_xticks([])
        axes.set_yticks([])
        if left == panels[0][-1]:
            names = [f"#{layout['pull_request']}, {layout['change']}" for layout in history]
            axes.set_yticks(range(len(history)), names)
            axes.tick_params(length=0)
    return figure


def chip_signals():
    """Return {pin: (direction, signal, bit)} for the pins that the example chip uses, from the table in its README."""
    signals = {}
    table = (HERE.parent.parent / "examples" / "chip" / "README.md").read_text()
    row = r"^\| `(\w+)(?:\[(\d+)(?::(\d+))?\])?` \| `?(\w+).*?\| (input|output) \|"
    for pin, high, low, signal, direction in re.findall(row, table, re.M):
        if signal != "unused":
            for bit in range(int(low), int(high) + 1) if low else [high]:
                name = f"{pin}[{bit}]" if high else pin
                signals[name] = direction, signal, bit - int(low) if low else None
    return signals


def show_stages(axes, part, kind, left, top, site, row):
    """Show the cells of an FFT or a chip by stage. Its upper left corner goes to (left, top), all in um."""
    colors = np.array([to_rgb(color) for color in ("#7d7d7d", *STAGES.values())])[part]
    colors[np.isin(kind, (KINDS.index("none"), KINDS.index("clock")))] = to_rgb(EMPTY)
    height, width = part.shape
    axes.imshow(colors, extent=(left, left + width * site, top - height * row, top), interpolation="none", aspect="auto", zorder=2)
    for index, name in enumerate(STAGES, 1):
        if (part == index).any():
            y, x = densest(part == index)
            axes.text(left + x * site, top - y * row, name, ha="center", va="center", fontweight="bold", zorder=3,
                      bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "edgecolor": "none"})


def draw_chip():
    """The example chip: what its pads are for, and where the stages of its FFT lie."""
    results, part, kind = read_layout("chip")
    width, height = results["block_um"]
    inch = width / 3.2  # um in an inch of the figure
    beside, above, below = 0.9 * inch, 0.33 * inch, 0.6 * inch
    figure = plt.figure(figsize=(WIDTH, (height + above + below) / inch))
    axes = figure.add_axes((0, 0, 1, 1), xlim=(-beside, width + beside), ylim=(-below, height + above), autoscale_on=False)
    axes.axis("off")
    axes.add_patch(Rectangle((0, 0), width, height, facecolor="white", edgecolor=INK, linewidth=0.8))

    uses = {"signal": "#a3a3a3", "power": "#4a4a4a", "not used": "white"}
    signals, sides = chip_signals(), {"left": [], "right": [], "bottom": [], "top": []}
    for pad in results["pads_um"]:
        name, *place = pad.split()
        x, y, wide, high = map(float, place)
        use = "signal" if name in signals else "power" if name in ("dvdd", "dvss") else "not used"
        axes.add_patch(Rectangle((x, y), wide, high, facecolor=uses[use], edgecolor=MUTED, linewidth=0.6))
        if wide > high:
            sides["left" if x < width / 2 else "right"].append((y, y + high, *signals.get(name, ("", "", None))))
        else:
            sides["bottom" if y < height / 2 else "top"].append((x, x + wide, *signals.get(name, ("", "", None))))

    # The point at a place along a side, and at a distance from the chip.
    points = {
        "left": lambda along, away: (-away * inch, along),
        "right": lambda along, away: (width + away * inch, along),
        "bottom": lambda along, away: (along, -away * inch),
        "top": lambda along, away: (along, height + away * inch),
    }
    for side, pads in sides.items():
        point = points[side]
        # Neighbors share a label if they are bits of one signal, or single signals that go the same way.
        for (direction, bus), group in groupby(sorted(pads), lambda pad: (pad[2], pad[4] is not None and pad[3])):
            starts, ends, _, names, bits = zip(*group)
            if not direction:
                continue
            middle = (starts[0] + ends[-1]) / 2
            axes.plot(*zip(point(starts[0], 0.05), point(ends[-1], 0.05)), color=INK, linewidth=0.8)
            tail, head = (0.17, 0.05) if direction == "input" else (0.05, 0.17)
            arrow(axes, point(middle, tail), point(middle, head), width=0.8, head=5)
            text = f"{bus} {min(bits)}" + f"\N{EN DASH}{max(bits)}" * (len(bits) > 1) if bus else ", ".join(names)
            align = {"left": "right", "right": "left"}.get(side, "center")
            label(axes, *point(middle, 0.25 if align == "center" else 0.22), text, ha=align)

    left, _, _, top = results["core_um"]
    show_stages(axes, part, kind, left, top, *results["site_um"])

    axes.plot((0, 500), (-0.48 * inch, -0.48 * inch), color=INK, linewidth=1.5, solid_capstyle="butt")
    label(axes, 500 + 0.08 * inch, -0.48 * inch, "500 µm", ha="left")
    for x, use in ((2.05, "power"), (2.6, "not used")):
        axes.add_patch(Rectangle(
            (x * inch, -0.535 * inch), 0.11 * inch, 0.11 * inch, facecolor=uses[use], edgecolor=MUTED, linewidth=0.6))
        label(axes, (x + 0.17) * inch, -0.48 * inch, use, ha="left")
    return figure


def draw_chip_cores():
    """The core of the example chip, with the FFT as logic and as a finished block."""
    chips = [read_layout(name) for name in ("chip", "chip-block")]
    left, bottom, right, top = chips[0][0]["core_um"]
    inch = (right - left) / 2.1  # um in an inch of the figure
    above, below = 0.24, 0.3
    height = (top - bottom) / inch + above + below
    figure = plt.figure(figsize=(WIDTH, height))
    panels = [
        figure.add_axes((x / WIDTH, below / height, 2.1 / WIDTH, 1 - (above + below) / height), xlim=(left, right), ylim=(bottom, top))
        for x in (0.2, 2.7)
    ]
    for axes, title, (results, part, kind) in zip(panels, ("(a) As logic", "(b) As a finished block"), chips):
        axes.set_title(title, loc="left", fontsize=9, fontweight="bold", pad=4)
        axes.axis("off")
        axes.autoscale(False)
        show_stages(axes, part, kind, left, top, *results["site_um"])

    # create.py puts the block into the middle of the core's lower edge.
    create = runpy.run_path(str(HERE.parent.parent / "examples" / "chip" / "create.py"))
    results, part, kind = read_layout("fft64")
    wide, high = results["block_um"]
    site, row = results["site_um"]
    first, lower, last = create["CORE"]
    x, y = (create["TRACKS"] * round(place / create["TRACKS"]) for place in ((first + last - wide) / 2, lower + 40))
    edge = (wide - part.shape[1] * site) / 2, (high - part.shape[0] * row) / 2
    show_stages(panels[1], part, kind, x + edge[0], y + high - edge[1], site, row)
    panels[1].add_patch(Rectangle((x, y), wide, high, fill=False, edgecolor=INK, linewidth=0.8, zorder=2))

    panels[0].plot((left, left + 500), (bottom - 0.16 * inch,) * 2, color=INK, linewidth=1.5, clip_on=False, solid_capstyle="butt")
    label(panels[0], left + 500 + 0.08 * inch, bottom - 0.16 * inch, "500 µm", ha="left")
    panels[1].add_patch(Rectangle((left, bottom - 0.215 * inch), 0.11 * inch, 0.11 * inch, facecolor="#7d7d7d", clip_on=False))
    label(panels[1], left + 0.17 * inch, bottom - 0.16 * inch, "cells of no stage", ha="left")
    return figure


FIGURES = {
    "pipeline": draw_pipeline,
    "signal-flow": draw_signal_flow,
    "butterfly": draw_butterfly,
    "delay": draw_delay,
    "rotator": draw_rotator,
    "twiddle": draw_twiddle,
    "handshake": draw_handshake,
    "accuracy": draw_accuracy,
    "checks": draw_checks,
    "arrivals": draw_arrivals,
    "layout": draw_layout,
    "area": draw_area,
    "progress": draw_progress,
    "word-length": draw_word_length,
    "sram": draw_sram,
    "chip": draw_chip,
    "chip-cores": draw_chip_cores,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", metavar="NAME", help=f"figures to draw: {', '.join(FIGURES)}")
    names = parser.parse_args().names
    unknown = [name for name in names if name not in FIGURES]
    if unknown:
        parser.error(f"no figure named {', '.join(unknown)}")
    for name in names or FIGURES:
        figure = FIGURES[name]()
        figure.savefig(HERE / f"{name}.svg", metadata={"Date": None})
        plt.close(figure)
        print(f"Drew {name}.svg")
    if not names:
        tables.fill()


if __name__ == "__main__":
    main()
