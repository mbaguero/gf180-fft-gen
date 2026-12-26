#!/usr/bin/env python3
"""Hold FFTs to the reference model for very long streams.

The other tests send up to a few hundred frames through each design. This one
compiles the Verilog with Verilator and sends a million frames of 64 points, or as
many samples in frames of another size, with random gaps and stalls. It does so
for every size, once with the generator's defaults and once with random options.
The same seed always gives the same options, frames, gaps and stalls:

    python3 scripts/soak.py --seed 123
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import nightly
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from batch_model import transform_all  # noqa: E402
from gf180fft.generate import generate, latency, module_name, reorder_delays  # noqa: E402
from model.fft import Config  # noqa: E402
from netlist import build  # noqa: E402
from simulation import stand_ins  # noqa: E402

HARNESS = Path(__file__).resolve().parent / "soak_main.cpp"
BATCH = 640000  # samples that one run of the program takes


def draw_frames(rng, count, config):
    """Return the real and imaginary parts of random frames.

    A third is noise, each frame at its own level. A third has only the largest
    and smallest values, which overflow the most. A third holds a tone each, whose
    energy ends up in one or two results.
    """
    top = (1 << (config.width - 1)) - 1
    shape = (2, count, config.points)
    level = rng.integers(0, config.width, (count, 1))
    noise = rng.integers(-top - 1, top, shape, endpoint=True) >> level
    loud = np.where(rng.random(shape) < rng.random((count, 1)), top, -top - 1)
    angle = 2 * np.pi * (rng.random((count, 1)) * np.arange(config.points) + rng.random((count, 1)))
    tone = np.rint((top >> level) * np.stack([np.cos(angle), np.sin(angle)])).astype(np.int64)
    kind = rng.integers(0, 3, (count, 1))
    return np.choose(kind, [noise, loud, tone])


def run_batch(program, config, seed, number, count):
    """Return None if `count` frames come out right, or a line saying what is wrong."""
    rng = np.random.default_rng([seed, number])
    # Frames of zeros push the real ones out, and then their own first results.
    held = config.points - 1 + sum(reorder_delays(config))
    flush = held // config.points + 1
    samples = np.concatenate([draw_frames(rng, count, config), np.zeros((2, flush, config.points), np.int64)], axis=1)
    mask = (1 << config.width) - 1

    wanted = np.stack(transform_all(*samples, config), axis=-1) & mask
    wanted[:, 0, 0] |= 1 << 31  # o_first
    wanted = wanted.reshape(-1, 2)[:-held]
    result = subprocess.run(
        [str(program), str(rng.integers(1 << 31)), str(2 * latency(config))],
        input=(np.stack(samples, axis=-1) & mask).astype(np.uint32).tobytes(), capture_output=True,
    )
    if result.returncode:
        return f"batch {number}: {result.stderr.decode().strip() or 'the program failed'}"
    got = np.frombuffer(result.stdout, np.uint32).reshape(-1, 2)
    if len(got) != len(wanted):
        return f"batch {number}: {len(got)} results instead of {len(wanted)}"
    wrong = np.flatnonzero((got != wanted).any(axis=1))
    if len(wrong):
        frame, index = divmod(int(wrong[0]), config.points)
        return f"batch {number}: {len(wrong)} wrong results, the first in frame {frame} at position {index}"
    return None


def soak(files, config, seed, frames, folder, jobs):
    """Return what went wrong in a design's Verilog files, one line for each batch of frames that failed."""
    program = build([*files, *stand_ins(files)], module_name(config), folder, "-O3", harness=HARNESS)
    size = BATCH // config.points
    counts = [size] * (frames // size) + [frames % size] * (frames % size > 0)
    with ThreadPoolExecutor(jobs) as pool:
        results = pool.map(lambda job: run_batch(program, config, seed, *job), enumerate(counts))
        return [problem for problem in results if problem]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--samples", type=int, default=64_000_000, help="samples for each design")
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("--report", help="file to append a Markdown table to")
    args = parser.parse_args()
    if args.samples < max(nightly.SIZES):
        parser.error(f"--samples must be at least {max(nightly.SIZES)}")

    lines = [
        f"Replay with `python3 scripts/soak.py --seed {args.seed} --samples {args.samples}`",
        "",
        "| Points | Width | Twiddle width | Inverse | Natural order | Latches | Frames | Seconds | Result |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    details = []
    designs = [(Config(points), "auto", args.seed) for points in nightly.SIZES]
    for config, latches, seed in designs + nightly.draw(args.seed, len(nightly.SIZES)):
        start = time.monotonic()
        frames = args.samples // config.points
        with tempfile.TemporaryDirectory() as folder:
            files = generate(config, Path(folder) / "design", latches=latches)
            problems = soak(files, config, seed, frames, Path(folder) / "build", args.jobs)
        cells = [
            config.points, config.width, config.twiddle_width, config.inverse, config.natural_order, latches,
            f"{frames:,}", f"{time.monotonic() - start:.0f}", "FAILED" if problems else "pass",
        ]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
        print(lines[-1], flush=True)
        details += [f"- {config}, {problem}" for problem in problems[:5]]
    report = "\n".join([*lines, "", *details]) + "\n"
    if args.report:
        with open(args.report, "a") as file:
            file.write(report)
    print("\n".join(details))
    sys.exit(bool(details))


if __name__ == "__main__":
    main()
