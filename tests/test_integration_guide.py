"""Hold docs/integration.md and examples/fft_autoflush.v to the generated design."""

import itertools
import json
import re
import subprocess
from dataclasses import asdict
from pathlib import Path

import pytest
from gf180fft.generate import generate, latency, module_name
from gf180fft.latches import CONSTRAINTS, SHORTEST
from model.fft import Config, bit_reverse
from simulation import simulate

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "integration.md"
TEST_COUNT = 3

# Each entry is (name, text in the example, replacement).
SEEDED_BUGS = [
    ("never_flushes", "flushing <= 1'b1", "flushing <= 1'b0"),
    ("flushes_in_mid_frame", " & ~(|taken[LOG2_POINTS-1:0])", ""),
    ("flushes_too_early", "paused & (&pause)", "paused"),
    ("no_reset_after_flush", "(rst | flushed),", "(rst),"),
    ("takes_samples_during_flush", "fft_ready & ~flushing", "fft_ready"),
    ("takes_samples_during_reset", "~flushing & ~rst", "~flushing"),
    ("shows_results_of_zeros", "fft_valid & ~empty", "fft_valid"),
    ("counts_samples_that_wait", "(i_valid & i_ready) taken", "(i_valid) taken"),
    ("counts_results_that_wait", "(o_valid & o_ready) given", "(o_valid) given"),
    ("counters_too_short", "reg  [LOG2_POINTS+1:0]", "reg  [LOG2_POINTS:0]"),
    ("order_not_reversed", "given[LOG2_POINTS-1-k]", "given[k]"),
]


