"""Prepare a layout that has antenna errors left for new routes around them.

    python3 -m gf180fft.reroute FOLDER/runs/TAG

While a chip is made, a long wire collects charge until the metal layer above
connects it to the gate that drives it, and this can destroy the gate behind it.
LibreLane adds diodes that drain the charge. But now and then it puts every one of
them where the router can only reach it through the layer above, which is too late.

A short blocked area across the long wire, close to its gate, cures that: the router
has to take a higher layer there, so only a short piece stays with the gate.
This writes FOLDER/reroute.yaml, a copy of the layout's settings with such areas,
and prints the command that routes those wires again. No cell moves.
"""

import argparse
import json
import re
from pathlib import Path

NEAR = 40  # um of wire that stay with the gate, if possible
STRAIGHT = 10  # um without a corner on both sides, if possible
DISTANCES = range(20, 81, 2)  # um. The smallest gate may have about 100 um or more, depending on the layer.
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


def wires(layout, net):
    """Return the straight wires and the vias of a net in a DEF file, as pairs of points (layer, x, y)."""
    routes = re.search(rf"^\s*- {re.escape(net)} \(.*?;\s*$", layout[layout.index("\nNETS "):], re.M | re.S)
    if not routes:
        raise ValueError(f"the layout has no net {net}")
    found = []
    for path in re.split(r"\+ ROUTED |\sNEW ", routes[0])[1:]:
        layer, points = number(path.split()[0]), []
        for x, y in POINT.findall(path):
            points.append((layer, points[-1][1] if x == "*" else int(x), points[-1][2] if y == "*" else int(y)))
        found += [(start, end) for start, end in zip(points, points[1:]) if start != end]
        via = re.search(r"\) Via(\d)_", path)
        if via:
            found.append(tuple((int(via[1]) + up, *points[-1][1:]) for up in (0, 1)))
    return found


def number(layer):
    return int(layer.removeprefix("Metal"))


def length(start, end):
    return sum(abs(a - b) for a, b in zip(start[1:], end[1:]))


def connections(found, highest):
    """Split wires where others meet them. Return {point: [neighbors]}, without the layers above `highest`."""
    found = [wire for wire in found if max(point[0] for point in wire) <= highest]
    links = {point: set() for wire in found for point in wire}
    for wire in found:
        low, high = (tuple(edge(values) for values in zip(*wire)) for edge in (min, max))
        on_it = sorted(point for point in links if all(a <= b <= c for a, b, c in zip(low, point, high)))
        for one, other in zip(on_it, on_it[1:]):
            links[one].add(other)
            links[other].add(one)
    return links


def longest_way(links, start, layer):
    """Return the most wire on `layer` between `start` and another point, and the points on the way there."""
    ways, waiting = {start: (0, [start])}, [start]
    while waiting:
        point = waiting.pop()
        so_far, way = ways[point]
        for neighbor in links[point]:
            if neighbor not in ways:
                ways[neighbor] = so_far + length(point, neighbor) * (point[0] == layer), [*way, neighbor]
                waiting.append(neighbor)
    return max(ways.values())


def straight_pieces(way, layer):
    """Return the straight pieces of a way on one layer, as [start, end]. Points in between may only be branches."""
    pieces = []
    for start, end in zip(way, way[1:]):
        if start[0] != layer or end[0] != layer:
            continue
        upright = start[1] == end[1]
        if pieces and pieces[-1][1] == start and (pieces[-1][0][1] == start[1]) == upright:
            pieces[-1][1] = end
        else:
            pieces.append([start, end])
    return pieces


def place(pieces, distance):
    """Return the point after so much wire, whether the wire is vertical there, and how far the next corner is."""
    for start, end in pieces:
        if distance <= length(start, end):
            break
        distance -= length(start, end)
    distance = min(distance, length(start, end))
    x, y = (a + distance / length(start, end) * (b - a) for a, b in zip(start[1:], end[1:]))
    return x, y, start[1] == end[1], min(distance, length(start, end) - distance)


def blocked_areas(layout, net, cell, layer):
    """Return the areas to block, as (layer, left, bottom, right, top) in um."""
    unit = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", layout)[1])
    found = re.search(rf"^\s*- {re.escape(cell)} [^;]*?\+ (?:PLACED|FIXED) \( ({NUMBER}) ({NUMBER}) \)", layout, re.M)
    corner = 0, int(found[1]), int(found[2])
    name, layer = layer, number(layer)

    # While this layer is made, the gate has only the wires up to here. The way to it may
    # leave the layer and come back. A via to Metal1 leads to a pin, and near the gate there
    # may be one to a diode too. The one with the most wire breaks the rule.
    links = connections(wires(layout, net), layer)
    pins = [point for point in links if point[0] == 1]
    near = [pin for pin in pins if length(pin, corner) <= CELL * unit]
    nearest = min(pins or links, key=lambda point: length(point, corner))
    total, way = max(longest_way(links, start, layer) for start in near or [nearest])
    if total == 0:
        raise ValueError(f"net {net} has no wire on {name} that leads to {cell}")
    pieces = straight_pieces(way, layer)

    # An area over another cell's pin would leave the router no way to that pin. One on
    # a short piece to the side of the wire, or near a corner, would be easy to avoid.
    vias = [(int(x), int(y)) for x, y in re.findall(rf"\( (\d+) (\d+) \) Via[1-{layer - 1}]_", layout)]
    vertical = layer % 2 == 0  # the direction of long wires on this layer
    half_x, half_y = (size * unit / 2 for size in ((WIDTH, LENGTH) if vertical else (LENGTH, WIDTH)))
    choices = []
    for distance in sorted(DISTANCES, key=lambda distance: abs(distance - NEAR)):
        x, y, upright, clear = place(pieces, min(distance * unit, total / 2))
        hidden = sum(abs(a - x) <= half_x + unit and abs(b - y) <= half_y + unit for a, b in vias)
        choices.append((upright != vertical, hidden, clear < STRAIGHT * unit, (x - half_x, y - half_y, x + half_x, y + half_y)))
    *_, area = min(choices, key=lambda choice: choice[:3])

    # Below this layer, the wire would stay connected to the gate. So block the layers there too.
    return [(f"Metal{low}", *(round(value / unit, 3) for value in area)) for low in range(2, layer + 1)]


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
    areas = [blocked_areas(layout, *error) for error in found]
    settings = (folder / "config.yaml").read_text()
    if settings.count(LAST_REPAIR) != 1:
        raise SystemExit(f"{folder / 'config.yaml'} doesn't have the steps that gf180fft writes")
    settings = settings.replace(LAST_REPAIR, LAST_REPAIR + STEPS)
    (folder / "reroute.yaml").write_text(block(settings, sum(areas, [])))
    for (net, cell, layer), blocked in zip(found, areas):
        print(f"{net} on {layer}, gate {cell}: blocks {blocked[-1][1:]} um")
    print(f"""\
Run LibreLane again with your usual options, but with this file and these:
  {folder / 'reroute.yaml'} --run-tag {run.name}-rerouted --from Odb.AddRoutingObstructions-1 --with-initial-state {state}""")


if __name__ == "__main__":
    main()
