"""Test the example chip, and broken copies of it, against its README and the reference model.

Two variables run the last tests on a chip that is put together elsewhere.
CHIP_FOLDER is the folder that create.py wrote it to. CHIP_NETLIST is its
finished netlist, which also needs PDK_ROOT, the folder that holds gf180mcuD.
With a finished FFT, name its netlist too, after a space. ICARUS_13 is the folder
that holds iverilog and vvp of version 13.
"""

import os
import re
import runpy
import shutil
import subprocess
from pathlib import Path

import pytest
from chip_spec import CONFIG, MASK, README, signature
from gf180fft.annotate import main as annotate
from gf180fft.generate import generate
from netlist import build, cell_models, run_stream, stream
from simulation import simulate

TESTS = Path(__file__).resolve().parent
CHIP = TESTS.parent / "examples" / "chip"
RTL = CHIP / "rtl"
BENCH = TESTS / "chip_bench.v"
PADS = TESTS / "chip_pads.v"
DELAYS_BENCH = TESTS / "chip_delays_bench.v"
TEST_COUNT = 5

# Each entry is (name, file, text in that file, replacement).
SEEDED_BUGS = [
    ("drives_an_input", "chip_core", "1'b1, 17'b0};\n    assign bidir_ie", "1'b1, 17'b1};\n    assign bidir_ie"),
    ("receiver_not_ready_if_open", "chip_core", "2'b01, 35'b0", "2'b00, 35'b0"),
    ("tests_itself_if_open", "chip_core", "assign input_pu  = {NUM_INPUT_PADS{1'b0}}", "assign input_pu  = 1'b1"),
    ("inputs_taken_a_clock_late", "chip_core", "@(negedge clk) {test", "@(posedge clk) {test"),
    ("mode_changes_at_any_time", "chip_core", "if (rst) testing", "testing"),
    ("takes_samples_during_test", "chip_core", "(rst | testing)", "(rst)"),
    ("test_waits_for_the_pins", "chip_core", "testing ? test_ready : pins_ready", "pins_ready"),
    ("signature_halves_swapped", "chip_core", "signature[31:16] : fft_re", "signature[15:0] : fft_re"),
    ("signature_has_no_start", "chip_core", "(testing | fft_first)", "(fft_first)"),
    ("input_halves_swapped", "chip_input", "if (~have_re) o_re", "if (have_re) o_re"),
    ("input_never_waits", "chip_input", "~have_re | o_ready", "1'b1"),
    ("input_reset_keeps_half", "chip_input", "if (rst) have_re", "if (have_re === 1'bx) have_re"),
    ("output_halves_swapped", "chip_output", "sent_re ? i_im : i_re", "sent_re ? i_re : i_im"),
    ("output_marks_both_halves", "chip_output", "i_first & ~sent_re", "i_first"),
    ("output_never_waits", "chip_output", "sent_re & half_ready", "sent_re"),
    ("output_reset_keeps_half", "chip_output", "if (rst) sent_re", "if (sent_re === 1'bx) sent_re"),
    ("test_skips_samples", "chip_self_test", "else if (o_ready)", "else"),
    ("test_repeats_samples", "chip_self_test", "noise[31] ^ noise[21]", "noise[31]"),
    ("test_never_pauses", "chip_self_test", "(|beat[1:0])", "1'b1"),
    ("test_counts_twice", "chip_self_test", "i_valid & i_ready & ~o_done", "i_valid & ~o_done"),
    ("test_ignores_frame_start", "chip_self_test", "feedback ^ i_first", "feedback"),
    ("signature_goes_on", "chip_self_test", "i_ready & ~o_done", "i_ready"),
    ("signature_misses_a_bit", "chip_self_test", "^ {i_re, i_im}", "^ {i_re, i_im & 16'hFFFE}"),
]


def write_chip(folder):
    """Put the chip's core and a new FFT into a folder, and return the files."""
    files = generate(CONFIG, folder)
    return [*(Path(shutil.copy(file, folder / "rtl")) for file in sorted(RTL.glob("*.v"))), *files]


def test_readme_gives_the_signature():
    assert re.search(r"^    ([0-9A-F]{8})$", README, re.MULTILINE)[1] == f"{signature():08X}"


