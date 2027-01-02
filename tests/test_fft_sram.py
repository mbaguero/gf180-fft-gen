"""Run generated FFTs with SRAM on the strict models of the macros, and check which delay lines go into SRAM.

`sram_models.v` explains the models. A run fails if one of them reports a
problem, even when every result is right.
"""

import itertools
import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from gf180fft.area import MARGINS, cell_area, floorplan, utilization
from gf180fft.generate import delay_lines, generate, module_name
from gf180fft.latches import lanes_and_stages
from gf180fft.sram import CHANNEL, MACRO_GAP, MACRO_HEIGHTS, MACRO_WIDTH, macro_area, macro_instances, macro_name
from model.fft import Config
from simulation import sram_models, stand_ins
from test_fft import TEST_COUNT, run

ROOT = Path(__file__).resolve().parent.parent

# Each entry is (configuration, `sram` option, `latches` option).
DESIGNS = [
    (Config(32, width=12, twiddle_width=14, natural_order=True), 5, "auto"),
    (Config(512), 256, "auto"),
    (Config(1024), "auto", "off"),
]

# Bugs in how the stages use the SRAM delay line. Each entry is (name, file, text
# in that file, replacement). They run in a 32-point FFT in natural order, with
# the delay lines of 16, 15, 8 and 6 samples in SRAM.
SRAM_LINE = "gf180fft_sram_delay #(\n                    .WIDTH(2 * WIDTH),\n                    "
SRAM_PORTS = """.DEPTH((1 << HIGH) - (1 << LOW))
                ) u_delay (
                    .clk   (clk),
                    """
SEEDED_BUGS = [
    ("stage_never_resets_delay", "gf180fft_sram_butterfly", ".rst   (rst)", ".rst   (1'b0)"),
    ("stage_resets_delay_too_long", "gf180fft_sram_butterfly", ".rst   (rst)", ".rst   (rst | (~primed & count < 2))"),
    ("stage_ignores_gaps", "gf180fft_sram_butterfly", ".en    (take)", ".en    (1'b1)"),
    ("stage_delay_too_short", "gf180fft_sram_butterfly", ".DEPTH(1 << LOG2_DEPTH)", ".DEPTH((1 << LOG2_DEPTH) - 1)"),
    ("reorder_never_resets_delay", "gf180fft_sram_reorder", f"{SRAM_LINE}{SRAM_PORTS}.rst   (rst)",
     f"{SRAM_LINE}{SRAM_PORTS}.rst   (1'b0)"),
    ("reorder_resets_delay_too_long", "gf180fft_sram_reorder", f"{SRAM_LINE}{SRAM_PORTS}.rst   (rst)",
     f"{SRAM_LINE}{SRAM_PORTS}.rst   (rst | (~primed & count < 2))"),
    ("reorder_delay_too_long", "gf180fft_sram_reorder", f"{SRAM_LINE}.DEPTH(", f"{SRAM_LINE}.DEPTH(1 + "),
    # Every result is right with this one. Only the strict model reports it.
    ("reads_before_writing", "gf180fft_sram_delay", "& ~second & full;", "& ~second;"),
]

# Each entry is (configuration, `sram` option, `latches` option, lengths of the
# stages' delay lines in SRAM, the same for natural order, macros by the number of
# words they hold).
CHOICES = [
    (Config(16), 5, "auto", [8], [], {64: 8}),
    (Config(64, width=9, natural_order=True), 15, "auto", [32, 16], [31], {64: 5 + 5 + 5}),
    (Config(512, natural_order=True), "auto", "auto", [], [], {}),
    (Config(512, natural_order=True), "auto", "off", [], [], {}),
    (Config(512), 256, "auto", [256], [], {128: 8}),
    (Config(512, natural_order=True), 126, "off", [256, 128], [255, 126], {128: 8 + 8, 64: 8 + 8}),
    (Config(1024), "auto", "auto", [], [], {}),
    (Config(1024), "auto", "off", [512], [], {256: 8}),
    (Config(1024, width=8, natural_order=True), "auto", "off", [512], [511], {256: 4 + 4}),
    (Config(1024, width=24, natural_order=True), "auto", "off", [512], [511], {256: 12 + 12}),
    (Config(1024, natural_order=True), "off", "off", [], [], {}),
]

# Bugs that put the wrong delay lines into SRAM. Every result stays right, so the
# summary has to show them. They run in a 32-point FFT in natural order, with the
# delay lines of 16 and 15 samples in SRAM.
WRONG_CHOICES = [
    ("stage", "fft32", "gf180fft_butterfly #(.WIDTH(16), .LOG2_DEPTH(3)", "gf180fft_sram_butterfly #(.WIDTH(16), .LOG2_DEPTH(3)"),
    ("reorder", "gf180fft_sram_reorder", "swap < SRAM_SWAPS", "swap == SRAM_SWAPS"),
]


