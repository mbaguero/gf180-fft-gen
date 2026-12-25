"""Prove that a shift register returns each word after exactly DEPTH accepted words.

`formal/delay_proof.v` says what the delay line must do. The proof is by
induction, like the one in `test_formal.py`, so it holds for any number of
clocks, any data and any pattern of `en`. The delay line's file is read as it is.
`test_formal_latch_delay.py` does the same for delay lines made of latches.
"""

import pytest
import test_formal
from gf180fft.generate import plan_stages, reorder_delays
from model.fft import Config
from test_formal import ROOT, run_solver

DELAY = ROOT / "rtl" / "gf180fft_delay.v"
PARTS = [ROOT / "rtl" / f"gf180fft_{name}.v" for name in ("enable", "latch_delay", "clock_gate")]
PROPERTIES = ("word_ok", "slot_ok")

SIZES = (16, 32, 64, 128, 256, 512, 1024)

# Every length that a butterfly stage can hold, and every width of a complex sample.
DEPTHS = sorted({
    1 << stage[1]
    for points in SIZES
    for stage in plan_stages(points) if stage[0] == "butterfly"
})
WIDTHS = [2 * width for width in range(8, 25)]
DEFAULT_WIDTH = 32

# The solver's time grows with the square of the length: a second for 32 words,
# over a minute for 512. So the long lines are proven at the default width only.
LONGEST_AT_EVERY_WIDTH = 64
PROVEN = [
    (depth, width) for depth in DEPTHS for width in WIDTHS
    if depth <= LONGEST_AT_EVERY_WIDTH or width == DEFAULT_WIDTH
]

# The buffer for natural order has delay lines of other lengths. To save time,
# those over 127 samples (254, 255 and 511) are not proven, and the others only
# at the default width.
LONGEST_REORDER = 127
REORDER_DEPTHS = sorted({
    depth for points in SIZES for depth in reorder_delays(Config(points, natural_order=True))
    if depth <= LONGEST_REORDER
})
PROVEN += [(depth, DEFAULT_WIDTH) for depth in REORDER_DEPTHS if (depth, DEFAULT_WIDTH) not in PROVEN]

# The bugs below are seeded in a short line, where each shows within 6 clocks.
# It gets two enables, as a long line would.
SHORT = 4
MAX_STEPS = 8
GROUP = "WORDS_PER_GATE = 64"

# Each entry is (name, depth, text in the delay line, replacement).
OUTPUT = "assign o_data = words[WIDTH*(DEPTH+1)-1 -: WIDTH];"
WORDS = "words  = {shift, i_data};"
MOVE = "if (part_en) shift["
SEEDED_BUGS = [
    ("one_early", SHORT, OUTPUT, "assign o_data = words[WIDTH*DEPTH-1 -: WIDTH];"),
    (
        "one_late", SHORT, OUTPUT,
        "reg [WIDTH-1:0] late; always @(posedge clk) if (en) late <= words[WIDTH*(DEPTH+1)-1 -: WIDTH]; assign o_data = late;",
    ),
    ("ignores_gaps", SHORT, MOVE, "shift["),
    ("ignores_gaps_when_single", 1, MOVE, "shift["),
    ("never_moves_when_single", 1, MOVE, "if (~part_en) shift["),
    ("changes_during_gap", SHORT, OUTPUT, OUTPUT.replace("= ", "= ~en ? i_data : ")),
    (
        "swaps_words", SHORT, WORDS,
        "words = {shift[WIDTH*(DEPTH-1) +: WIDTH], shift[WIDTH*(DEPTH-2)-1:0], i_data, shift[WIDTH*(DEPTH-2) +: WIDTH]};",
    ),
    ("loses_top_bit", SHORT, WORDS, "words = {shift, 1'b0, i_data[WIDTH-2:0]};"),
    # Random data would almost never show this one.
    ("spoils_one_value", SHORT, WORDS, "words = {shift, i_data ^ (i_data == 32'h600dcafe)};"),
    ("second_part_ignores_gaps", SHORT, ".i_en(en)", ".i_en(en | first > 0)"),
]

