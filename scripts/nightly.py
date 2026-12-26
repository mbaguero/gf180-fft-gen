#!/usr/bin/env python3
"""Hold randomly chosen FFTs to the reference model.

Pull requests test a fixed set of configurations. This draws from every size,
width and output order the generator accepts, with latches in the delay lines and
without. A new seed drives the test data as well.
The same seed and count always give the same run:

    python3 scripts/nightly.py --seed 123 --count 24

With --layout, it only prints the design whose layout belongs to the seed, as
layout.yml takes it.
"""

import argparse
import json
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from gf180fft.generate import generate, module_name  # noqa: E402
from model.fft import Config  # noqa: E402
from simulation import simulate, sram_models, stand_ins  # noqa: E402
from test_fft import TEST_COUNT  # noqa: E402

SIZES = (16, 32, 64, 128, 256, 512, 1024)
LARGEST_LAYOUT = 3  # mm2, which takes about two hours


def draw(seed, count):
    """Return `count` triples of (configuration, `latches` option, data seed), covering every size in turn."""
    rng = random.Random(seed)
    cases = []
    for number in range(count):
        config = Config(
            SIZES[number % len(SIZES)], rng.randint(8, 24), rng.randint(8, 24), rng.random() < 0.5, rng.random() < 0.5
        )
        cases.append((config, rng.choice(("auto", "off")), rng.randrange(1, 1 << 31)))
    return cases


def draw_layout(seed):
    """Return the generator's options for a random FFT that isn't too large to lay out every night."""
    rng = random.Random(seed)
    while True:
        [(config, latches, _)] = draw(rng.randrange(1 << 32), 1)
        config = replace(config, points=rng.choice(SIZES))
        with tempfile.TemporaryDirectory() as folder:
            generate(config, folder, latches=latches)
            area = json.loads((Path(folder) / "summary.json").read_text())["estimated_area_mm2"]
        if area <= LARGEST_LAYOUT:
            options = f"--points {config.points} --width {config.width} --twiddle-width {config.twiddle_width}"
            return options + " --inverse" * config.inverse + " --natural-order" * config.natural_order + f" --latches {latches}"


def judge(config, latches, data_seed, folder):
    """Return None if the design passes, or a line saying what failed."""
    top = module_name(config)
    files = generate(config, folder / "design", latches=latches)
    lint = subprocess.run(
        ["verilator", "--lint-only", "-Wall", "--top-module", top, *map(str, files + stand_ins(files))],
        capture_output=True, text=True,
    )
    if lint.returncode:
        print(lint.stderr, file=sys.stderr)
        return "lint failed"
    env = {"FFT_CONFIG": json.dumps(asdict(config)), "TEST_SEED": str(data_seed)}
    count, failed = simulate([*files, *sram_models(folder)], top, "fft_cocotb", folder / "build", env=env)
    if count != TEST_COUNT:
        return f"{count} of {TEST_COUNT} tests ran"
    return f"{failed} of {count} tests failed" if failed else None


def run_case(case):
    with tempfile.TemporaryDirectory() as folder:
        try:
            return judge(*case, Path(folder))
        except Exception as error:  # One broken design must not hide the others.
            return f"{type(error).__name__}: {error}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--report", help="file to append a Markdown table to")
    parser.add_argument("--layout", action="store_true", help="only print a design for layout.yml")
    args = parser.parse_args()
    if args.layout:
        print(json.dumps([{"name": "random", "options": draw_layout(args.seed)}]))
        return
    if args.count < 1:
        parser.error("--count must be at least 1")

    cases = draw(args.seed, args.count)
    with ThreadPoolExecutor(args.jobs) as pool:
        problems = list(pool.map(run_case, cases))
    lines = [
        f"Replay with `python3 scripts/nightly.py --seed {args.seed} --count {args.count}`",
        "",
        "| Points | Width | Twiddle width | Inverse | Natural order | Latches | Data seed | Result |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (config, latches, data_seed), problem in zip(cases, problems):
        cells = [
            config.points, config.width, config.twiddle_width, config.inverse, config.natural_order, latches, data_seed,
            problem or "pass",
        ]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    failures = sum(problem is not None for problem in problems)
    lines += ["", f"{len(cases) - failures} of {len(cases)} configurations passed."]
    report = "\n".join(lines) + "\n"
    print(report)
    if args.report:
        with open(args.report, "a") as file:
            file.write(report)
    sys.exit(failures > 0)


if __name__ == "__main__":
    main()
