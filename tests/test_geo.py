"""geo.py - trip geo files (D-057): readers, coordinate order, day rule, import, DB load."""

import json
import zlib

import pytest

from vodlore import archive, collections, db, geo

LAT, LNG = 48.208176, 16.373819  # one known point; every format must land it here
NEAR = (48.21, 16.38)            # a second point so a line has two
A, B = "A" * 11, "B" * 11

GPX = f"""<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <wpt lat="{LAT}" lon="{LNG}"><name>Old town</name></wpt>
  <trk><name>{{name}}</name><trkseg>
    <trkpt lat="{LAT}" lon="{LNG}"></trkpt><trkpt lat="{NEAR[0]}" lon="{NEAR[1]}"></trkpt>
  </trkseg></trk>
</gpx>
"""

KML = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <Placemark><name>Old town</name><Point><coordinates>{LNG},{LAT},0</coordinates></Point></Placemark>
  <Placemark><name>Day 1</name><LineString><coordinates>
    {LNG},{LAT},0 {NEAR[1]},{NEAR[0]},0
  </coordinates></LineString></Placemark>
  <Placemark><name>Area</name><Polygon></Polygon></Placemark>
</Document></kml>
"""

GEOJSON = json.dumps({"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {"name": "Old town"},
     "geometry": {"type": "Point", "coordinates": [LNG, LAT]}},
    {"type": "Feature", "properties": {"name": "Day 1"},
     "geometry": {"type": "LineString", "coordinates": [[LNG, LAT], [NEAR[1], NEAR[0]]]}}]})

ANCHORS = f"lat,lng,youtube_id,timestamp,label\n{LAT},{LNG},{A},0:50:21,Day 1 starts\n"
TRACK = f"youtube_id,t_seconds,lat,lng\n{A},120,{LAT},{LNG}\n{A},120,{LAT},{LNG}\n"


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    conn.executemany("INSERT INTO videos (youtube_id, title) VALUES (?, ?)",
                     [(A, "DAY 1"), (B, "DAY 2")])
    conn.commit()
    (root / "data" / "collections").mkdir()
    write(root / "data" / "collections" / "trip1.toml",
          f'title = "Trip"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n')
    yield root, conn
    conn.close()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def load(root, conn):
    collections.import_all(conn, root)
    return geo.import_all(conn, root)


def routes(conn):
    return {d: json.loads(zlib.decompress(b)) for d, b in
            conn.execute("SELECT day, geojson FROM geo_routes ORDER BY day")}


# --- readers: one point, every format --------------------------------------------------

@pytest.mark.parametrize("name,text", [("r.gpx", GPX.format(name="Day 1")), ("r.kml", KML),
                                       ("r.geojson", GEOJSON)])
def test_route_formats_land_the_same_point(tmp_path, name, text):
    """The coordinate-order footgun: GPX attributes, KML lon,lat text, GeoJSON
    [lon, lat] all read back as the one (lat, lng)."""
    parsed = geo.read_file(write(tmp_path / name, text))
    assert parsed.points == [("Old town", LAT, LNG)]
    assert parsed.lines == [("Day 1", [(LAT, LNG), NEAR])]


def test_csv_formats_land_the_same_point(tmp_path):
    a = geo.read_file(write(tmp_path / "a.csv", ANCHORS))
    assert a.anchors == [(A, 3021.0, LAT, LNG, "Day 1 starts")]
    t = geo.read_file(write(tmp_path / "t.csv", TRACK))
    assert t.track[0] == (A, 120.0, LAT, LNG)


def test_swapped_columns_fail_loudly(tmp_path):
    bad = f"lat,lng,youtube_id,timestamp,label\n{LNG + 100},{LAT},{A},0:01,x\n"
    with pytest.raises(geo.GeoError, match="swapped"):
        geo.read_file(write(tmp_path / "a.csv", bad))


def test_csv_with_bom_comments_and_wayword_header(tmp_path):
    text = f"# wayword export\nlat,lng,video_stem,timestamp,label,extra\n" \
           f"{LAT},{LNG},{A},5,Camp,x,y\n"
    p = tmp_path / "a.csv"
    p.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))   # the byte-order mark, UTF-8
    assert p.read_bytes()[:3] == bytes([0xEF, 0xBB, 0xBF])
    assert geo.read_file(p).anchors == [(A, 5.0, LAT, LNG, "Camp")]


# --- one trip: days ---------------------------------------------------------------------

def test_line_without_day_fails_import_and_copies_nothing(arch):
    root, _ = arch
    src = write(root.parent / "morning.gpx", GPX.format(name="morning ride"))
    with pytest.raises(SystemExit, match="'morning ride' has no day"):
        geo.import_files(root, "trip1", [src])
    assert not (root / geo.DIR / "trip1").exists()


def test_days_toml_gives_lines_their_day(arch):
    root, conn = arch
    tdir = root / geo.DIR / "trip1"
    write(tdir / geo.DAYS_FILE, '[files]\n"east.gpx" = 2\n[lines]\n"morning ride" = 4\n')
    write(tdir / "east.gpx", GPX.format(name="loop"))
    write(tdir / "west.gpx", GPX.format(name="morning ride"))
    write(tdir / "named.gpx", GPX.format(name="DAY 7 to the coast"))
    load(root, conn)
    assert sorted(routes(conn)) == [2, 4, 7]
    assert routes(conn)[2] == {"type": "MultiLineString",
                               "coordinates": [[[LNG, LAT], [NEAR[1], NEAR[0]]]]}


# --- import and load ----------------------------------------------------------------------

def test_import_copies_and_the_next_load_fills_the_tables(arch, capsys):
    root, conn = arch
    files = [write(root.parent / "route.gpx", GPX.format(name="Day 1")),
             write(root.parent / "anchors.csv", ANCHORS),
             write(root.parent / "track.csv", TRACK)]
    geo.import_files(root, "trip1", files)
    assert sorted(p.name for p in (root / geo.DIR / "trip1").iterdir()) == \
        ["anchors.csv", "route.gpx", "track.csv"]
    assert load(root, conn) == (1, 0)
    assert conn.execute("SELECT name, lat, lng FROM geo_pois").fetchall() == \
        [("Old town", LAT, LNG)]
    assert conn.execute("SELECT kind, t, label FROM geo_anchors ORDER BY kind").fetchall() == \
        [("poi", 3021.0, "Day 1 starts"), ("track", 120.0, None)]   # repeated track row dropped
    has, sha = conn.execute("SELECT has_geo, geo_sha1 FROM collections").fetchone()
    assert has == 1 and len(sha) == 40
    assert "1 trip(s), 1 line(s), 1 point(s), 1 moment(s), 1 track point(s)" in \
        capsys.readouterr().out
    load(root, conn)                                   # a rerun changes nothing
    assert conn.execute("SELECT geo_sha1 FROM collections").fetchone() == (sha,)


def test_broken_file_keeps_the_trips_previous_geo(arch, capsys):
    root, conn = arch
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", GPX.format(name="Day 1"))
    load(root, conn)
    before = routes(conn)
    write(tdir / "more.kml", "<kml><Placemark>")       # truncated by an editor crash
    assert load(root, conn) == (0, 1)
    assert "trip SKIPPED, it keeps its previous geo" in capsys.readouterr().err
    assert routes(conn) == before


def test_unknown_video_warns_and_applies_once_it_exists(arch, capsys):
    root, conn = arch
    c = "C" * 11
    write(root / geo.DIR / "trip1" / "anchors.csv",
          f"lat,lng,youtube_id,timestamp,label\n{LAT},{LNG},{c},1:00,Later\n")
    load(root, conn)
    assert f"1 video(s) not in the archive: {c}; their places wait" in capsys.readouterr().err
    assert conn.execute("SELECT count(*) FROM geo_anchors").fetchone() == (0,)
    conn.execute("INSERT INTO videos (youtube_id) VALUES (?)", (c,))
    conn.commit()
    load(root, conn)
    assert conn.execute("SELECT label FROM geo_anchors").fetchone() == ("Later",)


def test_removed_directory_or_collection_clears_geo(arch):
    root, conn = arch
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", GPX.format(name="Day 1"))
    load(root, conn)
    tdir.rename(root.parent / "trip1-aside")           # the operator took the files out
    load(root, conn)
    assert conn.execute("SELECT count(*) FROM geo_routes").fetchone() == (0,)
    assert conn.execute("SELECT has_geo, geo_sha1 FROM collections").fetchone() == (0, None)
    (root.parent / "trip1-aside").rename(tdir)
    load(root, conn)
    (root / "data" / "collections" / "trip1.toml").rename(root.parent / "trip1.toml")
    load(root, conn)                                   # collection gone: no orphaned rows
    assert conn.execute("SELECT count(*) FROM geo_routes").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM geo_pois").fetchone() == (0,)


def test_import_needs_a_trip_collection(arch):
    root, _ = arch
    src = write(root.parent / "route.gpx", GPX.format(name="Day 1"))
    with pytest.raises(SystemExit, match="no collection 'nope'"):
        geo.import_files(root, "nope", [src])
    write(root / "data" / "collections" / "tag1.toml", 'kind = "tag"\n')
    with pytest.raises(SystemExit, match="is a tag collection"):
        geo.import_files(root, "tag1", [src])


def test_repeated_point_names_are_kept(arch):
    """A real trip repeats nearly a third of its point names; none may be lost."""
    root, conn = arch
    write(root / geo.DIR / "trip1" / "p.geojson", json.dumps({"type": "FeatureCollection",
          "features": [{"type": "Feature", "properties": {"name": "Rest stop"},
                        "geometry": {"type": "Point", "coordinates": [LNG + i, LAT]}}
                       for i in range(3)]}))
    load(root, conn)
    assert conn.execute("SELECT count(*) FROM geo_pois WHERE name='Rest stop'").fetchone() == (3,)


# --- export (T-022) ---------------------------------------------------------------------
# seed_archive: trip1 holds A (id 1, day 1, chapter 'intro' at 5 s) and C (id 3, day 2).

TRIP_GPX = """<gpx version="1.1">
  <wpt lat="48.0" lon="16.2"><name>Day 2</name></wpt>
  <wpt lat="48.0" lon="16.05"><name>Intro</name></wpt>
  <wpt lat="48.1" lon="16.1"><name>Nowhere</name></wpt>
  <trk><name>Day 1</name><trkseg><trkpt lat="48.0" lon="16.0"></trkpt>
    <trkpt lat="48.0" lon="{end}"></trkpt></trkseg></trk>
  <trk><name>Day 2</name><trkseg><trkpt lat="48.0" lon="16.2"></trkpt>
    <trkpt lat="48.2" lon="16.2"></trkpt></trkseg></trk>