def replace(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def write_example(config, folder, bug=None):
    """Generate an FFT and wrap the example around it, with the changes that the example asks for. Return the files."""
    text = (ROOT / "examples" / "fft_autoflush.v").read_text()
    if bug:
        text = replace(text, *bug)
    text = replace(text, "fft64 u_fft", f"{module_name(config)} u_fft")
    text = replace(text, "WIDTH       = 16", f"WIDTH       = {config.width}")
    text = replace(text, "LOG2_POINTS = 6", f"LOG2_POINTS = {config.stages}")
    if config.natural_order:
        text = replace(text, "given[LOG2_POINTS-1-k]", "given[k]")
    files = generate(config, folder)
    files.insert(0, folder / "rtl" / "fft_autoflush.v")
    files[0].write_text(text)
    return files


def run(files, config, build_dir):
    return simulate(files, "fft_autoflush", "autoflush_cocotb", build_dir, env={"FFT_CONFIG": json.dumps(asdict(config))})


CONFIGS = [Config(64), Config(16, width=12), Config(16, natural_order=True), Config(128, inverse=True, natural_order=True)]


@pytest.mark.parametrize("config", CONFIGS, ids=str)
def test_example_matches_model(tmp_path, config):
    files = write_example(config, tmp_path / "design")
    assert run(files, config, tmp_path / "build") == (TEST_COUNT, 0)


@pytest.mark.parametrize("bug", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_in_example_is_caught(tmp_path, bug):
    # Only natural order keeps so many samples inside that short counters matter.
    config = Config(16, natural_order=bug[0] == "counters_too_short")
    files = write_example(config, tmp_path / "design", bug[1:])
    count, failed = run(files, config, tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


@pytest.mark.parametrize("config", CONFIGS, ids=str)
def test_example_lints(tmp_path, config):
    files = [str(file.relative_to(tmp_path)) for file in write_example(config, tmp_path)]
    subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", "fft_autoflush", *files], cwd=tmp_path, check=True
    )
    script = f"read_verilog {' '.join(files)}; hierarchy -check -top fft_autoflush; proc; check -assert"
    subprocess.run(["yowasp-yosys", "-q", "-p", script], cwd=tmp_path, check=True)


def table(first_cell):
    """Return the rows of the table in the guide that starts with this cell, as lists of cells."""
    lines = GUIDE.read_text().splitlines()
    start = next(number for number, line in enumerate(lines) if line.startswith(f"| {first_cell} |"))
    rows = itertools.takewhile(lambda line: line.startswith("|"), lines[start:])
    header, _, *body = [[cell.strip() for cell in row[1:-1].split("|")] for row in rows]
    return header, body


def test_ports(tmp_path):
    """The table lists every port, and no more registers than there are."""
    config = Config(64)
    files = generate(config, tmp_path)
    ports = re.findall(r"^    (input|output) +wire (?:\[(\d+):0\] )?(\w+)", files[0].read_text(), re.MULTILINE)
    listed, inputs, registers = [], [], []
    for names, direction, _, registered in table("Port")[1]:
        names = re.findall(r"\w+", names)
        listed += [(direction, name) for name in names]
        if registered == "yes":
            (inputs if direction == "input" else registers).extend(names)
    assert listed == [(direction, name) for direction, _, name in ports]
    assert f"At 16 bits it has {sum(int(top or 0) + 1 for _, top, _ in ports)} of them" in GUIDE.read_text()
    # Walk back from the outputs, and stop at flip-flops. No input may turn up,
    # and no cell at all behind the ports that the table calls registers. Walk
    # forward from the inputs that it calls registers, too. Only the multiplexer
    # that lets a register hold its value may turn up there.
    def ports_named(kind, names):
        return f"{' '.join(f'{kind}:{name}*' for name in names)}{' %u' * (len(names) - 1)}"

    script = (
        f"read_verilog {' '.join(f'rtl/{file.name}' for file in files)}; hierarchy -top fft64; proc; flatten; "
        "opt_clean; check -assert; splitnets -ports; "
        "select -assert-none o:* %ci*:-$dff i:* %i; "
        f"select -assert-none {ports_named('o', registers)} %ci*:-$dff c:* %i; "
        f"select -assert-none {ports_named('i', inputs)} %co*:-$dff c:* %i t:$dff %d t:$mux %d"
    )
    subprocess.run(["yowasp-yosys", "-q", "-p", script], cwd=tmp_path, check=True)


def test_frames():
    """The FFT's own tests hold it to `latency` and to this order."""
    text = GUIDE.read_text()
    order = re.search(r"For 64 points, the results are frequencies ([\d, ]+)", text)[1]
    assert [int(k) for k in order.split(", ")] == [bit_reverse(k, 6) for k in range(6)]
    clocks = [int(clock) for clock in re.search(r"^clock ([ \d]+)$", text, re.MULTILINE)[1].split()]
    first = latency(Config(64))
    assert clocks == [0, 64, first, 128, first + 64, 192, first + 128]
    assert f"so for {first + 1} clocks here" in text
    (_, *points), rows = table("Points")
    for natural_order, (_, *clocks) in enumerate(rows):
        expected = [latency(Config(int(n), natural_order=bool(natural_order))) for n in points]
        assert [int(number) for number in clocks] == expected
    assert (len(points), len(rows)) == (7, 2)


def test_folder(tmp_path):
    """The table names every file, and shared files don't depend on the options."""
    designs = [
        (Config(64), "off"),
        (Config(64, width=9, twiddle_width=12, natural_order=True), "off"),
        (Config(32, natural_order=True), 5),
        (Config(256, inverse=True), 64),
    ]
    folders, shared = [], {}
    for number, (config, sram) in enumerate(designs):
        folder = tmp_path / str(number)
        for file in generate(config, folder, sram=sram):
            if file.name.startswith("gf180fft_"):
                assert shared.setdefault(file.name, file.read_text()) == file.read_text()
        folders.append({path.name.replace(module_name(config), "fft64") for path in folder.iterdir()})
    rows = table("File")[1]
    assert folders[-1] == {name.strip("`/") for name, _ in rows}
    assert folders[0] == {name.strip("`/") for name, use in rows if "Only with" not in use}


def test_latches(tmp_path):
    """The guide says which delay lines are made of latches, and which lines and files those need."""
    text = GUIDE.read_text()
    assert int(re.search(r"^Delay lines of (\d+) samples or more are made of latches", text, re.M)[1]) == SHORTEST
    extras = {}
    for latches in ("auto", "off"):
        folder = tmp_path / latches
        generate(Config(64), folder, latches=latches)
        settings = [line for line in (folder / "config.yaml").read_text().splitlines() if "clock_gate" in line]
        extras[latches] = settings, (folder / "clock_gate.v").exists(), (folder / "fft64.sdc").read_text()
    assert extras["auto"][0] == [
        "- dir::rtl/gf180fft_clock_gate.v", "- gf180fft_clock_gate", "SYNTH_EXTRA_MAPPING_FILE: dir::clock_gate.v"
    ]
    assert extras["off"][0] == ["- dir::rtl/gf180fft_clock_gate.v"]
    assert (extras["auto"][1], extras["off"][1]) == (True, False)
    assert extras["auto"][2] == extras["off"][2] + CONSTRAINTS
    # The example chip has the same rule.
    chip = (ROOT / "examples" / "chip" / "chip_top.sdc").read_text()
    assert [line for line in CONSTRAINTS.splitlines() if line.startswith("set")] == chip.splitlines()[-2:]


def test_layout_settings(tmp_path):
    """The guide's numbers are LibreLane's defaults, so a new release or settings of our own call for a new look."""
    text = GUIDE.read_text()
    generate(Config(64), tmp_path / "design")
    settings = (tmp_path / "design" / "config.yaml").read_text()
    assert "CLOCK_PERIOD: 25 " in settings
    constraints = (tmp_path / "design" / "fft64.sdc").read_text()
    for _, value, name in table("Assumption")[1]:
        if name == "`set_load` in `fft64.sdc`":
            assert f"set_load {value.split()[0]} [all_outputs]" in constraints
        else:
            assert name.strip("`") not in settings
    assert "The block leaves Metal5 free" in text and "RT_MAX_LAYER: Metal4" in settings
    generate(Config(1024), tmp_path / "sram", sram=512)
    settings = (tmp_path / "sram" / "config.yaml").read_text()
    [size] = re.findall(r"^DIE_AREA: \[(.*)\]$", settings, re.MULTILINE)
    assert f"ROUTING_OBSTRUCTIONS: [[Metal5, {size}]]" in settings
    assert "Metal5" not in (tmp_path / "sram" / "pdn.tcl").read_text()
    workflows = "".join(path.read_text() for path in (ROOT / ".github" / "workflows").glob("*.yml"))
    releases = set(re.findall(r"librelane==([\d.]+)", workflows))
    assert releases == set(re.findall(r"(?:librelane==|LibreLane |librelane/blob/)(\d[\d.]*\d)", text))
