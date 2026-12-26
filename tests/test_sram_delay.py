"""Run the SRAM delay line next to the flip-flop version, on the vendor's SRAM model and a stricter one.

`sram_models.v` explains the two models. `tests/vendor` holds unmodified copies
of the vendor's, from https://github.com/google/globalfoundries-pdk-ip-gf180mcu_fd_ip_sram
at commit 9c411928870ce15226228fa52ddb6ecc0ea4ffbe (Apache-2.0). They can't check
timing at 40 MHz: they hard-code a minimum clock period of 55.6 ns, although the
datasheet's slowest corner allows 11 ns for the largest one used here. Icarus
skips those checks.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import pytest
from simulation import complaints, sram_models

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "tests"
SRAM_DELAY, SRAM, STUBS = (
    ROOT / "rtl" / f"{name}.v" for name in ("gf180fft_sram_delay", "gf180fft_sram", "gf180mcu_fd_ip_sram_stubs")
)
DESIGN = {file.stem: file for file in (SRAM_DELAY, SRAM)}
VENDOR = {
    64: "d8b43e7aec9e55d47a9af2c30e8beb49f1bce3ac937f5de136ea782dbedab302",
    128: "6bae6340f834dc6dc790726f243cc2da1afd5b1bf6f8439387c29d990751cba0",
    256: "9007bf5c5fbb04e582c848fe513a27a1438e05ea2a3409c7d755d8d04cb76d2e",
}

# Each entry is (depth, stored width, words in each macro, macros, flip-flops).
# The depths are the longest that generated FFTs hold.
SIZES = [
    (128, 32, 64, 8, 6 * 32 + 9),
    (256, 32, 128, 8, 6 * 32 + 10),
    (512, 32, 256, 8, 6 * 32 + 11),
    (128, 18, 64, 5, 6 * 18 + 9),
    (512, 48, 256, 12, 6 * 48 + 11),
    (127, 32, 64, 8, 5 * 32 + 9),
    (254, 32, 128, 8, 6 * 32 + 10),
    (255, 32, 128, 8, 5 * 32 + 10),
    (511, 32, 256, 8, 5 * 32 + 11),
    (255, 16, 128, 4, 5 * 16 + 10),
]
# The shorter depths that generated FFTs hold: in stages at the default width,
# and for natural order at the smallest. They go into SRAM only on request.
SHORT = [(depth, 32) for depth in (8, 16, 32, 64)] + [
    (depth, 16) for depth in (6, 7, 12, 14, 15, 24, 28, 30, 31, 56, 60, 62, 63, 124, 126)
]
# The limits of the design, and the last depths that fit each macro.
LIMITS = [(depth, 32) for depth in (5, 6, 131, 132, 133, 259, 260, 261, 515, 516)]

# Each entry is (name, depth, file, text in that file, replacement).
SEEDED_BUGS = [
    ("one_late", 128, "gf180fft_sram_delay", "PAIRS        = (DEPTH - 3) / 2", "PAIRS        = (DEPTH - 1) / 2"),
    ("one_early", 128, "gf180fft_sram_delay", "assign o_data = held", "assign o_data = out"),
    ("trusts_output_during_gap", 128, "gf180fft_sram_delay", "if (fresh) begin", "if (fresh & en) begin"),
    ("trusts_output_after_gap", 128, "gf180fft_sram_delay", "fresh ? read_first : kept_first", "read_first"),
    ("stores_output_too_late", 128, "gf180fft_sram_delay", "fresh ? read_first : kept_first", "kept_first"),
    ("changes_during_gap", 128, "gf180fft_sram_delay", "if (en) out", "out"),
    ("swaps_pair", 128, "gf180fft_sram_delay", ".i_data({first, in})", ".i_data({in, first})"),
    ("first_word_ignores_gap", 128, "gf180fft_sram_delay", "if (en) first", "first"),
    ("input_register_ignores_gap", 128, "gf180fft_sram_delay", "if (en) in", "in"),
    ("output_register_ignores_gap", 128, "gf180fft_sram_delay", "if (en) held", "held"),
    ("reads_too_early", 128, "gf180fft_sram_delay", "& ~second & full;", "& ~second;"),
    ("reads_and_writes_at_once", 128, "gf180fft_sram_delay", "en & ~second & full;", "en & full;"),
    ("reads_during_gap", 128, "gf180fft_sram_delay", "read  = ~rst & en &", "read  = ~rst &"),
    ("writes_during_reset", 128, "gf180fft_sram_delay", "write = ~rst & en", "write = en"),
    ("phase_has_no_reset", 128, "gf180fft_sram_delay", "            second <= 1'b0;\n", ""),
    ("address_has_no_reset", 128, "gf180fft_sram_delay", "            pair   <= {ADDRESS_BITS{1'b0}};\n", ""),
    ("address_never_wraps", 128, "gf180fft_sram_delay", "pair == LAST ? {ADDRESS_BITS{1'b0}} : pair", "pair"),
    ("macros_share_data", 128, "gf180fft_sram", ".D(d[8*i +: 8]), .Q(q[8*i +: 8])", ".D(d[7:0]), .Q(q[8*i +: 8])"),
    ("always_enabled", 128, "gf180fft_sram", "~(read | write)", "1'b0"),
    ("enable_active_high", 128, "gf180fft_sram", "~(read | write)", "read | write"),
    ("write_enable_active_high", 128, "gf180fft_sram", "read_n = ~write", "read_n = write"),
]


def macro(words):
    return f"gf180mcu_fd_ip_sram__sram{words}x8m8wm1"


def run_bench(bench, folder, parameters, design=(), arguments=(), macros=None):
    """Return (counts from the bench's last line, lines that report a problem). `macros` replaces the strict models."""
    program = folder / "bench.vvp"
    values = [f"-P{bench}.{name}={value}" for name, value in parameters.items()]
    subprocess.run(
        ["iverilog", "-g2005", "-s", bench, *values, "-o", program, TESTS / f"{bench}.v", *design,
         *(macros or sram_models(folder))],
        check=True,
    )
    output = subprocess.run(["vvp", "-n", program, *arguments], check=True, capture_output=True, text=True).stdout
    done = [line for line in output.splitlines() if line.startswith("DONE ")]
    assert len(done) == 1
    counts = {name: int(value) for name, value in re.findall(r"(\w+)=(\d+)", done[0])}
    return counts, complaints(output)


def run_delay(folder, depth, width, clocks, sram_delay=SRAM_DELAY, sram=SRAM, macros=None):
    others = [ROOT / "rtl" / f"gf180fft_{name}.v" for name in ("delay", "enable", "latch_delay", "clock_gate")]
    design = [sram_delay, sram, *others]
    # The seed only has to be fixed. This one differs between sizes.
    return run_bench(
        "sram_delay_bench", folder, {"DEPTH": depth, "WIDTH": width, "CLOCKS": clocks}, design, [f"+seed={depth * width}"],
        macros,
    )


@pytest.mark.parametrize("depth,width", [size[:2] for size in SIZES] + SHORT + LIMITS)
def test_matches_flip_flops(tmp_path, depth, width):
    counts, problems = run_delay(tmp_path, depth, width, clocks=20000 + 40 * depth)
    assert problems == []
    # The run says little unless all of this happened.
    assert counts["compared"] > 10 * depth
    assert counts["wraps"] >= 8
    assert counts["resets"] >= 5 and counts["resets_after_read"] >= 1
    assert counts["pauses_after_read"] >= 100 and counts["pauses_after_write"] >= 100
    assert counts["longest_pause"] > 500


@pytest.mark.parametrize("name,depth,file,old,new", SEEDED_BUGS, ids=[bug[0] for bug in SEEDED_BUGS])
def test_seeded_bug_is_caught(tmp_path, name, depth, file, old, new):
    source = DESIGN[file].read_text()
    # A change to the macros' ports must reach every size.
    assert source.count(old) == (3 if ".D(" in old else 1)
    broken = tmp_path / f"{file}.v"
    broken.write_text(source.replace(old, new))
    design = {"sram_delay" if file == SRAM_DELAY.stem else "sram": broken}
    assert run_delay(tmp_path, depth, 32, clocks=8000, **design)[1]


def test_vendor_models_are_unmodified():
    for words, digest in VENDOR.items():
        assert hashlib.sha256((TESTS / "vendor" / f"{macro(words)}.v").read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("address_bits", [6, 7, 8])
def test_strict_model_agrees_with_vendor(tmp_path, address_bits):
    counts, problems = run_bench("sram_model_bench", tmp_path, {"ADDRESS_BITS": address_bits})
    assert problems == []
    assert counts["reads"] > 100


@pytest.mark.parametrize("misuse,complaint", [
    (1, "is used before a clock with CEN high"),
    (2, "has an unknown CEN"),
    (3, "has an unknown GWEN or A"),
    (4, "has an unknown GWEN or A"),
    (5, "which was not written"),
])
def test_strict_model_reports_misuse(tmp_path, misuse, complaint):
    problems = run_bench("sram_model_bench", tmp_path, {"ADDRESS_BITS": 6}, arguments=[f"+misuse={misuse}"])[1]
    assert any(complaint in line for line in problems)


def ports(text, module):
    """Return {port: bits} of a module, leaving out the supplies."""
    body = re.search(rf"^module {module} \(.*?^endmodule", text, re.S | re.M)[0]
    found = re.findall(r"^\s*(input|output)\s+(?:wire\s+)?(?:\[(\d+):0\])?\s*(\w+)", body, re.M)
    return {name: (direction, int(top or 0) + 1) for direction, top, name in found}


@pytest.mark.parametrize("depth", [128, 256, 512])
def test_stubs_store_data(tmp_path, depth):
    """There is one depth for each size of macro."""
    counts, problems = run_delay(tmp_path, depth, 16, clocks=20000 + 40 * depth, macros=[STUBS])
    assert problems == []
    assert counts["compared"] > 10 * depth


@pytest.mark.parametrize("words", VENDOR)
def test_stub_has_the_macros_ports(words):
    vendor = (TESTS / "vendor" / f"{macro(words)}.v").read_text()
    stub = ports(STUBS.read_text(), macro(words))
    assert len(stub) == 7
    assert stub == ports(vendor, macro(words))


@pytest.mark.parametrize("depth", [5, 6, 127, 128, 131, 132, 254, 255, 256, 511, 512, 516])
def test_lint(depth):
    for width in (16, 18, 32, 48):
        subprocess.run(
            ["verilator", "--lint-only", "-Wall", "--top-module", SRAM_DELAY.stem, f"-GDEPTH={depth}", f"-GWIDTH={width}",
             SRAM_DELAY, SRAM, STUBS],
            check=True,
        )


def synthesize(folder, depth, width):
    files = [SRAM_DELAY, SRAM, STUBS]
    for file in files:
        (folder / file.name).write_text(file.read_text())
    return subprocess.run(
        ["yowasp-yosys", "-q", "-p", f"read_verilog {' '.join(file.name for file in files)}; "
         f"chparam -set DEPTH {depth} -set WIDTH {width} {SRAM_DELAY.stem}; "
         f"synth -flatten -top {SRAM_DELAY.stem}; tee -q -o stat.json stat -json; write_verilog netlist.v"],
        cwd=folder, capture_output=True, text=True,
    )


@pytest.mark.parametrize("depth,width,words,macros,flip_flops", SIZES)
def test_storage(tmp_path, depth, width, words, macros, flip_flops):
    result = synthesize(tmp_path, depth, width)
    assert result.returncode == 0, result.stderr
    cells = json.loads((tmp_path / "stat.json").read_text())["design"]["num_cells_by_type"]
    assert {name: count for name, count in cells.items() if "sram" in name} == {macro(words): macros}
    assert sum(count for name, count in cells.items() if re.match(r"\$_S?DFF", name)) == flip_flops
    # OpenSTA can't read this keyword.
    assert "signed" not in (tmp_path / "netlist.v").read_text()


@pytest.mark.parametrize("depth", [4, 517])
def test_other_depths_are_refused(tmp_path, depth):
    name = "gf180fft_sram_delay_needs_a_DEPTH_from_5_to_516"
    yosys = synthesize(tmp_path, depth, 32)
    verilator = subprocess.run(
        ["verilator", "--lint-only", "--top-module", SRAM_DELAY.stem, f"-GDEPTH={depth}", SRAM_DELAY, SRAM, STUBS],
        capture_output=True, text=True,
    )
    icarus = subprocess.run(
        ["iverilog", "-s", SRAM_DELAY.stem, f"-P{SRAM_DELAY.stem}.DEPTH={depth}", "-o", tmp_path / "out",
         SRAM_DELAY, SRAM, STUBS],
        capture_output=True, text=True,
    )
    for result in (yosys, verilator, icarus):
        assert result.returncode != 0
        assert name in result.stderr
