import sys
from pathlib import Path

import pytest
from gf180fft.generate import generate
from model.fft import Config

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_layout
import nightly
import path_guard

CLEAN = {key: 0 for key in check_layout.MUST_BE_ZERO.values()}


def test_clean_layout_passes():
    assert check_layout.evaluate(CLEAN)[1] == []


@pytest.mark.parametrize("key", CLEAN)
def test_any_violation_fails(key):
    assert len(check_layout.evaluate({**CLEAN, key: 1})[1]) == 1


@pytest.mark.parametrize("key", CLEAN)
def test_missing_metric_fails(key):
    metrics = {name: value for name, value in CLEAN.items() if name != key}
    assert len(check_layout.evaluate(metrics)[1]) == 1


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
