"""cocotb tests that use the example chip through its pins, as its README describes them.

They play the pads and the other chip on the board. The chip itself decides which
pins it drives and which ones have pull resistors, so a mistake there shows up.
"""

import os
import random
import re

import cocotb
from chip_spec import CONFIG, MASK, README, halves, read_pins, results, signature
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer
from cocotb.types import LogicArray

SEED = int(os.environ.get("TEST_SEED", "1"))
CLOCK_NS = 25
PINS = read_pins()
RESET_CLOCKS = int(re.search(r"low for at least (\d+) clocks", README)[1])
HOLD_TEST = int(re.search(r"until (\d+) clocks after", README)[1])
TEST_CLOCKS = int(re.search(r"within ([\d,]+) clocks", README)[1].replace(",", ""))
INPUT_NS = int(re.search(r"inputs may change from 0 to (\d+) ns after", README)[1])
ZEROS = [(0, 0)] * CONFIG.points


class Pins:
    """The pins, as the other chip sees them."""

    def __init__(self, dut):
        self.dut = dut
        self.levels = {}  # what the other chip drives, by signal
        self.waiting = None  # a transfer that the chip offers and must not change

    def pads(self, port, control):
        """Return one of the pads' control inputs, such as `oe`, as a string that starts with pin 0."""
        return str(getattr(self.dut, f"{port}_{control}").value)[::-1]

    def drive(self, **levels):
        """Set signals to levels. None leaves a signal open."""
        self.levels.update(levels)
        for port in ("input", "bidir"):
            pulls = zip(self.pads(port, "pu"), self.pads(port, "pd"))
            bits = [{"10": "1", "01": "0"}.get(up + down, "X") for up, down in pulls]
            for pin in PINS:
                level = self.levels.get(pin.signal)
                if pin.port == port and level is not None:
                    bits[pin.low : pin.low + pin.width] = f"{level:0{pin.width}b}"[::-1]
            if port == "bidir":
                bits = [bit if enable == "1" else "0" for bit, enable in zip(bits, self.pads(port, "ie"))]
            getattr(self.dut, f"{port}_in").value = LogicArray("".join(reversed(bits)))

    def read(self, signal):
        pin = next(pin for pin in PINS if pin.signal == signal)
        return self.dut.bidir_out.value[pin.low + pin.width - 1 : pin.low].to_unsigned()

    async def next_change(self, clocks=1):
        """Wait over some rising edges, until the inputs change. That is as late as the README allows."""
        await ClockCycles(self.dut.clk, clocks)
        await Timer(INPUT_NS, unit="ns")

    async def reset(self, clocks=RESET_CLOCKS, **levels):
        """Hold reset over some rising edges. A transfer that is offered meanwhile must not get in."""
        self.dut.rst_n.value = 0
        self.drive(**{"i_valid": 1, "i_data": MASK, "o_ready": 0, **levels})
        await self.next_change(clocks)
        self.dut.rst_n.value = 1
        self.waiting = None

    async def clock(self, half, received, ready=1):
        """Run one clock, from one change of the inputs to the next.

        `half` is what to send, or None for a gap. Return whether the chip took
        it, and collect what the chip sends.
        """
        self.drive(i_valid=int(half is not None), o_ready=ready)
        if half is not None:
            self.drive(i_data=half)
        await Timer(1, unit="ns")
        taken = half is not None and self.read("i_ready") == 1
        offer = (self.read("o_first"), self.read("o_data")) if self.read("o_valid") else None
        assert self.waiting in (None, offer), "an output changed before it was accepted"
        self.waiting = offer if ready == 0 else None
        if offer and ready != 0:
            received.append(offer)
        await self.next_change()
        return taken

    async def check(self, frames, gap=lambda: False, stall=lambda: False, ready=1):
        """Send frames right after a reset, push them out with zeros, and compare every transfer.

        Return in which clocks a transfer went in and came out.
        """
        sends = [half for frame in [*frames, ZEROS] for sample in frame for half in halves(sample)]
        # The first result of the zeros comes out too.
        want = [transfer for frame in frames for transfer in results(frame)] + [(1, 0), (0, 0)]
        received, sent, offered, log = [], 0, False, []
        while sent < len(sends) or len(received) < len(want):
            assert len(log) < 10 * len(sends), f"stuck after {sent} transfers in and {len(received)} out"
            offered = sent < len(sends) and (offered or not gap())
            before = len(received)
            taken = await self.clock(sends[sent] if offered else None, received, 0 if stall() else ready)
            if taken:
                sent += 1
                offered = False
            log.append((taken, len(received) > before))
        for _ in range(4 * CONFIG.points):
            await self.clock(None, received)
        assert received == want, f"differs first at transfer {[a == b for a, b in zip(received, want)].index(False)}"
        return log


