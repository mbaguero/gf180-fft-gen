"""Check where the wires with antenna errors get blocked, so that the router finds other ways for them.

Whether the layout is clean after that, only LibreLane can tell.
"""

import json
import sys

import pytest
import yaml
from gf180fft import reroute
from gf180fft.generate import generate
from model.fft import Config

# From a real layout. The wire on Metal2 has small steps on its way up from the gate of `_59951_`.
LAYOUT = r"""
VERSION 5.8 ;
UNITS DISTANCE MICRONS 2000 ;
COMPONENTS 5 ;
    - ANTENNA_6 gf180mcu_fd_sc_mcu7t5v0__antenna + SOURCE TIMING + PLACED ( 1542240 1199520 ) FS ;
    - _59951_ gf180mcu_fd_sc_mcu7t5v0__dffq_1 + PLACED ( 1542240 1246560 ) FS ;
    - _5995_ gf180mcu_fd_sc_mcu7t5v0__dffq_1 + PLACED ( 20 20 ) FS ;
    - u_a.g\[3\] gf180mcu_fd_sc_mcu7t5v0__dffq_1 + FIXED ( 0 0 ) N ;
    - wire1364 gf180mcu_fd_sc_mcu7t5v0__buf_2 + PLACED ( 1551200 925120 ) FN ;
END COMPONENTS
NETS 3 ;
    - net136 ( _5995_ D ) + USE SIGNAL
      + ROUTED Metal2 ( 0 0 ) ( * 900000 ) ;
    - net1364 ( ANTENNA_6 I ) ( _59951_ D ) ( wire1364 Z ) + USE SIGNAL
      + ROUTED Metal2 ( 1551760 930160 ) ( 1552880 * )
      NEW Metal2 ( 1551760 930160 ) ( * 942480 )
      NEW Metal3 ( 1551760 942480 ) ( 1555120 * )
      NEW Metal2 ( 1555120 942480 0 ) ( * 1024800 )
      NEW Metal2 ( 1552880 1024800 ) ( 1555120 * )
      NEW Metal2 ( 1552880 1024800 ) ( * 1251600 )
      NEW Metal1 ( 1552880 930160 ) Via1_VV
      NEW Metal2 ( 1551760 942480 ) Via2_VV ;
    - y\[0\] ( u_a.g\[3\] Q ) + USE SIGNAL
      + ROUTED Metal3 ( 0 1000 ) ( 400000 * ) ;
END NETS
"""

REPORT = """\
Net: net1364
  Pin:   _59951_/D (gf180mcu_fd_sc_mcu7t5v0__dffq_1)
    Layer: Via1
      Partial area ratio:    0.17
      Required ratio:   20.00 (Gate area)
    Layer: Metal2
      Partial area ratio:  522.74
      Required ratio:  400.00 (Side area) (VIOLATED)
    Layer: Metal3
      Partial area ratio:    0.10

Net: y\\[0\\]
  Pin:   u_a.g\\[3\\]/D (gf180mcu_fd_sc_mcu7t5v0__dffq_1)
    Layer: Metal3
      Partial area ratio:  408.10
      Required ratio:  400.00 (Side area) (VIOLATED)
"""


def test_report_names_the_nets_gates_and_layers():
    assert reroute.errors(REPORT) == [("net1364", "_59951_", "Metal2"), (r"y\[0\]", r"u_a.g\[3\]", "Metal3")]
    assert reroute.errors(REPORT.replace(" (VIOLATED)", "")) == []


def test_area_crosses_the_wire_near_the_gate():
    # The wire ends at y = 625.8 um, near the gate, so 40 um below that.
    assert reroute.blocked_area(LAYOUT, "net1364", "_59951_", "Metal2") == ("Metal2", 773.44, 585.5, 779.44, 586.1)
    # Across a horizontal wire, the area is upright.
    assert reroute.blocked_area(LAYOUT, r"y\[0\]", r"u_a.g\[3\]", "Metal3") == ("Metal3", 39.7, -2.5, 40.3, 3.5)


def test_area_follows_the_wire_around_corners():
    layout = LAYOUT.replace("( 1552880 1024800 ) ( * 1251600 )", "( 1552880 1201600 ) ( * 1251600 )").replace(
        "( 1552880 1024800 ) ( 1555120 * )", "( 1552880 1201600 ) ( 1555120 * )").replace("( * 1024800 )", "( * 1201600 )")
    # 25 um up to the corner, 1.12 um to the side, and the rest from there.
    assert reroute.blocked_area(layout, "net1364", "_59951_", "Metal2") == ("Metal2", 774.56, 586.62, 780.56, 587.22)


