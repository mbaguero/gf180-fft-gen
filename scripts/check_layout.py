#!/usr/bin/env python3
"""Decide whether a LibreLane run is clean, from its metrics file.

A metric that is missing counts as a failure, so a skipped step cannot pass.
With --design, the layout must also be no more than 5% larger than the area
that baselines/area.json records for that design.

A whole chip and a design with SRAM need --magic, because Magic's rules don't
fit the foundry's bond pads and SRAM macros. Only errors that lie inside those,
and only of the rules listed below, are left out. KLayout checks everything with
the foundry's own rules.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gf180fft.sram import MACRO_HEIGHTS, MACRO_WIDTH  # noqa: E402

BASELINES = ROOT / "baselines" / "area.json"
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

# Bond pads are wide metal without slots. SRAM macros pack their devices closer
# than logic may. Magic's rules for the metal over a macro still count.
PAD_RULES = ("(MSLOTMT.1)",)
SRAM_RULES = (
    "(DF.3a)", "(DF.8)", "(DF.9)", "(DV.6 + DV.3)", "(DV.9)", "(CO.4)",
    "Can't overlap those layers", "This layer can't abut or partially overlap between subcells",
)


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


def sram_outlines(layout):
    """Return the outlines of the SRAM macros in a finished layout (DEF), in um."""
    units = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", layout)[1])
    macro = r"gf180mcu_fd_ip_sram__sram(\d+)x8m8wm1\s[^;]*?\+ (?:FIXED|PLACED) \( (\d+) (\d+) \) F?[NS]\s"
    corners = [(int(words), int(x) / units, int(y) / units) for words, x, y in re.findall(macro, layout)]
    return [(x, y, x + MACRO_WIDTH, y + MACRO_HEIGHTS[words]) for words, x, y in corners]


def errors_in_blocks(report, layout, core):
    """Return (errors that Magic finds inside the foundry's own blocks, all errors) in its report.

    `core` is the outline of the area for logic, which a chip's pads surround.
    """
    macros = sram_outlines(layout)
    has_pads = "gf180mcu_fd_io__" in layout

    def in_block(rule, left, bottom, right, top):
        if rule.endswith(PAD_RULES):
            return has_pads and (right <= core[0] or top <= core[1] or left >= core[2] or bottom >= core[3])
        return rule.endswith(SRAM_RULES) and any(
            left >= x0 and bottom >= y0 and right <= x1 and top <= y1 for x0, y0, x1, y1 in macros
        )

    rule, in_blocks, total = "", 0, 0
    for line in report.splitlines():
        box = re.fullmatch(r"\s*(\S+)um\s+(\S+)um\s+(\S+)um\s+(\S+)um\s*", line)
        if box:
            in_blocks += in_block(rule, *map(float, box.groups()))
            total += 1
        elif line.strip("- "):
            rule = line.strip()
    return in_blocks, total


def leave_out_blocks(metrics, report, layout):
    """Take the errors in the foundry's blocks out of the number of Magic's errors. Return a table row about them."""
    key = MUST_BE_ZERO["Magic DRC errors"]
    in_blocks, total = errors_in_blocks(report, layout, [float(side) for side in metrics["design__core__bbox"].split()])
    if total != metrics.get(key):
        return ("Magic DRC errors in the report", f"{total}, which is not the number above", "")
    metrics[key] -= in_blocks
    return ("Magic DRC errors in the foundry's own blocks", in_blocks, "")


def main(path, design=None, magic_report=None):
    metrics = json.loads(Path(path).read_text())
    in_blocks = []
    if magic_report:
        [layout] = Path(path).parent.glob("def/*.def")
        in_blocks.append(leave_out_blocks(metrics, Path(magic_report).read_text(), layout.read_text()))
    rows, failed = evaluate(metrics)
    rows += in_blocks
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
    parser.add_argument("--magic", metavar="REPORT", help="Magic's report, to leave out the errors inside the foundry's bond pads and SRAM macros")
    arguments = parser.parse_args()
    sys.exit(main(arguments.metrics, arguments.design, arguments.magic))
