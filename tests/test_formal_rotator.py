"""Prove that the rotator gives exact products, rounded, and never loses a sample.

The files `formal/round_proof.v` and `formal/rotator_proof.v` say what must hold.
The Verilog is read as it is.

- The rounding is proven for every input at every sample width.
- For the whole rotator, the solver goes through every input of the first clocks,
  with any pattern of valid, ready and reset. It can't handle large multipliers,
  so the samples have 3 bits in each part and the factors 4. The simulations use
  the real widths.
"""

import pytest
import test_formal
from test_formal import ROOT, run_solver

ROUND = ROOT / "rtl" / "gf180fft_round.v"
ROTATOR = ROOT / "rtl" / "gf180fft_rotator.v"
MULTIPLIER = ROOT / "rtl" / "gf180fft_mul.v"

# Each entry is (name, text in the rounding, replacement).
ROUNDING_BUGS = [
    ("rounds_half_up", "up[0] & (i_rest | ~i_half)", "up[0]"),
    ("rounds_half_down", "{{(WIDTH - 1){1'b0}}, i_half}", "{{(WIDTH - 1){1'b0}}, i_half & i_rest}"),
    ("truncates", "{{(WIDTH - 1){1'b0}}, i_half}", "{WIDTH{1'b0}}"),
    ("drops_carry", "{{(WIDTH - 1){1'b0}}, i_carry}", "{WIDTH{1'b0}}"),
    ("overflows_after_rounding", "+ {1'b0, reaches}", "+ 2'b00"),
    ("counts_half_only_with_carry", "i_whole[0] ? i_carry | i_half", "i_whole[0] ? i_carry"),
    ("wraps", "(top[1] == top[0]) ? even", "1'b1 ? even"),
    ("saturates_to_wrong_end", "{i_whole[WIDTH], {(WIDTH - 1){~i_whole[WIDTH]}}}", "{~i_whole[WIDTH], {(WIDTH - 1){i_whole[WIDTH]}}}"),
]

# The first clock can only be a reset. A sample that goes in right after it comes
# out six clocks later. The rules about samples need far more clocks than the one
# about products, because a bug at the input shows six clocks later at the output.
CLOCKS = {"offers_ok": 20, "arrives_ok": 20, "index_ok": 20, "value_ok": 11}

# Each entry is (name, property that must fail, text in the rotator, replacement).
ROTATOR_BUGS = [
    ("repeats_a_sample", "offers_ok", "take        = i_valid & i_ready", "take        = i_valid"),
    ("invents_a_result", "arrives_ok", "if (clamp_ready) o_valid", "if (sum_ready) o_valid"),
    ("loses_a_sample", "arrives_ok", "assign i_ready = clamp_ready", "assign i_ready = 1'b1"),
    ("loses_a_product", "arrives_ok", "if (sum_ready)   sum_valid", "if (clamp_ready & ~sum_valid) sum_valid"),
    ("counts_during_stalls", "index_ok", "if (take) begin", "if (i_valid) begin"),
    ("looks_up_too_late", "value_ok", "o_index   <= {{(INDEX_WIDTH - 1){1'b0}}, 1'b1}", "o_index   <= {INDEX_WIDTH{1'b0}}"),
    ("starts_with_an_old_factor", "value_ok", "            w_re      <= {2'b01, {FRACTION{1'b0}}};\n", ""),
    ("overwrites_a_sum", "value_ok", "if (sum_ready & (&product_valid))", "if (&product_valid)"),
    ("overwrites_a_result", "value_ok", "if (clamp_ready & sum_valid)", "if (sum_valid)"),
    ("conjugates", "value_ok", "+ ~im_part[TOP:FRACTION]", "+ im_part[TOP:FRACTION]"),
    ("forgets_borrow", "value_ok", "{{FRACTION{1'b0}}, 1'b1}", "{(FRACTION + 1){1'b0}}"),
    ("swaps_half_and_carry", "value_ok", "{carry_im, half_im} <=", "{half_im, carry_im} <="),
    ("ignores_sign_of_sample", "value_ok", "{i_re[WIDTH-1], i_re} + {i_im", "{1'b0, i_re} + {i_im"),
]

