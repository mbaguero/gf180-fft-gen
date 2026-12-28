"""Run generated FFTs, and deliberately broken copies, against the reference model."""

import json
import re
import subprocess
from dataclasses import asdict

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config, twiddle_table
from simulation import simulate, stand_ins

TEST_COUNT = 11
CONFIGS = [
    Config(16),
    Config(32),
    Config(64),
    Config(64, inverse=True),
    Config(64, width=12, twiddle_width=14),
    Config(64, width=9, twiddle_width=18),
    Config(256),
    Config(16, natural_order=True),
    Config(32, natural_order=True),
    Config(64, natural_order=True),
    Config(128, width=9, twiddle_width=14, inverse=True, natural_order=True),
]

# Each entry is (name, file, text in that file, replacement). Every one must be
# caught by the 64-point tests. Bugs in the reorder buffer run in natural order.
SEEDED_BUGS = [
    ("input_never_stops_sender", "fft64", "i_ready = ~in_valid | ready[0]", "i_ready = 1'b1"),
    ("input_at_half_speed", "fft64", "i_ready = ~in_valid | ready[0]", "i_ready = ~in_valid"),
    ("input_ignores_gaps", "fft64", "in_valid <= i_valid", "in_valid <= 1'b1"),
    ("input_forgets_waiting_sample", "fft64", "if (i_valid & i_ready) begin", "begin"),
    # This register clears at power-up, but not at a later reset.
    ("input_survives_reset", "fft64", "if (rst) in_valid <= 1'b0", "if (rst) in_valid <= in_valid === 1'b1"),
    ("turn_by_plus_j", "gf180fft_butterfly", "straight ? plus_im : minus_im", "straight ? minus_im : plus_im"),
    ("no_turn", "gf180fft_butterfly", "(ROTATE != 0) && count[COUNT_WIDTH-1]", "1'b0"),
    ("sum_rounds_half_up", "gf180fft_butterfly", "half_sum = {x[WIDTH:2], x[1] & x[0]}", "half_sum = x[WIDTH:1]"),
    ("difference_rounds_half_up", "gf180fft_butterfly", ": {x[WIDTH:2], x[1] & x[0]}", ": x[WIDTH:1]"),
    ("butterfly_wraps", "gf180fft_butterfly", "a == LARGEST && b == ~LARGEST", "1'b0"),
    ("butterfly_limits_too_much", "gf180fft_butterfly", "a == LARGEST && b == ~LARGEST", "a == LARGEST"),
    ("output_too_early", "gf180fft_butterfly", "i_valid & (primed | second_half)", "i_valid"),
    ("ignores_gaps", "gf180fft_butterfly", ".en    (take)", ".en    (1'b1)"),
    # These two registers clear at power-up, but not at a later reset.
    ("reset_keeps_position", "gf180fft_butterfly", "count  <= {COUNT", "if (^count === 1'bx) count <= {COUNT"),
    ("reset_keeps_output_on", "gf180fft_butterfly", "primed <= 1'b0", "if (primed === 1'bx) primed <= 1'b0"),
    ("rotator_truncates", "gf180fft_round", "{{(WIDTH - 1){1'b0}}, i_half}", "{WIDTH{1'b0}}"),
    ("rotator_rounds_half_up", "gf180fft_round", "up[0] & (i_rest | ~i_half)", "up[0]"),
    ("rotator_forgets_carry", "gf180fft_round", "{{(WIDTH - 1){1'b0}}, i_carry}", "{WIDTH{1'b0}}"),
    ("rotator_forgets_borrow", "gf180fft_rotator", "{{FRACTION{1'b0}}, 1'b1}", "{(FRACTION + 1){1'b0}}"),
    ("rotator_wraps", "gf180fft_round", "(top[1] == top[0]) ? even", "1'b1 ? even"),
    ("rotator_conjugates", "gf180fft_rotator", "+ ~im_part[TOP:FRACTION]", "+ im_part[TOP:FRACTION]"),
    ("rotator_swaps_difference", "gf180fft_rotator", "w_diff = i_w_im - i_w_re", "w_diff = i_w_re - i_w_im"),
    ("rotator_sum_overflows", "gf180fft_rotator", "{i_re[WIDTH-1], i_re} + {i_im[WIDTH-1], i_im}",
     "$signed({i_re + i_im})"),
    ("short_delay", "gf180fft_delay", "words[WIDTH*(DEPTH+1)-1 -: WIDTH]", "words[WIDTH*2-1 -: WIDTH]"),
    ("latches_too_short", "gf180fft_delay", "(\n                .WIDTH(WIDTH),\n                .DEPTH(DEPTH)",
     "(\n                .WIDTH(WIDTH),\n                .DEPTH(DEPTH - 1)"),
    ("delay_never_resets", "gf180fft_butterfly", ".rst   (rst)", ".rst   (1'b0)"),
    ("delay_resets_too_long", "gf180fft_butterfly", ".rst   (rst)", ".rst   (rst | (~primed & count < 2))"),
    ("reorder_never_resets_delay", "gf180fft_reorder", ".rst   (rst)", ".rst   (1'b0)"),
    ("ignores_receiver", "gf180fft_slice", "~o_valid | o_ready", "1'b1"),
    ("never_stops_sender", "gf180fft_slice", "i_ready <= ~next_full", "i_ready <= 1'b1"),
    ("half_speed", "gf180fft_slice", "i_ready <= ~next_full", "i_ready <= ~next_full & ~take"),
    ("forgets_spare", "gf180fft_slice", "full ? spare : i_data", "i_data"),
    ("reset_needs_two_clocks", "gf180fft_slice", "            o_valid <= 1'b0;", "            o_valid <= o_valid & full;"),
    ("reset_lets_a_sample_in", "gf180fft_slice", "            o_valid <= 1'b0;", "            o_valid <= i_valid;"),
    ("repeats_data", "gf180fft_slice", "~step & (full | take)", "full ? ~step : take"),
    ("rotator_never_waits", "gf180fft_rotator", "~sum_valid | clamp_ready", "1'b1"),
    ("rotator_repeats_a_sample", "gf180fft_rotator", "take        = i_valid & i_ready", "take        = i_valid"),
    ("twiddle_ignores_stalls", "fft64", ".i_next(valid[2] & ready[2])", ".i_next(valid[2])"),
    ("twiddle_ignores_gaps", "fft64", ".i_next(valid[2] & ready[2])", ".i_next(ready[2])"),
    ("twiddle_comes_too_late", "gf180fft_twiddle", "2'd2}", "2'd1}"),
    ("twiddle_starts_with_0", "gf180fft_twiddle", "{2'b01, {(WIDTH - 2){1'b0}}}", "{WIDTH{1'b0}}"),
    ("multiplier_never_waits", "gf180fft_mul", "~o_valid | o_ready", "1'b1"),
    ("multiplier_loads_too_early", "gf180fft_mul", "step & valid_q[1]", "step & valid_q[0]"),
    ("rotator_misses_a_sum", "gf180fft_rotator", "sum_ready & (&product_valid)", "sum_ready & i_valid"),
    ("rotator_misses_a_result", "gf180fft_rotator", "clamp_ready & sum_valid", "clamp_ready & i_valid"),
    ("marker_ignores_stalls", "fft64", "else if (o_valid & o_ready) begin", "else if (o_valid) begin"),
    ("marker_off_by_one", "fft64", "starts <= &count;", "starts <= count == 6'd0;"),
    ("marker_misses_the_first_frame", "fft64", "starts <= 1'b1;", "starts <= 1'b0;"),
    ("twiddle_off_by_one", "fft64_sincos64", "4'd5: {o_cos, o_sin} = ", "4'd5: {o_cos, o_sin} = 32'd1 ^ "),
    ("reorder_never_skips", "gf180fft_reorder", "out = skip ? in : stored", "out = stored"),
    ("reorder_drops_waiting_sample", "gf180fft_reorder", ".i_data(skip ? stored : in)", ".i_data(in)"),
    ("reorder_skips_wrong_samples", "gf180fft_reorder", "== (ONE << HIGH)", "== (ONE << LOW)"),
    ("reorder_forgets_earlier_swaps", "gf180fft_reorder", "count[HIGH:0] + OFFSET", "count[HIGH:0]"),
    ("reorder_ignores_gaps", "gf180fft_reorder", ".en    (take)", ".en    (i_ready)"),
    ("reorder_ignores_stalls", "gf180fft_reorder", "take = i_valid & i_ready", "take = i_valid"),
    ("reorder_starts_too_early", "gf180fft_reorder", "count == LAST", "count == LAST - 1'b1"),
    ("reorder_starts_too_late", "gf180fft_reorder", "count == LAST", "count == LAST + 1'b1"),
    # These two registers clear at power-up, but not at a later reset.
    ("reorder_reset_keeps_position", "gf180fft_reorder", "count  <= {", "if (^count === 1'bx) count <= {"),
    ("reorder_reset_keeps_output_on", "gf180fft_reorder", "primed <= 1'b0", "if (primed === 1'bx) primed <= 1'b0"),
]

