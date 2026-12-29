import argparse
import sys

from gf180fft.clocks import warning
from gf180fft.generate import generate
from gf180fft.library import Config


def main():
    parser = argparse.ArgumentParser(prog="gf180fft", description="Generate a streaming FFT for GF180MCU.")
    parser.add_argument("--points", type=int, default=64, help="power of two from 16 to 1024 (default: 64)")
    parser.add_argument("--width", type=int, default=16, help="bits in each real and imaginary part (default: 16)")
    parser.add_argument("--twiddle-width", type=int, default=16, help="bits in each twiddle factor (default: 16)")
    parser.add_argument("--inverse", action="store_true", help="generate the inverse transform")
    parser.add_argument("--natural-order", action="store_true", help="put results in natural order instead of bit-reversed")
    parser.add_argument("--sram", type=lambda text: int(text) if text.isdecimal() else text, default="auto", metavar="CHOICE",
                        help="which delay lines go into SRAM macros: auto for those that take less area there, off for none, "
                        "or a number for those of at least that many samples (default: auto)")
    parser.add_argument("--latches", default="auto", metavar="CHOICE",
                        help="auto to make other long delay lines of latches, which take less area than flip-flops, "
                        "or off to use flip-flops (default: auto)")
    parser.add_argument("--clock-mhz", type=float, default=40.0, help="layout clock target (default: 40)")
    parser.add_argument("--output", required=True, help="new or empty folder to write to")
    args = parser.parse_args()
    try:
        config = Config(args.points, args.width, args.twiddle_width, args.inverse, args.natural_order)
        files = generate(config, args.output, args.clock_mhz, args.sram, args.latches)
    except ValueError as error:
        sys.exit(f"gf180fft: {error}")
    if text := warning(config, args.clock_mhz, args.latches):
        print(f"gf180fft: {text}", file=sys.stderr)
    print(f"Wrote {files[0].stem} to {args.output}")


if __name__ == "__main__":
    main()
