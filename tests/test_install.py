"""Install the generator with pip, and check that it works without this repository."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Together these write every kind of file.
DESIGNS = ["--points 64", "--points 1024 --natural-order --inverse --width 10 --clock-mhz 25"]


@pytest.fixture(scope="module")
def packages(tmp_path_factory):
    folder = tmp_path_factory.mktemp("packages")
    pip = [sys.executable, "-m", "pip", "install", "--quiet", "--no-index", "--no-build-isolation", "--no-deps"]
    subprocess.run([*pip, "--target", folder, ROOT], check=True)
    return folder


def files(folder):
    return {str(path.relative_to(folder)): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


@pytest.mark.parametrize("options", DESIGNS)
def test_installed_command_writes_the_same_files(packages, tmp_path, options):
    # Folders with these names must not get in the way.
    for name in ("model", "rtl"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "__init__.py").touch()
    installed = [packages / "bin" / "gf180fft", *options.split(), "--output", "installed"]
    subprocess.run(installed, cwd=tmp_path, env=os.environ | {"PYTHONPATH": str(packages)}, check=True)
    here = [sys.executable, "-m", "gf180fft", *options.split(), "--output", tmp_path / "here"]
    subprocess.run(here, cwd=ROOT, check=True)
    assert files(tmp_path / "installed") == files(tmp_path / "here")


def test_only_the_generator_is_installed(packages):
    """A folder named model or rtl would clash with other packages."""
    names = {path.name.split("-")[0] for path in packages.iterdir()}
    assert names == {"bin", "gf180fft"}