def test_chip_takes_only_the_shared_settings(tmp_path):
    """The other settings of the FFT suit only a block. The chip has a size, a clock and metal layers of its own."""
    generate(CONFIG, tmp_path / "fft64")
    settings = (tmp_path / "fft64" / "config.yaml").read_text()
    shared = runpy.run_path(str(CHIP / "create.py"))["shared_settings"](settings)
    names, shared_names = (set(re.findall(r"^(\w+):", text, re.MULTILINE)) for text in (settings, shared))
    assert names - shared_names == {
        "meta", "DESIGN_NAME", "VERILOG_FILES", "CLOCK_PORT", "CLOCK_PERIOD", "PNR_SDC_FILE", "SIGNOFF_SDC_FILE",
        "FP_CORE_UTIL", "FP_ASPECT_RATIO", "PL_TARGET_DENSITY_PCT", "PDN_MULTILAYER", "RT_MAX_LAYER",
        "PDN_VWIDTH",
    }


CLOCK_PIN = """\
    pin("clk") {
      timing() {
        timing_type : min_clock_tree_path;
        cell_rise(scalar) {
          values("5.02619");
        }
        cell_fall(scalar) {
          values("4.90721");
        }
      }
      timing() {
        timing_type : max_clock_tree_path;
        cell_rise(scalar) {
          values("6.94908");
        }
        cell_fall(scalar) {
          values("7.08962");
        }
      }
    }
    pin("i_ready") {
      timing() {
        timing_type : rising_edge;
        cell_rise(scalar) {
          values("10.39634");
        }
      }
    }
"""


def test_finished_fft_hides_only_its_clock_delay(tmp_path):
    hide_clock_delay = runpy.run_path(str(CHIP / "create.py"))["hide_clock_delay"]
    model = tmp_path / "fft64.lib"
    model.write_text(CLOCK_PIN)
    hide_clock_delay(model)
    values = re.findall(r'values\("(.*)"\)', model.read_text())
    assert values == ["0", "0", "0", "0", "10.39634"]
    assert re.sub(r'".*"', "", model.read_text()) == re.sub(r'".*"', "", CLOCK_PIN)

    model.write_text(CLOCK_PIN.replace("min_clock_tree_path", "rising_edge"))
    with pytest.raises(ValueError, match="clock delay"):
        hide_clock_delay(model)


def test_pins(tmp_path):
    files = write_chip(tmp_path / "design")
    assert simulate(files, "chip_core", "chip_cocotb", tmp_path / "build") == (TEST_COUNT, 0)


@pytest.mark.parametrize("name,module,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    files = write_chip(tmp_path / "design")
    path = next(file for file in files if file.stem == module)
    source = path.read_text()
    assert source.count(old) == 1
    path.write_text(source.replace(old, new))
    count, failed = simulate(files, "chip_core", "chip_cocotb", tmp_path / "build")
    assert count == TEST_COUNT
    assert failed > 0


def check_on_board(sources, build_dir):
    """Stream hundreds of frames through the chip's pins, and run its self-test."""
    assert run_stream([BENCH, PADS, *sources], "chip_bench", CONFIG, build_dir / "stream") == 0
    program = build([BENCH, PADS, *sources], "chip_bench", build_dir / "test", "-GTEST=1")
    results = stream(program, ["reset"], 20000)
    assert len(results) > 100
    assert set(results) == {(1, signature() >> 16, signature() & MASK)}


def test_on_board(tmp_path):
    check_on_board([TESTS / "chip_top.v", *write_chip(tmp_path / "design")], tmp_path)


def test_lint(tmp_path):
    files = [str(file.relative_to(tmp_path)) for file in write_chip(tmp_path)]
    subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", "chip_core", *files], cwd=tmp_path, check=True
    )
    script = f"read_verilog {' '.join(files)}; hierarchy -check -top chip_core; proc; check -assert"
    subprocess.run(["yowasp-yosys", "-q", "-p", script], cwd=tmp_path, check=True)


@pytest.mark.skipif("CHIP_FOLDER" not in os.environ, reason="CHIP_FOLDER is not set")
def test_whole_chip(tmp_path):
    folder = Path(os.environ["CHIP_FOLDER"]).resolve()
    settings = (folder / "librelane" / "config.yaml").read_text()
    files = [folder / "librelane" / file for file in re.findall(r"^- dir::(.+\.s?v)$", settings, re.MULTILINE)]
    check_on_board([f"+incdir+{folder / 'src'}", *files], tmp_path)


