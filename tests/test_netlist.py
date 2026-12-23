"""Simulate an FFT's finished netlist, and check that the simulation finds faults.

FFT_NETLIST is the netlist of a 64-point FFT with the default settings, and
PDK_ROOT is the folder that holds gf180mcuD.
"""

import os
from pathlib import Path

import pytest
from gf180fft.generate import generate, module_name
from model.fft import Config
from netlist import cell_models, run_stream

CONFIG = Config(64)
LIBRARY = "gf180mcu_fd_sc_mcu7t5v0"


def test_stream_matches_model(tmp_path):
    files = generate(CONFIG, tmp_path / "design")
    assert run_stream(files, module_name(CONFIG), CONFIG, tmp_path / "build") == 0


def test_stream_finds_a_fault(tmp_path):
    files = generate(CONFIG, tmp_path / "design")
    path = next(file for file in files if file.stem == "gf180fft_butterfly")
    old = "x[0] & x[1] & ~("
    assert path.read_text().count(old) == 1
    path.write_text(path.read_text().replace(old, "x[0] & ~("))
    assert run_stream(files, module_name(CONFIG), CONFIG, tmp_path / "build") > 0


@pytest.mark.skipif("FFT_NETLIST" not in os.environ, reason="FFT_NETLIST is not set")
def test_finished_netlist(tmp_path):
    liberty = Path(os.environ["PDK_ROOT"]) / "gf180mcuD" / "libs.ref" / LIBRARY / "lib" / f"{LIBRARY}__tt_025C_5v00.lib"
    sources = [cell_models(liberty, tmp_path / "cells"), Path(os.environ["FFT_NETLIST"]).resolve()]
    assert run_stream(sources, module_name(CONFIG), CONFIG, tmp_path / "build") == 0