</gpx>
"""


@pytest.fixture
def seeded(tmp_path):
    from tests.helpers import seed_archive
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    # trips without a stream here; tests/test_takeout.py waits, tests/test_nights.py hides
    cfg.site = {"place_delay_days": 0, "hide_nights": False}
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", TRIP_GPX.format(end="16.2"))
    write(tdir / "anchors.csv", f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n")
    write(tdir / "track.csv", f"youtube_id,t_seconds,lat,lng\n{A},100,48.0,16.1\n")
    yield root, cfg, conn
    conn.close()


def export(seeded, dry=False):
    from vodlore import export as export_mod
    root, cfg, conn = seeded
    geo.import_all(conn, root)
    return export_mod.export(conn, cfg, root, dry=dry)


def site_json(root, rel):
    return json.loads((root / "site" / "data" / rel).read_text(encoding="utf-8"))


def test_export_writes_the_trip_files_and_links_moments(seeded):
    root, _, _ = seeded
    export(seeded)
    col = site_json(root, "collections.json")["1"]
    assert col["has_geo"] == 1 and col["bbox"] == [16.0, 48.0, 16.2, 48.2]
    assert len(col["geo_rev"]) == 12
    days = [f["properties"]["day"] for f in site_json(root, "geo/trip1/routes.geojson")["features"]]
    assert days == [1, 2]
    markers = {m["name"]: m["m"] for m in site_json(root, "geo/trip1/markers.json")}
    assert markers == {"Day 2": [[3, 0.0]],          # "Day N" -> that day's first video
                       "Intro": [[1, 5.0]],          # named like a chapter -> its start
                       "Nowhere": [],                # drawn, no video
                       "Camp": [[1, 600.0]]}         # a hand-placed moment, its own marker
    track = site_json(root, "geo/trip1/track.json")
    assert track["1"]["day"] == 1 and track["1"]["a"] == [[100.0, 0.5]]
    assert export(seeded, dry=True) == []                # nothing left to write or delete


def test_a_geo_edit_rewrites_only_that_trips_files(seeded):
    root, _, conn = seeded
    conn.execute("INSERT INTO collections (id, slug, title, kind) VALUES (9,'trip9','T9','trip')")
    conn.commit()
    write(root / geo.DIR / "trip9" / "r.gpx", GPX.format(name="Day 1"))   # no videos yet
    site = root / "site"
    assert not geo.export_pending(conn, site, hide=False)            # nothing loaded, nothing owed
    geo.import_all(conn, root)
    assert geo.export_pending(conn, site, hide=False)                # loaded, never exported
    export(seeded)
    assert not geo.export_pending(conn, site, hide=False)
    write(root / geo.DIR / "trip1" / "route.gpx", TRIP_GPX.format(end="16.3"))
    geo.import_all(conn, root)
    assert geo.export_pending(conn, site, hide=False)                # what makes `update` export
    # a geo edit marks no video dirty: no word of the trip's videos is swept again
    assert conn.execute("SELECT count(*) FROM videos WHERE export_dirty=1").fetchone() == (0,)
    would = {rel for op, rel in export(seeded, dry=True)}
    assert would == {"data/collections.json", "data/geo/trip1/routes.geojson",
                     "data/geo/trip1/track.json",      # the track's fraction moved too
                     "data/trips.json"}
    export(seeded)
    assert not geo.export_pending(conn, site, hide=False)
    write(root / geo.DIR / "trip9" / "r.gpx", GPX.format(name="Day 2"))
    geo.import_all(conn, root)
    assert geo.export_pending(conn, site, hide=False)                # a trip with no videos counts too


def test_a_removed_trip_loses_its_files(seeded):
    root, _, conn = seeded
    export(seeded)
    out = root / "site" / "data" / "geo" / "trip1"
    assert sorted(p.name for p in out.iterdir()) == ["markers.json", "routes.geojson",
                                                     "track.json"]
    (root / geo.DIR / "trip1").rename(root.parent / "trip1-aside")
    geo.import_all(conn, root)
    assert geo.export_pending(conn, root / "site", hide=False)
    export(seeded)
    assert list(out.iterdir()) == []
    assert "has_geo" not in site_json(root, "collections.json")["1"]
    assert not geo.export_pending(conn, root / "site", hide=False)


def test_hidden_video_moments_stay_out(seeded):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET hidden=1 WHERE id=1")
    conn.commit()
    export(seeded)
    markers = {m["name"]: m["m"] for m in site_json(root, "geo/trip1/markers.json")}
    assert markers["Intro"] == [] and "Camp" not in markers
    assert "1" not in site_json(root, "geo/trip1/track.json")


def test_moments_with_no_place_group_by_spot(seeded):
    root, _, _ = seeded
    write(root / geo.DIR / "trip1" / "anchors.csv",
          f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n"
          f"48.0,16.15,{A},20:00,Camp\n48.1,16.15,{A},30:00,Camp\n")
    export(seeded)
    camps = [m["m"] for m in site_json(root, "geo/trip1/markers.json") if m["name"] == "Camp"]
    assert camps == [[[1, 600.0], [1, 1200.0]], [[1, 1800.0]]]


def test_an_unchanged_trip_is_not_rewritten(seeded):
    root, _, conn = seeded
    geo.import_all(conn, root)
    before = conn.total_changes
    geo.import_all(conn, root)
    assert conn.total_changes == before


def brute(pt, coords):
    """wayword's project_to_polyline as it was: every segment, no boxes."""
    import math
    kx = math.cos(math.radians(pt[1]))
    cum = geo._cumdist(coords)
    best = (cum[-1], float("inf"))
    for i in range(1, len(coords)):
        ax, ay, bx, by = coords[i - 1][0] * kx, coords[i - 1][1], coords[i][0] * kx, coords[i][1]
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        u = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((pt[0] * kx - ax) * dx
                                                     + (pt[1] - ay) * dy) / seg2))
        gap = (pt[0] * kx - ax - u * dx) ** 2 + (pt[1] - ay - u * dy) ** 2
        if gap < best[1]:
            best = (cum[i - 1] + u * (cum[i] - cum[i - 1]), gap)
    return best


