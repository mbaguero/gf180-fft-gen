"""Prove that a delay line made of latches returns each word after exactly DEPTH accepted words.

`formal/latch_delay_proof.v` says what the delay line must do. The proof is by
induction, like the one in `test_formal.py`, so it holds for any number of
clocks, any data and any pattern of `en` and `rst`. The delay line's files are
read as they are.
"""

import pytest
import test_formal
from gf180fft.generate import plan_stages, reorder_delays
from gf180fft.latches import SHORTEST, lanes_and_stages
from model.fft import Config
from test_formal import ROOT, run_solver

DELAY = ROOT / "rtl" / "gf180fft_latch_delay.v"
GATE = ROOT / "rtl" / "gf180fft_clock_gate.v"
ENABLE = ROOT / "rtl" / "gf180fft_enable.v"
PROPERTIES = ("word_ok", "open_ok", "stay_ok", "turn_ok", "place_ok")

SIZES = (16, 32, 64, 128, 256, 512, 1024)
STAGE_DEPTHS = sorted({
    1 << stage[1] for points in SIZES for stage in plan_stages(points)
    if stage[0] == "butterfly" and 1 << stage[1] >= SHORTEST
})
REORDER_DEPTHS = sorted({
    depth for points in SIZES for depth in reorder_delays(Config(points, natural_order=True)) if depth >= SHORTEST
} - {*STAGE_DEPTHS})

# Every width of a complex sample. The solver takes a few seconds for 64 words
# and two minutes for 512, so the longer lines are proven at the default width only.
WIDTHS = [2 * width for width in range(8, 25)]
DEFAULT_WIDTH = 32
LONGEST_AT_EVERY_WIDTH = 64
PROVEN = [
    (depth, width) for depth in STAGE_DEPTHS for width in WIDTHS
    if depth <= LONGEST_AT_EVERY_WIDTH or width == DEFAULT_WIDTH
] + [(depth, DEFAULT_WIDTH) for depth in REORDER_DEPTHS]

# The bugs below are seeded in a short line, with 3 lanes of 2 stages. Each step
# is half a clock, and the slowest bug takes 14 to show.
SHORT = 5
MAX_STEPS = 16

# Each entry is (name, property that must fail, text in the delay line or its clock gate, replacement).
SEEDED_BUGS = [
    ("turn_ignores_gaps", "word_ok", "else if (en) turn", "else turn"),
    ("output_ignores_gaps", "word_ok", "if (en) o_data", "o_data"),
    ("reset_keeps_turn", "word_ok", "if (rst)     turn <= {{(LANES - 1){1'b0}}, 1'b1};\n        else if", "if"),
    ("one_early", "word_ok", "turn[(lane + DEPTH - 1) % LANES]", "turn[(lane + DEPTH) % LANES]"),
    ("one_late", "word_ok", "turn[(lane + DEPTH - 1) % LANES]", "turn[(lane + DEPTH - 2) % LANES]"),
    ("one_stage_fewer", "word_ok", "(DEPTH + LANES - 3) / (LANES - 1);", "(DEPTH + LANES - 3) / (LANES - 1) - 1;"),
    ("one_stage_more", "word_ok", "(DEPTH + LANES - 3) / (LANES - 1);", "(DEPTH + LANES - 3) / (LANES - 1) + 1;"),
    ("words_slip_through", "word_ok", "STAGES * LANES - stage", "STAGES * LANES"),
    ("word_leaves_too_late", "stay_ok", "STAGES * LANES - stage", "STAGES * LANES + stage"),
    ("two_words_leave", "word_ok", "{WIDTH{last}}", "{WIDTH{1'b1}}"),
    ("loses_top_bit", "word_ok", "latest <= i_data;", "latest <= {1'b0, i_data[WIDTH-2:0]};"),
    # Random data would almost never show this one.
    ("spoils_one_value", "word_ok", "latest <= i_data;", "latest <= i_data ^ (i_data == 32'h600dcafe);"),
    ("every_lane_opens", "open_ok", "en & turn[lane]", "en"),
    ("opens_in_the_second_half", "open_ok", "o_clk = clk & open", "o_clk = ~clk & open"),
    ("gate_follows_its_enable", "word_ok", "if (~clk) open = i_en", "open = i_en"),
]

