import json
import re
import sys
from pathlib import Path

import pytest
from gf180fft.generate import generate
from model.fft import Config

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_layout
import nightly
import path_guard

CLEAN = {key: 0 for key in check_layout.MUST_BE_ZERO.values()}
AREAS = {key: 1000 for key in check_layout.AREAS.values()}


def test_clean_layout_passes():
    assert check_layout.evaluate(CLEAN)[1] == []


@pytest.mark.parametrize("key", CLEAN)
def test_any_violation_fails(key):
    assert len(check_layout.evaluate({**CLEAN, key: 1})[1]) == 1


@pytest.mark.parametrize("key", CLEAN)
def test_missing_metric_fails(key):
    metrics = {name: value for name, value in CLEAN.items() if name != key}
    assert len(check_layout.evaluate(metrics)[1]) == 1


def layout_passes(tmp_path, monkeypatch, metrics, design="fft"):
    (tmp_path / "metrics.json").write_text(json.dumps({**CLEAN, **metrics}))
    (tmp_path / "area.json").write_text(json.dumps({"fft": AREAS}))
    monkeypatch.setattr(check_layout, "BASELINES", tmp_path / "area.json")
    return check_layout.main(tmp_path / "metrics.json", design) == 0


@pytest.mark.parametrize("area", (500, 1000, 1050))
def test_area_within_the_limit_passes(tmp_path, monkeypatch, area):
    assert layout_passes(tmp_path, monkeypatch, {key: area for key in AREAS})


@pytest.mark.parametrize("area", (1051, None))
@pytest.mark.parametrize("key", AREAS)
def test_area_that_grew_or_is_missing_fails(tmp_path, monkeypatch, key, area):
    assert not layout_passes(tmp_path, monkeypatch, {**AREAS, key: area})


def test_design_without_a_recorded_area_can_be_tried(tmp_path, monkeypatch):
    assert layout_passes(tmp_path, monkeypatch, AREAS, design="new")
    assert not layout_passes(tmp_path, monkeypatch, {**AREAS, "route__drc_errors": 1}, design="new")


def test_every_design_in_the_workflows_has_a_recorded_area():
    """Otherwise its growth would go unnoticed."""
    workflows = (ROOT / ".github" / "workflows" / f"{name}.yml" for name in ("checks", "nightly"))
    designs = {name for file in workflows for name in re.findall(r'"name": "([^"]+)"', file.read_text())}
    recorded = json.loads((ROOT / "baselines" / "area.json").read_text())
    assert designs == set(recorded)
    assert all(set(areas) == set(AREAS) for areas in recorded.values())


def test_rtl_change_needs_no_approval():
    assert not path_guard.needs_approval([{"filename": "rtl/gf180fft_mul.v"}])


@pytest.mark.parametrize("name", ["tests/test_multiplier.py", ".github/workflows/checks.yml", "agents/builder.md", "CLAUDE.md"])
def test_protected_change_needs_approval(name):
    assert path_guard.needs_approval([{"filename": "rtl/a.v"}, {"filename": name}])


def test_moving_a_file_out_of_a_protected_folder_needs_approval():
    assert path_guard.needs_approval([{"filename": "old.py", "previous_filename": "tests/old.py"}])


def test_truncated_file_list_needs_approval():
    assert path_guard.needs_approval([{"filename": f"rtl/{i}.v"} for i in range(path_guard.API_FILE_LIMIT)])


def test_nightly_seed_replays_the_same_run():
    assert nightly.draw(7, 20) == nightly.draw(7, 20) != nightly.draw(8, 20)
    assert {config.points for config, _ in nightly.draw(7, 7)} == set(nightly.SIZES)
    assert {config.natural_order for config, _ in nightly.draw(7, 7)} == {False, True}


def test_nightly_reports_a_broken_design(monkeypatch):
    def broken(config, folder):
        files = generate(config, folder)
        path = next(file for file in files if file.stem == "gf180fft_slice")
        source = path.read_text()
        assert "full ? spare : i_data" in source
        path.write_text(source.replace("full ? spare : i_data", "full ? ~spare : i_data"))
        return files

    case = (Config(16), 1)
    assert nightly.run_case(case) is None
    monkeypatch.setattr(nightly, "generate", broken)
    assert "tests failed" in nightly.run_case(case)
