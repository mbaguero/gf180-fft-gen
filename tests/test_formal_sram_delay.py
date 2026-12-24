"""Prove that the SRAM delay line returns each word after exactly DEPTH accepted words.

`formal/sram_delay_proof.v` says what it must do, and replaces the memory with
one that promises less than the macros do. The proof is by induction, like the
one in `test_formal.py`, so it holds for any number of clocks, any data and any
pattern of `en` and `rst`. The delay line's file is read as it is.
"""

import pytest
import test_formal
from gf180fft.generate import plan_stages, reorder_delays
from model.fft import Config
from test_formal import ROOT, run_solver

SRAM_DELAY = ROOT / "rtl" / "gf180fft_sram_delay.v"
PROPERTIES = ("word_ok", "memory_ok", "count_ok", "place_ok")

# Every length of 127 or more that a generated FFT can hold, at every width that
# goes with it. A butterfly stage stores one more bit in each part.
SHORTEST = 127
STAGE_DEPTHS = sorted({1 << stage[1] for stage in plan_stages(1024) if stage[0] == "butterfly" and 1 << stage[1] >= SHORTEST})
REORDER_DEPTHS = sorted({
    depth for points in (256, 512, 1024) for depth in reorder_delays(Config(points, natural_order=True))
    if depth >= SHORTEST
})
PROVEN = [(depth, 2 * (width + 1)) for depth in STAGE_DEPTHS for width in range(8, 25)]
PROVEN += [(depth, 2 * width) for depth in REORDER_DEPTHS for width in range(8, 25)]

# The bugs below are seeded in lines of 4 or 5. The slowest takes 8 clocks to show.
MAX_STEPS = 10

# Each entry is (name, property that must fail, depth, text in the delay line, replacement).
SEEDED_BUGS = [
    ("one_late", "word_ok", 4, "PAIRS        = DEPTH / 2 - 1", "PAIRS        = DEPTH / 2"),
    ("one_early", "word_ok", 5, "assign in = held", "assign in = i_data"),
    ("trusts_output_during_gap", "word_ok", 4, "if (fresh) begin", "if (fresh & en) begin"),
    ("trusts_output_after_gap", "word_ok", 4, "fresh ? read_first : kept_first", "read_first"),
    ("stores_output_too_late", "word_ok", 4, "fresh ? read_first : kept_first", "kept_first"),
    ("stores_output_too_long", "word_ok", 4, "if (fresh) begin", "if (1'b1) begin"),
    ("changes_during_gap", "word_ok", 4, "if (en) o_data", "o_data"),
    ("swaps_pair", "word_ok", 4, ".i_data({first, in})", ".i_data({in, first})"),
    ("first_word_ignores_gap", "word_ok", 4, "if (en) first", "first"),
    ("input_register_ignores_gap", "word_ok", 5, "if (en) held", "held"),
    # Random data would almost never show this one.
    ("spoils_one_value", "word_ok", 4, "{first, in}", "{first ^ (first == 34'h2600dcafe), in}"),
    ("reset_keeps_full", "memory_ok", 4, "            full   <= 1'b0;\n", ""),
    ("reads_too_early", "memory_ok", 4, "& ~second & full;", "& ~second;"),
    ("reads_and_writes_at_once", "memory_ok", 4, "en & ~second & full;", "en & full;"),
    ("reads_during_gap", "memory_ok", 4, "read  = ~rst & en &", "read  = ~rst &"),
    ("writes_during_reset", "memory_ok", 4, "write = ~rst & en", "write = en"),
]

# Each entry is what the solver must make happen, clock by clock, in a line of 4.
# Only a clock right after a read has `fresh` high.
RESET = {"rst": 1}
TAKE = {"rst": 0, "en": 1}
GAP = {"rst": 0, "en": 0}
FRESH = {"u_delay.fresh": 1}
STALE = {"u_delay.fresh": 0}
SITUATIONS = {
    "back_to_back": [
        RESET, {**TAKE, "i_data": 11, "mark": 1}, {**TAKE, "i_data": 22}, {**TAKE, "i_data": 33},
        {**TAKE, "i_data": 44, **FRESH}, {**TAKE, "o_data": 11, "due": 1}, {**TAKE, "o_data": 22, **FRESH},
        {**TAKE, "o_data": 33}, {**TAKE, "o_data": 44, **FRESH},
    ],
    "gap_after_every_word": [
        RESET, {**TAKE, "i_data": 11, "mark": 1}, {**GAP, "i_data": 99}, {**TAKE, "i_data": 22}, GAP, TAKE,
        {**GAP, **FRESH}, {**GAP, **STALE}, TAKE, {**GAP, "o_data": 11, "due": 1}, {**TAKE, "o_data": 11, "due": 1},
        {**GAP, "o_data": 22, **FRESH}, {**GAP, "o_data": 22, **STALE},
    ],
    "second_of_a_pair": [
        RESET, TAKE, {**TAKE, "i_data": 22, "mark": 1}, TAKE, {**TAKE, **FRESH}, {**TAKE, "due": 0},
        {**GAP, "o_data": 22, "due": 1, "half": 1, **FRESH}, {**GAP, "o_data": 22, "due": 1, **STALE},
    ],
    "reset_right_after_a_read": [
        RESET, TAKE, TAKE, TAKE, {**RESET, **FRESH}, {**TAKE, **STALE, "i_data": 11, "mark": 1}, TAKE, TAKE, TAKE,
        {"o_data": 11, "due": 1},
    ],
}


def solve(folder, options, source=None, depth=4, width=34, prepare=""):
    return run_solver(folder, SRAM_DELAY, {"WIDTH": width, "DEPTH": depth}, options, source=source, prepare=prepare)


@pytest.mark.parametrize("depth,width", PROVEN)
def test_sram_delay_returns_every_word_on_time(tmp_path, depth, width):
    goals = " ".join(f"-prove {name} 1" for name in PROPERTIES)
    log = solve(tmp_path, f"-tempinduct -maxsteps 1 {goals}", depth=depth, width=width)
    assert "Induction step proven: SUCCESS!" in log


@pytest.mark.parametrize("name,broken,depth,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, broken, depth, old, new):
    source = SRAM_DELAY.read_text()
    assert source.count(old) == 1
    # Only the rules about behavior. The other two could fail for a harmless change.
    options = f"-tempinduct-baseonly -maxsteps {MAX_STEPS} -prove {broken} 1"
    assert "base case: FAIL!" in solve(tmp_path, options, source=source.replace(old, new), depth=depth)


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert test_formal.can_happen(tmp_path, SITUATIONS[name], solve=solve)


# The solver's time grows with the square of the length, so not for the longer ones.
@pytest.mark.parametrize("depth", [depth for depth in (*REORDER_DEPTHS, *STAGE_DEPTHS) if depth <= 128])
def test_word_comes_due_after_exactly_depth_words(tmp_path, depth):
    """`word_ok` says nothing until a word is due, so show when that happens."""

    def is_due(clock):
        # What decides this is small, so the solver can go through every clock.
        log = solve(
            tmp_path, f"-seq {clock} -set-at 1 rst 1 -set-at 2 mark 1 -set-at {clock} due 1 "
            + " ".join(f"-set-at {number} rst 0 -set-at {number} en 1" for number in range(2, clock + 1)),
            depth=depth, prepare="select w:due %ci*;",
        )
        assert ("model found:" in log) != ("no model found" in log)
        return "no model found" not in log

    # Clock 1 is the reset and clock 2 accepts the word, so clock N has seen N - 2 words accepted.
    assert is_due(depth + 2)
    assert not is_due(depth + 1)
