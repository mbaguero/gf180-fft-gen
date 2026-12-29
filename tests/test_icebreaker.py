"""Check the test that runs on the iCEBreaker board: what it expects, and that it notices faults."""

import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "examples" / "icebreaker"))

import build as board  # noqa: E402

LOG_FRAMES = 6
RED, GREEN = "red 1, green 0", "red 0, green 1"


def run_bench(folder, sources, parameters, *options):
    """Simulate the board with its button. Return which LEDs were on after each test, and how often the green one lit up."""
    subprocess.run(
        ["iverilog", "-g2012", "-s", "icebreaker_bench", *options, "-o", "bench.vvp",
         *(f"-Picebreaker_bench.{name}={value}" for name, value in parameters.items()),
         *sources, str(TESTS / "icebreaker_bench.v")],
        cwd=folder, check=True,
    )
    output = subprocess.run(["vvp", "-n", "bench.vvp"], cwd=folder, check=True, capture_output=True, text=True).stdout
    return [tuple(line.split(", blinks ")) for line in output.splitlines() if line.startswith("red")]


def test_random_numbers_match_a_plain_loop():
    def shuffle(x):
        for shift in (13, -17, 5):
            x ^= (x << shift if shift > 0 else x >> -shift) & 0xFFFFFFFF
        return x

    batches = board.random_batches(2)
    number = 1
    for numbers in batches:
        for got in numbers.tolist():
            assert got == number
            number = shuffle(number)


def test_frames_are_varied():
    re, im = board.samples(next(board.random_batches(1)))
    assert set(re[8:16].flat) == set(im[8:16].flat) == {-128, 127}
    for part in (re, im):
        assert (part[::16].min(), part[::16].max()) == (-128, 127)
        assert (part[7::16].min(), part[7::16].max()) == (-1, 0)
        assert abs(part[::16].mean()) < 2


def test_sums_do_not_depend_on_the_batches(monkeypatch):
    whole = board.expected(100)
    monkeypatch.setattr(board, "BATCH", 32)
    assert board.expected(100) == whole


def test_button_and_leds(tmp_path):
    sources, parameters = board.prepare(tmp_path, LOG_FRAMES)
    leds = run_bench(tmp_path, sources, parameters)
    # After power-up, after a press, after a press while the test ran, and after another press.
    assert [state for state, _ in leds] == [GREEN, GREEN, RED, GREEN]
    # Eight blinks, and then it stays on.
    assert [blinks for state, blinks in leds if state == GREEN] == ["9"] * 3


BUGS = [
    # name, module, original text, broken text
    ("wrong_result", "gf180fft_butterfly", "(a == LARGEST && b == ~LARGEST) ? LARGEST : ", ""),
    ("lost_result", "gf180fft_slice", "full ? spare : i_data", "full ? ~spare : i_data"),
    ("never_ready", "gf180fft_rotator", "assign i_ready = clamp_ready;", "assign i_ready = 1'b0;"),
    ("marker_off_by_one", "fft64", "starts <= &count;", "starts <= count == 6'd0;"),
    ("wrong_sum", "icebreaker", "sum_of_sums <= sum_of_sums + sum;", "sum_of_sums <= sum;"),
]


@pytest.mark.parametrize("name, module, old, new", BUGS, ids=[bug[0] for bug in BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new):
    sources, parameters = board.prepare(tmp_path, LOG_FRAMES)
    path = tmp_path / f"{module}.v"
    assert path.read_text().count(old) == 1
    path.write_text(path.read_text().replace(old, new))
    assert [state for state, _ in run_bench(tmp_path, sources, {**parameters, "TESTS": "1"})] == [RED]


def test_mapped_netlist_passes(tmp_path):
    # The netlist that Yosys makes for the iCE40. Yosys also has models of its cells, and puts them in here.
    sources, parameters = board.prepare(tmp_path, 5)
    board.synthesize(tmp_path, sources, {**parameters, "LOG_BOUNCE": "6"})
    board.run("yowasp-yosys", "-p", (
        "read_verilog -defer mapped.v +/ice40/cells_sim.v; hierarchy -top icebreaker; proc; flatten; opt_clean; "
        "write_verilog -noattr gates.v"
    ), folder=tmp_path)
    assert run_bench(tmp_path, ["gates.v"], {"TESTS": "1", "LOG_FRAMES": "5"}, "-DMAPPED") == [(GREEN, "9")]