def test_nearest_with_boxes_equals_every_segment():
    """The boxes only skip work: random walks of several chunks, random points, same
    day, same km and same gap as testing every segment of every day."""
    import random
    rng = random.Random(7)
    days = {}
    for d in range(1, 6):
        lon, lat, coords = 16 + rng.random(), 48 + rng.random(), []
        for _ in range(rng.randint(2, 5 * geo.CHUNK)):
            lon, lat = lon + rng.uniform(-0.01, 0.01), lat + rng.uniform(-0.01, 0.01)
            coords.append([lon, lat])
        days[d] = coords
    spines = {d: geo.Spine(c) for d, c in days.items()}
    for _ in range(300):
        pt = [16 + rng.uniform(-0.5, 1.5), 48 + rng.uniform(-0.5, 1.5)]
        want = min(((d, *brute(pt, c)) for d, c in days.items()), key=lambda r: r[2])
        got = geo.nearest(pt, spines)
        assert got[0] == want[0]
        assert got[1] == pytest.approx(want[1], abs=1e-9)
        assert got[2] == pytest.approx(want[2], abs=1e-15)


@pytest.mark.parametrize("day, fits", [("9999", True), ("0009999", True), ("10000", False), ("1" * 30, False), ("1" * 5000, False)])
def test_a_day_has_a_limit(tmp_path, day, fits):
    path = tmp_path / "t.geojson"
    line = {"type": "LineString", "coordinates": [[16.0, 48.0], [16.1, 48.0]]}
    path.write_text(json.dumps({"type": "Feature", "properties": {"name": f"Day {day}"}, "geometry": line}))
    if fits:
        assert list(geo.read_trip(tmp_path)["routes"]) == [9999]
        return
    with pytest.raises(geo.GeoError, match="0 to 9999"):
        geo.read_trip(tmp_path)


@pytest.mark.parametrize("table", ["files", "lines"])
def test_a_day_in_the_file_of_days_has_the_same_limit(tmp_path, table):
    write(tmp_path / "days.toml", f'[{table}]\n"x" = 10000\n')
    with pytest.raises(geo.GeoError, match="0 to 9999"):
        geo.read_trip(tmp_path)


@pytest.mark.parametrize("t, fits", [("999999", True), ("1000000", False), ("9" * 30, False), ("9" * 5000, False), ("inf", False), ("nan", False), ("278:00:00", False)])
def test_a_second_has_a_limit(tmp_path, t, fits):
    path = tmp_path / "track.csv"
    path.write_text(f"youtube_id,t_seconds,lat,lng\n{A},{t},48.0,16.0\n")
    if fits:
        assert geo.read_file(path).track[0][1] == 999999
        return
    with pytest.raises(geo.GeoError):
        geo.read_file(path)
