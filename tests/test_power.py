"""Check the parts of scripts/power.py that work without a finished layout.

The layout job runs all of it.
"""

import json
import re
import sys
from pathlib import Path

import pytest
from gf180fft.generate import generate
from model.fft import Config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import power

REPORT = """\
Annotated 58940 pin activities.
vcd         {recorded}
unannotated     {missing}
Group                  Internal  Switching    Leakage      Total
                          Power      Power      Power      Power (Watts)
----------------------------------------------------------------
Sequential             7.88e-02   9.19e-03   1.59e-06   8.80e-02  60.7%
Combinational          2.89e-02   1.83e-02   1.78e-06   4.72e-02  32.6%
Clock                  1.21e-03   8.41e-03   1.55e-08   9.63e-03   6.6%
Macro                  0.00e+00   0.00e+00   0.00e+00   0.00e+00   0.0%
Pad                    0.00e+00   0.00e+00   0.00e+00   0.00e+00   0.0%
----------------------------------------------------------------
Total                  1.09e-01   3.59e-02   3.39e-06   1.45e-01 100.0%
                          75.2%      24.8%       0.0%
########## IR report #################
Total power      : 1.45e-01 W
Supply voltage   : 5.00e+00 V
"""


def test_total_power():
    assert power.read_report(REPORT.format(recorded=58940, missing=0)) == pytest.approx(145)
    assert power.read_report(REPORT.format(recorded=58940, missing=500)) == pytest.approx(145)


@pytest.mark.parametrize("recorded,missing", [(58940, 600), (71, 58869), (0, 58940)])
def test_power_of_unrecorded_pins_is_refused(recorded, missing):
    with pytest.raises(ValueError, match="none for"):
        power.read_report(REPORT.format(recorded=recorded, missing=missing))


DROPS = """\
########## IR report #################
Net              : {net}
Corner           : default
Total power      : 2.15e-01 W
Supply voltage   : {supply} V
Worstcase voltage: {worst} V
Average voltage  : {average} V
Average IR drop  : 5.80e-04 V
Worstcase IR drop: {drop} V
Percentage drop  : 0.04 %
######################################
"""


def test_voltage_drops():
    first = DROPS.format(net="VDD", supply="5.00e+00", worst="5.00e+00", average="5.00e+00", drop="2.37e-03")
    second = DROPS.format(net="VSS", supply="0.00e+00", worst="1.63e-03", average="5.64e-04", drop="1.63e-03")
    assert power.read_drops(REPORT.format(recorded=58940, missing=0) + first + second) == [0.00237, 0.00163]
    assert power.read_drops(REPORT.format(recorded=58940, missing=0)) == []


MACRO_POWER = """\
    internal_power() {{
        when : "{when}";
        rise_power(power_template) {{
            index_1 ("0.02, 1.547");
            values  ("{energy}, {energy}");
        }}
        fall_power(power_template) {{
            index_1 ("0.02, 1.547");
            values  ("{fall}, {fall}");
        }}
    }}
"""


def test_macros_take_power_once_for_each_access():
    accesses = [("!CEN & !GWEN", "939.625"), ("CEN", "0.000343015"), ("!CEN & GWEN", "841.225")]
    library = "".join(MACRO_POWER.format(when=when, energy=energy, fall=energy) for when, energy in accesses)
    wanted = "".join(MACRO_POWER.format(when=when, energy=energy, fall=0) for when, energy in accesses)
    assert power.macro_library(library) == wanted
    with pytest.raises(ValueError, match="not 6"):
        power.macro_library(library * 2)


LAYOUT = """\
UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 800000 {height} ) ;
VIAS 3 ;
    - via1_2_small + VIARULE Via1_GEN_HH + CUTSIZE 520 520  + LAYERS Metal1 Via1 Metal2  + CUTSPACING 520 520  + ENCLOSURE 100 40  + ROWCOL 1 3  ;
    - via3_4_large + VIARULE Via3_GEN_HH + CUTSIZE 520 520  + LAYERS Metal3 Via3 Metal4  + CUTSPACING 520 760  + ENCLOSURE 100 40  + ROWCOL 2 3  ;
    - via3_4_single + VIARULE Via3_GEN_HH + CUTSIZE 520 520  + LAYERS Metal3 Via3 Metal4  + CUTSPACING 520 520  + ENCLOSURE 100 40  ;
END VIAS
PINS 1 ;
    - VDD + NET VDD + SPECIAL + DIRECTION INOUT + USE POWER ;
END PINS
SPECIALNETS 2 ;
    - VDD ( PIN VDD ) ( * VDD ) + USE POWER
      + ROUTED Metal1 0 + SHAPE STRIPE ( 65120 31360 ) via1_2_small
      NEW Metal3 0 + SHAPE STRIPE ( 65120 31360 ) via3_4_large
      NEW Metal1 1200 + SHAPE FOLLOWPIN ( 13440 31360 ) ( 786240 31360 )
      NEW Metal4 3200 + SHAPE STRIPE ( 65120 30160 ) ( 65120 600000 )
      NEW Metal4 3200 + SHAPE STRIPE ( 372320 30160 ) ( * 600000 ) ;
    - VSS ( PIN VSS ) ( * VSS ) + USE GROUND
      + ROUTED Metal1 1200 + SHAPE FOLLOWPIN ( 13440 39200 ) ( 786240 39200 )
      NEW Metal3 0 + SHAPE STRIPE ( 71720 39200 ) via3_4_single
      NEW Metal4 {width} + SHAPE STRIPE ( 71720 30160 ) ( 71720 600000 ) ;
END SPECIALNETS
"""