async def start(dut, **levels):
    # The clock starts low, so that reset is on before the first rising edge.
    Clock(dut.clk, CLOCK_NS, unit="ns").start(start_high=False)
    await Timer(1, unit="ns")
    pins = Pins(dut)
    await pins.reset(**levels)
    return pins


def random_frame(rng):
    return [(rng.randint(-32768, 32767), rng.randint(-32768, 32767)) for _ in range(CONFIG.points)]


@cocotb.test()
async def pads_match_readme(dut):
    await Timer(1, unit="ns")
    pins = Pins(dut)
    seen = {port: " " * len(getattr(dut, f"{port}_in")) for port in ("input", "bidir")}
    for pin in PINS:
        where = slice(pin.low, pin.low + pin.width)
        assert seen[pin.port][where].isspace(), "two rows of the table share a pin"
        seen[pin.port] = seen[pin.port][: pin.low] + "x" * pin.width + seen[pin.port][pin.low + pin.width :]
        pulls = {"1": ("1", "0"), "0": ("0", "1"), "": ("0", "0")}[pin.open_level]
        want = dict(zip(("pu", "pd"), pulls))
        if pin.port == "bidir":
            want |= {"oe": "1", "ie": "0"} if pin.direction == "output" else {"oe": "0", "ie": "1"}
            want |= {"cs": "0", "sl": "0"}
        for control, level in want.items():
            assert pins.pads(pin.port, control)[where] == level * pin.width, f"{control} of {pin}"
    assert not " " in "".join(seen.values()), "a pin is missing in the table"


@cocotb.test()
async def full_speed(dut):
    """Without gaps or stalls, neither side ever pauses. `test` and `o_ready` are left open."""
    rng = random.Random(SEED)
    pins = await start(dut)
    log = await pins.check([random_frame(rng) for _ in range(3)], ready=None)
    for name, moved in zip(("input", "output"), zip(*log)):
        first, count = moved.index(True), sum(moved)
        assert all(moved[first : first + count]), f"the {name} paused"


@cocotb.test()
async def gaps_and_stalls(dut):
    """Both sides pause in bursts. `test` changes too, but it counts only during reset."""
    rng = random.Random(SEED + 1)

    def bursts():
        paused = False
        while True:
            paused = not paused
            for _ in range(rng.randint(1, 150)):
                yield paused
                pins.levels["test"] = rng.getrandbits(1)

    pins = await start(dut, test=0)
    await pins.next_change(HOLD_TEST)
    gaps, stalls = bursts(), bursts()
    await pins.check([random_frame(rng) for _ in range(5)], lambda: next(gaps), lambda: next(stalls))


@cocotb.test()
async def reset_in_mid_sample(dut):
    rng = random.Random(SEED + 2)
    pins = await start(dut)
    for clocks in (RESET_CLOCKS, 10):
        # The reset comes when half a sample is in and half a result is out.
        ignored, sent = [], 0
        while len(ignored) < 11 or sent % 2 == 0:
            sent += await pins.clock(rng.getrandbits(16), ignored, ready=int(len(ignored) < 11))
        await pins.reset(clocks)
        await pins.check([random_frame(rng) for _ in range(2)])
        await pins.reset()


@cocotb.test()
async def self_test(dut):
    """The signature is that of the model, and on time. Until the next reset it repeats, whatever the other chip does."""
    rng = random.Random(SEED + 3)
    pins = await start(dut, test=1)
    received, clocks = [], 0
    while not pins.read("o_valid"):
        if clocks % 16 == HOLD_TEST:
            pins.drive(**{name: rng.getrandbits(1) for name in ("test", "i_valid", "o_ready")}, i_data=rng.getrandbits(16))
        assert pins.read("i_ready") == 0
        clocks += 1
        await pins.next_change()
        assert clocks <= TEST_CLOCKS, "the signature is late"
    assert clocks > TEST_CLOCKS - 100, "the test is shorter than it should be"
    while len(received) < 200:
        assert not await pins.clock(rng.getrandbits(16), received, ready=rng.getrandbits(1))
    want = signature()
    assert received == [(1, want >> 16), (0, want & MASK)] * 100
    await pins.reset(test=0)
    await pins.check([random_frame(rng)])
