"""What the example chip must do: its pins and its test result from the README, and a model of the test."""

import re
from pathlib import Path
from typing import NamedTuple

from model.fft import Config, transform

README = (Path(__file__).resolve().parent.parent / "examples" / "chip" / "README.md").read_text()
CONFIG = Config(64)
MASK = 0xFFFF


class Pin(NamedTuple):
    port: str  # "input" or "bidir"
    low: int  # number of the first pin
    width: int
    signal: str
    direction: str
    open_level: str  # what the chip reads when nothing drives the pin


def read_pins():
    row = r"^\| `(input|bidir)_PAD\[(?:(\d+):)?(\d+)\]` \| `?(\w+)`? \| (\w+) \| (\w*) ?\|$"
    return [
        Pin(port, int(low), int(high or low) - int(low) + 1, *rest)
        for port, high, low, *rest in re.findall(row, README, re.MULTILINE)
    ]


def halves(value):
    """Return the two transfers of a sample or result, as bits on the pins."""
    return [part & MASK for part in value]


def results(frame):
    """Return the transfers (o_first, o_data) that must follow from a frame."""
    values = [half for value in transform(frame, CONFIG) for half in halves(value)]
    return [(int(k == 0), half) for k, half in enumerate(values)]


def signature(frames=256):
    """Return the result of the self-test, from the reference model."""

    def feedback(state):
        return (state >> 31 ^ state >> 21 ^ state >> 1 ^ state) & 1

    def signed(half):
        return half - (MASK + 1) if half > MASK >> 1 else half

    noise, result = 0xFFFFFFFF, 0
    for _ in range(frames):
        frame = []
        for _ in range(CONFIG.points):
            frame.append((signed(noise >> 16), signed(noise & MASK)))
            noise = (noise << 1 & 0xFFFFFFFF) | feedback(noise)
        for k, value in enumerate(transform(frame, CONFIG)):
            re_half, im_half = halves(value)
            shifted = (result << 1 & 0xFFFFFFFF) | (feedback(result) ^ (k == 0))
            result = shifted ^ (re_half << 16 | im_half)
    return result
