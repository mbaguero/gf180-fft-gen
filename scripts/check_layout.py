#!/usr/bin/env python3
"""Decide whether a LibreLane run is clean, from its metrics file.

A metric that is missing counts as a failure, so a skipped step cannot pass.
"""

import json
import sys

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
    "Die area (um^2)": "design__die__area",
    "Cell area (um^2)": "design__instance__area__stdcell",
    "Core utilization": "design__instance__utilization",
}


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


def main(path):
    with open(path) as file:
        rows, failed = evaluate(json.load(file))
    print("| Check | Value | Result |\n| --- | --- | --- |")
    for row in rows:
        print("| {} | {} | {} |".format(*row))
    print(f"\n{'Layout is NOT clean: ' + ', '.join(failed) if failed else 'Layout is clean.'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
