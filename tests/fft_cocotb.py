"""cocotb tests that hold a generated FFT to the reference model, bit for bit.

FFT_CONFIG holds the configuration as JSON, and TEST_SEED sets the random seed.
"""

import json
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

from gf180fft.generate import latency
from model.fft import Config, transform

CONFIG = Config(**json.loads(os.environ["FFT_CONFIG"]))
SEED = int(os.environ.get("TEST_SEED", "1"))
TOP = (1 << (CONFIG.width - 1)) - 1
CLOCK_NS = 25


def positions():
    """Every index for small transforms, and a spread of 32 for large ones."""
    if CONFIG.points <= 64:
        return range(CONFIG.points)
    return sorted({0, 1, CONFIG.points - 1} | set(range(0, CONFIG.points, CONFIG.points // 32)))


def random_frame(rng, limit=TOP):
    return [(rng.randint(-limit - 1, limit), rng.randint(-limit - 1, limit)) for _ in range(CONFIG.points)]


def tone(bin_number):
    import math

    step = 2 * math.pi * bin_number / CONFIG.points
    return [(round(TOP * math.cos(step * n)), round(TOP * math.sin(step * n))) for n in range(CONFIG.points)]


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, CLOCK_NS, unit="ns").start())
    await reset(dut)


async def reset(dut):
    dut.rst.value = 1
    dut.i_valid.value = 0
    dut.i_re.value = 0
    dut.i_im.value = 0
    for _ in range(10):
        await FallingEdge(dut.clk)
    dut.rst.value = 0


async def clock(dut, sample, outputs):
    """Drive one clock. `sample` is None for a gap. Collect any output."""
    dut.i_valid.value = sample is not None
    if sample is not None:
        dut.i_re.value = sample[0]
        dut.i_im.value = sample[1]
    await FallingEdge(dut.clk)
    if int(dut.o_valid.value):
        assert int(dut.o_first.value) == (len(outputs) % CONFIG.points == 0), "o_first is misplaced"
        outputs.append((dut.o_re.value.to_signed(), dut.o_im.value.to_signed()))
    else:
        assert int(dut.o_first.value) == 0, "o_first without o_valid"


async def check(dut, frames, gap=lambda: False):
    """Stream frames from reset, push them out with zeros, and compare exactly."""
    outputs = []
    zeros = [(0, 0)] * CONFIG.points
    for frame in [*frames, zeros]:
        for sample in frame:
            while gap():
                await clock(dut, None, outputs)
            await clock(dut, sample, outputs)
    for _ in range(latency(CONFIG)):
        await clock(dut, None, outputs)
    # The zeros push out every real frame, and then their own first result.
    assert len(outputs) == len(frames) * CONFIG.points + 1
    for number, frame in enumerate(frames):
        got = outputs[number * CONFIG.points:(number + 1) * CONFIG.points]
        want = transform(frame, CONFIG)
        assert got == want, f"frame {number} differs first at output {[g == w for g, w in zip(got, want)].index(False)}"


@cocotb.test()
async def impulses(dut):
    await start(dut)
    frames = []
    for position in positions():
        frame = [(0, 0)] * CONFIG.points
        frame[position] = (TOP, -TOP - 1)
        frames.append(frame)
    await check(dut, frames)


@cocotb.test()
async def tones(dut):
    await start(dut)
    await check(dut, [tone(k) for k in positions()])


@cocotb.test()
async def full_scale(dut):
    """Constant and random frames made only of the extreme values."""
    rng = random.Random(SEED)
    await start(dut)
    extremes = [(a, b) for a in (-TOP - 1, TOP) for b in (-TOP - 1, TOP)]
    frames = [[value] * CONFIG.points for value in extremes]
    frames += [[rng.choice(extremes) for _ in range(CONFIG.points)] for _ in range(4)]
    # Inputs lined up with one output bin drive the rotators into saturation.
    for k in list(positions())[1:9]:
        frames.append([(TOP if re >= 0 else -TOP - 1, TOP if im >= 0 else -TOP - 1) for re, im in tone(k)])
    await check(dut, frames)


@cocotb.test()
async def random_frames(dut):
    rng = random.Random(SEED)
    dut._log.info("seed %d", SEED)
    await start(dut)
    small = [random_frame(rng, limit) for limit in (1, 3, 40)]
    await check(dut, small + [random_frame(rng) for _ in range(8)])


@cocotb.test()
async def random_frames_with_gaps(dut):
    rng = random.Random(SEED + 1)
    await start(dut)
    await check(dut, [random_frame(rng) for _ in range(4)], gap=lambda: rng.random() < 0.4)


@cocotb.test()
async def reset_in_mid_frame(dut):
    rng = random.Random(SEED + 2)
    await start(dut)
    ignored = []
    for sample in (random_frame(rng) * 2)[: CONFIG.points * 2 - 5]:
        await clock(dut, sample, ignored)
    await reset(dut)
    await check(dut, [random_frame(rng) for _ in range(2)])


@cocotb.test()
async def latency_and_throughput(dut):
    """The first output arrives on time, and output then never pauses."""
    rng = random.Random(SEED + 3)
    await start(dut)
    seen = []
    for sample in random_frame(rng) * 3:
        dut.i_valid.value = 1
        dut.i_re.value, dut.i_im.value = sample
        await FallingEdge(dut.clk)
        seen.append(int(dut.o_valid.value))
    # `seen` starts one clock after the first input was presented.
    first = latency(CONFIG) - 1
    assert seen == [0] * first + [1] * (len(seen) - first)