# Each entry is what the solver must make happen, clock by clock. The proof
# would say nothing about a situation that can't occur in it.
RESET, RUN = {"rst": 1}, {"rst": 0, "o_ready": 1}
FOLLOW = {**RUN, "accept": 1, "mark": 1, "fits": 1}
SITUATIONS = {
    "straight_through": [
        RESET, {**FOLLOW, "i_re": 3, "i_im": 0, "w_re": 4, "w_im": 0}, RUN, RUN, RUN, RUN, RUN,
        {**RUN, "deliver": 1, "ahead": 0, "o_re": 3, "o_im": 0},
    ],
    "saturates": [
        RESET, {**RUN, "accept": 1}, {**FOLLOW, "i_re": 3, "i_im": 5, "w_re": 3, "w_im": 3}, RUN, RUN, RUN, RUN, RUN,
        {**RUN, "deliver": 1, "ahead": 0, "o_re": 3},
    ],
    "stalls_with_a_sample_behind": [
        RESET, {**RUN, "accept": 1}, FOLLOW, RUN, RUN, RUN, RUN,
        {"rst": 0, "o_valid": 1, "o_ready": 0, "i_valid": 1, "i_ready": 0, "held": 2, "ahead": 1},
        {**RUN, "deliver": 1, "accept": 1, "ahead": 1}, {**RUN, "deliver": 1, "ahead": 0},
    ],
    "full_and_stalled": [
        RESET, *[{**RUN, "accept": 1}] * 6, *[{"rst": 0, "o_ready": 0, "i_valid": 1, "accept": 0, "held": 6}] * 3,
        {**RUN, "accept": 1, "deliver": 1, "held": 6},
    ],
    "reset_while_busy": [
        RESET, FOLLOW, RUN, RUN, {"rst": 1, "held": 1}, {**RUN, "held": 0, "o_index": 1}, RUN, {**RUN, "o_valid": 0},
    ],
}


def prove_rounding(folder, width, source=None):
    return run_solver(folder, ROUND, {"WIDTH": width}, "-prove result_ok 1", source=source)


def solve(folder, options, rotator=None):
    source = "".join([rotator or ROTATOR.read_text(), MULTIPLIER.read_text(), ROUND.read_text()])
    # Fewer and narrower operations make the longest proof almost twice as fast.
    return run_solver(folder, ROTATOR, {}, options, source=source, prepare="opt; wreduce; share; opt -full;")


def go_through(folder, name, **design):
    return solve(folder, f"-tempinduct-baseonly -maxsteps {CLOCKS[name]} -prove {name} 1", **design)


@pytest.mark.parametrize("width", range(8, 25))
def test_rounding_is_right_for_every_input(tmp_path, width):
    assert "SAT proof finished - no model found: SUCCESS!" in prove_rounding(tmp_path, width)


@pytest.mark.parametrize("name,old,new", ROUNDING_BUGS, ids=[bug[0] for bug in ROUNDING_BUGS])
def test_seeded_rounding_bug_has_a_counterexample(tmp_path, name, old, new):
    source = ROUND.read_text()
    assert source.count(old) == 1
    assert "SAT proof finished - model found: FAIL!" in prove_rounding(tmp_path, 16, source=source.replace(old, new))


@pytest.mark.parametrize("name", CLOCKS)
def test_rotator_keeps_every_promise(tmp_path, name):
    assert f"proved base case for {CLOCKS[name]} steps: SUCCESS!" in go_through(tmp_path, name)


@pytest.mark.parametrize("name,broken,old,new", ROTATOR_BUGS, ids=[bug[0] for bug in ROTATOR_BUGS])
def test_seeded_rotator_bug_has_a_counterexample(tmp_path, name, broken, old, new):
    source = ROTATOR.read_text()
    assert source.count(old) == 1
    assert "base case: FAIL!" in go_through(tmp_path, broken, rotator=source.replace(old, new))


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert test_formal.can_happen(tmp_path, SITUATIONS[name], solve=solve)
