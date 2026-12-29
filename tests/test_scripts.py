import json
import re
import sys
import zipfile
from pathlib import Path

import pytest
from gf180fft.generate import generate
from model.fft import Config

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_layout
import nightly
import path_guard
import release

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


PAD = "Metal5 maximum width without slots < 6000 (MSLOTMT.1)"
DEVICE = "Diffusion spacing < 56 (DF.3a)"
METAL = "Metal4 spacing < 56 (M4.2a)"
CHIP = "- u_pad gf180mcu_fd_io__in_c + FIXED ( 0 442000 ) W ;"
# It covers 100 to 531.86 um in one direction, and 200 to 540.88 um in the other.
SRAM = "- u_delay.g_macro\\[0\\].u_sram gf180mcu_fd_ip_sram__sram256x8m8wm1 + FIXED ( 200000 400000 ) FS ;"


@pytest.mark.parametrize("passes,layout,errors", [
    (True, CHIP, []),
    (True, CHIP, [(PAD, "10 10 90 90"), (PAD, "910 500 990 580")]),
    (False, CHIP, [(PAD, "10 10 90 90"), (METAL, "10 10 90 90")]),  # another rule
    (False, CHIP, [(PAD, "10 10 90 90"), (PAD, "500 500 580 580")]),  # inside the core
    (False, CHIP, [(PAD, "60 500 101 580")]),  # reaches into the core
    (False, SRAM, [(PAD, "10 10 90 90")]),  # no pads in this layout
    (True, SRAM, [(DEVICE, "100 200 101 201"), (DEVICE, "531 539 531.86 540.88")]),
    (False, SRAM, [(DEVICE, "100 200 101 201"), (METAL, "100 200 101 201")]),  # another rule
    (False, SRAM, [(DEVICE, "100 200 101 201"), (DEVICE, "600 200 601 201")]),  # outside the macro
    (False, SRAM, [(DEVICE, "531 300 531.87 301")]),  # reaches out of the macro
    (False, SRAM.replace("sram256", "sram128"), [(DEVICE, "300 500 301 501")]),  # above a smaller macro
    (False, SRAM.replace("FS", "FE"), [(DEVICE, "300 300 301 301")]),  # turned on its side
    (False, CHIP, [(DEVICE, "300 300 301 301")]),  # no macro in this layout
])
def test_only_errors_in_the_foundrys_blocks_are_left_out(tmp_path, passes, layout, errors):
    (tmp_path / "def").mkdir()
    (tmp_path / "def" / "design.def").write_text(f"UNITS DISTANCE MICRONS 2000 ;\nCOMPONENTS 1 ;\n    {layout}\n")
    lines = ["design", "-" * 40]
    for rule in dict.fromkeys(rule for rule, _ in errors):
        boxes = [" " + " ".join(f"{float(side):.3f}um" for side in box.split()) for name, box in errors if name == rule]
        lines += [rule, "-" * 40, *boxes, "-" * 40]
    report, metrics = tmp_path / "drc.magic.rpt", tmp_path / "metrics.json"
    report.write_text("\n".join([*lines, f"[INFO] COUNT: {len(errors)}", "[INFO] Should be divided by 3 or 4", ""]))
    found = {**CLEAN, "design__core__bbox": "100 100 900 900", "magic__drc_error__count": len(errors)}
    metrics.write_text(json.dumps(found))
    assert (check_layout.main(metrics, magic_report=report) == 0) == passes
    # Without the report, and with the report of another run, every error counts.
    assert (check_layout.main(metrics) == 0) == (not errors)
    metrics.write_text(json.dumps({**found, "magic__drc_error__count": len(errors) + 1}))
    assert check_layout.main(metrics, magic_report=report) == 1


def test_every_design_in_the_workflows_has_a_recorded_area():
    """Otherwise its growth would go unnoticed."""
    workflows = (ROOT / ".github" / "workflows" / f"{name}.yml" for name in ("checks", "nightly", "monthly"))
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
    configs, latches, _ = zip(*nightly.draw(7, 7))
    assert {config.points for config in configs} == set(nightly.SIZES)
    assert {config.natural_order for config in configs} == {False, True}
    assert set(latches) == {"auto", "off"}


def test_nightly_draws_a_layout():
    drawn = [nightly.draw_layout(seed) for seed in range(30)]
    assert drawn == [nightly.draw_layout(seed) for seed in range(30)]
    parts = " ".join(drawn).split()
    assert {"--inverse", "--natural-order", "auto", "off"} < set(parts)
    assert {str(size) for size in nightly.SIZES[:-1]} <= {b for a, b in zip(parts, parts[1:]) if a == "--points"}


