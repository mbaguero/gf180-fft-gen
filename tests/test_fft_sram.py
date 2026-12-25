"""Run generated FFTs with SRAM on the strict models of the macros, and check which delay lines go into SRAM.

`sram_models.v` explains the models. A run fails if one of them reports a
problem, even when every result is right.
"""

import itertools
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from gf180fft.generate import delay_lines, generate, module_name
from gf180fft.sram import MACRO_GAP, MACRO_HEIGHTS, MACRO_WIDTH, macro_name
from model.fft import Config
from simulation import sram_models, stand_ins
from test_fft import TEST_COUNT, run

ROOT = Path(__file__).resolve().parent.parent

# Each entry is (configuration, `sram` option).
DESIGNS = [
    (Config(32, width=12, twiddle_width=14, natural_order=True), 4),
    (Config(512), 256),
    (Config(1024), "auto"),
]

# Bugs in how the stages use the SRAM delay line. Each entry is (name, file, text
# in that file, replacement). They run in a 32-point FFT in natural order, with
# the delay lines of 16, 15, 8 and 6 samples in SRAM.
SRAM_LINE = "gf180fft_sram_delay #(\n                    .WIDTH(2 * WIDTH),\n                    "
SEEDED_BUGS = [
    ("stage_never_resets_delay", "gf180fft_sram_butterfly", ".rst   (rst)", ".rst   (1'b0)"),
    ("stage_resets_delay_too_long", "gf180fft_sram_butterfly", ".rst   (rst)", ".rst   (rst | (~primed & count < 2))"),
    ("stage_ignores_gaps", "gf180fft_sram_butterfly", ".en    (take)", ".en    (1'b1)"),
    ("stage_delay_too_short", "gf180fft_sram_butterfly", ".DEPTH(1 << LOG2_DEPTH)", ".DEPTH((1 << LOG2_DEPTH) - 1)"),
    ("reorder_never_resets_delay", "gf180fft_sram_reorder", ".rst   (rst)", ".rst   (1'b0)"),
    ("reorder_resets_delay_too_long", "gf180fft_sram_reorder", ".rst   (rst)", ".rst   (rst | (~primed & count < 2))"),
    ("reorder_delay_too_long", "gf180fft_sram_reorder", f"{SRAM_LINE}.DEPTH(", f"{SRAM_LINE}.DEPTH(1 + "),
    # Every result is right with this one. Only the strict model reports it.
    ("reads_before_writing", "gf180fft_sram_delay", "& ~second & full;", "& ~second;"),
]

# Each entry is (configuration, `sram` option, lengths of the stages' delay lines
# in SRAM, the same for natural order, macros by the number of words they hold).
CHOICES = [
    (Config(16), 4, [8, 4], [], {64: 8 + 8}),
    (Config(64, width=9, natural_order=True), 15, [32, 16], [31], {64: 5 + 5 + 5}),
    (Config(512, natural_order=True), "auto", [], [], {}),
    (Config(512), 256, [256], [], {128: 8}),
    (Config(512, natural_order=True), 126, [256, 128], [255, 126], {128: 8 + 8, 64: 8 + 8}),
    (Config(1024), "auto", [512], [], {256: 8}),
    (Config(1024, width=8, natural_order=True), "auto", [512], [511], {256: 4 + 4}),
    (Config(1024, width=24, natural_order=True), "auto", [512], [511], {256: 12 + 12}),
    (Config(1024, natural_order=True), "off", [], [], {}),
]

# Bugs that put the wrong delay lines into SRAM. Every result stays right, so the
# summary has to show them. They run in a 32-point FFT in natural order, with the
# delay lines of 16 and 15 samples in SRAM.
WRONG_CHOICES = [
    ("stage", "fft32", "gf180fft_butterfly #(.WIDTH(16), .LOG2_DEPTH(3)", "gf180fft_sram_butterfly #(.WIDTH(16), .LOG2_DEPTH(3)"),
    ("reorder", "gf180fft_sram_reorder", "swap < SRAM_SWAPS", "swap >= SRAM_SWAPS"),
]


