"""Judge the reference model against NumPy's floating-point FFT."""

import json
from pathlib import Path

import numpy as np
import pytest
from gf180fft.accuracy import signal_to_noise_db
from model.fft import Config, natural_order, round_shift, transform

FLOORS = json.loads((Path(__file__).resolve().parent.parent / "baselines" / "accuracy.json").read_text())


def ideal(samples, config):
    x = np.array([complex(re, im) for re, im in samples])
    return np.fft.ifft(x) if config.inverse else np.fft.fft(x) / config.points


def result(samples, config):
    return np.array([complex(re, im) for re, im in natural_order(transform(samples, config))])


def measured_ratio(config):
    limit = int(0.7 * (1 << (config.width - 1)))
    rng = np.random.default_rng(1)
    signal = noise = 0.0
    for _ in range(max(4, 4096 // config.points)):
        samples = [tuple(map(int, pair)) for pair in rng.integers(-limit, limit, (config.points, 2))]
        exact = ideal(samples, config)
        signal += np.sum(np.abs(exact) ** 2)
        noise += np.sum(np.abs(result(samples, config) - exact) ** 2)
    return 10 * np.log10(signal / noise)


@pytest.mark.parametrize("floor", FLOORS, ids=lambda floor: "-".join(str(v) for v in floor["config"].values()))
def test_signal_to_noise_ratio(floor):
    """Random frames at 70% of full scale, where nothing saturates."""
    config = Config(**floor["config"])
    ratio = measured_ratio(config)
    print(f"{ratio:.2f} dB, floor {floor['snr_db']} dB")
    assert ratio >= floor["snr_db"]
    # The generator reports this ratio, and works it out without NumPy.
    assert abs(signal_to_noise_db(config) - ratio) < 0.3


@pytest.mark.parametrize("inverse", [False, True])
def test_tone_lands_in_its_bin(inverse):
    config = Config(64, inverse=inverse)
    sign = -1 if inverse else 1
    for k in range(64):
        angles = sign * 2 * np.pi * k * np.arange(64) / 64
        samples = [(round(30000 * np.cos(a)), round(30000 * np.sin(a))) for a in angles]
        output = result(samples, config)
        assert abs(output[k] - 30000) < 4
        assert np.max(np.abs(np.delete(output, k))) < 4


@pytest.mark.parametrize("points", [16, 32])
@pytest.mark.parametrize("inverse", [False, True])
def test_natural_order_puts_each_tone_at_its_index(points, inverse):
    config = Config(points, inverse=inverse, natural_order=True)
    sign = -1 if inverse else 1
    for k in range(points):
        angles = sign * 2 * np.pi * k * np.arange(points) / points
        output = transform([(round(30000 * np.cos(a)), round(30000 * np.sin(a))) for a in angles], config)
        assert [abs(re) + abs(im) > 1000 for re, im in output] == [index == k for index in range(points)]


@pytest.mark.parametrize("value,expected", [(-6, -2), (-5, -1), (-2, 0), (2, 0), (3, 1), (6, 2), (7, 2)])
def test_round_half_to_even(value, expected):
    assert round_shift(value, 2) == expected


@pytest.mark.parametrize("bad", [{"points": 48}, {"points": 8}, {"width": 4}, {"twiddle_width": 40}])
def test_unsupported_configuration_is_refused(bad):
    with pytest.raises(ValueError):
        Config(**bad)
