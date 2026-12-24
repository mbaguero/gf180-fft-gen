"""Run generated FFTs, and deliberately broken copies, against the reference model."""

import json
import re
import subprocess
from dataclasses import asdict

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config
from simulation import simulate

TEST_COUNT = 10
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
    ("ignores_gaps", "gf180fft_butterfly", ".en    (take)", ".en    (1'b1)"),
    ("rotator_truncates", "gf180fft_rotator", "x[FRACTION-1] & (x[FRACTION] | (|x[FRACTION-2:0]))", "1'b0"),
    ("rotator_wraps", "gf180fft_rotator", "x[WIDTH+2:WIDTH-1] == {4{x[WIDTH+2]}}", "1'b1"),
    ("rotator_conjugates", "gf180fft_rotator", "re_re} - {im_im", "re_re} + {im_im"),
    ("short_delay", "gf180fft_delay", "shift[WIDTH*DEPTH-1 -: WIDTH]", "shift[WIDTH-1:0]"),
    ("ignores_receiver", "gf180fft_slice", "~o_valid | o_ready", "1'b1"),
    ("never_stops_sender", "gf180fft_slice", "i_ready <= ~next_full", "i_ready <= 1'b1"),
    ("half_speed", "gf180fft_slice", "i_ready <= ~next_full", "i_ready <= ~next_full & ~take"),
    ("forgets_spare", "gf180fft_slice", "full ? spare : i_data", "i_data"),
    ("repeats_data", "gf180fft_slice", "~step & (full | take)", "full ? ~step : take"),
    ("rotator_never_waits", "gf180fft_rotator", "~sum_valid | clamp_ready", "1'b1"),
    ("twiddle_ignores_stalls", "gf180fft_rotator", "if (i_valid & i_ready) o_index", "if (i_valid) o_index"),
    ("multiplier_never_waits", "gf180fft_mul", "~o_valid | o_ready", "1'b1"),
    ("marker_ignores_stalls", "fft64", "else if (o_valid & o_ready) count", "else if (o_valid) count"),
    ("marker_off_by_one", "fft64", "count == 6'd0", "count == 6'd1"),
    ("twiddle_off_by_one", "fft64_twiddle64", "6'd21: {o_re, o_im} = {16'd", "6'd21: {o_re, o_im} = 32'd1 ^ {16'd"),
]

# Each entry is (configuration, complex multipliers, delay of each stage in
# samples, bits in the delay lines).
COSTS = [
    (Config(16), 1, [8, 4, 2, 1], 510),
    (Config(64), 2, [32, 16, 8, 4, 2, 1], 2142),
    (Config(64, width=12, twiddle_width=14), 2, [32, 16, 8, 4, 2, 1], 1638),
    (Config(1024), 4, [512, 256, 128, 64, 32, 16, 8, 4, 2, 1], 34782),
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


def measure_cost(files, config, folder):
    """Read the same three costs from the Verilog, as Yosys understands it."""
    subprocess.run(
        ["yowasp-yosys", "-q", "-p", f"read_verilog {' '.join(f'rtl/{file.name}' for file in files)}; "
         f"hierarchy -top {module_name(config)}; proc; flatten; write_json design.json"],
        cwd=folder, check=True,
    )
    design = json.loads((folder / "design.json").read_text())["modules"][module_name(config)]
    bits = {name: len(net["bits"]) for name, net in design["netnames"].items()}
    multipliers = [name for name in bits if re.fullmatch(r"u_stage\d+\.u_re_re\.o_p", name)]
    lines = sorted(
        (int(match[1]), bits[name], bits[f"u_stage{match[1]}.u_delay.i_data"])
        for name in bits if (match := re.fullmatch(r"u_stage(\d+)\.u_delay\.shift", name))
    )
    return len(multipliers), [stored // width for _, stored, width in lines], sum(stored for _, stored, _ in lines)


@pytest.mark.parametrize("config,multipliers,delays,delay_bits", COSTS, ids=[str(cost[0]) for cost in COSTS])
def test_summary_reports_cost(tmp_path, config, multipliers, delays, delay_bits):
    files = generate(config, tmp_path)
    summary = json.loads((tmp_path / "summary.json").read_text())
    reported = summary["complex_multipliers"], summary["stage_delay_samples"], summary["delay_bits"]
    assert reported == (multipliers, delays, delay_bits)
    assert measure_cost(files, config, tmp_path) == reported