def test_read_grid():
    grid = power.read_grid(LAYOUT.format(height=630000, width=4000))
    cuts = {
        ("VDD", "Metal1"): [(32.04, 15.68), (32.56, 15.68), (33.08, 15.68)],
        ("VDD", "Metal3"): [(x, y) for y in (15.36, 16.0) for x in (32.04, 32.56, 33.08)],
        ("VSS", "Metal3"): [(35.86, 19.6)],
    }
    assert grid == (315, {"VDD": [32.56, 186.16], "VSS": [35.86]}, {"Metal1": 0.6, "Metal4": 1.6}, cuts)
    with pytest.raises(ValueError, match="Metal5"):
        power.read_grid(LAYOUT.format(height=630000, width=4000).replace("Metal4 4000", "Metal5 4000"))


@pytest.mark.parametrize("first", range(0, 150, 10))
@pytest.mark.parametrize("height", [160, 299.9, 300.1, 781, 2662.71])
def test_block_is_fed_as_far_apart_as_allowed(height, first):
    points = power.feeds(power.Grid(height, {"VDD": [10, 160], "VSS": [15]}, {}, {}), "VDD", first)
    assert {x for x, _ in points} == {10, 160}
    places = [y for x, y in points if x == 10]
    assert first in places and places == sorted(places) and places[0] >= 0 and places[-1] <= height
    # From the lower edge to the first, half way from each to the next, and from the last to the upper edge
    reach = [places[0], *((b - a) / 2 for a, b in zip(places, places[1:])), height - places[-1]]
    assert max(reach) <= power.REACH
    # All gaps are as wide as allowed, except for one at each edge
    assert set(reach[2:-2]) <= {power.REACH}


def test_currents_are_compared_with_the_limits():
    cuts = {("VDD", "Metal1"): [(4.5, 7.5), (5.0, 7.5), (5.5, 7.5)], ("VSS", "Metal3"): [(5.0, 0.4 * y) for y in range(30)]}
    grid = power.Grid(315, {}, {"Metal1": 0.6, "Metal4": 1.6}, cuts)

    def piece(layer0, layer1, current, place0=("4.8", "7.5"), place1=("5.0", "7.5")):
        keys = ("Node0 Layer", "Node0 X location", "Node0 Y location", "Node1 Layer", "Node1 X location", "Node1 Y location")
        return {**dict(zip(keys, (layer0, *place0, layer1, *place1))), "Current": current}

    wires = [
        piece("Metal1", "Metal1", "1.000e-05"), piece("Metal1", "Metal1", "-2.010e-04"), piece("Metal2", "Metal2", "9.000e-01"),
        piece("Metal4", "Metal4", "1.072e-03"),
    ]
    # The foundry allows 0.402 mA in the rails, 1.072 mA in the straps, and 0.54 mA in the small via.
    small = piece("Metal1", "Metal2", "5.400e-05")
    assert power.loads(grid, {"VDD": [*wires, small]}) == pytest.approx({"Metal1": 0.55, "Metal4": 1.1, "vias": 0.11})
    # OpenROAD's first two pieces of the large one have 10 and 20 cuts. The third one is nearest to none and joins the second.
    ends = [("-0.900e-03", (5, 2.0)), ("1.700e-03", (5, 5.8)), ("1.000e-03", (7.5, 5.8))]
    large = [piece("Metal4", "Metal3", current, end, (9, 9)) for current, end in ends]
    both = {"VDD": [*wires, small], "VSS": large}
    assert power.loads(grid, both) == pytest.approx({"Metal1": 0.55, "Metal4": 1.1, "vias": 0.825})
    with pytest.raises(ValueError, match="no cuts for"):
        power.loads(grid, {"VDD": [piece("Metal2", "Metal3", "1.000e-05")]})
    with pytest.raises(ValueError, match="no current for"):
        power.loads(grid, {"VSS": large[:1]})


def switching(path):
    """Return {name: how often it changed} for the ports, and the time from the first record to the last in ps."""
    names, values, changes, times = {}, {}, {}, []
    header, body = path.read_text().split("$enddefinitions $end")
    assert "$timescale 1ps $end" in header
    for symbol, name in re.findall(r"\$var wire +\d+ (\S+) (\w+) ", header.split("$scope")[1]):
        names[symbol], changes[name] = name, 0
    for line in body.split("\n"):
        if line.startswith("#"):
            times.append(int(line[1:]))
        elif match := re.fullmatch(r"([01])(\S+)|b([01]+) (\S+)", line):
            value, name = match[1] or match[3], names.get(match[2] or match[4])
            if name and values.get(name) not in (None, value):
                changes[name] += 1
            values[name] = value
    return changes, times[-1] - times[0], values


def test_record(tmp_path):
    config = Config(16)
    files = generate(config, tmp_path / "design")
    power.record(files, json.loads((tmp_path / "design" / "summary.json").read_text()), tmp_path)
    for state, valid in (("busy", "1"), ("idle", "0")):
        changes, duration, values = switching(tmp_path / f"{state}.vcd")
        # 64 clocks of 25 ns, from the first falling edge to the last rising one
        assert (changes["clk"], duration) == (127, 127 * 12_500)
        assert changes["i_re"] > 60 and changes["i_im"] > 60
        assert (values["rst"], values["i_valid"], values["o_valid"], values["o_ready"]) == ("0", valid, valid, "1")
        if state == "busy":
            assert changes["o_re"] > 60 and changes["o_im"] > 60
        else:
            assert changes["o_re"] == changes["o_im"] == changes["o_valid"] == 0
