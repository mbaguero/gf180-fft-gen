"""cocotb tests that hold a generated FFT to the reference model, bit for bit.

FFT_CONFIG holds the configuration as JSON, and TEST_SEED sets the random seed.
"""

import json
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from gf180fft.generate import latency, plan_stages, reorder_delays
from model.fft import Config, transform

CONFIG = Config(**json.loads(os.environ["FFT_CONFIG"]))
SEED = int(os.environ.get("TEST_SEED", "1"))
TOP = (1 << (CONFIG.width - 1)) - 1
CLOCK_NS = 25
STAGES = len(plan_stages(CONFIG.points, CONFIG.natural_order))

# Zeros that push out every real frame, and then their own first result.
FLUSH = [(0, 0)] * (CONFIG.points + sum(reorder_delays(CONFIG)))

# What each link between stages is holding for a receiver that isn't ready.
waiting = {}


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
    # The clock starts low, so that reset is on before the first rising edge.
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    await reset(dut)


async def reset(dut, clocks=1):
    """Hold reset over some rising edges. One is enough, and a sample that is offered meanwhile must not get in."""
    dut.rst.value = 1
    dut.i_valid.value = 1
    dut.i_re.value = TOP
    dut.i_im.value = TOP
    dut.o_ready.value = 0
    for _ in range(clocks):
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
    dut.rst.value = 0
    waiting.clear()


def check_links(dut):
    """Hold every link, from the input to the output, to the handshake rules.

    Once a stage raises valid, valid and the data must not change until the
    receiver has raised ready.
    """
    valid, ready = int(dut.valid.value), int(dut.ready.value)
    for link in range(1, STAGES + 1):
        data = None
        if valid >> link & 1:
            data = (int(dut.re[link].value), int(dut.im[link].value))
        if link in waiting:
            assert data == waiting[link], f"link {link} changed before its data was accepted"
        waiting.pop(link, None)
        if data is not None and not ready >> link & 1:
            waiting[link] = data


async def clock(dut, sample, outputs, ready=True):
    """Drive one clock, from falling edge to falling edge.

    `sample` is None for a gap. Return whether the design took the sample, and
    collect any output that leaves.
    """
    dut.i_valid.value = sample is not None
    if sample is not None:
        dut.i_re.value, dut.i_im.value = sample
    dut.o_ready.value = ready
    await Timer(1, unit="ns")
    taken = sample is not None and bool(int(dut.i_ready.value))
    output = None
    if int(dut.o_valid.value):
        output = (int(dut.o_first.value), dut.o_re.value.to_signed(), dut.o_im.value.to_signed())
        assert output[0] == (len(outputs) % CONFIG.points == 0), "o_first is misplaced"
    else:
        assert int(dut.o_first.value) == 0, "o_first without o_valid"
    check_links(dut)
    if output is not None and ready:
        outputs.append(output[1:])
    await FallingEdge(dut.clk)
    return taken


async def check(dut, frames, gap=lambda: False, stall=lambda: False):
    """Stream frames from reset, push them out with zeros, and compare exactly."""
    outputs = []
    samples = [sample for frame in [*frames, FLUSH] for sample in frame]
    expected = len(frames) * CONFIG.points + 1
    sent = 0
    offered = False
    stalled = False
    patience = 20 * (len(samples) + latency(CONFIG))
    while sent < len(samples) or len(outputs) < expected:
        patience -= 1
        assert patience > 0, f"stuck after {sent} inputs and {len(outputs)} outputs"
        # An offered sample must stay offered until the design takes it.
        offered = sent < len(samples) and (offered or not gap())
        ready = not stall()
        stalled = stalled or not ready
        if await clock(dut, samples[sent] if offered else None, outputs, ready):
            sent += 1
            offered = False
        assert stalled or not offered, "the input paused, but the receiver never did"
    for _ in range(2 * latency(CONFIG)):
        await clock(dut, None, outputs)
    assert len(outputs) == expected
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
async def random_frames_with_stalls(dut):
    rng = random.Random(SEED + 4)
    await start(dut)
    await check(dut, [random_frame(rng) for _ in range(4)], stall=lambda: rng.random() < 0.4)


@cocotb.test()
async def random_frames_with_gaps_and_stalls(dut):
    """Both sides pause in bursts. In long ones the buffers run full and empty, and short ones meet inside a stage."""
    rng = random.Random(SEED + 5)

    def bursts(longest):
        paused = False
        while True:
            paused = not paused
            for _ in range(rng.randint(1, longest)):
                yield paused

    await start(dut)
    for longest in (60, 6):
        gaps, stalls = bursts(longest), bursts(longest)
        await reset(dut)
        await check(dut, [random_frame(rng) for _ in range(6)], lambda: next(gaps), lambda: next(stalls))


@cocotb.test()
async def long_stall(dut):
    """A receiver that isn't ready stops the input, and nothing is lost."""
    rng = random.Random(SEED + 6)
    frames = [random_frame(rng) for _ in range(3)]
    samples = [sample for frame in [*frames, FLUSH] for sample in frame]
    await start(dut)
    outputs, sent = [], 0
    for _ in range(4 * len(samples)):
        sent += await clock(dut, samples[sent], outputs, ready=False)
    # The first output waits without ready, and the input has stopped.
    assert int(dut.o_valid.value) == 1
    assert int(dut.i_ready.value) == 0
    assert CONFIG.points <= sent < CONFIG.points + 2 * latency(CONFIG)
    for _ in range(2 * len(samples)):
        sent += await clock(dut, samples[sent] if sent < len(samples) else None, outputs)
    assert outputs[:-1] == [value for frame in frames for value in transform(frame, CONFIG)]


@cocotb.test()
async def frames_of_zeros(dut):
    """One frame of zeros, or two in natural order, pushes out the frame before it and keeps the input aligned."""
    rng = random.Random(SEED + 7)
    zeros = [[(0, 0)] * CONFIG.points] * (2 if CONFIG.natural_order else 1)
    await start(dut)
    outputs, want = [], []
    for _ in range(3):
        needed = len(want) + CONFIG.points
        for frame in [random_frame(rng), *zeros]:
            want += transform(frame, CONFIG)
            for sample in frame:
                assert await clock(dut, sample, outputs)
        for _ in range(latency(CONFIG)):
            await clock(dut, None, outputs)
        assert needed <= len(outputs) < len(want)
    assert outputs == want[: len(outputs)]


@cocotb.test()
async def reset_in_mid_frame(dut):
    rng = random.Random(SEED + 2)
    await start(dut)
    for clocks in (1, 10):
        ignored = []
        # The receiver stops partway through, so the reset also clears stalled data.
        for number, sample in enumerate((random_frame(rng) * 3)[: CONFIG.points * 3 - 5]):
            await clock(dut, sample, ignored, ready=number < CONFIG.points * 2)
        await reset(dut, clocks)
        await check(dut, [random_frame(rng) for _ in range(2)])
        await reset(dut)


@cocotb.test()
async def latency_and_throughput(dut):
    """With no gaps or stalls, output starts on time and neither side ever pauses."""
    rng = random.Random(SEED + 3)
    await start(dut)
    seen, outputs = [], []
    for sample in random_frame(rng) * 3:
        seen.append(int(dut.o_valid.value))
        assert await clock(dut, sample, outputs), "the input paused"
    first = latency(CONFIG)
    assert seen == [0] * first + [1] * (len(seen) - first)
