"""cocotb tests that hold examples/fft_autoflush.v to the reference model, bit for bit.

They read FFT_CONFIG and TEST_SEED like the tests of the FFT itself. The sender
and the receiver run side by side, and nothing tells the module when a frame is
the last one.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

from fft_cocotb import CLOCK_NS, CONFIG, SEED, random_frame
from gf180fft.generate import latency
from model.fft import bit_reverse, transform


async def start(dut, stall=lambda: False):
    """Power up, and return the list that collects the results."""
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    dut.i_valid.value = 0
    await reset(dut)
    results = []
    cocotb.start_soon(receive(dut, results, stall))
    return results


async def reset(dut, delay_ps=0):
    """Pull `rst_n` low for two clocks, like a pin that knows nothing of the clock. Return while the FFT is in reset."""
    await Timer(1 + delay_ps, unit="ps")
    dut.rst_n.value = 0
    await Timer(2 * CLOCK_NS, unit="ns")
    dut.rst_n.value = 1
    await FallingEdge(dut.clk)
    assert dut.rst.value == 1


async def send(dut, sample, gap=0):
    """Offer a sample after a gap, until it is taken. Return for how many clocks it waited."""
    for _ in range(gap):
        await FallingEdge(dut.clk)
    dut.i_valid.value = 1
    dut.i_re.value, dut.i_im.value = sample
    for waited in range(10 * latency(CONFIG)):
        await Timer(1, unit="ns")
        taken = dut.i_ready.value == 1
        await FallingEdge(dut.clk)
        if taken:
            dut.i_valid.value = 0
            return waited
    raise AssertionError("the module never takes this sample")


async def receive(dut, results, stall):
    """Collect results as (frequency, real, imaginary). One that waits must not change."""
    waiting = None
    while True:
        ready = not stall()
        dut.o_ready.value = ready
        await Timer(1, unit="ns")
        result = None
        if dut.rst.value == 1:
            results.clear()
            waiting = None
        elif dut.o_valid.value == 1:
            result = (int(dut.o_bin.value), dut.o_re.value.to_signed(), dut.o_im.value.to_signed())
            assert dut.o_first.value == (result[0] == 0), "o_first is misplaced"
        assert waiting in (None, result), "a result changed while it waited"
        waiting = None if ready else result
        if ready and result:
            results.append(result)
        await FallingEdge(dut.clk)


def expected(frame):
    """Return what `receive` collects for a frame."""
    order = range(CONFIG.points)
    if not CONFIG.natural_order:
        order = [bit_reverse(k, CONFIG.stages) for k in order]
    return [(k, *value) for k, value in zip(order, transform(frame, CONFIG), strict=True)]


async def finish(dut, results, want):
    """Wait for the results without sending more, and for some time after the last one."""
    for _ in range(10 * latency(CONFIG)):
        if len(results) >= len(want):
            break
        await FallingEdge(dut.clk)
    for _ in range(3 * latency(CONFIG)):
        await FallingEdge(dut.clk)
    assert results == want


@cocotb.test()
async def gaps_pauses_and_stalls(dut):
    rng = random.Random(SEED)
    pause = 1 << int(dut.LOG2_PAUSE.value)

    def stalls():
        # The first one lasts until the FFT is full.
        stalled, clocks = True, 4 * CONFIG.points
        while True:
            yield from [stalled] * clocks
            stalled, clocks = not stalled, rng.randint(1, 60)

    stall = stalls()
    results = await start(dut, lambda: next(stall))
    want = []
    for number in range(16):
        frame = random_frame(rng)
        want += expected(frame)
        for position, sample in enumerate(frame):
            gap = 0
            if number > 3 and (position == 0 or rng.random() < 0.02):
                gap = rng.randint(0, 2 * pause + 2)
            await send(dut, sample, gap)
    await finish(dut, results, want)


@cocotb.test()
async def only_a_long_pause_starts_a_flush(dut):
    """A flush holds up the sender for the latency and one clock of reset."""
    rng = random.Random(SEED + 1)
    pause = 1 << int(dut.LOG2_PAUSE.value)
    results = await start(dut)
    want, waits = [], []
    for gap in (0, 0, pause - 1, pause, 0):
        frame = random_frame(rng)
        want += expected(frame)
        waits.append(await send(dut, frame[0], gap))
        for sample in frame[1:]:
            assert await send(dut, sample) == 0
    assert waits[1:] == [0, 0, latency(CONFIG) + 1, 0]
    await finish(dut, results, want)


@cocotb.test()
async def reset_from_a_pin(dut):
    """The sender offers its next sample while the FFT is in reset. The sample waits, and then starts a frame."""
    rng = random.Random(SEED + 2)
    results = await start(dut, lambda: rng.random() < 0.3)
    for samples in (1, CONFIG.points, 2 * CONFIG.points + 5):
        for _ in range(samples):
            await send(dut, (1, -1))
        await reset(dut, rng.randrange(1000 * CLOCK_NS))
        frame = random_frame(rng)
        for sample in frame:
            await send(dut, sample)
        await finish(dut, results, expected(frame))
