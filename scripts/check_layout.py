#!/usr/bin/env python3
"""Decide whether a LibreLane run is clean, from its metrics file.

A metric that is missing counts as a failure, so a skipped step cannot pass.
With --design, the layout must also be no more than 5% larger than the area
that baselines/area.json records for that design. A whole chip needs --magic,
to tell its own errors from those that Magic finds in the foundry's bond pads.
"""

import argparse
import json
import re
import sys
from pathlib import Path

BASELINES = Path(__file__).resolve().parent.parent / "baselines" / "area.json"
GROWTH_LIMIT_PCT = 5
AREAS = {"Die area": "design__die__area", "Cell area": "design__instance__area__stdcell"}

MUST_BE_ZERO = {
    "Setup violations": "timing__setup_vio__count",
    "Hold violations": "timing__hold_vio__count",
    "Max slew violations": "design__max_slew_violation__count",
    "Max capacitance violations": "design__max_cap_violation__count",
    "Routing DRC errors": "route__drc_errors",
    "KLayout DRC errors": "klayout__drc_error__count",
    "Magic DRC errors": "magic__drc_error__count",
    "KLayout antenna errors": "klayout__antenna_error__count",
    "LVS errors": "design__lvs_error__count",
    "GDS XOR differences": "design__xor_difference__count",
    "Power grid violations": "design__power_grid_violation__count",
    "Disconnected pins": "design__critical_disconnected_pin__count",
}

REPORTED = {
    "Worst setup slack (ns)": "timing__setup__ws",
    "Worst hold slack (ns)": "timing__hold__ws",
    **{f"{name} (um^2)": key for name, key in AREAS.items()},
    "Core utilization": "design__instance__utilization",
}

# Magic wants slots in wide metal, and the top metal of the foundry's own bond
# pads has none. The foundry's rules for KLayout accept it.
PAD_METAL = "(MSLOTMT.1)"


def evaluate(metrics):
    """Return (table rows, names of failed checks)."""
    rows, failed = [], []
    for label, key in MUST_BE_ZERO.items():
        value = metrics.get(key)
        passed = value is not None and value == 0
        rows.append((label, "missing" if value is None else value, "pass" if passed else "FAIL"))
        if not passed:
            failed.append(label)
    for label, key in REPORTED.items():
        rows.append((label, metrics.get(key, "missing"), ""))
    return rows, failed


def compare_areas(metrics, recorded):
    """Return the same as `evaluate`, for the growth over the recorded areas."""
    rows, failed = [], []
    for name, key in AREAS.items():
        label = f"{name} growth over {recorded[key]:,.0f} um^2"
        area = metrics.get(key)
        growth = None if area is None else 100 * (area - recorded[key]) / recorded[key]
        passed = growth is not None and growth <= GROWTH_LIMIT_PCT
        rows.append((label, "missing" if growth is None else f"{growth:+.1f}%", "pass" if passed else "FAIL"))
        if not passed:
            failed.append(label)
    return rows, failed


def errors_in_pads(report, core):
    """Return (errors about the metal of bond pads, all errors) in Magic's report. The pads lie outside `core`."""
    left, bottom, right, top = core
    rule, in_pads, total = "", 0, 0
    for line in report.splitlines():
        box = re.fullmatch(r"\s*(\S+)um\s+(\S+)um\s+(\S+)um\s+(\S+)um\s*", line)
        if box:
            x0, y0, x1, y1 = map(float, box.groups())
            outside = x1 <= left or x0 >= right or y1 <= bottom or y0 >= top
            in_pads += outside and rule.endswith(PAD_METAL)
            total += 1
        elif line.strip("- "):
            rule = line.strip()
    return in_pads, total


def leave_out_pads(metrics, report):
    """Take the errors in bond pads out of the number of Magic's errors. Return a table row that names them."""
    key = MUST_BE_ZERO["Magic DRC errors"]
    in_pads, total = errors_in_pads(report, map(float, metrics["design__core__bbox"].split()))
    if total != metrics.get(key):
        return ("Magic DRC errors in the report", f"{total}, which is not the number above", "")
    metrics[key] -= in_pads
    return ("Magic DRC errors in the foundry's bond pads", in_pads, "")


def main(path, design=None, magic_report=None):
    metrics = json.loads(Path(path).read_text())
    in_pads = [leave_out_pads(metrics, Path(magic_report).read_text())] if magic_report else []
    rows, failed = evaluate(metrics)
    rows += in_pads
    if design:
        recorded = json.loads(BASELINES.read_text()).get(design)
        if recorded:
            more_rows, more_failed = compare_areas(metrics, recorded)
            rows += more_rows
            failed += more_failed
        else:
            rows.append((f"Area growth of {design}", "no recorded area", ""))
    print("| Check | Value | Result |\n| --- | --- | --- |")
    for row in rows:
        print("| {} | {} | {} |".format(*row))
    print(f"\n{'Layout is NOT clean: ' + ', '.join(failed) if failed else 'Layout is clean.'}")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("metrics", help="metrics.json of the finished run")
    parser.add_argument("--design", help="compare the area with the one recorded under this name")
    parser.add_argument("--magic", metavar="REPORT", help="leave out the errors about the foundry's bond pads in Magic's report")
    arguments = parser.parse_args()
    sys.exit(main(arguments.metrics, arguments.design, arguments.magic))
