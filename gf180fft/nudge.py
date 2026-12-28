"""Get past a layout step that stopped because some cells still overlap.

    python3 -m gf180fft.nudge FOLDER/runs/TAG

Each repair adds and enlarges cells, and then moves all cells to places without
overlaps. Now and then a few cells in a crowded spot don't find one, and LibreLane
stops with the message "detailed placement checks failed". The same step always ends
the same way. But with a slightly larger margin it repairs a few other cells too, so
the cells around the crowded spot end up elsewhere.

This prints the command that starts again with the step that stopped, with such a
margin. If the new run stops there too, use this on the new run. It takes the next
larger margin.
"""

import argparse
import json
from pathlib import Path

FAILURE = "DPL-0033"

# The steps that repair cells, with the setting that asks for a larger margin and how much more.
# A larger margin only makes a repair do more, so no check gets easier.
MARGINS = {
    "OpenROAD.ResizerTimingPostCTS": ("PL_RESIZER_HOLD_SLACK_MARGIN", 0.01),  # ns
    "OpenROAD.RepairDesignPostGRT": ("GRT_DESIGN_REPAIR_MAX_SLEW_PCT", 1),
    "OpenROAD.ResizerTimingPostGRT": ("GRT_RESIZER_HOLD_SLACK_MARGIN", 0.01),  # ns
}


def options(run):
    """Return LibreLane's options for the next try, or explain why there is none."""
    steps = [folder for folder in run.glob("*-*") if folder.name.partition("-")[0].isdigit()]
    if not steps:
        raise SystemExit(f"{run} is not the folder of a LibreLane run")
    last = max(steps, key=lambda folder: int(folder.name.partition("-")[0]))
    if not any(FAILURE in log.read_text() for log in last.glob("*.log")):
        raise SystemExit("The last step has no overlapping cells, so this doesn't help.")
    settings = json.loads((last / "config.json").read_text())
    step = settings["meta"]["step"]
    if step not in MARGINS:
        raise SystemExit(f"{step} has no margin to change")
    setting, more = MARGINS[step]
    # A step that runs more than once has a number behind its name.
    number = last.name.partition("-")[2].removeprefix(step.lower().replace(".", "-"))
    return (
        f"{run.parent.parent / 'config.yaml'} --run-tag {run.name}-nudged --from {step}{number} "
        f"--with-initial-state {last / 'state_in.json'} -c {setting}={round(settings[setting] + more, 3):g}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="folder of a LibreLane run that stopped, such as build/fft64/runs/local")
    print(f"Run LibreLane again with your usual options and these:\n  {options(parser.parse_args().run)}")


if __name__ == "__main__":
    main()
