"""satellite.py - the steps from eight pictures to one tile file (T-037, D-096). The pictures
here are 64 px wide and come from this disk; no network."""

import hashlib
import json
import shutil
import subprocess

import pytest

from tests.helpers import seed_archive
from tests.test_tiles import pmtiles_bytes, put, run_export, tdir, trip  # noqa: F401
from vodlore import cli, satellite, tiles

COLOURS = {"A": 40, "B": 90, "C": 140, "D": 190}      # red by quarter; green says the half


@pytest.fixture
def pictures(tmp_path):
    """Eight small pictures of one colour each, and their checksums."""
    if not shutil.which("gdal_translate"):
        pytest.fail("gdal is not installed (Arch package gdal)")
    d = tmp_path / "nasa"
    d.mkdir()
    pins = {}
    for p in satellite.PINS:
        ppm = d / f"{p}.ppm"
        ppm.write_bytes(b"P6 64 64 255\n" + bytes([COLOURS[p[0]], 200 if p[1] == "1" else 60, 0]) * 4096)
        subprocess.run(["gdal_translate", "-q", "-of", "JPEG", str(ppm), str(d / f"{p}.jpg")],
                       check=True, stdin=subprocess.DEVNULL)
        pins[p] = hashlib.sha256((d / f"{p}.jpg").read_bytes()).hexdigest()
    return d, pins


@pytest.fixture
def arch(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    return root


def test_the_eight_pictures_cover_the_world_once():
    corners = [satellite.corner(p) for p in satellite.PINS]
    assert sorted(c[0] for c in corners) == [-180, -180, -90, -90, 0, 0, 90, 90]
    assert satellite.corner("A1") == [-180, 90, -90, 0] and satellite.corner("D2") == [90, 0, 180, -90]
    assert all(len(sha) == 64 for sha in satellite.PINS.values())


def test_pictures_become_tiles_and_the_work_files_go(arch, pictures, capfd):
    src, pins = pictures
    out = satellite.make(arch, zoom=1, pins=pins, base=f"file://{src}/")
    head = tiles.read_header(out)
    assert (head["min_zoom"], head["max_zoom"]) == (0, 1)
    assert not (tdir(arch) / satellite.SRC).exists()
    assert sorted(p.name for p in tdir(arch).iterdir()) == ["satellite.pmtiles"]
    # the picture stands where it belongs: tile 1/1/0 is the north-east quarter of the map
    tile = tdir(arch) / "tile.webp"
    with open(tile, "wb") as f:
        subprocess.run(["pmtiles", "tile", str(out), "1", "1", "0"], stdout=f, check=True)
    info = subprocess.run(["gdallocationinfo", "-valonly", str(tile), "100", "400"],
                          capture_output=True, text=True, check=True).stdout.split()
    assert abs(int(info[0]) - COLOURS["C"]) < 12 and abs(int(info[1]) - 200) < 12, info


def test_a_changed_picture_is_refused_and_the_old_file_stays(arch, pictures, capfd):
    src, pins = pictures
    old = put(tdir(arch) / satellite.NAME, b"old")
    with pytest.raises(SystemExit, match="B2.jpg is not the picture this tool was made for"):
        satellite.make(arch, zoom=1, pins={**pins, "B2": "0" * 64}, base=f"file://{src}/")
    assert old.read_bytes() == b"old"
    assert (tdir(arch) / satellite.SRC / "B2.jpg.wrong").is_file()
    out = satellite.make(arch, zoom=1, pins=pins, base=f"file://{src}/")   # goes on, all is there
    assert tiles.read_header(out)["max_zoom"] == 1
    assert (tdir(arch) / satellite.SRC / "B2.jpg.wrong").is_file(), "a file it did not make stays"


def test_a_failed_step_and_a_missing_tool_say_so(arch, pictures, capfd):
    src, pins = pictures
    with pytest.raises(SystemExit, match="not installed: no-such-tool"):
        satellite.make(arch, zoom=1, pins=pins, base=f"file://{src}/", tools={"warp": "no-such-tool"})
    with pytest.raises(SystemExit, match="false failed"):
        satellite.make(arch, zoom=1, pins=pins, base=f"file://{src}/", tools={"warp": "false"})
    assert not (tdir(arch) / satellite.NAME).exists()
    with pytest.raises(SystemExit, match="the download of A1.jpg failed"):
        satellite.make(seed_archive(arch.parent / "b")[0], pins=pins, base=f"file://{src}/nowhere/")


def test_dry_run_downloads_nothing(arch, capfd):
    cli.main(["-C", str(arch), "tiles", "--satellite", "--dry-run"])
    said = capfd.readouterr().out
    assert said.count("would download: https://assets.science.nasa.gov/") == 8
    assert "-ts 32768 32768" in said and not tdir(arch).exists()


def test_the_export_publishes_the_picture_and_drops_it_again(trip):  # noqa: F811
    root, _, _ = trip
    meta = root / "site" / "data" / "meta.json"
    pic = put(tdir(root) / satellite.NAME, pmtiles_bytes(0, 6, (-180, -85, 180, 85)))
    run_export(trip)
    assert json.loads(meta.read_text())["satellite_tiles"] == satellite.NAME
    assert (root / "site" / "data" / "tiles" / satellite.NAME).is_file()
    pic.rename(root / "aside")
    run_export(trip)
    assert "satellite_tiles" not in json.loads(meta.read_text())
    assert not (root / "site" / "data" / "tiles" / satellite.NAME).exists()
