"""Measure how accurate an FFT is, with the reference model and an exact transform."""

import cmath
import math
import random
from dataclasses import replace

from gf180fft.library import transform


def exact_transform(samples):
    """Return the transform of a list of complex numbers, without scaling."""
    if len(samples) == 1:
        return samples
    even, odd = exact_transform(samples[::2]), exact_transform(samples[1::2])
    turned = [cmath.exp(-1j * math.pi * k / len(odd)) * value for k, value in enumerate(odd)]
    return [a + b for a, b in zip(even, turned)] + [a - b for a, b in zip(even, turned)]


def signal_to_noise_db(config, samples=4096):
    """Return the signal-to-noise ratio of the results, for random frames at 70% of full scale."""
    # The order of the results doesn't change their errors. Neither does the
    # inverse, which only swaps the real and imaginary parts at both ends.
    config = replace(config, inverse=False, natural_order=True)
    rng = random.Random(1)
    top = int(0.7 * (1 << (config.width - 1)))
    signal = noise = 0.0
    for _ in range(samples // config.points):
        frame = [(rng.randint(-top, top), rng.randint(-top, top)) for _ in range(config.points)]
        exact = exact_transform([complex(*sample) for sample in frame])
        for result, value in zip(transform(frame, config), exact):
            signal += abs(value / config.points) ** 2
            noise += abs(complex(*result) - value / config.points) ** 2
    return 10 * math.log10(signal / noise)
