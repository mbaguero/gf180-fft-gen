"""Prove that the handshake register never loses, repeats or reorders data.

`formal/slice_proof.v` says what the register must do. The SAT solver inside
Yosys proves it by induction, so it holds for any number of clocks and any
pattern of valid, ready, data and reset. The register's file is read as it is.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SLICE = ROOT / "rtl" / "gf180fft_slice.v"
PROPERTIES = ("offers_ok", "accepts_ok", "word_ok")

# The proof needs 3 steps. The slowest seeded bug below shows within 7.
MAX_STEPS = 10

# Each entry is (name, property that must fail, text in the register, replacement).
SEEDED_BUGS = [
    ("ignores_receiver", "offers_ok", "~o_valid | o_ready", "1'b1"),
    ("loses_spare", "offers_ok", "o_valid <= full | take", "o_valid <= take"),
    ("repeats_word", "offers_ok", "~step & (full | take)", "full ? ~step : take"),
    ("reset_keeps_word", "offers_ok", "            o_valid <= 1'b0;\n", ""),
    ("never_stops_sender", "accepts_ok", "i_ready <= ~next_full", "i_ready <= 1'b1"),
    ("half_speed", "accepts_ok", "i_ready <= ~next_full", "i_ready <= ~next_full & ~take"),
    ("ready_during_reset", "accepts_ok", "i_ready <= 1'b0", "i_ready <= 1'b1"),
    ("forgets_spare", "word_ok", "full ? spare : i_data", "i_data"),
    ("overwrites_spare", "word_ok", "if (take & ~step) spare", "if (i_valid & ~step) spare"),
    ("keeps_old_word", "word_ok", "step & (full | take)) o_data", "step & take) o_data"),
    ("changes_during_stall", "word_ok", "if (step & (full | take)) o_data", "if (full | take) o_data"),
    (
        "swaps_words", "word_ok",
        "if (take & ~step) spare <= i_data;\n        if (step & (full | take)) o_data <=",
        "if (take & ~step) spare <= o_data;\n        if (take | (step & full)) o_data <=",
    ),
    # Random data would almost never show this one.
    ("spoils_one_value", "word_ok", "full ? spare : i_data", "full ? spare ^ (spare == 32'h600dcafe) : i_data"),
]

# Each entry is what the solver must make happen, clock by clock. The proof
# would say nothing about a situation that can't occur in it.
RESET = {"rst": 1}
FILL = [
    RESET,
    {"rst": 0, "after_reset": 1, "i_valid": 1, "i_ready": 0},
    {"rst": 0, "accept": 1, "o_ready": 0, "held": 0},
    {"rst": 0, "accept": 1, "o_ready": 0, "held": 1, "mark": 1},
]
STALL = {"rst": 0, "held": 2, "i_valid": 1, "i_ready": 0, "o_ready": 0, "following": 1, "ahead": 1}
FLOW = {"rst": 0, "accept": 1, "deliver": 1, "held": 1}
SITUATIONS = {
    "stalled_while_full_then_drained": [
        *FILL, STALL, STALL, STALL,
        {"rst": 0, "deliver": 1, "held": 2, "ahead": 1},
        {"rst": 0, "deliver": 1, "held": 1, "ahead": 0, "following": 1, "i_valid": 0},
        {"rst": 0, "held": 0, "o_valid": 0},
    ],
    "back_to_back": [RESET, {"rst": 0}, {"rst": 0, "accept": 1, "deliver": 0}, FLOW, FLOW, FLOW, FLOW],
    "back_to_back_after_a_stall": [*FILL, STALL, {"rst": 0, "deliver": 1, "held": 2}, FLOW, FLOW, FLOW],
    "reset_while_full": [*FILL, {**STALL, "rst": 1}, {"rst": 0, "held": 0}, {"rst": 0, "accept": 1}, FLOW],
}


def run_solver(folder, design, parameters, options, source=None, prepare=""):
    """Run Yosys's solver on the proof of one file in `rtl` and return its log."""
    top = design.stem.replace("gf180fft_", "") + "_proof"
    (folder / "design.v").write_text(source or design.read_text())
    shutil.copy(ROOT / "formal" / f"{top}.v", folder)
    values = "".join(f" -chparam {name} {value}" for name, value in parameters.items())
    result = subprocess.run(
        ["yowasp-yosys", "-p", f"read_verilog design.v {top}.v; "
         f"hierarchy -check -top {top}{values}; proc; flatten; {prepare} sat {options}"],
        cwd=folder, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def solve(folder, options, register=None, width=32):
    return run_solver(folder, SLICE, {"WIDTH": width}, options, source=register)


def prove(folder, properties, **design):
    goals = " ".join(f"-prove {name} 1" for name in properties)
    return solve(folder, f"-tempinduct -maxsteps {MAX_STEPS} {goals}", **design)


def can_happen(folder, clocks, solve=solve):
    goals = " ".join(
        f"-set-at {number} {name} {value}" for number, clock in enumerate(clocks, 1) for name, value in clock.items()
    )
    log = solve(folder, f"-seq {len(clocks)} {goals}")
    found = "SAT solving finished - model found" in log
    assert found != ("SAT solving finished - no model found" in log)
    return found


# A register holds one complex sample of 8 to 24 bits in each part.
@pytest.mark.parametrize("width", range(16, 49, 2))
def test_register_keeps_every_word_in_order(tmp_path, width):
    assert "Induction step proven: SUCCESS!" in prove(tmp_path, PROPERTIES, width=width)


@pytest.mark.parametrize("name,broken,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_has_a_counterexample(tmp_path, name, broken, old, new):
    source = SLICE.read_text()
    assert source.count(old) == 1
    log = prove(tmp_path, [broken], register=source.replace(old, new))
    # A real sequence of clocks from power-up, not just a proof that got stuck.
    assert "model found for base case: FAIL!" in log


@pytest.mark.parametrize("name", SITUATIONS)
def test_proof_covers(tmp_path, name):
    assert can_happen(tmp_path, SITUATIONS[name])


def test_a_third_word_never_fits(tmp_path):
    assert not can_happen(tmp_path, [*FILL, {**STALL, "i_ready": 1}])
