"""Bit-exact integer reference model of the streaming FFT.

The model follows the radix-2^2 decimation-in-frequency algorithm of He and
Torkelson ("A new approach to pipeline FFT processor", IPPS 1996). It works on
whole frames with plain integers, so it shares no structure with the Verilog
beyond the arithmetic that both must agree on:

* Every butterfly halves its result, so the output is the DFT divided by N.
* Halving and twiddle products round half to even, then saturate.
* Twiddle factors have two integer bits, so that 1.0 is exact.
* The output is in bit-reversed order, unless the configuration asks for natural
  order.
"""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    points: int = 64
    width: int = 16
    twiddle_width: int = 16
    inverse: bool = False
    natural_order: bool = False

    def __post_init__(self):
        if self.points not in (16, 32, 64, 128, 256, 512, 1024):
            raise ValueError("points must be a power of two from 16 to 1024")
        if not 8 <= self.width <= 24:
            raise ValueError("width must be from 8 to 24")
        if not 8 <= self.twiddle_width <= 24:
            raise ValueError("twiddle width must be from 8 to 24")

    @property
    def stages(self):
        return self.points.bit_length() - 1


def saturate(value, width):
    top = (1 << (width - 1)) - 1
    return max(-top - 1, min(top, value))


def round_shift(value, shift):
    """Divide by 2**shift and round half to even."""
    floor = value >> shift
    rest = value - (floor << shift)
    half = 1 << (shift - 1)
    return floor + (rest > half or (rest == half and floor & 1))


def twiddle(exponent, size, width):
    """Return exp(-2j*pi*exponent/size) as a pair of scaled integers."""
    scale = 1 << (width - 2)
    angle = -2 * math.pi * exponent / size
    return round(scale * math.cos(angle)), round(scale * math.sin(angle))


def twiddle_table(size, width):
    """Factors applied to one block of `size` samples, in stream order."""
    quarter = size // 4
    return [twiddle(step * n, size, width) for step in (0, 2, 1, 3) for n in range(quarter)]


def bit_reverse(index, bits):
    return int(format(index, f"0{bits}b")[::-1], 2)


def _butterflies(data, size, width, rotate):
    """Apply one column of butterflies to blocks of `size` samples.

    With `rotate`, every second block multiplies its lower half by -j first.
    """
    out = list(data)
    half = size // 2
    for start in range(0, len(data), size):
        turn = rotate and (start // size) % 2 == 1
        for n in range(start, start + half):
            a_re, a_im = data[n]
            b_re, b_im = data[n + half]
            if turn:
                b_re, b_im = b_im, -b_re
            out[n] = tuple(saturate(round_shift(v, 1), width) for v in (a_re + b_re, a_im + b_im))
            out[n + half] = tuple(saturate(round_shift(v, 1), width) for v in (a_re - b_re, a_im - b_im))
    return out


def _rotate(data, size, width, twiddle_width):
    table = twiddle_table(size, twiddle_width)
    shift = twiddle_width - 2
    out = []
    for n, (re, im) in enumerate(data):
        w_re, w_im = table[n % size]
        product = (re * w_re - im * w_im, re * w_im + im * w_re)
        out.append(tuple(saturate(round_shift(v, shift), width) for v in product))
    return out


def transform(samples, config):
    """Transform one frame of (re, im) integers. The result is in stream order."""
    if len(samples) != config.points:
        raise ValueError(f"expected {config.points} samples, got {len(samples)}")
    limit = 1 << (config.width - 1)
    if any(not -limit <= v < limit for sample in samples for v in sample):
        raise ValueError(f"samples must fit in {config.width} bits")

    data = [(im, re) for re, im in samples] if config.inverse else list(samples)
    size = config.points
    while size >= 4:
        data = _butterflies(data, size, config.width, rotate=False)
        data = _butterflies(data, size // 2, config.width, rotate=True)
        if size > 4:
            data = _rotate(data, size, config.width, config.twiddle_width)
        size //= 4
    if size == 2:
        data = _butterflies(data, 2, config.width, rotate=False)
    if config.inverse:
        data = [(im, re) for re, im in data]
    return natural_order(data) if config.natural_order else data


def natural_order(data):
    bits = len(data).bit_length() - 1
    return [data[bit_reverse(k, bits)] for k in range(len(data))]
