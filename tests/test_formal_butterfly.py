"""Prove that a butterfly stage gives the right sums and differences, whatever the stalls.

`formal/butterfly_proof.v` says what must hold. The solver goes through every
input of the first clocks, with any pattern of valid, ready and reset. The
Verilog is read as it is, but for the delay line, which `formal/delay_model.v`
stands in for.

- Stages that delay by one sample are proven for every sample at every width.
- The order of the results is also proven for stages that delay by two samples.
  Those samples have 3 bits in each part, which makes the proof much faster.

`test_formal_delay.py` and `test_formal_latch_delay.py` prove the delay lines of
every length on their own.
"""

import pytest
import test_formal
from test_formal import ROOT, SLICE, run_solver

BUTTERFLY = ROOT / "rtl" / "gf180fft_butterfly.v"
DELAY = ROOT / "formal" / "delay_model.v"
PROPERTIES = ("offers_ok", "accepts_ok", "value_ok")

ONE_SAMPLE = {"WIDTH": 16, "LOG2_DEPTH": 0, "ROTATE": 1}
TWO_SAMPLES = {"WIDTH": 3, "LOG2_DEPTH": 1, "ROTATE": 1}

# After a reset and one more clock, the last kind of result comes after five
# samples for a delay of one sample, and after nine for two. The longer proof
# leaves time for two stalls.
CLOCKS = {0: 8, 1: 14}

# Each entry is (name, stage, property that must fail, text in the butterfly, replacement).
SEEDED_BUGS = [
    ("offers_too_early", TWO_SAMPLES, "offers_ok", "i_valid & (primed | second_half)", "i_valid"),
    ("skips_differences", TWO_SAMPLES, "offers_ok", "primed <= primed | second_half", "primed <= second_half"),
    ("reset_keeps_output_on", TWO_SAMPLES, "offers_ok", "            primed <= 1'b0;\n", ""),
    ("counts_during_stalls", TWO_SAMPLES, "offers_ok", "else if (take)", "else if (i_valid)"),
    ("ignores_receiver", TWO_SAMPLES, "accepts_ok", ".o_ready(o_ready)", ".o_ready(1'b1)"),
    ("reset_keeps_position", TWO_SAMPLES, "value_ok", "            count  <= {COUNT_WIDTH{1'b0}};\n", ""),
    ("stores_during_stalls", TWO_SAMPLES, "value_ok", ".en    (take)", ".en    (i_valid)"),
    ("never_turns", TWO_SAMPLES, "value_ok", "(ROTATE != 0) && count[COUNT_WIDTH-1]", "1'b0"),
    ("turns_every_block", TWO_SAMPLES, "value_ok", "(ROTATE != 0) && count[COUNT_WIDTH-1]", "ROTATE != 0"),
    ("turns_the_wrong_way", TWO_SAMPLES, "value_ok", "straight ? plus_im : minus_im", "plus_im"),
    ("never_swaps_im", TWO_SAMPLES, "value_ok", "turn_copy <= turn", "turn_copy <= 1'b0"),
    ("swaps_the_results", TWO_SAMPLES, "value_ok", "second_half ? {plus_re", "~second_half ? {plus_re"),
    ("sum_rounds_half_up", ONE_SAMPLE, "value_ok", "half_sum = {x[WIDTH:2], x[1] & x[0]}", "half_sum = x[WIDTH:1]"),
    ("difference_wraps", ONE_SAMPLE, "value_ok", "a == LARGEST && b == ~LARGEST", "1'b0"),
    ("difference_limits_too_much", ONE_SAMPLE, "value_ok", "a == LARGEST && b == ~LARGEST", "a == LARGEST"),
    # Random samples would almost never show this one.
    ("spoils_one_sum", ONE_SAMPLE, "value_ok", "x[1] & x[0]};\n        end\n    endfunction\n\n    // The largest",
     "x[1] & x[0]} ^ (a == 16'h600d && b == 16'hcafe);\n        end\n    endfunction\n\n    // The largest"),
]

# Each entry is what the solver must make happen, clock by clock, with a delay
# of one sample of 3 bits. The proof would say nothing about a situation that
# can't occur in it.
START = [{"rst": 1}, {"rst": 0, "i_ready": 0}]
RUN = {"rst": 0, "o_ready": 1, "accept": 1}
SITUATIONS = {
    # The samples are 3, -4, 0 and 2. The first difference is 3.5, which would
    # round to 4. In the second block, 2 turns into -2j.
    "all_four_kinds_of_results": [
        *START, {**RUN, "i_re": 3, "i_im": 0}, {**RUN, "i_re": 4, "i_im": 0},
        {**RUN, "i_re": 0, "i_im": 0, "deliver": 1, "o_re": 0, "o_im": 0},
        {**RUN, "i_re": 2, "i_im": 0, "deliver": 1, "o_re": 3, "o_im": 0},
        {**RUN, "mark": 1, "creates": 1, "deliver": 1, "o_re": 0, "o_im": 7},
        {**RUN, "following": 1, "ahead": 0, "deliver": 1, "o_re": 0, "o_im": 1},
    ],
    "full_and_stalled_then_drained": [
        *START, RUN, *[{**RUN, "o_ready": 0}] * 2, *[{"rst": 0, "o_ready": 0, "i_valid": 1, "i_ready": 0, "held": 2}] * 3,
        {"rst": 0, "deliver": 1, "held": 2}, {"rst": 0, "deliver": 1, "held": 1, "i_valid": 0}, {"rst": 0, "held": 0},
    ],
    "reset_inside_a_block": [
        *START, RUN, RUN, {**RUN, "rst": 1, "place": 2}, {"rst": 0, "i_ready": 0}, {**RUN, "place": 0}, {**RUN, "place": 1},
    ],
}


def solve(folder, options, butterfly=None, **values):
    others = "".join(file.read_text() for file in (DELAY, SLICE))
    source = (butterfly or BUTTERFLY.read_text()) + others
    return run_solver(folder, BUTTERFLY, values, options, source=source, prepare="opt; wreduce; share; opt -full;")


def go_through(folder, properties, **design):
    goals = " ".join(f"-prove {name} 1" for name in properties)
    return solve(folder, f"-tempinduct-baseonly -maxsteps {CLOCKS[design['LOG2_DEPTH']]} {goals}", **design)


@pytest.mark.parametrize("width", range(8, 25))
def test_stage_is_right_for_every_sample(tmp_path, width):
    assert "steps: SUCCESS!" in go_through(tmp_path, PROPERTIES, **{**ONE_SAMPLE, "WIDTH": width})


@pytest.mark.parametrize("rotate", [0, 1])
def test_stage_keeps_the_order_of_results(tmp_path, rotate):
    assert "steps: SUCCESS!" in go_through(tmp_path, PROPERTIES, **{**TWO_SAMPLES, "ROTATE": rotate})


@pytest.mark.parametrize("name,stage,broken,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, stage, broken, old, new):
    source = BUTTERFLY.read_text()
    assert source.count(old) == 1
    assert "base case: FAIL!" in go_through(tmp_path, [broken], butterfly=source.replace(old, new), **stage)


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    def solve_small(folder, options):
        return solve(folder, options, **{**ONE_SAMPLE, "WIDTH": 3})

    assert test_formal.can_happen(tmp_path, SITUATIONS[name], solve=solve_small)