# Each entry is (configuration, complex multipliers, delay of each stage in
# samples, bits in the delay lines, bits in the reorder buffer).
COSTS = [
    (Config(16), 1, [8, 4, 2, 1], 480, 0),
    (Config(64), 2, [32, 16, 8, 4, 2, 1], 2016, 0),
    (Config(64, width=12, twiddle_width=14), 2, [32, 16, 8, 4, 2, 1], 1512, 0),
    (Config(1024), 4, [512, 256, 128, 64, 32, 16, 8, 4, 2, 1], 32736, 0),
    (Config(64, natural_order=True), 2, [32, 16, 8, 4, 2, 1], 2016, 1568),
    (Config(32, width=9, natural_order=True), 2, [16, 8, 4, 2, 1], 558, 378),
    (Config(1024, natural_order=True), 4, [512, 256, 128, 64, 32, 16, 8, 4, 2, 1], 32736, 30752),
]


def run(files, config, build_dir, tests=""):
    """Return (tests run, tests failed). `tests` is a regular expression that selects some of them."""
    env = {"FFT_CONFIG": json.dumps(asdict(config)), "COCOTB_TEST_FILTER": tests}
    return simulate(files, module_name(config), "fft_cocotb", build_dir, env=env)


@pytest.mark.parametrize("config", CONFIGS, ids=str)
def test_matches_model(tmp_path, config):
    files = generate(config, tmp_path / "design")
    assert run(files, config, tmp_path / "build") == (TEST_COUNT, 0)


