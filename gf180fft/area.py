"""Estimate how large a layout gets."""

import math

from gf180fft.latches import SHORTEST, lanes_and_stages
from gf180fft.sram import macro_area, place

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


def logic_area(config):
    """Estimate the area of the logic in um2: all cells but those of the delay lines."""
    rotators = (config.stages - 1) // 2
    return 1260 * config.stages * config.width + rotators * (
        353 * config.width * config.twiddle_width + 1100 * (config.width + config.twiddle_width)
    )


def cell_area(config, lines, fast=False):
    """Estimate the area of the synthesized cells in um2. `lines` are the design's delay lines.

    `fast` tells whether synthesis goes for fast logic instead of small logic. The
    factors are fitted to layouts of 16 to 1024 points, and of 64 points with 8 to
    24 bits. The result is within 5% of each of them.
    """
    return sum(delay_area(line) for line in lines) + logic_area(config) * (1.21 if fast else 1)


def utilization(config, lines, fast=False):
    """Return the share of the core that the synthesized cells may take up.

    The wires around SRAM macros need more free space, and so do long shift
    registers. The data there would arrive too soon, so timing repair puts two or
    three small buffers behind nearly every flip-flop. They take about 36 um2 for
    each bit. If the cells then fill much more than 60% of the core, placement can
    fail. This counts on 56%, because repair adds buffers in other places too.
    """
    shift_registers = [line for line in lines if line.storage == "flip-flops" and line.samples >= SHORTEST]
    if not shift_registers and all(line.storage != "sram" for line in lines):
        return 0.58
    cells = cell_area(config, lines, fast)
    buffers = sum(36 * line.samples * line.bits for line in shift_registers)
    return min(0.5, round(0.56 * cells / (cells + buffers), 3))


def floorplan(config, lines, macros, fast=False):
    """Estimate the width and height of the whole layout in um. Return them after {macro: (x, y)}, the places of SRAM macros."""
    area = cell_area(config, lines, fast) / utilization(config, lines, fast) + macro_area(macros)
    places, width = {}, math.sqrt(area / ASPECT_RATIO)
    height = width * ASPECT_RATIO
    if macros:
        places, width, height = place(macros, area, ASPECT_RATIO)
    return places, width + MARGINS[0], height + MARGINS[1]