def test_area_leaves_the_pins_of_other_cells_free():
    # A via to a pin, 40 um from the gate and 2 um beside the wire. The next place to try is 2 um closer to the gate.
    pin = "NEW Metal1 ( 1556880 1171600 ) Via1_VV"
    layout = LAYOUT.replace("NEW Metal2 ( 1551760 942480 ) Via2_VV", f"{pin}\n      NEW Metal2 ( 1551760 942480 ) Via2_VV")
    assert reroute.blocked_area(layout, "net1364", "_59951_", "Metal2") == ("Metal2", 773.44, 587.5, 779.44, 588.1)
    # A via to the layer above doesn't lead to a pin.
    layout = layout.replace(pin, pin.replace("Via1", "Via2"))
    assert reroute.blocked_area(layout, "net1364", "_59951_", "Metal2") == ("Metal2", 773.44, 585.5, 779.44, 586.1)


def test_short_wire_is_cut_in_the_middle():
    layout = LAYOUT.replace("( 400000 * )", "( 60000 * )")
    assert reroute.blocked_area(layout, r"y\[0\]", r"u_a.g\[3\]", "Metal3") == ("Metal3", 14.7, -2.5, 15.3, 3.5)


def test_missing_wires_are_reported():
    with pytest.raises(ValueError, match="no net net13"):
        reroute.blocked_area(LAYOUT, "net13", "_59951_", "Metal2")
    with pytest.raises(ValueError, match="no wire on Metal4"):
        reroute.blocked_area(LAYOUT, "net1364", "_59951_", "Metal4")


@pytest.fixture
def run(tmp_path):
    """A generated FFT with as much of a LibreLane run as the tool reads."""
    generate(Config(16), tmp_path / "fft16")
    run = tmp_path / "fft16" / "runs" / "local"
    for step in ("9-openroad-checkantennas", "56-openroad-checkantennas-1", "55-odb-removeroutingobstructions"):
        (run / step / "reports").mkdir(parents=True)
    (run / "9-openroad-checkantennas" / "reports" / "antenna.rpt").write_text("")
    (run / "56-openroad-checkantennas-1" / "reports" / "antenna.rpt").write_text(REPORT)
    (run / "layout.def").write_text(LAYOUT)
    state = {"def": str(run / "layout.def"), "metrics": {}}
    (run / "55-odb-removeroutingobstructions" / "state_out.json").write_text(json.dumps(state))
    return run


def test_settings_get_the_areas_and_two_steps(run, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reroute", str(run)])
    reroute.main()
    old, new = (yaml.safe_load((run.parent.parent / f"{name}.yaml").read_text()) for name in ("config", "reroute"))
    assert new.pop("ROUTING_OBSTRUCTIONS") == [
        ["Metal2", 773.44, 585.5, 779.44, 586.1], ["Metal3", 39.7, -2.5, 40.3, 3.5],
    ]
    steps = new["meta"]["substituting_steps"]
    assert list(steps.items())[-2:] == [
        ("+OpenROAD.RepairAntennasPostDRT-4", "Odb.AddRoutingObstructions"),
        ("+Odb.AddRoutingObstructions-1", "OpenROAD.DetailedRouting"),
    ]
    for step in list(steps)[-2:]:
        del steps[step]
    assert new == old
    command = capsys.readouterr().out.splitlines()[-1]
    assert "--run-tag local-rerouted --from Odb.AddRoutingObstructions-1" in command
    assert command.endswith("55-odb-removeroutingobstructions/state_out.json")


def test_areas_that_a_design_with_sram_blocks_stay_blocked(tmp_path):
    generate(Config(1024), tmp_path, sram=512)
    settings = (tmp_path / "config.yaml").read_text()
    old = yaml.safe_load(settings)
    new = yaml.safe_load(reroute.block(settings, [("Metal2", 1, 2, 3.5, 4)]))
    assert old["ROUTING_OBSTRUCTIONS"][0][0] == "Metal5"
    assert new.pop("ROUTING_OBSTRUCTIONS") == [*old.pop("ROUTING_OBSTRUCTIONS"), ["Metal2", 1, 2, 3.5, 4]]
    assert new == old


def test_layout_without_antenna_errors_is_left_alone(run, monkeypatch):
    (run / "56-openroad-checkantennas-1" / "reports" / "antenna.rpt").write_text(REPORT.replace(" (VIOLATED)", ""))
    monkeypatch.setattr(sys, "argv", ["reroute", str(run)])
    with pytest.raises(SystemExit, match="has no antenna errors"):
        reroute.main()
    assert not (run.parent.parent / "reroute.yaml").exists()