@pytest.mark.parametrize("config,sram", DESIGNS, ids=str)
def test_matches_model(tmp_path, config, sram):
    files = generate(config, tmp_path / "design", sram=sram)
    assert run([*files, *sram_models(tmp_path)], config, tmp_path / "build") == (TEST_COUNT, 0)


def test_longest_natural_order_delay_matches_model(tmp_path):
    """This one takes long, so it leaves out the tests that are about the arithmetic."""
    config = Config(1024, width=9, twiddle_width=12, inverse=True, natural_order=True)
    files = generate(config, tmp_path / "design")
    tests = "gaps_and_stalls|long_stall|reset_in_mid_frame|latency"
    assert run([*files, *sram_models(tmp_path)], config, tmp_path / "build", tests) == (4, 0)


def test_stand_ins_work_in_simulation(tmp_path):
    config = Config(16)
    files = generate(config, tmp_path / "design", sram=4)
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

    A delay line is "sram" or its number of samples in flip-flops. The stages come
    first, and then the lines for natural order.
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
        if match := re.fullmatch(rf"{line}shift", name):
            width = len(design["netnames"][name.replace(".shift", ".i_data")]["bits"])
            storage[match.groups("0")] = len(net["bits"]) // width
    return [storage[place] for place in sorted(storage, key=lambda place: tuple(map(int, place)))], macros


def reported_storage(folder):
    """Return the same from the summary, with the macros as {type: count}."""
    summary = json.loads((folder / "summary.json").read_text())
    lines = [
        *zip(summary["stage_delay_samples"], summary["stage_delay_storage"], strict=True),
        *zip(summary["reorder_delay_samples"], summary["reorder_delay_storage"], strict=True),
    ]
    assert {storage for _, storage in lines} <= {"sram", "flip-flops"}
    return ["sram" if storage == "sram" else samples for samples, storage in lines], summary["sram_macros"]


def placed_macros(folder):
    """Return {name: (type, x, y)} from the layout settings."""
    placed = {}
    for line in (folder / "config.yaml").read_text().splitlines():
        if match := re.fullmatch(r"  (gf180mcu_fd_ip_sram__\w+):", line):
            macro = match[1]
        if match := re.fullmatch(r"      (\S+): \{location: \[([\d.]+), ([\d.]+)\], orientation: FS\}", line):
            placed[match[1]] = (macro, float(match[2]), float(match[3]))
    return placed


@pytest.mark.parametrize("config,sram,in_stages,in_reorder,macros", CHOICES, ids=str)
def test_summary_and_settings_match_the_verilog(tmp_path, config, sram, in_stages, in_reorder, macros):
    files = generate(config, tmp_path, sram=sram)
    storage, found = measure_storage(files, config, tmp_path)
    reported, counts = reported_storage(tmp_path)
    stages, reorder = ([line.samples for line in lines] for lines in delay_lines(config, sram))
    assert storage == reported == [
        *("sram" if samples in in_stages else samples for samples in stages),
        *("sram" if samples in in_reorder else samples for samples in reorder),
    ]
    assert Counter(found.values()) == counts == {macro_name(words): count for words, count in macros.items()}
    placed = placed_macros(tmp_path)
    assert {name: macro for name, (macro, _, _) in placed.items()} == found
    heights = {macro_name(words): height for words, height in MACRO_HEIGHTS.items()}
    for (a, ax, ay), (b, bx, by) in itertools.combinations(placed.values(), 2):
        space = max(abs(ax - bx) - MACRO_WIDTH, by - ay - heights[a], ay - by - heights[b])
        assert space > MACRO_GAP - 0.01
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
            stages, reorder = delay_lines(Config(points, width, natural_order=True), "auto")
            in_sram = [line.samples for line in stages + reorder if line.in_sram]
            assert in_sram == ([512, 511] if points == 1024 else [])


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
    assert generate_with("always").stderr == "gf180fft: sram must be auto, off or a number of samples from 4\n"
