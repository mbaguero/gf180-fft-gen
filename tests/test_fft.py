"""Run generated FFTs, and deliberately broken copies, against the reference model."""

import json
import subprocess
from dataclasses import asdict

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config
from simulation import simulate

TEST_COUNT = 7
CONFIGS = [
    Config(16),
    Config(32),
    Config(64),
    Config(64, inverse=True),
    Config(64, width=12, twiddle_width=14),
    Config(64, width=9, twiddle_width=18),
    Config(256),
]

# Each entry is (name, file, text in that file, replacement). Every one must be
# caught by the 64-point tests.
SEEDED_BUGS = [
    ("turn_by_plus_j", "gf180fft_butterfly", "add(a_im, b_im, turn)", "add(a_im, b_im, ~turn)"),
    ("no_turn", "gf180fft_butterfly", "(ROTATE != 0) && count[COUNT_WIDTH-1]", "1'b0"),
    ("round_half_up", "gf180fft_butterfly", "x[0] & x[1] & ~(", "x[0] & ~("),
    ("butterfly_wraps", "gf180fft_butterfly", "x[1] & ~(~x[WIDTH] & (&x[WIDTH-1:1]))", "x[1]"),
    ("output_too_early", "gf180fft_butterfly", "i_valid & (primed | second_half)", "i_valid"),
    ("ignores_gaps", "gf180fft_butterfly", ".en    (i_valid)", ".en    (1'b1)"),
    ("rotator_truncates", "gf180fft_rotator", "x[FRACTION-1] & (x[FRACTION] | (|x[FRACTION-2:0]))", "1'b0"),
    ("rotator_wraps", "gf180fft_rotator", "x[WIDTH+2:WIDTH-1] == {4{x[WIDTH+2]}}", "1'b1"),
    ("rotator_conjugates", "gf180fft_rotator", "re_re} - {im_im", "re_re} + {im_im"),
    ("short_delay", "gf180fft_delay", "shift[WIDTH*DEPTH-1 -: WIDTH]", "shift[WIDTH-1:0]"),
    ("marker_off_by_one", "fft64", "count == 6'd0", "count == 6'd1"),
    ("twiddle_off_by_one", "fft64_twiddle64", "6'd21: {o_re, o_im} = {16'd", "6'd21: {o_re, o_im} = 32'd1 ^ {16'd"),
]


def run(files, config, build_dir):
    env = {"FFT_CONFIG": json.dumps(asdict(config))}
    return simulate(files, module_name(config), "fft_cocotb", build_dir, env=env)


@pytest.mark.parametrize("config", CONFIGS, ids=str)
def test_matches_model(tmp_path, config):
    files = generate(config, tmp_path / "design")
    assert run(files, config, tmp_path / "build") == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    config = Config(64)
    files = generate(config, tmp_path / "design")
    path = next(file for file in files if file.stem == module)
    source = path.read_text()
    assert source.count(old) == 1
    path.write_text(source.replace(old, new))
    count, failed = run(files, config, tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


@pytest.mark.parametrize("points", [16, 32, 64, 128, 256, 512, 1024])
def test_lint(tmp_path, points):
    config = Config(points)
    files = generate(config, tmp_path)
    subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", module_name(config), *map(str, files)], check=True
    )
