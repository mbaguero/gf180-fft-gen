"""Check which options get a layout past a step that left overlapping cells."""

import json
import sys

import pytest
import yaml
from gf180fft import nudge
from gf180fft.generate import generate
from model.fft import Config

# From a real layout.
LOG = """\
[WARNING DPL-0701] NegotiationLegalizer did not fully converge. Violations remain: 4
[WARNING DPL-0005] Overlap check failed (2).
 _067447_ (gf180mcu_fd_sc_mcu7t5v0__latq_1) overlaps _067095_ (gf180mcu_fd_sc_mcu7t5v0__latq_1)
[ERROR DPL-0033] detailed placement checks failed during check placement.
"""


def stopped(run, folder, step, log=LOG, **settings):
    """Write what LibreLane leaves behind when it stops in a step."""
    (run / folder).mkdir(parents=True)
    (run / folder / "config.json").write_text(json.dumps({**settings, "meta": {"step": step}}))
    (run / folder / "step.log").write_text(log)
    return run


@pytest.mark.parametrize("folder,step,setting,old,new", [
    ("45-openroad-repairdesignpostgrt-1", "OpenROAD.RepairDesignPostGRT", "GRT_DESIGN_REPAIR_MAX_SLEW_PCT", 35, "36"),
    ("41-openroad-repairdesignpostgrt", "OpenROAD.RepairDesignPostGRT", "GRT_DESIGN_REPAIR_MAX_SLEW_PCT", 36, "37"),
    ("36-openroad-resizertimingpostcts", "OpenROAD.ResizerTimingPostCTS", "PL_RESIZER_HOLD_SLACK_MARGIN", 0.3, "0.31"),
    ("47-openroad-resizertimingpostgrt-1", "OpenROAD.ResizerTimingPostGRT", "GRT_RESIZER_HOLD_SLACK_MARGIN", 0.31, "0.32"),
])
def test_next_try_starts_at_the_step_with_more_margin(tmp_path, monkeypatch, capsys, folder, step, setting, old, new):
    run = stopped(tmp_path / "fft64" / "runs" / "local", folder, step, **{setting: old})
    (run / "9-yosys-synthesis").mkdir()
    (run / "tmp").mkdir()
    monkeypatch.setattr(sys, "argv", ["nudge", str(run)])
    nudge.main()
    number = "-1" if folder.endswith("-1") else ""
    assert capsys.readouterr().out.splitlines()[-1].split() == [
        f"{tmp_path}/fft64/config.yaml", "--run-tag", "local-nudged", "--from", f"{step}{number}",
        "--with-initial-state", f"{run / folder}/state_in.json", "-c", f"{setting}={new}",
    ]


def test_other_failures_are_left_alone(tmp_path):
    step = "OpenROAD.RepairDesignPostGRT"
    with pytest.raises(SystemExit, match="no overlapping cells"):
        nudge.options(stopped(tmp_path / "a", "45-openroad-repairdesignpostgrt-1", step, log="[ERROR GRT-0116] congestion\n"))
    with pytest.raises(SystemExit, match="OpenROAD.CTS has no margin"):
        nudge.options(stopped(tmp_path / "b", "35-openroad-cts", "OpenROAD.CTS"))
    with pytest.raises(SystemExit, match="not the folder of a LibreLane run"):
        nudge.options(tmp_path / "c")


def test_only_the_last_step_counts(tmp_path):
    run = stopped(tmp_path, "45-openroad-repairdesignpostgrt-1", "OpenROAD.RepairDesignPostGRT")
    stopped(run, "88-checker-setupviolations", "Checker.SetupViolations", log="Setup violations found\n")
    with pytest.raises(SystemExit, match="no overlapping cells"):
        nudge.options(run)


@pytest.mark.parametrize("clock_mhz", [40, 60])
def test_every_design_has_these_settings(tmp_path, clock_mhz):
    generate(Config(64), tmp_path / "fft", clock_mhz)
    settings = yaml.safe_load((tmp_path / "fft" / "config.yaml").read_text())
    assert all(setting in settings for setting, _ in nudge.MARGINS.values())
