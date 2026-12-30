"""tiles.py - PMTiles header, corridor cells, the export's coverage check and links,
`vodlore tiles` (T-023, D-068). Synthetic header-only files; no network."""

import errno
import hashlib
import json
import os
import struct
import sys

import pytest

from tests.helpers import A, seed_archive
from vodlore import cli, export as export_mod, geo, nights, tiles

# seed_archive(collection=True): trip1 holds A (day 1) and C (day 2)
ROUTE = """<gpx version="1.1">
  <wpt lat="48.0" lon="16.2"><name>Day 2</name></wpt>
  <wpt lat="48.1" lon="16.1"><name>Lookout</name></wpt>
  <trk><name>Day 1</name><trkseg><trkpt lat="48.0" lon="16.0"></trkpt>
    <trkpt lat="48.0" lon="16.2"></trkpt></trkseg></trk>
  <trk><name>Day 2</name><trkseg><trkpt lat="48.0" lon="16.2"></trkpt>
    <trkpt lat="48.2" lon="16.2"></trkpt></trkseg></trk>
</gpx>
"""
COVERS = (15.9, 47.9, 16.3, 48.3)


def pmtiles_bytes(min_zoom, max_zoom, bounds):
    """A header-only PMTiles v3 file: enough for read_header and the export."""
    head = b"PMTiles" + bytes([3]) + bytes(92) + bytes([min_zoom, max_zoom])
    head += struct.pack("<4i", *(round(v * 1e7) for v in bounds)) + bytes(9)
    assert len(head) == tiles.HEADER_LEN
    return head


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    (path.write_bytes if isinstance(data, bytes) else path.write_text)(data)
    return path


@pytest.fixture
def trip(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.site = {"hide_nights": False}
    put(root / geo.DIR / "trip1" / "route.gpx", ROUTE)
    put(root / geo.DIR / "trip1" / "anchors.csv",
        f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n")
    geo.import_all(conn, root)
    yield root, cfg, conn
    conn.close()


def run_export(trip, dry=False):
    root, cfg, conn = trip
    return export_mod.export(conn, cfg, root, dry=dry)


def tdir(root):
    return root / tiles.TILES


def on_site(root, stem="trip1"):
    """The files of this map that the site has. More than one would be a mistake."""
    return sorted((root / "site/data/tiles").glob(f"{stem}*.pmtiles"))


def named(src):
    return f"{src.stem}.{hashlib.sha256(src.read_bytes()).hexdigest()[:8]}.pmtiles"


# --- header and cells ---------------------------------------------------------------

def test_read_header_reads_zooms_and_bounds(tmp_path):
    p = put(tmp_path / "x.pmtiles", pmtiles_bytes(0, 13, (119.9, 22.0, 122.2, 25.4)))
    assert tiles.read_header(p) == {"min_zoom": 0, "max_zoom": 13,
                                    "bounds": [119.9, 22.0, 122.2, 25.4]}
    with pytest.raises(SystemExit, match="not a PMTiles v3 file"):
        tiles.read_header(put(tmp_path / "y.pmtiles", b"MBTiles" + bytes(200)))


def test_corridor_follows_the_line_with_a_ring_of_buffer():
    cells = tiles.corridor_cells([[[0.0, 0.0], [2.0, 0.0]]], [(30.0, 10.0)])
    boxes = tiles._rects(tiles.region_geojson(cells))
    width = 360 / 2 ** tiles.CELL_ZOOM

    def covered(lon, lat):
        return any(tiles._inside(lon, lat, b) for b in boxes)
    assert all(covered(i / 100, 0.0) for i in range(201))   # every point of the line
    assert covered(1.0, 0.9 * width) and covered(2.0 + 0.9 * width, 0.0)   # the ring
    assert not covered(1.0, 2.5 * width) and not covered(2.0 + 2.5 * width, 0.0)
    assert covered(30.0, 10.0) and not covered(30.0 + 2.5 * width, 10.0)   # a marker


def test_region_is_one_rectangle_per_run_of_cells():
    region = tiles.region_geojson({(0, 5), (1, 5), (2, 5), (7, 5), (0, 6)})
    assert region["type"] == "MultiPolygon" and len(region["coordinates"]) == 3


# --- the export's check and links --------------------------------------------------------

def test_export_fails_before_writing_when_a_place_is_outside(trip):
    root, _, _ = trip
    put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, (15.9, 47.9, 16.12, 48.3)))
    with pytest.raises(SystemExit) as e:
        run_export(trip)
    assert "trip1: 2 marked place(s) outside" in str(e.value)
    assert "Day 2" in str(e.value) and "Camp" in str(e.value)
    assert not (root / "site" / "data").exists()               # nothing written


