"""Estimate the power of a finished layout."""

from gf180fft.area import logic_area
from gf180fft.latches import lanes_and_stages


def estimate(config, lines, clock_mhz, fast=False):
    """Estimate the power in mW, first with a random sample on every clock and then without samples.

    `lines` are the design's delay lines, and `fast` tells whether synthesis goes for
    fast logic. The estimate is for 5 V and 25 °C, like `scripts/power.py`, which
    measures the finished netlist. The factors are the energy in pJ for each clock,
    fitted to its results for 34 layouts of 8 to 24 bits at 40 to 60 MHz. The estimate
    is within 6% of each of them with samples, and within 14% without.
    """
    latches = [(line.bits, sum(lanes_and_stages(line.samples))) for line in lines if line.storage == "latches"]
    flip_flops = [line for line in lines if line.storage == "flip-flops"]
    sram_bits = sum(line.bits for line in lines if line.storage == "sram")
    # On each clock, a delay line of latches writes its word to all lanes and opens one latch of each stage.
    # One of flip-flops shifts all of its words, and one in SRAM reads or writes the macros.
    busy = (
        353
        + (0.0119 if fast else 0.0097) * logic_area(config)
        + 1.02 * sum(bits * parts for bits, parts in latches)
        + 1.35 * sum(line.samples * line.bits for line in flip_flops)
        + 248 * sram_bits
    )
    # Without samples only the clock moves, as far as the clock gates.
    rotators = (config.stages - 1) // 2
    idle = (
        25.8 * config.stages
        + 0.184 * rotators * config.width * config.twiddle_width
        + 2.04 * sum(parts for _, parts in latches)
        + 0.96 * sum(line.samples for line in flip_flops)
        + 10.7 * sram_bits
    )
    return busy * clock_mhz / 1000, idle * clock_mhz / 1000