def test_matches_model_without_latches(tmp_path):
    config = Config(64, natural_order=True)
    files = generate(config, tmp_path / "design", latches="off")
    assert run(files, config, tmp_path / "build") == (TEST_COUNT, 0)


def test_matches_model_with_logic_for_a_fast_clock(tmp_path):
    files = generate(Config(64), tmp_path / "design", clock_mhz=60)
    assert run(files, Config(64), tmp_path / "build") == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    config = Config(64, natural_order=module == "gf180fft_reorder")
    files = generate(config, tmp_path / "design")
    path = next(file for file in files if file.stem == module)
    source = path.read_text()
    assert source.count(old) == 1
    path.write_text(source.replace(old, new))
    count, failed = run(files, config, tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


@pytest.mark.parametrize("width", range(8, 25))
def test_twiddle_sums_fit(width):
    """The rotator keeps the sum and the difference of a factor's two parts in as many bits as each part has."""
    limit = 1 << (width - 1)
    for size in (8, 16, 32, 64, 128, 256, 512, 1024):
        for re, im in twiddle_table(size, width):
            assert -limit <= im - re < limit
            assert -limit <= im + re < limit


@pytest.mark.parametrize("clock_mhz", [40, 60])
@pytest.mark.parametrize("latches", ["auto", "off"])
@pytest.mark.parametrize("natural_order", [False, True])
@pytest.mark.parametrize("points", [16, 32, 64, 128, 256, 512, 1024])
def test_lint(tmp_path, points, natural_order, latches, clock_mhz):
    config = Config(points, natural_order=natural_order)
    files = generate(config, tmp_path, clock_mhz, latches=latches)
    files += stand_ins(files)
    subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", module_name(config), *map(str, files)], check=True
    )


def measure_cost(files, config, folder):
    """Read the same four costs from the Verilog, as Yosys understands it."""
    subprocess.run(
        ["yowasp-yosys", "-q", "-p", f"read_verilog {' '.join(f'rtl/{file.name}' for file in files)}; "
         f"hierarchy -top {module_name(config)}; proc; flatten; write_json design.json"],
        cwd=folder, check=True,
    )
    design = json.loads((folder / "design.json").read_text())["modules"][module_name(config)]
    bits = {name: len(net["bits"]) for name, net in design["netnames"].items()}
    multipliers = [name for name in bits if re.fullmatch(r"u_stage\d+\.u_shared\.o_p", name)]
    lines = sorted(
        (int(match[1]), bits[name], bits[f"u_stage{match[1]}.u_delay.i_data"])
        for name in bits if (match := re.fullmatch(r"u_stage(\d+)\.u_delay\.g_registers\.shift", name))
    )
    reorder = r"u_stage\d+\.g_swap\[\d+\]\.u_delay\.g_registers\.shift"
    reorder_bits = sum(bits[name] for name in bits if re.fullmatch(reorder, name))
    return (
        len(multipliers), [stored // width for _, stored, width in lines], sum(stored for _, stored, _ in lines),
        reorder_bits,
    )


@pytest.mark.parametrize("config,multipliers,delays,delay_bits,reorder_bits", COSTS, ids=[str(cost[0]) for cost in COSTS])
def test_summary_reports_cost(tmp_path, config, multipliers, delays, delay_bits, reorder_bits):
    # This finds delay lines by their flip-flops. `test_fft_sram.py` looks at the others.
    files = generate(config, tmp_path, sram="off", latches="off")
    summary = json.loads((tmp_path / "summary.json").read_text())
    reported = tuple(
        summary[key] for key in ("complex_multipliers", "stage_delay_samples", "delay_bits", "reorder_bits")
    )
    assert reported == (multipliers, delays, delay_bits, reorder_bits)
    assert measure_cost(files, config, tmp_path) == reported


@pytest.mark.parametrize("points,clocks", [(16, 10), (32, 22), (64, 50), (1024, 962)])
def test_summary_reports_reorder_latency(tmp_path, points, clocks):
    """The cocotb tests hold `latency_clocks` to the design."""
    summaries = []
    for natural_order in (False, True):
        folder = tmp_path / str(natural_order)
        generate(Config(points, natural_order=natural_order), folder)
        summaries.append(json.loads((folder / "summary.json").read_text()))
    default, natural = summaries
    assert (default["output_order"], natural["output_order"]) == ("bit-reversed", "natural")
    assert (default["reorder_latency_clocks"], natural["reorder_latency_clocks"]) == (0, clocks)
    assert natural["latency_clocks"] == default["latency_clocks"] + clocks