def test_a_corridor_short_of_street_zoom_fails(trip):
    root, _, _ = trip
    put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 10, COVERS))
    with pytest.raises(SystemExit, match="stops at zoom 10"):
        run_export(trip)


def test_a_region_file_is_the_coverage_when_present(trip):
    root, _, conn = trip
    put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 12, COVERS))
    shown = geo.build(conn, hide=False)[1]
    less = tiles.corridor_cells(*tiles.trip_inputs(shown)) - {tiles.cell_of(m["lng"], m["lat"]) for m in shown["markers"]}
    put(tdir(root) / "trip1.region.geojson", json.dumps(tiles.region_geojson(less)))
    with pytest.raises(SystemExit, match=f"{len(shown['markers'])} marked place"):
        run_export(trip)


def test_export_links_tiles_tracks_them_and_drops_a_removed_one(trip):
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    world = put(tdir(root) / "world.pmtiles", pmtiles_bytes(0, 6, (-180, -85, 180, 85)))
    run_export(trip)
    site = root / "site" / "data"
    assert os.path.samefile(site / "tiles" / named(src), src)      # a hard link
    assert os.path.samefile(site / "tiles" / named(world), world)
    trip1 = json.loads((site / "collections.json").read_text())["1"]
    assert trip1["has_tiles"] == 1 and trip1["tiles"] == named(src)
    assert json.loads((site / "meta.json").read_text())["world_tiles"] == named(world)
    assert run_export(trip, dry=True) == []                      # nothing to write
    assert run_export(trip) == 0
    os.replace(src, root / "trip1.pmtiles.aside")                # the operator drops it
    run_export(trip)
    assert not on_site(root) and on_site(root, "world")
    assert not {"has_tiles", "tiles"} & json.loads((site / "collections.json").read_text())["1"].keys()


# --- the name of a map ------------------------------------------------------------------

def as_before(trip, src):
    """The archive after an export of before D-219: the map is on the site under its own name."""
    root, _, conn = trip
    run_export(trip)
    (now,) = on_site(root, src.stem)
    os.replace(now, now.with_name(src.name))
    with conn:
        conn.execute("UPDATE export_state SET path=? WHERE path=?", (f"data/tiles/{src.name}", f"data/tiles/{now.name}"))


def names_said(root):
    data = root / "site/data"
    return json.loads((data / "collections.json").read_text())["1"].get("tiles"), json.loads((data / "meta.json").read_text()).get("world_tiles")


def test_a_map_that_changes_gets_a_new_name(trip, capsys):
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    run_export(trip)
    first = named(src)
    assert "has a new name" not in capsys.readouterr().out
    os.replace(put(tdir(root) / "next", pmtiles_bytes(0, 12, COVERS)), src)          # as `vodlore tiles` does it
    assert ("write", f"data/tiles/{named(src)}") in run_export(trip, dry=True)
    capsys.readouterr()
    run_export(trip)
    said = capsys.readouterr().out
    assert named(src) != first and [p.name for p in on_site(root)] == [named(src)] and names_said(root)[0] == named(src)
    assert f"data/tiles/{first}, is not on the site any more" in said and "take it off the server" in said
    assert run_export(trip) == 0 and "has a new name" not in capsys.readouterr().out


