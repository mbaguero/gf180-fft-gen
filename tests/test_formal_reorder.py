"""Prove that the natural order stage puts every result in its right place.

`formal/reorder_proof.v` says what must hold. The SAT solver inside Yosys proves
it by induction, so it holds for any number of clocks and any pattern of valid,
ready, data and reset. The Verilog is read as it is, but for the delay lines.
`formal/delay_model.v` stands in for them, and `test_formal_delay.py` and
`test_formal_latch_delay.py` prove the real ones.
"""

import pytest
import test_formal
from test_formal import ROOT, SLICE, run_solver

REORDER = ROOT / "rtl" / "gf180fft_reorder.v"
PARTS = [ROOT / "formal" / "delay_model.v", SLICE]
PROPERTIES = ("offers_ok", "accepts_ok", "result_ok", "inside_ok")

# Each entry is (name, property that must fail, text in the stage, replacement).
SEEDED_BUGS = [
    ("starts_too_late", "offers_ok", "DELAY[LOG2_POINTS-1:0] - 1'b1", "DELAY[LOG2_POINTS-1:0]"),
    ("starts_at_once", "offers_ok", "primed | (count == LAST)", "1'b1"),
    ("offers_during_gaps", "offers_ok", ".i_valid(i_valid & primed)", ".i_valid(primed)"),
    ("reset_keeps_results", "offers_ok", "            primed <= 1'b0;\n", ""),
    ("reset_keeps_place", "result_ok", "            count  <= {LOG2_POINTS{1'b0}};\n", ""),
    ("counts_during_stalls", "result_ok", "else if (take) begin", "else if (i_valid) begin"),
    ("moves_during_gaps", "result_ok", ".en    (take)", ".en    (i_ready)"),
    ("moves_during_stalls", "result_ok", ".en    (take)", ".en    (i_valid)"),
    ("skips_wrong_samples", "result_ok", "== (ONE << HIGH);", "== (ONE << LOW);"),
    ("skips_too_many", "result_ok", "(position & ((ONE << HIGH) | (ONE << LOW)))", "(position & (ONE << HIGH))"),
    ("never_goes_twice", "result_ok", "skip ? stored : in)", "in)"),
    ("forgets_earlier_swaps", "result_ok", "count[HIGH:0] + OFFSET", "count[HIGH:0]"),
    ("swaps_parts", "result_ok", "assign in = {i_re, i_im}", "assign in = {i_im, i_re}"),
]

# What the solver must make happen with frames of 8 samples, clock by clock. The
# proof would say nothing about a situation that can't occur in it. The first
# result is due with the fourth sample.
RESET, WAIT = {"rst": 1}, {"rst": 0, "i_ready": 0}
IN = {"rst": 0, "accept": 1, "o_ready": 1}
SITUATIONS = {
    # The second sample is the fifth result, and goes through the line twice.
    "the_longest_way": [
        RESET, WAIT, IN, {**IN, "mark": 1, "place": 1}, *[IN] * 5, {**IN, "ahead": 1},
        {**IN, "following": 1, "ahead": 0, "deliver": 1, "path": 6},
    ],
    # The fifth sample is the second result, and leaves at once.
    "the_shortest_way": [
        RESET, WAIT, *[IN] * 4, {**IN, "mark": 1, "place": 4}, {**IN, "following": 1, "ahead": 0, "deliver": 1, "path": 0},
    ],
    "gaps_and_stalls": [
        RESET, WAIT, IN, {**IN, "mark": 1}, IN, {"rst": 0, "accept": 0}, IN, {**IN, "o_ready": 0},
        *[{"rst": 0, "i_valid": 1, "i_ready": 0, "o_ready": 0, "waiting": 2, "following": 1}] * 2,
        {"rst": 0, "i_ready": 0, "deliver": 1}, IN, {"rst": 0, "accept": 0, "deliver": 1}, IN, IN,
        {"rst": 0, "following": 1, "ahead": 0, "deliver": 1},
    ],
    "a_later_frame": [
        RESET, WAIT, *[IN] * 9, {**IN, "mark": 1, "place": 1}, *[IN] * 6, {**IN, "following": 1, "ahead": 0, "deliver": 1},
    ],
    "reset_while_busy": [
        RESET, WAIT, *[IN] * 3, {**IN, "mark": 1}, {"rst": 1, "following": 1, "o_valid": 1},
        {**WAIT, "following": 0, "o_valid": 0}, *[{**IN, "o_valid": 0}] * 4, {**IN, "o_valid": 1},
    ],
}


def solve(folder, options, reorder=None, log2_points=3, width=1):
    source = "".join([reorder or REORDER.read_text(), *(part.read_text() for part in PARTS)])
    parameters = {"LOG2_POINTS": log2_points, "WIDTH": width}
    return run_solver(folder, REORDER, parameters, options, source=source, prepare="opt -full;")


# All bits of a sample take the same way, so one in each part is enough.
@pytest.mark.parametrize("log2_points,width", [*((size, 1) for size in range(2, 11)), (6, 16)])
def test_every_result_comes_out_in_its_place(tmp_path, log2_points, width):
    goals = " ".join(f"-prove {name} 1" for name in PROPERTIES)
    log = solve(tmp_path, f"-tempinduct -maxsteps 2 {goals}", log2_points=log2_points, width=width)
    assert "Induction step proven: SUCCESS!" in log


@pytest.mark.parametrize("name,broken,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, broken, old, new):
    source = REORDER.read_text()
    assert source.count(old) == 1
    # A real sequence of clocks from power-up. 16 points are the fewest with two swaps.
    options = f"-tempinduct-baseonly -maxsteps 30 -prove {broken} 1"
    assert "base case: FAIL!" in solve(tmp_path, options, reorder=source.replace(old, new), log2_points=4)


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert test_formal.can_happen(tmp_path, SITUATIONS[name], solve=solve)
