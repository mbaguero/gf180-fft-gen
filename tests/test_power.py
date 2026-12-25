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
"""


def test_total_power():
    assert power.read_report(REPORT.format(recorded=58940, missing=0)) == pytest.approx(145)
    assert power.read_report(REPORT.format(recorded=58940, missing=500)) == pytest.approx(145)


@pytest.mark.parametrize("recorded,missing", [(58940, 600), (71, 58869), (0, 58940)])
def test_power_of_unrecorded_pins_is_refused(recorded, missing):
    with pytest.raises(ValueError, match="none for"):
        power.read_report(REPORT.format(recorded=recorded, missing=missing))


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