def test_maps_of_before_keep_their_names_until_they_change(trip, capsys):
    """Six maps with 1.7 GB are on a server. Another name for each would be an upload of all of them."""
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    world = put(tdir(root) / "world.pmtiles", pmtiles_bytes(0, 6, (-180, -85, 180, 85)))
    as_before(trip, src)
    as_before(trip, world)
    capsys.readouterr()
    run_export(trip)
    assert names_said(root) == ("trip1.pmtiles", "world.pmtiles") and "new name" not in capsys.readouterr().out
    os.replace(put(tdir(root) / "next", pmtiles_bytes(0, 12, COVERS)), src)
    run_export(trip)
    assert names_said(root) == (named(src), "world.pmtiles") and "The old one, data/tiles/trip1.pmtiles," in capsys.readouterr().out
    assert [p.name for p in on_site(root)] == [named(src)]


def test_a_map_that_only_moved_keeps_its_name(trip, capsys):
    """The archive on another disk, or put back from a copy: other numbers of the file, the same bytes."""
    root, _, conn = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    as_before(trip, src)
    os.replace(put(tdir(root) / "again", src.read_bytes()), src)
    os.utime(src, (1, 1))
    run_export(trip)
    assert names_said(root)[0] == "trip1.pmtiles" and os.path.samefile(on_site(root)[0], src)
    with conn:                                                       # and a database that forgot what was written
        conn.execute("DELETE FROM export_state")
    run_export(trip)
    assert names_said(root)[0] == "trip1.pmtiles" and "new name" not in capsys.readouterr().out


def test_a_map_that_was_written_over_in_its_place_is_another_one(trip):
    """The site has it by a hard link, so the file there changed with it, and only its time tells."""
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    as_before(trip, src)
    src.write_bytes(pmtiles_bytes(0, 12, COVERS))
    os.utime(src, (1, 1))
    assert os.path.samefile(on_site(root)[0], src)
    run_export(trip)
    assert names_said(root)[0] == named(src) and [p.name for p in on_site(root)] == [named(src)]


def test_a_map_that_was_away_does_not_come_back_under_its_old_name(trip):
    """The export forgets a map that it takes off, and the server may still have the old one."""
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    as_before(trip, src)
    os.replace(src, root / "aside")
    run_export(trip)
    put(src, pmtiles_bytes(0, 12, COVERS))
    run_export(trip)
    assert names_said(root)[0] == named(src)


def test_two_trips_with_names_alike_are_two_maps(trip):
    paths = ["data/tiles/a.pmtiles", "data/tiles/a.0123abcd.pmtiles", "data/tiles/a-0123abcd.pmtiles", "data/tiles/ab.pmtiles", "data/geo/a.pmtiles"]
    assert tiles._on_site(paths, "a") == ["data/tiles/a.0123abcd.pmtiles", "data/tiles/a.pmtiles"]
    assert tiles._on_site(paths, "a-0123abcd") == ["data/tiles/a-0123abcd.pmtiles"]


def test_a_trip_without_a_corridor_exports_with_the_globe_only(trip, capsys):
    root, _, _ = trip
    run_export(trip)
    assert "trip1 - their map shows no basemap" in capsys.readouterr().out
    put(tdir(root) / "world.pmtiles", pmtiles_bytes(0, 6, (-180, -85, 180, 85)))
    run_export(trip)
    assert "trip1 - their map shows the globe only" in capsys.readouterr().out


def test_a_site_on_another_file_system_gets_a_copy(trip, monkeypatch):
    root, _, _ = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))

    def cross_device(a, b):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    monkeypatch.setattr(export_mod.os, "link", cross_device)
    run_export(trip)
    (out,) = on_site(root)
    assert not os.path.samefile(out, src) and out.read_bytes() == src.read_bytes()
    assert run_export(trip) == 0                                 # tracked like a link


def test_full_export_replaces_a_damaged_tile_file(trip):
    root, cfg, conn = trip
    src = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    run_export(trip)
    (out,) = on_site(root)
    os.replace(out, root / "trip1.pmtiles.aside")
    out.write_bytes(b"truncated")                       # a broken upload or a hand edit
    assert run_export(trip) == 0                        # the quick run trusts the state
    export_mod.export(conn, cfg, root, full=True)
    assert os.path.samefile(out, src)


# --- vodlore tiles --------------------------------------------------------------------

