"""cocotb tests for gf180fft_mul, used on both the Verilog and the final netlist."""

import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer

A_WIDTH = int(os.environ.get("TEST_A_WIDTH", "16"))
B_WIDTH = int(os.environ.get("TEST_B_WIDTH", "16"))
LATENCY = 4
CLOCK_NS = 25
SEED = int(os.environ.get("TEST_SEED", "1"))


def corners(width):
    top = 1 << (width - 1)
    return [-top, -top + 1, -1, 0, 1, top - 2, top - 1]


async def start(dut):
    """Reset the block. Inputs change on falling edges, away from the sampling edge."""
    cocotb.start_soon(Clock(dut.clk, CLOCK_NS, unit="ns").start())
    dut.rst.value = 1
    dut.i_valid.value = 0
    dut.i_a.value = 0
    dut.i_b.value = 0
    dut.o_ready.value = 1
    for _ in range(LATENCY + 2):
        await FallingEdge(dut.clk)
    dut.rst.value = 0


async def run(dut, stimulus):
    """Drive (valid, a, b) once per clock and check every output on every clock."""
    pipeline = [None] * LATENCY
    checked = 0
    for valid, a, b in list(stimulus) + [(0, 0, 0)] * LATENCY:
        dut.i_valid.value = valid
        dut.i_a.value = a
        dut.i_b.value = b
        await FallingEdge(dut.clk)
        pipeline = [(a, b) if valid else None] + pipeline[:-1]
        expected = pipeline[-1]
        assert int(dut.o_valid.value) == (expected is not None), "o_valid is wrong"
        if expected is not None:
            a_out, b_out = expected
            got = dut.o_p.value.to_signed()
            assert got == a_out * b_out, f"{a_out} * {b_out}: got {got}"
            checked += 1
    return checked


@cocotb.test()
async def corner_values(dut):
    await start(dut)
    pairs = [(1, a, b) for a in corners(A_WIDTH) for b in corners(B_WIDTH)]
    assert await run(dut, pairs) == len(pairs)


@cocotb.test()
async def every_bit_position(dut):
    await start(dut)
    a_bits = [1 << i for i in range(A_WIDTH - 1)] + [-(1 << (A_WIDTH - 1))]
    b_bits = [1 << i for i in range(B_WIDTH - 1)] + [-(1 << (B_WIDTH - 1))]
    pairs = [(1, a, b) for a in a_bits for b in b_bits]
    assert await run(dut, pairs) == len(pairs)


@cocotb.test()
async def random_values_with_gaps(dut):
    rng = random.Random(SEED)
    dut._log.info("seed %d", SEED)
    await start(dut)
    a_top, b_top = 1 << (A_WIDTH - 1), 1 << (B_WIDTH - 1)
    stimulus = [
        (int(rng.random() < 0.7), rng.randrange(-a_top, a_top), rng.randrange(-b_top, b_top))
        for _ in range(5000)
    ]
    assert await run(dut, stimulus) == sum(valid for valid, _, _ in stimulus)


@cocotb.test()
async def random_values_with_gaps_and_stalls(dut):
    """Products leave in order, and one that is waiting doesn't change."""
    rng = random.Random(SEED + 1)
    await start(dut)
    a_top, b_top = 1 << (A_WIDTH - 1), 1 << (B_WIDTH - 1)
    pairs = [(rng.randrange(-a_top, a_top), rng.randrange(-b_top, b_top)) for _ in range(2000)]
    sent, offered, products, waiting = 0, False, [], None
    for _ in range(20 * len(pairs)):
        if len(products) == len(pairs):
            break
        offered = sent < len(pairs) and (offered or rng.random() < 0.7)
        ready = rng.random() < 0.6
        dut.i_valid.value = offered
        dut.i_a.value, dut.i_b.value = pairs[sent] if offered else (0, 0)
        dut.o_ready.value = ready
        await Timer(1, unit="ns")
        product = dut.o_p.value.to_signed() if int(dut.o_valid.value) else None
        assert waiting is None or product == waiting, "a product changed before it was accepted"
        waiting = None if ready else product
        if ready and product is not None:
            products.append(product)
        if offered and int(dut.i_ready.value):
            sent, offered = sent + 1, False
        await FallingEdge(dut.clk)
    assert products == [a * b for a, b in pairs]


@cocotb.test()
async def reset_discards_data_in_flight(dut):
    await start(dut)
    dut.i_valid.value = 1
    dut.i_a.value = 3
    dut.i_b.value = 5
    for _ in range(LATENCY):
        await FallingEdge(dut.clk)
    assert int(dut.o_valid.value) == 1
    dut.rst.value = 1
    await FallingEdge(dut.clk)
    assert int(dut.o_valid.value) == 0
    dut.rst.value = 0
    dut.i_valid.value = 0
    for _ in range(LATENCY + 1):
        await FallingEdge(dut.clk)
        assert int(dut.o_valid.value) == 0
    assert await run(dut, [(1, -7, 9)]) == 1
