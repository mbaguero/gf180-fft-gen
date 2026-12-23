import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import check_layout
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


@pytest.mark.parametrize("name", ["tests/test_multiplier.py", ".github/workflows/checks.yml", "CLAUDE.md"])
def test_protected_change_needs_approval(name):
    assert path_guard.needs_approval([{"filename": "rtl/a.v"}, {"filename": name}])


def test_moving_a_file_out_of_a_protected_folder_needs_approval():
    assert path_guard.needs_approval([{"filename": "old.py", "previous_filename": "tests/old.py"}])


def test_truncated_file_list_needs_approval():
    assert path_guard.needs_approval([{"filename": f"rtl/{i}.v"} for i in range(path_guard.API_FILE_LIMIT)])