@pytest.mark.skipif("CHIP_NETLIST" not in os.environ, reason="CHIP_NETLIST is not set")
def test_finished_netlist(tmp_path):
    netlists = [Path(name).resolve() for name in os.environ["CHIP_NETLIST"].split()]
    check_on_board([cell_models(tmp_path / "cells"), *netlists], tmp_path)


def run_benches(netlist, models, tmp_path, *options, delays=(), icarus="", inputs_change=0, period=25):
    """Stream frames through the pins of a chip in Icarus, and run its self-test. Return the output of both.

    `netlist` and its SDF file in `delays` give the chip the name that the testbench has for it.
    """
    generate(CONFIG, tmp_path / "fft64")
    testbench = tmp_path / "fft64" / "test" / "fft64_tb.v"
    text = testbench.read_text()
    assert text.count("    fft64 u_fft (") == 1
    testbench.write_text(text.replace("    fft64 u_fft (", "    chip_as_fft u_fft ("))
    for file in (netlist, *delays):
        (tmp_path / file.name).write_text(re.sub(r"\bchip_top\b", "chip_netlist", file.read_text()))
    outputs = []
    benches = ("fft64_tb", ["-Pfft64_tb.MARGIN=0.1", testbench]), ("chip_self_test_tb", [])
    for toplevel, files in benches:
        subprocess.run(
            [f"{icarus}iverilog", "-g2005", f"-DINPUTS_CHANGE={inputs_change}", f"-P{toplevel}.PERIOD={period}",
             *options, "-s", toplevel, "-o", tmp_path / toplevel,
             BENCH, DELAYS_BENCH, *files, tmp_path / netlist.name, *models], check=True,
        )
        run = [f"{icarus}vvp", "-n", tmp_path / toplevel]
        outputs.append(subprocess.run(run, cwd=tmp_path / "fft64", check=True, capture_output=True, text=True).stdout)
    return outputs


SELF_TEST = rf"(Signature {signature():08x}, valid 1, first 1 after \d+ clocks\n){{3}}"


def test_benches_for_delays(tmp_path):
    """Both testbenches pass with the chip's Verilog, which has no delays."""
    stream_output, self_test_output = run_benches(TESTS / "chip_top.v", [PADS, *write_chip(tmp_path / "design")], tmp_path)
    assert stream_output.startswith("PASS"), stream_output
    assert re.fullmatch(SELF_TEST, self_test_output), self_test_output


@pytest.mark.skipif("CHIP_NETLIST" not in os.environ, reason="CHIP_NETLIST is not set")
@pytest.mark.skipif("ICARUS_13" not in os.environ, reason="ICARUS_13 is not set")
@pytest.mark.parametrize("corner,pick,inputs_change,speed", [
    ("max_ss_125C_4v50", "max", 10, 1), ("max_ss_125C_4v50", "max", 0, 1), ("min_ff_n40C_5v50", "min", 0, 1),
    ("max_ss_125C_4v50", "max", 10, 1.5),
])
def test_finished_netlist_with_delays(tmp_path, corner, pick, inputs_change, speed):
    """It works with its real delays, at both limits of the time at which its inputs may change."""
    netlist, *blocks = (Path(name).resolve() for name in os.environ["CHIP_NETLIST"].split())
    if blocks:
        pytest.skip("the finished FFT inside has a simulation of its own")
    libraries = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref"
    cells = libraries / "gf180mcu_fd_sc_mcu7t5v0" / "verilog"
    timed = tmp_path / "timed"
    annotate(
        netlist, netlist.parents[1] / "sdf" / corner / f"chip_top__{corner}.sdf",
        [cells / "primitives.v", cells / "gf180mcu_fd_sc_mcu7t5v0.v",
         libraries / "gf180mcu_fd_io" / "verilog" / "gf180mcu_fd_io.v"], timed,
    )
    outputs = run_benches(
        timed / "netlist.v", [timed / "cells.v"], tmp_path, "-gspecify", "-ginterconnect", f"-T{pick}",
        f'-DDELAYS="{tmp_path / "delays.sdf"}"', delays=[timed / "delays.sdf"], icarus=os.environ["ICARUS_13"] + "/",
        inputs_change=inputs_change, period=25 / speed,
    )
    assert not re.findall(r".*\bSDF\b.*", "".join(outputs))
    passed = "PASS" in outputs[0], bool(re.fullmatch(SELF_TEST, outputs[1]))
    assert passed == (speed == 1, speed == 1), [output[-1000:] for output in outputs]
