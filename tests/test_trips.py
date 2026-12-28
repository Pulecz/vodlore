"""data/trips.json (D-087): thinned day lines, land behind them, and where on its day's
line each second of a trip video is."""

import json
import math
import random

import pytest

from tests.helpers import seed_archive
from tests.test_geo import TRIP_GPX, A, write
from vodlore import export as export_mod
from vodlore import geo, trips


def test_thin_stays_within_its_error():
    rng = random.Random(7)
    line = [[16.0, 48.0]]
    for _ in range(4000):
        x, y = line[-1]
        line.append([x + rng.uniform(-0.001, 0.003), y + rng.uniform(-0.002, 0.002)])
    tol = 0.01
    kept = geo.thin(line, tol)
    assert kept[0] == 0 and kept[-1] == len(line) - 1 and kept == sorted(set(kept))
    assert len(kept) < len(line) / 20
    spine = geo.Spine([line[i] for i in kept])
    worst = max(math.sqrt(geo.nearest(p, {1: spine})[2]) for p in line)
    assert worst <= 1.5 * tol * 1.01          # nearest() scales x at each point's own latitude


def test_thin_keeps_a_closed_ring_and_short_lines():
    ring = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]
    assert [ring[i] for i in geo.thin(ring, 0.1)] == ring
    assert geo.thin([[1, 1], [1, 1]], 0.1) == [0, 1] and geo.thin([], 0.1) == []


def test_clip_ring_cuts_at_the_box():
    square = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    cut = trips.clip_ring(square, (5, -5, 20, 5))
    assert {tuple(p) for p in cut} == {(5, 0), (10, 0), (10, 5), (5, 5)}
    assert trips.clip_ring(square, (20, 20, 30, 30)) == []


def test_rising_drops_the_fewest_points():
    points = [(0, 1.0), (1, 5.0), (2, 2.0), (3, 2.0), (4, 9.0), (5, 3.0), (6, 9.5)]
    assert trips.rising(points) == [(0, 1.0), (2, 2.0), (3, 2.0), (4, 9.0), (6, 9.5)] or \
        trips.rising(points) == [(0, 1.0), (2, 2.0), (3, 2.0), (5, 3.0), (6, 9.5)]
    assert trips.rising([]) == []


def test_place_day_lays_the_videos_end_to_end():
    # no marks: 300 s of video over 30 km, spread evenly
    assert trips.place_day([(1, 100), (2, 200)], {}, 30.0) == {
        1: [[0, 0.0], [100, 10.0]], 2: [[0, 10.0], [200, 30.0]]}
    # a mark in the second video bends the first one's way too
    assert trips.place_day([(1, 100), (2, 200)], {2: [(100, 10.0)]}, 30.0) == {
        1: [[0, 0.0], [100, 5.0]], 2: [[0, 5.0], [100, 10.0], [200, 30.0]]}
    # marks at the very start and end replace the day's own ends; one past the video is out
    assert trips.place_day([(1, 100)], {1: [(0, 4.0), (100, 6.0), (500, 1.0)]}, 30.0) == {
        1: [[0, 4.0], [100, 6.0]]}
    # a video without a known length still gets its place
    assert trips.place_day([(1, 0), (2, 100)], {}, 10.0)[1] == [[0, 0.0], [0, 0.0]]


def test_land_is_cut_to_the_neighbourhood():
    box = [16.0, 48.0, 16.6, 48.3]                       # around Vienna
    rings = trips.land(box)
    assert rings and all(ring[0] == ring[-1] or len(ring) > 3 for ring in rings)
    lons = [p[0] for r in rings for p in r]
    lats = [p[1] for r in rings for p in r]
    assert min(lons) > 14 and max(lons) < 19 and min(lats) > 46 and max(lats) < 50
    assert trips.land([-140.0, -50.0, -139.0, -49.0]) == []          # open ocean


@pytest.fixture
def trip(tmp_path):
    """seed_archive's trip1 (A on day 1, C on day 2) with a route and one place."""
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.site = {"hide_nights": False}                     # every km of the line is counted here
    conn.execute("UPDATE videos SET duration=1000")
    conn.commit()
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", TRIP_GPX.format(end="16.2"))
    write(tdir / "anchors.csv", f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n")

    def export():
        geo.import_all(conn, root)
        export_mod.export(conn, cfg, root)
        path = root / "site" / "data" / "trips.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    yield root, conn, export
    conn.close()


def test_a_place_ties_a_second_to_the_line(trip):
    root, conn, export = trip
    out = export()
    t = out["trips"]["1"]
    day1 = t["days"]["1"][0]
    total = day1[-1][2]                                   # 0.2 degrees of longitude at 48 N
    assert day1[0] == [16.0, 48.0, 0.0] and total == pytest.approx(14.88, abs=0.05)
    assert t["km"] == round(total + t["days"]["2"][0][-1][2])
    a = t["videos"]["1"]
    assert (a["day"], a["by"]) == (1, "places")
    # the chapter "intro" at 5 s is at 16.05, the camp at 600 s is at 16.15
    assert a["a"] == [[0, 0.0], [5, round(total / 4, 2)], [600, round(total * 0.75, 2)],
                      [1000, total]]
    assert out["land"] and t["land"]


def test_gps_fixes_win_over_places(trip):
    root, conn, export = trip
    write(root / geo.DIR / "trip1" / "track.csv",
          f"youtube_id,t_seconds,lat,lng\n{A},100,48.0,16.1\n")
    a = export()["trips"]["1"]["videos"]["1"]
    assert a["by"] == "gps" and [t for t, _ in a["a"]] == [0, 100, 1000]


def test_a_place_far_from_the_day_line_is_not_on_it(trip):
    root, conn, export = trip
    write(root / geo.DIR / "trip1" / "anchors.csv",
          f"lat,lng,youtube_id,timestamp,label\n48.5,16.15,{A},10:00,Detour\n")
    assert [t for t, _ in export()["trips"]["1"]["videos"]["1"]["a"]] == [0, 5, 1000]


def test_trips_without_a_route_and_hidden_videos(trip):
    root, conn, export = trip
    conn.execute("UPDATE videos SET hidden=1 WHERE id=1")
    conn.execute("INSERT INTO collections (id, slug, title, kind) VALUES (9,'t9','T9','trip')")
    conn.execute("INSERT INTO video_collections (collection_id, video_id) VALUES (9, 2)")
    conn.commit()
    out = export()
    assert "1" not in out["trips"]["1"]["videos"]
    assert out["trips"]["9"] == {"videos": {"2": {}}}


def test_the_file_goes_away_with_the_last_trip(trip):
    root, conn, export = trip
    assert export()
    (root / geo.DIR / "trip1").rename(root.parent / "aside")
    conn.execute("UPDATE collections SET kind='tag'")
    conn.commit()
    assert export() is None
