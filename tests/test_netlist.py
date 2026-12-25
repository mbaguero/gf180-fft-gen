"""Simulate an FFT's finished netlist, and check that the simulation finds faults.

FFT_NETLIST is the netlist, FFT_FOLDER is the folder that the generator wrote the
FFT to, and PDK_ROOT is the folder that holds gf180mcuD.
"""

import json
import os
from pathlib import Path

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config
from netlist import cell_models, run_stream

CONFIG = Config(64)
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"


def read_config(folder):
    """Return the configuration of a generated design, from its summary."""
    summary = json.loads((Path(folder) / "summary.json").read_text())
    values = {key: summary[key] for key in ("points", "width", "twiddle_width", "inverse")}
    return Config(**values, natural_order=summary["output_order"] == "natural")


@pytest.mark.parametrize("config", [CONFIG, Config(32, 9, 12, True, True)], ids=str)
def test_stream_matches_model(tmp_path, config):
    files = generate(config, tmp_path / "design")
    assert read_config(tmp_path / "design") == config
    assert run_stream(files, module_name(config), config, tmp_path / "build") == 0


def test_stream_finds_a_fault(tmp_path):
    files = generate(CONFIG, tmp_path / "design")
    path = next(file for file in files if file.stem == "gf180fft_butterfly")
    old = "half_sum = {x[WIDTH:2], x[1] & x[0]}"
    assert path.read_text().count(old) == 1
    path.write_text(path.read_text().replace(old, "half_sum = x[WIDTH:1]"))
    assert run_stream(files, module_name(CONFIG), CONFIG, tmp_path / "build") > 0


@pytest.mark.skipif("FFT_NETLIST" not in os.environ, reason="FFT_NETLIST is not set")
def test_finished_netlist(tmp_path):
    folder = Path(os.environ["FFT_FOLDER"]).resolve()
    liberty = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / LIBRARY / "lib" / f"{LIBRARY}__tt_025C_5v00.lib"
    # A design with SRAM comes with stand-ins for the foundry's macros.
    stubs = folder.glob("stubs/*.v")
    sources = [cell_models(liberty, tmp_path / "cells"), Path(os.environ["FFT_NETLIST"]).resolve(), *stubs]
    config = read_config(folder)
    assert run_stream(sources, module_name(config), config, tmp_path / "build") == 0
