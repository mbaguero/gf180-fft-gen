#!/usr/bin/env python3
"""Build the test that runs on the iCEBreaker board. README.md explains it.

    pip install -r requirements.txt -r examples/icebreaker/requirements.txt
    python3 examples/icebreaker/build.py

This writes build/icebreaker/icebreaker.bin, the file to load onto the board.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from batch_model import transform_all  # noqa: E402
from gf180fft.generate import generate  # noqa: E402
from model.fft import Config  # noqa: E402

# The largest FFT that fits. With more than 8 bits, 64 points need more logic
# than the board has.
CONFIG = Config(64, 8, 8)
BATCH = 1 << 12  # frames that go through the model at once
MASK = 0xFFFFFFFF


def shuffle(x):
    """Take one step of the random generator from every number in an array."""
    x = x ^ (x << 13 & MASK)
    x = x ^ (x >> 17)
    return x ^ (x << 5 & MASK)


def jump(images, x):
    """Take many steps at once, given where they lead from each power of two.

    Every step only combines bits with exclusive or. So the result is the
    combination of the images of all bits that are set.
    """
    result = np.zeros_like(x)
    for bit, image in enumerate(images):
        result ^= (x >> bit & 1) * image
    return result


def random_batches(count):
    """Yield the random numbers that the board makes for `count` batches of frames."""
    numbers = np.array([1])
    images = shuffle(1 << np.arange(32))
    while len(numbers) < BATCH * CONFIG.points:
        numbers = np.concatenate([numbers, jump(images, numbers)])
        images = jump(images, images)
    for _ in range(count):
        yield numbers
        numbers = jump(images, numbers)


def samples(numbers):
    """Return the frames that the board makes from its random numbers, as real and imaginary parts."""
    numbers = numbers.reshape(-1, CONFIG.points)
    frame = np.arange(len(numbers))[:, None]
    level, loud = frame % 8, frame // 8 % 2 == 1
    signed = [((numbers >> shift & 255) ^ 128) - 128 for shift in (24, 16)]
    return [np.where(loud, np.where(numbers >> bit & 1, -128, 127), part >> level) for bit, part in enumerate(signed)]


def expected(frames):
    """Return the sums that the board must get for a number of frames."""
    total = sum_of_sums = 0
    for numbers in random_batches(-(-frames // BATCH)):
        re, im = (part[:frames] & 255 for part in transform_all(*samples(numbers), CONFIG))
        results = re << 8 | im
        results[:, 0] |= 1 << 16  # o_first
        sums = total + np.cumsum(results)
        # The board adds the old sum to the second one while it adds a result to the first.
        sum_of_sums += total + int(sums[:-1].sum())
        total = int(sums[-1])
        frames -= len(re)
    return (sum_of_sums & MASK) << 32 | total & MASK


def run(tool, *arguments, folder):
    """Run a tool in a folder, and return what it says."""
    # These tools are WebAssembly programs, which only see the files below their folder.
    result = subprocess.run([tool, *arguments], cwd=folder, capture_output=True, text=True)
    output = result.stdout + result.stderr
    (folder / f"{tool}.log").write_text(output)
    if result.returncode:
        sys.exit(f"{output[-2000:]}\n{tool} failed. {folder / f'{tool}.log'} has the whole output.")
    return output


def prepare(folder, log_frames):
    """Write all Verilog files into a folder. Return their names, and the parameters of the top module."""
    folder.mkdir(parents=True, exist_ok=True)
    files = [*generate(CONFIG, folder / "fft64", latches="off"), HERE / "icebreaker.v", HERE / "icebreaker.pcf"]
    for file in files:
        (folder / file.name).write_text(file.read_text())
    parameters = {"LOG_FRAMES": str(log_frames), "EXPECTED": f"64'h{expected(1 << log_frames):016x}"}
    return [file.name for file in files if file.suffix == ".v"], parameters


def synthesize(folder, sources, parameters):
    """Map the design to the cells of the iCE40."""
    settings = " ".join(f"-set {name} {value}" for name, value in parameters.items())
    run("yowasp-yosys", "-p", (
        f"read_verilog {' '.join(sources)}; chparam {settings} icebreaker; "
        "synth_ice40 -device u -abc9 -top icebreaker -json icebreaker.json; write_verilog -noattr mapped.v"
    ), folder=folder)


def place_and_route(folder):
    """Write icebreaker.bin. Return the share of logic cells used, and the fastest clock in MHz."""
    output = run(
        "yowasp-nextpnr-ice40", "--up5k", "--package", "sg48", "--freq", "12", "--seed", "1",
        "--json", "icebreaker.json", "--pcf", "icebreaker.pcf", "--asc", "icebreaker.asc", folder=folder,
    )
    run("yowasp-icepack", "icebreaker.asc", "icebreaker.bin", folder=folder)
    used, available = map(int, re.search(r"ICESTORM_LC: +(\d+)/ +(\d+)", output).groups())
    return used / available, float(re.findall(r"Max frequency for clock .*?: ([\d.]+) MHz", output)[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "icebreaker")
    parser.add_argument("--log-frames", type=int, default=20, help="the test runs 2 to the power of this many frames")
    args = parser.parse_args()
    if not 5 <= args.log_frames <= 24:
        parser.error("--log-frames must be from 5 to 24")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error(f"{args.output} already holds files. Remove it, or name another folder with --output.")
    sources, parameters = prepare(args.output, args.log_frames)
    synthesize(args.output, sources, parameters)
    share, clock = place_and_route(args.output)
    print(f"{1 << args.log_frames:,} frames, and the sums must be {parameters['EXPECTED']}")
    print(f"{share:.0%} of the logic cells, and it could run at {clock:.0f} MHz instead of 12 MHz")
    print(args.output / "icebreaker.bin")


if __name__ == "__main__":
    main()
