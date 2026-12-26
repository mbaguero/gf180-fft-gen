"""The reference model for many frames at once.

model/fft.py works on one frame of plain Python integers, which takes about a
millisecond for 64 points. This one takes arrays with a frame in each row. It
does the same arithmetic, and tests/test_soak.py holds it to the reference.
"""

import numpy as np

from model.fft import bit_reverse, twiddle_table


def round_shift(values, shift):
    """Divide by 2**shift and round half to even."""
    floor = values >> shift
    rest = values - (floor << shift)
    half = 1 << (shift - 1)
    return floor + ((rest > half) | ((rest == half) & (floor & 1 == 1)))


def saturate(values, width):
    top = (1 << (width - 1)) - 1
    return np.clip(values, -top - 1, top)


def butterflies(re, im, size, width, rotate):
    """Apply one column of butterflies to blocks of `size` samples."""
    shape = (len(re), -1, 2, size // 2)
    (a_re, b_re), (a_im, b_im) = (np.moveaxis(part.reshape(shape), 2, 0) for part in (re, im))
    if rotate:
        turn = np.arange(a_re.shape[1])[:, None] % 2 == 1
        b_re, b_im = np.where(turn, b_im, b_re), np.where(turn, -b_re, b_im)
    pairs = ((a_re + b_re, a_re - b_re), (a_im + b_im, a_im - b_im))
    return tuple(saturate(round_shift(np.stack(pair, axis=2), 1), width).reshape(re.shape) for pair in pairs)


def rotate_all(re, im, size, width, twiddle_width):
    table = np.array(twiddle_table(size, twiddle_width))
    w_re, w_im = np.tile(table, (re.shape[1] // size, 1)).T
    products = (re * w_re - im * w_im, re * w_im + im * w_re)
    return tuple(saturate(round_shift(product, twiddle_width - 2), width) for product in products)


def transform_all(re, im, config):
    """Transform every row of two arrays of 64-bit integers. The results are in stream order."""
    if config.inverse:
        re, im = im, re
    size = config.points
    while size >= 4:
        re, im = butterflies(re, im, size, config.width, rotate=False)
        re, im = butterflies(re, im, size // 2, config.width, rotate=True)
        if size > 4:
            re, im = rotate_all(re, im, size, config.width, config.twiddle_width)
        size //= 4
    if size == 2:
        re, im = butterflies(re, im, 2, config.width, rotate=False)
    if config.inverse:
        re, im = im, re
    if config.natural_order:
        order = [bit_reverse(k, config.stages) for k in range(config.points)]
        re, im = re[:, order], im[:, order]
    return re, im
