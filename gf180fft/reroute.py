"""Prepare a layout that has antenna errors left for new routes around them.

    python3 -m gf180fft.reroute FOLDER/runs/TAG

While a chip is made, a long wire collects charge until the metal layer above
connects it to the gate that drives it, and this can destroy the gate behind it.
LibreLane adds diodes that drain the charge. But now and then it puts every one of
them where the router can only reach it through the layer above, which is too late.

A short blocked area across the long wire, close to its gate, always helps: the
router has to leave the layer there, so only a short piece stays with the gate.
This writes FOLDER/reroute.yaml, a copy of the layout's settings with such areas,
and prints the command that routes those wires again. No cell moves.
"""

import argparse
import json
import re
from pathlib import Path

NEAR = 40  # um of wire that stay with the gate, if possible
DISTANCES = range(20, 81, 2)  # um. The rule allows about 146 um at the smallest gate.
CELL = 25  # um. No cell is wider, so a wire to its gate ends within this distance from its corner.
WIDTH, LENGTH = 6, 0.6  # um across and along the wire. The router needs room to change layers on both sides.
NUMBER = r"-?\d+"
POINT = re.compile(rf"\( ({NUMBER}|\*) ({NUMBER}|\*)(?: {NUMBER})? \)")

# The steps go right behind the last antenna repair.
STEPS = """\
    +OpenROAD.RepairAntennasPostDRT-4: Odb.AddRoutingObstructions
    +Odb.AddRoutingObstructions-1: OpenROAD.DetailedRouting
"""
LAST_REPAIR = "    +OpenROAD.RepairAntennasPostDRT-3: OpenROAD.RepairAntennasPostDRT\n"


def errors(report):
    """Return (net, cell, layer) for each antenna error in OpenROAD's report."""
    found, net, cell, layer = [], None, None, None
    for line in report.splitlines():
        match = re.match(r"\s*(Net|Pin|Layer):\s+(\S+)", line)
        if match:
            kind, name = match.groups()
            if kind == "Net":
                net = name
            elif kind == "Pin":
                cell = name.rpartition("/")[0]
            else:
                layer = name
        elif "VIOLATED" in line and (net, cell, layer) not in found:
            found.append((net, cell, layer))
    return found


def wires(layout, net, layer):
    """Return the straight wires of a net on one layer of a DEF file, as pairs of points."""
    routes = re.search(rf"^\s*- {re.escape(net)} \(.*?;\s*$", layout[layout.index("\nNETS "):], re.M | re.S)
    if not routes:
        raise ValueError(f"the layout has no net {net}")
    found = []
    for path in re.split(r"\+ ROUTED |\sNEW ", routes[0])[1:]:
        if path.split()[0] != layer:
            continue
        points = []
        for x, y in POINT.findall(path):
            points.append((points[-1][0] if x == "*" else int(x), points[-1][1] if y == "*" else int(y)))
        found += [(start, end) for start, end in zip(points, points[1:]) if start != end]
    return found


def length(start, end):
    return sum(abs(a - b) for a, b in zip(start, end))


def pieces(found):
    """Split wires where others meet them, and return each connected piece as {point: [neighbors]}."""
    points = {point for wire in found for point in wire}
    links = {point: set() for point in points}
    for start, end in found:
        low, high = (min(start[0], end[0]), min(start[1], end[1])), (max(start[0], end[0]), max(start[1], end[1]))
        on_it = sorted(p for p in points if low[0] <= p[0] <= high[0] and low[1] <= p[1] <= high[1])
        for one, other in zip(on_it, on_it[1:]):
            links[one].add(other)
            links[other].add(one)
    result = []
    while links:
        piece, waiting = {}, [next(iter(links))]
        while waiting:
            point = waiting.pop()
            if point in links:
                piece[point] = links.pop(point)
                waiting += piece[point]
        result.append(piece)
    return result


def longest_way(piece, start):
    """Return the points on the way from `start` to the point of a piece that is farthest along its wires."""
    ways, waiting = {start: (0, [start])}, [start]
    while waiting:
        point = waiting.pop()
        so_far, way = ways[point]
        for neighbor in piece[point]:
            if neighbor not in ways:
                ways[neighbor] = so_far + length(point, neighbor), [*way, neighbor]
                waiting.append(neighbor)
    return max(ways.values())


def pin_accesses(layout, layer):
    """Return the points where wires on a layer end in a via to the layer below. On Metal2, those lead to pins."""
    cut = f"Via{int(layer.removeprefix('Metal')) - 1}_"
    return [(int(x), int(y)) for x, y in re.findall(rf"\( (\d+) (\d+) \) {cut}", layout)]


