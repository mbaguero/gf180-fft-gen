"""Compare the twiddle factors that the Verilog finds with those of the reference model, for every size and width."""

import re
import subprocess
from pathlib import Path

import pytest
from gf180fft.generate import sincos_module
from model.fft import twiddle_table

ROOT = Path(__file__).resolve().parent.parent
TWIDDLE = ROOT / "rtl" / "gf180fft_twiddle.v"
BENCH = ROOT / "tests" / "twiddle_bench.v"

# Each entry is (name, text in the module, replacement).
SEEDED_BUGS = [
    ("comes_too_late", "2'd2}", "2'd1}"),
    ("comes_too_early", "2'd2}", "2'd3}"),
    ("ignores_pauses", "else if (i_next)", "else"),
    ("swaps_quarters", "assign {quarters, rest} = once + twice", "assign {quarters, rest} = (once << 1) + (twice >> 1)"),
    ("forgets_third_quarter", "assign {quarters, rest} = once + twice", "assign {quarters, rest} = once | twice"),
    ("never_counts_back", "back ? -rest : rest", "rest"),
    ("counts_back_one_too_far", "back ? -rest : rest", "back ? ~rest : rest"),
    ("never_swaps_beyond_an_eighth", "back ^ quarters[0]", "quarters[0]"),
    ("never_swaps_in_second_quarter", "back ^ quarters[0]", "back"),
    ("re_turns_positive_again", "quarters != 2'd0", "quarters[0]"),
    ("im_stays_negative", "quarters != 2'd2", "1'b1"),
    ("negates_re_by_inverting", "minus_re ? -size_re", "minus_re ? ~size_re"),
    ("negates_im_by_inverting", "minus_im ? -size_im", "minus_im ? ~size_im"),
    ("swaps_re_too_early", "<= swap_next ? i_sin : i_cos", "<= back ^ quarters[0] ? i_sin : i_cos"),
    ("swaps_im_too_early", "<= swap_next ? i_cos : i_sin", "<= back ^ quarters[0] ? i_cos : i_sin"),
    ("signs_come_too_early", "minus_im      <= minus_im_next;", "minus_im      <= quarters != 2'd2;"),
    ("reset_keeps_index", "            index         <= {{REST{1'b0}}, 2'd2};\n", ""),
    ("reset_keeps_entry", "            o_entry       <= {REST{1'b0}};\n", ""),
    ("reset_keeps_re", "            size_re       <= {2'b01, {(WIDTH - 2){1'b0}}};\n", ""),
    ("reset_keeps_im", "            size_im       <= {WIDTH{1'b0}};\n", ""),
    ("reset_keeps_sign", "            minus_re      <= 1'b0;\n", ""),
    ("reset_keeps_sign_on_its_way", "            minus_re_next <= 1'b0;\n", ""),
    ("reset_keeps_order_on_its_way", "            swap_next     <= 1'b0;\n", ""),
]


def run_bench(folder, size, width, table=None, twiddle=None):
    """Return (factors compared, lines that report a problem)."""
    mask = (1 << width) - 1
    factors = [f"{(re & mask) << width | im & mask:x}\n" for re, im in twiddle_table(size, width)]
    (folder / "factors.hex").write_text("".join(factors))
    (folder / "sincos.v").write_text(table or sincos_module("sincos", size, width))
    (folder / "twiddle.v").write_text(twiddle or TWIDDLE.read_text())
    subprocess.run(
        ["iverilog", "-g2005", "-s", BENCH.stem, f"-P{BENCH.stem}.WIDTH={width}",
         f"-P{BENCH.stem}.INDEX_WIDTH={size.bit_length() - 1}", "-o", "bench.vvp", BENCH, "sincos.v", "twiddle.v"],
        cwd=folder, check=True,
    )
    output = subprocess.run(["vvp", "-n", "bench.vvp"], cwd=folder, check=True, capture_output=True, text=True).stdout
    compared = int(re.search(r"^DONE compared=(\d+)$", output, re.M)[1])
    return compared, [line for line in output.splitlines() if "ERROR" in line]


@pytest.mark.parametrize("width", range(8, 25))
@pytest.mark.parametrize("size", [8, 16, 32, 64, 128, 256, 512, 1024])
def test_matches_model(tmp_path, size, width):
    compared, problems = run_bench(tmp_path, size, width)
    assert problems == []
    assert compared > 5 * size


@pytest.mark.parametrize("name,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, old, new):
    source = TWIDDLE.read_text()
    assert source.count(old) == 1
    assert run_bench(tmp_path, 64, 16, twiddle=source.replace(old, new))[1]


@pytest.mark.parametrize("entry", range(9))
def test_wrong_table_is_caught(tmp_path, entry):
    table = sincos_module("sincos", 64, 16)
    line = f"4'd{entry}: {{o_cos, o_sin}} = "
    assert table.count(line) == 1
    assert run_bench(tmp_path, 64, 16, table=table.replace(line, f"{line}32'd1 ^ "))[1]
