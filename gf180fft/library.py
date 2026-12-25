"""The reference model and the Verilog modules that the generator uses.

In the repository, both have folders of their own beside this package. An
installed package holds a copy of them.
"""

from pathlib import Path

try:
    from gf180fft.model.fft import Config, transform, twiddle_table
except ModuleNotFoundError:
    from model.fft import Config, transform, twiddle_table

__all__ = ["RTL", "Config", "transform", "twiddle_table"]

PACKAGE = Path(__file__).resolve().parent
RTL = next(folder for folder in (PACKAGE / "rtl", PACKAGE.parent / "rtl") if folder.is_dir())