# Each entry is what the solver must make happen, clock by clock, in a line of 5.
RESET = {"rst": 1}
TAKE = {"rst": 0, "en": 1}
GAP = {"rst": 0, "en": 0}
SITUATIONS = {
    "back_to_back": [
        RESET, {**TAKE, "i_data": 11, "mark": 1}, {**TAKE, "i_data": 22}, {**TAKE, "i_data": 33}, {**TAKE, "i_data": 44},
        {**TAKE, "i_data": 55, "due": 0}, {**TAKE, "o_data": 11, "due": 1}, {**TAKE, "o_data": 22, "following": 0},
        {**TAKE, "o_data": 33}, {**TAKE, "o_data": 44}, {**TAKE, "o_data": 55},
    ],
    "gaps_everywhere": [
        RESET, {**GAP, "mark": 1}, {**TAKE, "i_data": 11, "mark": 1, "following": 0}, {**GAP, "i_data": 99, "following": 1},
        TAKE, GAP, GAP, TAKE, TAKE, GAP, TAKE, {**GAP, "i_data": 99, "o_data": 11, "due": 1},
        {**GAP, "i_data": 98, "o_data": 11, "due": 1}, {**TAKE, "o_data": 11, "due": 1}, {**GAP, "following": 0},
    ],
    "starts_in_another_lane": [
        RESET, TAKE, TAKE, {**TAKE, "i_data": 11, "mark": 1, "kind": 2}, TAKE, TAKE, TAKE, {**TAKE, "stage": 1, "due": 0},
        {"o_data": 11, "due": 1},
    ],
    "reset_on_the_way": [
        RESET, {**TAKE, "mark": 1}, TAKE, {**TAKE, "rst": 1, "following": 1},
        {**TAKE, "i_data": 11, "mark": 1, "following": 0}, TAKE, TAKE, TAKE, {**TAKE, "due": 0}, {"o_data": 11, "due": 1},
    ],
}


def solve(folder, options, source=None, depth=SHORT, width=DEFAULT_WIDTH, prepare="simplemap; opt_clean;"):
    lanes, stages = lanes_and_stages(depth)
    words = [
        [rf"\u_delay.g_lane[{(kind + stage) % lanes}].g_stage[{stage}].word " for stage in range(stages)]
        for kind in range(lanes)
    ]
    lines = [f"(* hierconn *) wire [WIDTH-1:0] {name};" for names in words for name in names]
    lines += [f"assign latches[{kind}] = {{{', '.join(reversed(names))}}};" for kind, names in enumerate(words)]
    (folder / "latches.v").write_text("\n".join(lines) + "\n")
    return run_solver(
        folder, DELAY, {"WIDTH": width, "DEPTH": depth, "LANES": lanes, "STAGES": stages}, options,
        source=source or DELAY.read_text() + GATE.read_text() + ENABLE.read_text(), prepare=f"memory; clk2fflogic; {prepare}",
    )


@pytest.mark.parametrize("depth,width", PROVEN)
def test_delay_returns_every_word_on_time(tmp_path, depth, width):
    goals = " ".join(f"-prove {name} 1" for name in PROPERTIES)
    log = solve(tmp_path, f"-tempinduct -maxsteps 1 {goals}", depth=depth, width=width)
    assert "Induction step proven: SUCCESS!" in log


@pytest.mark.parametrize("name,broken,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, broken, old, new):
    source = DELAY.read_text() + GATE.read_text()
    assert source.count(old) == 1
    # Only the rules about behavior. The other two could fail for a harmless change.
    options = f"-tempinduct-baseonly -maxsteps {MAX_STEPS} -prove {broken} 1"
    assert "base case: FAIL!" in solve(tmp_path, options, source=source.replace(old, new))


def in_half_clocks(clocks):
    """Say what must hold just before each rising edge, which is in every other step."""
    return [step for clock in clocks for step in (clock, {})]


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert test_formal.can_happen(tmp_path, in_half_clocks(SITUATIONS[name]), solve=solve)


@pytest.mark.parametrize("depth", [*STAGE_DEPTHS, *REORDER_DEPTHS])
def test_word_comes_due_after_exactly_depth_words(tmp_path, depth):
    """`word_ok` says nothing until a word is due, so show when that happens."""

    def is_due(clock):
        # What decides this is small, so the solver can go through every clock.
        clocks = [RESET, {**TAKE, "mark": 1}, *[TAKE] * (clock - 3), {**TAKE, "due": 1}]
        return test_formal.can_happen(
            tmp_path, in_half_clocks(clocks),
            solve=lambda *args: solve(*args, depth=depth, prepare="select w:due %ci*;"),
        )

    # Clock 1 is the reset and clock 2 accepts the word, so clock N has seen N - 2 words accepted.
    assert is_due(depth + 2)
    assert not is_due(depth + 1)