@pytest.mark.parametrize("config,sram,latches", DESIGNS, ids=str)
def test_matches_model(tmp_path, config, sram, latches):
    files = generate(config, tmp_path / "design", sram=sram, latches=latches)
    assert run([*files, *sram_models(tmp_path)], config, tmp_path / "build") == (TEST_COUNT, 0)


def test_longest_natural_order_delay_matches_model(tmp_path):
    """This one takes long, so it leaves out the tests that are about the arithmetic."""
    config = Config(1024, width=9, twiddle_width=12, inverse=True, natural_order=True)
    files = generate(config, tmp_path / "design", latches="off")
    tests = "gaps_and_stalls|long_stall|reset_in_mid_frame|latency"
    assert run([*files, *sram_models(tmp_path)], config, tmp_path / "build", tests) == (4, 0)


def test_stand_ins_work_in_simulation(tmp_path):
    config = Config(16)
    files = generate(config, tmp_path / "design", sram=8)
    assert run(files + stand_ins(files), config, tmp_path / "build") == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    config = Config(32, natural_order=True)
    files = generate(config, tmp_path / "design", sram=6)
    replace(files, module, old, new)
    count, failed = run([*files, *sram_models(tmp_path)], config, tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


def replace(files, module, old, new):
    path = next(file for file in files if file.stem == module)
    source = path.read_text()
    assert source.count(old) == 1
    path.write_text(source.replace(old, new))


def measure_storage(files, config, folder):
    """Return what holds each delay line, and the macros as {name: type}, from the Verilog as Yosys understands it.

    A delay line is "sram", ("latches", number of words in them), or its number of
    samples in flip-flops. The stages come first, and then the lines for natural
    order.
    """
    sources = [str(file.relative_to(folder)) for file in files + stand_ins(files)]
    top = module_name(config)
    subprocess.run(
        ["yowasp-yosys", "-q", "-p",
         f"read_verilog {' '.join(sources)}; hierarchy -check -top {top}; proc; flatten; write_json design.json"],
        cwd=folder, check=True,
    )
    design = json.loads((folder / "design.json").read_text())["modules"][top]
    macros = {name: cell["type"] for name, cell in design["cells"].items() if "_ip_sram_" in cell["type"]}
    line = r"u_stage(\d+)(?:\.g_swap\[(\d+)\])?\..*u_delay\."
    storage = {re.match(line, name).groups("0"): "sram" for name in macros}
    for name, net in design["netnames"].items():
        if match := re.fullmatch(rf"({line})g_registers\.shift", name):
            width = len(design["netnames"][f"{match[1]}i_data"]["bits"])
            storage[match.groups("0")[1:]] = len(net["bits"]) // width
        if match := re.fullmatch(rf"({line})g_latches\.u_line\.g_lane\[0\]\.g_stage\[0\]\.word", name):
            words = sum(re.fullmatch(rf"{re.escape(match[1])}.*\.word", other) is not None for other in design["netnames"])
            storage[match.groups("0")[1:]] = "latches", words
    return [storage[place] for place in sorted(storage, key=lambda place: tuple(map(int, place)))], macros


def reported_storage(folder):
    """Return the same from the summary, with the macros as {type: count}."""
    summary = json.loads((folder / "summary.json").read_text())
    lines = [
        *zip(summary["stage_delay_samples"], summary["stage_delay_storage"], strict=True),
        *zip(summary["reorder_delay_samples"], summary["reorder_delay_storage"], strict=True),
    ]
    return [describe(samples, storage) for samples, storage in lines], summary["sram_macros"]


def describe(samples, storage):
    """Say the same about one delay line as `measure_storage`."""
    return {"sram": "sram", "latches": ("latches", math.prod(lanes_and_stages(samples))), "flip-flops": samples}[storage]


def placed_macros(folder):
    """Return {name: (type, x, y)} from the layout settings."""
    placed = {}
    for line in (folder / "config.yaml").read_text().splitlines():
        if match := re.fullmatch(r"  (gf180mcu_fd_ip_sram__\w+):", line):
            macro = match[1]
        if match := re.fullmatch(r"      (\S+): \{location: \[([\d.]+), ([\d.]+)\], orientation: FS\}", line):
            placed[match[1]] = (macro, float(match[2]), float(match[3]))
    return placed


@pytest.mark.parametrize("config,sram,latches,in_stages,in_reorder,macros", CHOICES, ids=str)
def test_summary_and_settings_match_the_verilog(tmp_path, config, sram, latches, in_stages, in_reorder, macros):
    def cells(samples):
        return describe(samples, "latches" if latches == "auto" and samples >= 16 else "flip-flops")

    files = generate(config, tmp_path, sram=sram, latches=latches)
    storage, found = measure_storage(files, config, tmp_path)
    reported, counts = reported_storage(tmp_path)
    stages, reorder = ([line.samples for line in lines] for lines in delay_lines(config))
    assert storage == reported == [
        *("sram" if samples in in_stages else cells(samples) for samples in stages),
        *("sram" if samples in in_reorder else cells(samples) for samples in reorder),
    ]
    assert Counter(found.values()) == counts == {macro_name(words): count for words, count in macros.items()}
    placed = placed_macros(tmp_path)
    assert {name: macro for name, (macro, _, _) in placed.items()} == found
    heights = {macro_name(words): height for words, height in MACRO_HEIGHTS.items()}
    for (a, ax, ay), (b, bx, by) in itertools.combinations(placed.values(), 2):
        above = max(by - ay - heights[a], ay - by - heights[b])
        assert abs(ax - bx) > MACRO_WIDTH + MACRO_GAP - 0.01 or above > CHANNEL - 0.01
    if placed:
        [size] = re.findall(r"^DIE_AREA: \[0, 0, ([\d.]+), ([\d.]+)\]$", (tmp_path / "config.yaml").read_text(), re.M)
        right, top = map(float, size)
        assert all(x + MACRO_WIDTH < right and y + heights[macro] < top for macro, x, y in placed.values())
        summary = json.loads((tmp_path / "summary.json").read_text())
        assert summary["estimated_area_mm2"] == pytest.approx(right * top / 1e6, abs=0.01)
    # LibreLane's lint needs the ports of every size that gf180fft_sram.v names.
    ports = re.findall(r"(\w+)__blackbox_pp\.v", (tmp_path / "config.yaml").read_text())
    assert sorted(ports) == (sorted(heights) if macros else [])
    assert (tmp_path / "pdn.tcl").exists() == bool(stand_ins(files)) == bool(macros)


@pytest.mark.parametrize("name,module,old,new", WRONG_CHOICES, ids=[bug[0] for bug in WRONG_CHOICES])
def test_wrong_choice_is_caught(tmp_path, name, module, old, new):
    config = Config(32, natural_order=True)
    files = generate(config, tmp_path, sram=15)
    replace(files, module, old, new)
    assert measure_storage(files, config, tmp_path)[0] != reported_storage(tmp_path)[0]


def test_only_the_two_longest_delays_take_less_area_in_sram():
    for width in range(8, 25):
        for points in (16, 32, 64, 128, 256, 512, 1024):
            stages, reorder = delay_lines(Config(points, width, natural_order=True), latches="off")
            in_sram = [line.samples for line in stages + reorder if line.storage == "sram"]
            assert in_sram == ([512, 511] if points == 1024 else [])


def test_macros_stand_in_full_rows_below_the_cells():
    for points, width, natural_order in itertools.product((16, 64, 256, 1024), range(8, 25), (False, True)):
        config = Config(points, width, natural_order=natural_order)
        for sram in ("auto", 5, 8, 16, 32, 64, 128, 256, 512):
            lines = [line for part in delay_lines(config, sram, "off") for line in part]
            macros = macro_instances(lines)
            if not macros:
                continue
            places, right, top = floorplan(config, lines, macros)
            assert places.keys() == {name for names in macros.values() for name in names}
            # No strip is left beside the rows, and only the highest one may have gaps.
            columns = sorted({x for x, _ in places.values()})
            assert columns[-1] + MACRO_WIDTH + MACRO_GAP + MARGINS[0] == pytest.approx(right)
            pins = Counter(round(places[name][1] + MACRO_HEIGHTS[words], 2) for words, names in macros.items() for name in names)
            assert all(pins[y] == len(columns) for y in sorted(pins)[:-1])
            assert max(pins) + CHANNEL < top
            assert (right - MARGINS[0]) * (top - MARGINS[1]) >= (
                cell_area(config, lines) / utilization(config, lines) + macro_area(macros) - 0.01
            )
            if points == 1024:
                assert 0.6 < top / right < 3


@pytest.mark.parametrize("sram", ["on", "", 3, -1, 256.0, None])
def test_other_options_are_refused(tmp_path, sram):
    with pytest.raises(ValueError, match="sram must be"):
        generate(Config(16), tmp_path, sram=sram)


def test_command_line(tmp_path):
    def generate_with(choice):
        return subprocess.run(
            [sys.executable, "-m", "gf180fft", "--points", "16", "--sram", choice, "--output", tmp_path / choice],
            cwd=ROOT, capture_output=True, text=True,
        )

    assert generate_with("8").returncode == 0
    assert reported_storage(tmp_path / "8")[0] == ["sram", 4, 2, 1]
    assert generate_with("always").stderr == "gf180fft: sram must be auto, off or a number of samples from 5\n"


@pytest.mark.parametrize("options,straps", [
    ({}, "PDN_VWIDTH: 3.2"),
    ({"clock_mhz": 60}, "PDN_VWIDTH: 3.2"),
    ({"sram": 8}, "PDN_VWIDTH: 3.2 PDN_VPITCH: 76.8"),
], ids=str)
def test_power_straps_are_strong_enough(tmp_path, options, straps):
    generate(Config(16), tmp_path, **options)
    settings = (tmp_path / "config.yaml").read_text()
    assert " ".join(re.findall(r"^PDN_V.*: [\d.]+", settings, re.MULTILINE)) == straps