def test_tiles_dry_run_prints_box_zoom_and_command(trip, capsys):
    root, _, conn = trip
    assert tiles.cut(conn, root, slug="trip1", dry=True) is None
    out = capsys.readouterr().out
    assert "cut to zoom 12" in out and f"cells at zoom {tiles.CELL_ZOOM}" in out
    assert "box 15.8" in out                                   # the route, plus a ring
    assert ("would run: pmtiles extract <SOURCE> data/tiles/trip1.pmtiles "
            "--region=data/tiles/trip1.region.geojson --maxzoom=12") in out
    assert not tdir(root).exists()                             # dry-run writes nothing


def fake_pmtiles(tmp_path, code=0):
    """A stand-in `pmtiles`: records its argv; on success writes a header-only file
    at its output path, as the real tool writes the cut."""
    log = tmp_path / "argv.json"
    script = tmp_path / "pmtiles"
    script.write_text(
        f"#!{sys.executable}\nimport json, sys\n"
        f"open({str(log)!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        f"if {code}: sys.exit({code})\n"
        f"open(sys.argv[3], 'wb').write({pmtiles_bytes(0, 12, COVERS)!r})\n")
    script.chmod(0o755)
    return script, log


def test_tiles_cut_runs_pmtiles_and_the_export_checks_its_region(trip, tmp_path):
    root, _, conn = trip
    script, log = fake_pmtiles(tmp_path)
    out = tiles.cut(conn, root, slug="trip1", source="planet.pmtiles", pmtiles=str(script))
    argv = json.loads(log.read_text())
    assert argv[:4] == ["extract", "planet.pmtiles", "data/tiles/trip1.pmtiles.part",
                        "--region=data/tiles/trip1.region.geojson.next"]
    assert argv[4] == "--maxzoom=12"
    assert out == tdir(root) / "trip1.pmtiles" and out.is_file()
    assert sorted(p.name for p in tdir(root).iterdir()) == [
        "trip1.pmtiles", "trip1.region.geojson"]
    run_export(trip)                                           # every place covered
    assert [p.name for p in on_site(root)] == [named(out)]


def test_a_failed_cut_leaves_the_old_corridor(trip, tmp_path):
    root, _, conn = trip
    old = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 13, COVERS))
    script, _ = fake_pmtiles(tmp_path, code=1)
    with pytest.raises(SystemExit, match="exit 1"):
        tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script))
    assert sorted(p.name for p in tdir(root).iterdir()) == ["trip1.pmtiles"]
    assert tiles.read_header(old)["max_zoom"] == 13


def test_tiles_needs_geo_and_a_source(trip):
    root, _, conn = trip
    with pytest.raises(SystemExit, match="has no geo"):
        tiles.cut(conn, root, slug="nope", dry=True)
    with pytest.raises(SystemExit, match="--source is required"):
        tiles.cut(conn, root, slug="trip1")


def test_tiles_world_dry_run_and_the_command_line(trip, capsys):
    root, _, _ = trip
    cli.main(["-C", str(root), "tiles", "--world", "--dry-run"])
    assert ("would run: pmtiles extract <SOURCE> data/tiles/world.pmtiles "
            "--bbox=-180,-85,180,85 --maxzoom=6") in capsys.readouterr().out
    for argv in (["tiles", "--dry-run"], ["tiles", "trip1", "--world"]):
        with pytest.raises(SystemExit, match="name a trip slug, or --world"):
            cli.main(["-C", str(root), *argv])


# --- a private place and the shape of a corridor -----------------------------------------

FAR = "<trkpt lat=\"48.2\" lon=\"16.2\"></trkpt>"


def with_a_home(trip, home=(49.2, 16.2)):
    """The second day leads to a private place 110 km off the rest."""
    root, cfg, conn = trip
    put(root / geo.DIR / "trip1" / "route.gpx", ROUTE.replace(FAR, FAR + f"<trkpt lat=\"{home[0]}\" lon=\"{home[1]}\"></trkpt>"))
    put(root / nights.FILE, f"[[places]]\nname = \"Home\"\nlat = {home[0]}\nlng = {home[1]}\nradius_km = 40\n")
    geo.import_all(conn, root)
    nights.refresh(conn, root)