def test_nightly_prints_the_layout_for_the_workflow(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["nightly.py", "--seed", "7", "--layout"])
    nightly.main()
    [design] = json.loads(capsys.readouterr().out)
    assert design == {"name": "random", "options": nightly.draw_layout(7)}


def test_nightly_reports_a_broken_design(monkeypatch):
    def broken(config, folder, latches):
        files = generate(config, folder, latches=latches)
        path = next(file for file in files if file.stem == "gf180fft_slice")
        source = path.read_text()
        assert "full ? spare : i_data" in source
        path.write_text(source.replace("full ? spare : i_data", "full ? ~spare : i_data"))
        return files

    case = (Config(16), "auto", 1)
    assert nightly.run_case(case) is None
    monkeypatch.setattr(nightly, "generate", broken)
    assert "tests failed" in nightly.run_case(case)


def finished_layout(folder, area, kinds):
    final = folder / "runs" / "ci" / "final"
    if "power.json" in kinds:
        final.mkdir(parents=True)
        (final / "power.json").write_text(json.dumps({"busy_mw": 124.04, "idle_mw": 7.8, "frame_nj": 50}))
    for kind in set(kinds) - {"power.json"}:
        (final / kind).mkdir(parents=True)
        (final / kind / f"design.{kind}").write_text(kind)
    metrics = {"design__die__area": area, "design__instance__area__stdcell": area / 2}
    metrics |= {"timing__setup__ws": 1.234, "timing__hold__ws": 0.126}
    (final / "metrics.json").write_text(json.dumps(metrics))


def test_release_packs_the_layouts_and_lists_them(tmp_path):
    kinds = [kind for kind in release.PACKED if kind != "metrics.json"]
    finished_layout(tmp_path / "layouts" / "fft64-layout", 1_100_000, [*kinds, "odb"])
    finished_layout(tmp_path / "layouts" / "fft16-layout", 500_000, kinds)
    chip_kinds = [kind for kind in kinds if kind not in ("lef", "power.json")]
    finished_layout(tmp_path / "layouts" / "chip-layout" / "chip", 4_900_000, chip_kinds)
    release.main(tmp_path / "layouts", tmp_path / "out")
    assert {path.name for path in (tmp_path / "out").iterdir()} == {"chip.zip", "fft16.zip", "fft64.zip", "notes.md"}
    with zipfile.ZipFile(tmp_path / "out" / "fft64.zip") as packed:
        folders = {f"fft64/{kind}/design.{kind}" for kind in kinds if kind != "power.json"}
        assert set(packed.namelist()) == {"fft64/metrics.json", "fft64/power.json", "fft64/LICENSE", *folders}
        assert packed.read("fft64/LICENSE") == (ROOT / "LICENSE").read_bytes()
    table = [line for line in (tmp_path / "out" / "notes.md").read_text().splitlines() if line.startswith("|")][2:]
    assert table[0] == "| fft16 | 0.50 | 0.25 | 1.23 | 0.13 | 124.04 | 7.80 |"
    assert table[2] == "| chip | 4.90 | 2.45 | 1.23 | 0.13 |  |  |"
    assert table[1].split()[1] == "fft64"


@pytest.mark.parametrize("missing", ["lef", "power.json"])
def test_release_misses_no_file(tmp_path, missing):
    kinds = [kind for kind in release.PACKED if kind not in ("metrics.json", missing)]
    finished_layout(tmp_path / "layouts" / "fft64-layout", 1_100_000, kinds)
    with pytest.raises(FileNotFoundError):
        release.main(tmp_path / "layouts", tmp_path / "out")
    with pytest.raises(FileNotFoundError):
        release.main(tmp_path / "nothing", tmp_path / "out")


def test_release_tells_what_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "ROOT", tmp_path)
    (tmp_path / "CHANGELOG.md").write_text("# Changes\n\n## 1.1.0\n\n- New.\n\n## 1.0.0\n\nFirst.\n")
    for version, text in ("1.1.0", "- New."), ("1.0.0", "First."):
        (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
        assert release.changes() == text
        assert release.notes({}).startswith(f"## What's new\n\n{text}\n\n## ")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "1.2.0"\n')
    with pytest.raises(KeyError):
        release.changes()
