"""Estimate how large a layout gets."""

import math

from gf180fft.latches import SHORTEST, lanes_and_stages
from gf180fft.sram import macro_area

ASPECT_RATIO = 1.5  # of the core, height divided by width
MARGINS = 13.44, 31.36  # um that LibreLane adds to the core's width and height


def delay_area(line):
    """Estimate the area of a delay line's cells in um2. SRAM macros are counted separately."""
    if line.storage == "sram":
        return 0
    if line.storage == "flip-flops":
        return 67.5 * line.samples * line.bits
    lanes, stages = lanes_and_stages(line.samples)
    return line.bits * (44 * lanes * stages + 36 * lanes + 135) + 170 * lanes


def utilization(lines):
    """Return the share of the core that the cells may take up before placement.

    Long shift registers need more free space, for a buffer behind nearly every
    flip-flop, and so do the wires around SRAM macros.
    """
    needs_space = any(line.storage != "latches" and line.samples >= SHORTEST for line in lines)
    return 0.5 if needs_space else 0.58


def cell_area(config, lines):
    """Estimate the area of the synthesized cells in um2. `lines` are the design's delay lines.

    The factors are fitted to layouts for 40 MHz of 16 to 1024 points, and of 64
    points with 8 to 24 bits. The result is within 5% of each of them.
    """
    rotators = (config.stages - 1) // 2
    return (
        sum(delay_area(line) for line in lines)
        + 1260 * config.stages * config.width
        + rotators * (353 * config.width * config.twiddle_width + 1100 * (config.width + config.twiddle_width))
    )


def block_size(config, lines, macros):
    """Estimate the width and height of the whole layout in um."""
    core = cell_area(config, lines) / utilization(lines) + macro_area(macros)
    width = math.sqrt(core / ASPECT_RATIO)
    return width + MARGINS[0], width * ASPECT_RATIO + MARGINS[1]