def place(way, distance):
    """Return the point at a distance along the way, and whether the wire is vertical there."""
    for start, end in zip(way, way[1:]):
        if distance <= length(start, end):
            break
        distance -= length(start, end)
    part = distance / length(start, end)
    return [a + part * (b - a) for a, b in zip(start, end)], start[0] == end[0]


def blocked_area(layout, net, cell, layer):
    """Return the area to block, as (layer, left, bottom, right, top) in um."""
    unit = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", layout)[1])
    found = re.search(rf"^\s*- {re.escape(cell)} [^;]*?\+ (?:PLACED|FIXED) \( ({NUMBER}) ({NUMBER}) \)", layout, re.M)
    corner = int(found[1]), int(found[2])

    # Several pieces of the net may end near the gate, for diodes too. The longest breaks the rule.
    ways = []
    for piece in pieces(wires(layout, net, layer)):
        start = min(piece, key=lambda point: length(point, corner))
        ways.append((length(start, corner) > CELL * unit, *longest_way(piece, start)))
    if not ways:
        raise ValueError(f"net {net} has no wire on {layer}")
    _, total, way = max(ways, key=lambda each: (not each[0], each[1]))

    # An area over another cell's pin would leave the router no way to that pin, and
    # one on a short piece to the side of the wire would be easy to avoid.
    accesses = pin_accesses(layout, layer)
    vertical = int(layer.removeprefix("Metal")) % 2 == 0  # the direction of long wires on this layer
    half_x, half_y = (size * unit / 2 for size in ((WIDTH, LENGTH) if vertical else (LENGTH, WIDTH)))
    choices = []
    for distance in sorted(DISTANCES, key=lambda distance: abs(distance - NEAR)):
        (x, y), upright = place(way, min(distance * unit, total / 2))
        hidden = sum(abs(a - x) <= half_x + unit and abs(b - y) <= half_y + unit for a, b in accesses)
        choices.append((upright != vertical, hidden, (x - half_x, y - half_y, x + half_x, y + half_y)))
    *_, area = min(choices, key=lambda choice: choice[:2])
    return (layer, *(round(value / unit, 3) for value in area))


def block(settings, areas):
    """Add areas to the ones that the settings already block. With SRAM, those cover Metal5."""
    added = ", ".join(f"[{', '.join(map(str, area))}]" for area in areas)
    old = re.search(r"^ROUTING_OBSTRUCTIONS: \[(.*)\]$", settings, re.M)
    if old:
        return settings.replace(old[0], f"ROUTING_OBSTRUCTIONS: [{old[1]}, {added}]")
    return f"{settings}\n# Written by gf180fft.reroute\nROUTING_OBSTRUCTIONS: [{added}]\n"


def latest(run, step):
    """Return the folder of the last step with this name in a run."""
    folders = [folder for folder in run.glob(f"*-{step}") if folder.name.partition("-")[0].isdigit()]
    if not folders:
        raise SystemExit(f"{run} has no step {step}")
    return max(folders, key=lambda folder: int(folder.name.partition("-")[0]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="folder of a finished LibreLane run, such as build/fft64/runs/local")
    run = parser.parse_args().run
    folder = run.parent.parent

    found = errors((latest(run, "openroad-checkantennas-1") / "reports" / "antenna.rpt").read_text())
    if not found:
        raise SystemExit("The layout has no antenna errors, so new routes don't help.")
    state = latest(run, "odb-removeroutingobstructions") / "state_out.json"
    layout = Path(json.loads(state.read_text())["def"]).read_text()
    areas = [blocked_area(layout, *error) for error in found]
    settings = (folder / "config.yaml").read_text()
    if settings.count(LAST_REPAIR) != 1:
        raise SystemExit(f"{folder / 'config.yaml'} doesn't have the steps that gf180fft writes")
    settings = settings.replace(LAST_REPAIR, LAST_REPAIR + STEPS)
    (folder / "reroute.yaml").write_text(block(settings, areas))
    for (net, cell, layer), area in zip(found, areas):
        print(f"{net} on {layer}, gate {cell}: blocks {area[1:]} um")
    print(f"""\
Run LibreLane again with your usual options, but with this file and these:
  {folder / 'reroute.yaml'} --run-tag {run.name}-rerouted --from Odb.AddRoutingObstructions-1 --with-initial-state {state}""")


if __name__ == "__main__":
    main()
