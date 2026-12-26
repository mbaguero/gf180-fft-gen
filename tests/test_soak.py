"""Check the model for many frames at once, and the long streams that rely on it."""

import sys
from pathlib import Path

import numpy as np
import pytest
from batch_model import transform_all
from gf180fft.generate import generate
from model.fft import Config, transform

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import nightly
import soak

CONFIGS = [Config(size) for size in nightly.SIZES] + [config for config, *_ in nightly.draw(3, 21)]


@pytest.mark.parametrize("config", CONFIGS, ids=str)
def test_batch_model_matches_the_reference(config):
    samples = soak.draw_frames(np.random.default_rng(1), 6400 // config.points, config)
    results = np.stack(transform_all(*samples, config), axis=-1)
    for frame, result in zip(np.stack(samples, axis=-1).tolist(), results.tolist()):
        assert result == [list(value) for value in transform(frame, config)]


@pytest.mark.parametrize("width", [8, 16, 24])
def test_frames_use_the_whole_range(width):
    frames = soak.draw_frames(np.random.default_rng(1), 1000, Config(64, width))
    top = (1 << (width - 1)) - 1
    assert (frames.min(), frames.max()) == (-top - 1, top)


@pytest.mark.parametrize("config", [Config(64), Config(16, 24, 9, True, True)], ids=str)
def test_stream_passes(tmp_path, config, monkeypatch):
    monkeypatch.setattr(soak, "BATCH", 32000)
    files = generate(config, tmp_path / "design")
    assert soak.soak(files, config, 1, 70000 // config.points, tmp_path / "build", 2) == []


def test_stream_passes_with_sram(tmp_path):
    config = Config(1024, 13, 11)
    files = generate(config, tmp_path / "design", latches="off")
    assert any(file.stem == "gf180fft_sram" for file in files)
    assert soak.soak(files, config, 1, 100, tmp_path / "build", 2) == []


BUGS = [
    # name, module, original text, broken text, what the report must say
    ("wrong_result", "gf180fft_butterfly", "(a == LARGEST && b == ~LARGEST) ? LARGEST : ", "", "wrong results"),
    ("lost_result", "gf180fft_slice", "full ? spare : i_data", "full ? ~spare : i_data", "wrong results"),
    ("never_ready", "gf180fft_rotator", "assign i_ready = clamp_ready;", "assign i_ready = 1'b0;", "never rose"),
]


@pytest.mark.parametrize("name, module, old, new, message", BUGS, ids=[bug[0] for bug in BUGS])
def test_seeded_bug_is_caught(tmp_path, name, module, old, new, message):
    config = Config(64)
    files = generate(config, tmp_path / "design")
    path = next(file for file in files if file.stem == module)
    assert path.read_text().count(old) == 1
    path.write_text(path.read_text().replace(old, new))
    [problem] = soak.soak(files, config, 1, 1000, tmp_path / "build", 1)
    assert message in problem


def test_missing_results_are_reported(tmp_path, monkeypatch):
    config = Config(16)
    files = generate(config, tmp_path / "design")
    monkeypatch.setattr(soak, "latency", lambda config: 0)
    [problem] = soak.soak(files, config, 1, 100, tmp_path / "build", 1)
    assert "results instead of" in problem