# Each entry is what the solver must make happen, clock by clock, in a line of 4.
TAKE = {"en": 1}
GAP = {"en": 0}
SITUATIONS = {
    "back_to_back": [
        {**TAKE, "i_data": 11, "mark": 1}, {**TAKE, "i_data": 22}, {**TAKE, "i_data": 33}, {**TAKE, "i_data": 44},
        {**TAKE, "o_data": 11, "due": 1}, {**TAKE, "o_data": 22, "following": 0}, {**TAKE, "o_data": 33},
        {**TAKE, "o_data": 44},
    ],
    "gaps_everywhere": [
        {**GAP, "mark": 1}, {**TAKE, "i_data": 11, "mark": 1, "following": 0}, {**GAP, "i_data": 99, "following": 1},
        TAKE, GAP, GAP, TAKE, TAKE, {**GAP, "i_data": 99, "o_data": 11, "due": 1},
        {**GAP, "i_data": 98, "o_data": 11, "due": 1}, {**TAKE, "o_data": 11, "due": 1}, {**GAP, "following": 0},
    ],
    "follows_another_word_later": [
        {**TAKE, "mark": 1}, TAKE, TAKE, TAKE, {**TAKE, "due": 1}, {**TAKE, "i_data": 11, "mark": 1, "following": 0},
        TAKE, TAKE, TAKE, {"o_data": 11, "due": 1},
    ],
}


def solve(folder, options, source=None, depth=SHORT, width=DEFAULT_WIDTH, prepare="memory; simplemap; opt_clean;"):
    source = "".join([source or DELAY.read_text(), *(part.read_text() for part in PARTS)])
    # Plain gates make the longest proofs about three times as fast.
    return run_solver(folder, DELAY, {"WIDTH": width, "DEPTH": depth}, options, source=source, prepare=prepare)


def can_happen(folder, clocks, **design):
    return test_formal.can_happen(folder, clocks, solve=lambda *args: solve(*args, prepare="memory;", **design))


@pytest.mark.parametrize("depth,width", PROVEN)
def test_delay_returns_every_word_on_time(tmp_path, depth, width):
    goals = " ".join(f"-prove {name} 1" for name in PROPERTIES)
    log = solve(tmp_path, f"-tempinduct -maxsteps 1 {goals}", depth=depth, width=width)
    assert "Induction step proven: SUCCESS!" in log


@pytest.mark.parametrize("name,depth,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, depth, old, new):
    source = DELAY.read_text()
    assert source.count(old) == source.count(GROUP) == 1
    source = source.replace(GROUP, f"WORDS_PER_GATE = {SHORT // 2}")
    # Only the rule about the ports. The other could fail for a harmless change.
    options = f"-tempinduct-baseonly -maxsteps {MAX_STEPS} -prove word_ok 1"
    assert "base case: FAIL!" in solve(tmp_path, options, source=source.replace(old, new), depth=depth)


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert can_happen(tmp_path, SITUATIONS[name])


@pytest.mark.parametrize("depth", sorted({*DEPTHS, *REORDER_DEPTHS}))
def test_word_comes_due_after_exactly_depth_words(tmp_path, depth):
    """`word_ok` says nothing until a word is due, so show when that happens."""

    def is_due(clock):
        # What decides this is small, so the solver can go through every clock.
        log = solve(
            tmp_path, f"-seq {clock} -set en 1 -set-at 1 mark 1 -set-at {clock} due 1",
            depth=depth, prepare="memory; select w:due %ci*;",
        )
        assert ("model found:" in log) != ("no model found" in log)
        return "no model found" not in log

    # The word is accepted in clock 1, so clock N has seen N - 1 words accepted.
    assert is_due(depth + 1)
    assert not is_due(depth)
