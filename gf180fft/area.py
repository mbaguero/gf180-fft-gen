"""Estimate how large a layout gets."""

import math

from gf180fft.sram import macro_area

UTILIZATION = 0.5  # share of the core that the cells take up before placement
ASPECT_RATIO = 1.5  # of the core, height divided by width
MARGINS = 13.44, 31.36  # um that LibreLane adds to the core's width and height


def cell_area(config, lines):
    """Estimate the area of the synthesized cells in um2. `lines` are the design's delay lines.

    The factors are fitted to layouts for 40 MHz of 16 to 512 points, and of 64
    points with 8 to 24 bits. The result is within 3% of each of them.
    """
    stored = sum(line.samples * line.bits for line in lines if not line.in_sram)
    rotators = (config.stages - 1) // 2
    return (
        67.5 * stored
        + 1260 * config.stages * config.width
        + rotators * (353 * config.width * config.twiddle_width + 1100 * (config.width + config.twiddle_width))
    )


def block_size(config, lines, macros):
    """Estimate the width and height of the whole layout in um."""
    core = cell_area(config, lines) / UTILIZATION + macro_area(macros)
    width = math.sqrt(core / ASPECT_RATIO)
    return width + MARGINS[0], width * ASPECT_RATIO + MARGINS[1]