def test_a_corridor_is_cut_from_what_the_site_shows(trip, tmp_path):
    root, _, conn = trip
    with_a_home(trip)
    script, _ = fake_pmtiles(tmp_path)
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script), hide=False)
    boxes = tiles._rects(json.loads((tdir(root) / "trip1.region.geojson").read_text()))
    assert not any(tiles._inside(16.2, 49.2, b) for b in boxes) and any(tiles._inside(16.2, 48.2, b) for b in boxes)
    run_export(trip)
    assert on_site(root)


def test_a_corridor_cut_before_the_place_was_named_is_not_published(trip, tmp_path, capsys):
    root, _, conn = trip
    with_a_home(trip)
    script, _ = fake_pmtiles(tmp_path)
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script), hide=None)
    run_export(trip)
    err = capsys.readouterr().err
    assert not on_site(root) and "vodlore tiles trip1" in err and "off the server" in err
    assert "has_tiles" not in json.loads((root / "site/data/collections.json").read_text())["1"]
    os.replace(root / nights.FILE, root / "aside")                  # nothing is private any more
    nights.refresh(conn, root)
    run_export(trip)
    assert on_site(root)


def test_a_file_without_its_region_is_asked_by_its_bounds(trip, capsys):
    root, _, _ = trip
    with_a_home(trip)
    f = put(tdir(root) / "trip1.pmtiles", pmtiles_bytes(0, 12, (15.9, 47.9, 16.3, 49.3)))
    run_export(trip)
    assert not on_site(root) and "off the server" in capsys.readouterr().err
    put(f, pmtiles_bytes(0, 12, COVERS))                            # one that ends where the site does
    run_export(trip)
    assert on_site(root)


def test_a_corridor_with_a_way_that_is_gone_is_not_published(trip, tmp_path, capsys):
    """No zone hides it: the stretch was cut out of the file of the route."""
    root, _, conn = trip
    more = ROUTE.replace(FAR, FAR + '<trkpt lat="49.2" lon="16.2"></trkpt>')
    put(root / geo.DIR / "trip1" / "route.gpx", more)
    geo.import_all(conn, root)
    script, _ = fake_pmtiles(tmp_path)
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script))
    run_export(trip)
    assert on_site(root) and "covers more" not in capsys.readouterr().err
    put(root / geo.DIR / "trip1" / "route.gpx", ROUTE)
    geo.import_all(conn, root)
    run_export(trip)
    assert not on_site(root) and "covers more than the trip shows today" in capsys.readouterr().err
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script))
    run_export(trip)
    assert on_site(root)


def test_a_region_is_held_against_the_cells_of_today():
    need = tiles.corridor_cells([[(16.0, 48.0), (16.9, 48.4)]], [(179.99, -10.0)])
    boxes = tiles._rects(tiles.region_geojson(need))
    assert tiles._too_many(boxes, need) == 0 and tiles._too_many(boxes[1:], need) == 0, "one with less is asked for its places"
    x, y = min(need)
    assert tiles._too_many(boxes, need - {(x, y)}) == 1
    assert tiles._too_many([*boxes, tiles.cell_box(x + 900, y)], need) == 1
    assert tiles._too_many([(-180, -85, 180, 85)], need) > 4_000_000, "said without walking through them"


def test_a_corridor_cut_before_nights_were_hidden_is_not_published(trip, tmp_path, capsys):
    """The bed lies 100 m inside the next cell, and only the way to it leads there."""
    root, cfg, conn = trip
    x, y = next((x, y) for x, y in tiles.corridor_cells([[(16.2, 48.6)]], []) if tiles._inside(16.2, 48.6, tiles.cell_box(x, y)))
    bed = tiles.cell_box(x, y)[1] + 0.001
    put(root / geo.DIR / "trip1" / "route.gpx", ROUTE.replace(FAR, FAR + f"<trkpt lat=\"{bed}\" lon=\"16.2\"></trkpt>"))
    geo.import_all(conn, root)
    script, _ = fake_pmtiles(tmp_path)
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script), hide=False)
    run_export(trip)
    assert on_site(root), "nights are shown here, by the setting"
    cfg.site = {}
    capsys.readouterr()
    run_export(trip)
    assert not on_site(root) and "a night, a way" in capsys.readouterr().err
    tiles.cut(conn, root, slug="trip1", source="x", pmtiles=str(script), hide=True)
    run_export(trip)
    assert on_site(root)
