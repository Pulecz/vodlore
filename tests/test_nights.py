"""nights.py: the map tells nobody where somebody slept (D-123, DESIGN section 21)."""

import datetime
import importlib.util
import json
import math
import random
import re
import sqlite3
import statistics
import zlib
from pathlib import Path

import pytest

from tests.helpers import write_srt
from vodlore import archive, collections, db, export, geo, indexer, nights

LAT = 48.0
START = datetime.date(2024, 3, 1)
BED = [16.5, LAT]                       # five nights here
KM = 1 / nights.KM_PER_DEGREE           # degrees of latitude in one km


def yid(n):
    return f"day{n:08d}"


def way(a, b, steps=60):
    """A line from a to b with a wiggle, so that no two vertices share a latitude."""
    return [[a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps + 0.001 * math.sin(i) * (0 < i < steps)]
            for i in range(steps + 1)]


def loop(a, reach=0.15):
    """A day out and back to the same bed, by two roads."""
    far = [a[0] + reach, a[1] + reach]
    return way(a, far) + way(far, [a[0], a[1] + reach]) + way([a[0], a[1] + reach], a)


DAYS = {1: way([16.0, LAT], BED), 2: loop(BED), 3: loop(BED, 0.2), 4: loop(BED, 0.1), 5: loop(BED, 0.12),
        6: way(BED, [17.0, LAT])}
PLACES = [("Day 2", BED), ("Grand Hotel", [16.25, LAT]), ("Old temple", [16.503, LAT + 0.002]),
          ("Corner cafe", [16.502, LAT]), ("Night market", [16.504, LAT]), ("Late kiosk", [16.505, LAT]), ("Camp ruins", [16.501, LAT]), ("Camp Nou", [16.75, LAT])]


def feature(name, kind, at):
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": kind, "coordinates": at}}


def put_route(root, days=DAYS, places=PLACES, slug="trip"):
    out = root / geo.DIR / slug
    out.mkdir(parents=True, exist_ok=True)
    (out / "way.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        *(feature(f"Day {d}", "LineString", line) for d, line in days.items()),
        *(feature(n, "Point", at) for n, at in places)]}))
    # the cafe was visited five minutes after day 3 began, the temple in the middle of day 4,
    # the kiosk a quarter of an hour before that day ended
    (out / "moments.csv").write_text(f"lat,lng,youtube_id,timestamp,label\n{LAT},16.502,{yid(3)},5:00,Corner cafe\n"
                                     f"{LAT + 0.002},16.503,{yid(4)},2:00:00,Old temple\n"
                                     f"{LAT},16.505,{yid(4)},3:45:00,Late kiosk\n")
    # a phone wrote down where it was: one point in the bed, one far away
    (out / "track.csv").write_text(f"youtube_id,t_seconds,lat,lng\n{yid(6)},10,{LAT},16.5\n{yid(6)},7000,{LAT},16.75\n")


@pytest.fixture
def stay(tmp_path):
    """Six days: a ride to a town, four days out and back to one bed, a ride away."""
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn, cfg = db.connect(root / "archive.db"), archive.Config()
    for n in range(1, 7):
        write_srt(root / "data/subs" / f"{yid(n)}.en.srt", [(60, f"we ride on day number {n}")])
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_path, subs_status) "
                     "VALUES (?,?,?,14400,?,'fetched')",
                     (yid(n), f"Ride {n}", (START + datetime.timedelta(days=n - 1)).isoformat(), f"data/subs/{yid(n)}.en.srt"))
    conn.commit()
    (root / "data/collections").mkdir(exist_ok=True)
    (root / "data/collections/trip.toml").write_text('title = "Trip"\nkind = "trip"\n' + "".join(
        f'[[videos]]\nyoutube_id = "{yid(n)}"\nday = {n}\n' for n in range(1, 7)))
    put_route(root)
    yield root, cfg, conn
    conn.close()


def run(stay, today=datetime.date(2024, 6, 1)):
    root, cfg, conn = stay
    collections.import_all(conn, root)
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root, now=datetime.datetime.combine(today, datetime.time(), datetime.timezone.utc).timestamp())
    return export.export(conn, cfg, root, today=today)


def site(stay):
    """{name: text} of every data file on the site."""
    base = stay[0] / "site"
    return {str(p.relative_to(base)): p.read_text(encoding="utf-8") for p in sorted((base / "data").rglob("*.json"))
            } | {str(p.relative_to(base)): p.read_text() for p in (base / "data").rglob("routes.geojson")}


def drawn(stay):
    """{file: every position of a line in it}"""
    files = site(stay)
    routes = json.loads(files["data/geo/trip/routes.geojson"])
    small = json.loads(files["data/trips.json"])["trips"]["1"].get("days", {})
    return {"routes": [p for f in routes["features"] for line in f["geometry"]["coordinates"] for p in line],
            "trips": [p[:2] for lines in small.values() for line in lines for p in line]}


def names(stay):
    return {m["name"]: m["m"] for m in json.loads(site(stay)["data/geo/trip/markers.json"])}


def test_no_file_has_a_line_near_a_bed_and_two_exports_say_the_same(stay):
    root, cfg, conn = stay
    run(stay)
    zones = conn.execute("SELECT lng, lat, km, spot_lng, spot_lat FROM hidden_zones WHERE used=1").fetchall()
    assert len(zones) == 3                                          # the start, one bed for five nights, the finish
    for x, y, km, sx, sy in zones:
        assert nights.gap_km((x, y), (sx, sy)) <= km - nights.SAME_KM + 1e-9
        for name, points in drawn(stay).items():
            assert len(points) > 10, name                           # the zones are drawn by lot: 33 to 73 on a trip, once 20
            assert min(nights.gap_km(p, (x, y)) for p in points) > km - 0.01, name
    first = site(stay)
    assert run(stay) == 0 and site(stay) == first
    # the bed is in no file, neither as a point nor as the edge of the map's box
    assert [n for n, text in first.items() if re.search(r"16\.50*,48\.0*[],]", text)] == []
    box = json.loads(first["data/collections.json"])["1"]["bbox"]
    assert box[0] > 16.0 and box[2] < 17.0


def test_the_same_bed_keeps_its_zone_on_another_trip_and_after_a_break(stay):
    root, cfg, conn = stay
    run(stay)
    before = conn.execute("SELECT id, lng, lat, km FROM hidden_zones ORDER BY id").fetchall()
    (root / "data/collections/again.toml").write_text(f'title = "Again"\nkind = "trip"\n[[videos]]\nyoutube_id = "{yid(6)}"\nday = 1\n')
    near = [BED[0], BED[1] + 0.3 * KM]                              # 300 m from it, as a phone measures
    put_route(root, {1: way(near, [16.5, 49.0])}, [], slug="again")
    run(stay)
    after = conn.execute("SELECT id, lng, lat, km FROM hidden_zones ORDER BY id").fetchall()
    assert after[:3] == before and len(after) == 4                  # only the new finish is new
    put_route(root, {1: way([20.0, LAT], [21.0, LAT])}, [])
    run(stay)
    assert conn.execute("SELECT used FROM hidden_zones WHERE id=1").fetchone() == (0,)
    put_route(root)
    run(stay)
    assert conn.execute("SELECT id, lng, lat, km FROM hidden_zones WHERE id<=3 AND used=1").fetchall() == before


def test_places_that_tell_go_and_the_others_stay(stay):
    run(stay)
    assert names(stay) == {"Old temple": [[4, 7200.0]], "Camp Nou": []}
    track = json.loads(site(stay)["data/geo/trip/track.json"])
    assert [[t for t, _ in row["a"]] for row in track.values()] == [[7000]]
    stay[1].site["hide_nights"] = False
    run(stay)
    assert set(names(stay)) == {n for n, _ in PLACES}
    assert [len(row["a"]) for row in json.loads(site(stay)["data/geo/trip/track.json"]).values()] == [2]
    assert [16.5, LAT] in drawn(stay)["routes"]


def test_kilometres_do_not_say_how_much_is_hidden(stay):
    root, cfg, conn = stay
    true = sum(nights.gap_km(a, b) for line in DAYS.values() for a, b in zip(line, line[1:]))

    def told():
        run(stay)
        t = json.loads(site(stay)["data/trips.json"])["trips"]["1"]
        return t["km"], sum(line[-1][2] - line[0][2] for lines in t["days"].values() for line in lines), t
    km, seen, t = told()
    assert km % 10 == 0 and abs(km - true) < 6 and seen < true - 10 and t["cut"] == 1
    # a day's clock starts at the edge of its zone, at km 0, and ends at its other edge
    for v in t["videos"].values():
        lines = t["days"][str(v["day"])]
        assert v["a"][0] == [0, 0.0] and v["a"][-1][1] == pytest.approx(lines[-1][-1][2], abs=0.02)
    put_route(root, {d: DAYS[d] for d in (5, 6)})                   # two days: the true sum would tell
    km, seen, _ = told()
    assert km == round(seen)


def test_a_stay_waits_as_a_whole(stay):
    def on(day):
        run(stay, datetime.date(2024, 3, day))
        files = site(stay)
        text = files.get("data/geo/trip/routes.geojson")
        return [f["properties"]["day"] for f in json.loads(text)["features"]] if text else []
    assert on(2) == on(15) == on(18) == []                          # day 1 alone is 14 days old on the 15th
    assert on(19) == [1, 2, 3, 4, 5]                                # the last night there was March 5th
    assert on(20) == [1, 2, 3, 4, 5, 6]


def test_nobody_knows_yet_where_the_next_day_began(stay):
    root, cfg, conn = stay
    put_route(root, {d: DAYS[d] for d in (1, 2)})                   # drawn so far; the streams went on to March 6th
    limit = geo.place_limit(cfg, datetime.date(2024, 3, 19))
    collections.import_all(conn, root)
    geo.import_all(conn, root)
    assert geo.days_shown(conn, 1, limit) == ([], True)
    assert {1, 2} <= geo.fresh(conn, limit)                         # their other data wait with them
    limit = geo.place_limit(cfg, datetime.date(2024, 3, 20))
    assert geo.days_shown(conn, 1, limit)[0] == [1, 2] and geo.fresh(conn, limit) == set()


def test_a_private_place_is_in_no_file(stay):
    root, cfg, conn = stay
    home = [16.62, LAT + 0.12]                                      # on the roads of days 2 to 5
    (root / nights.FILE).write_text(f'[[places]]\nname = "Grandmother"\nlat = {home[1]}\nlng = {home[0]}\nradius_km = 3\n')
    put_route(root, places=[*PLACES, ("Famous bakery", home)])
    cfg.site["hide_nights"] = False                                 # it is hidden all the same
    (root / nights.FILE).rename(root / "aside")
    run(stay)
    limit = geo.place_limit(cfg, datetime.date(2024, 6, 1))
    assert not geo.export_pending(conn, root / "site", limit, False)
    (root / "aside").rename(root / nights.FILE)
    nights.refresh(conn, root)
    assert geo.export_pending(conn, root / "site", limit, False)    # so `update` exports
    run(stay)
    assert not geo.export_pending(conn, root / "site", limit, False)
    files = site(stay)
    assert "cut" not in json.loads(files["data/trips.json"])["trips"]["1"]    # nobody is told that something is missing
    assert not any("Grandmother" in t or "bakery" in t or "private" in t for t in files.values())
    assert min(nights.gap_km(p, home) for p in drawn(stay)["routes"]) > 3
    (x, y, km), = conn.execute("SELECT lng, lat, km FROM hidden_zones WHERE kind='private'")
    assert km >= 4.5 and nights.gap_km((x, y), home) <= km - 3 + 1e-9
    assert not any(str(x)[:9] in t for t in files.values())
    assert "Famous bakery" not in names(stay) and "Day 2" in names(stay)


@pytest.mark.parametrize("text, says", [
    ("[[places]\n", "nothing is written"), ('[[places]]\nname = "x"\nlat = 48\n', "lng must be a number"),
    ("[[places]]\nlat = 480\nlng = 16\n", "lat must be a number from -90 to 90"),
    ("[[places]]\nlat = 48\nlng = 16\nradius = 2\n", "another line than"), ("[home]\nlat = 48\n", "and nothing else")])
def test_a_private_file_that_can_not_be_read_stops_the_export(stay, text, says):
    root, cfg, conn = stay
    (root / nights.FILE).write_text(text)
    with pytest.raises(SystemExit, match=says):
        export.export(conn, cfg, root)
    assert not (root / "site/data").exists()


def test_a_line_is_cut_where_it_meets_a_zone():
    zones = nights.Zones.__new__(nights.Zones)
    zones.all = [(1, "night", 16.0, LAT, 1.5)]
    across = [[15.9, LAT], [16.1, LAT]]                             # one segment, straight through
    (a, _, cut_a), (b, cut_b, _) = zones._parts(across)
    assert cut_a and cut_b and a[0] == across[0] and b[-1] == across[1]
    assert nights.gap_km(a[-1], (16.0, LAT)) == pytest.approx(1.5) == nights.gap_km(b[0], (16.0, LAT))
    left, right = zones.cut(across, "1 1 0")
    for end in (left[-1], right[0]):                                # and then up to two km before it
        assert 1.5 <= nights.gap_km(end, (16.0, LAT)) <= 1.5 + nights.SHORT_KM
    assert zones.cut(across, "1 1 0") == [left, right] != zones.cut(across, "1 2 0")
    past = [[15.9, LAT + 2 * KM], [16.1, LAT + 2 * KM]]
    assert zones.cut(past) == [past]
    assert zones.cut([[16.0, LAT], [16.001, LAT]]) == []            # wholly inside
    assert zones.cut([[16.0, LAT], [16.0, LAT], [15.9, LAT]], "x")[0][-1] == [15.9, LAT]    # a phone that lay still


@pytest.mark.parametrize("name, anywhere, near", [
    ("Day 5", True, True), ("DAY 11 starts", True, True), ("Hotel Astoria", True, True), ("My room", True, True),
    ("Checked in", True, True), ("Camp Nou", False, True), ("Holiday Inn", False, True), ("Day 3 market", False, True),
    ("Old temple", False, False), ("Innsbruck", False, False), ("Birthday cake shop", False, False), ("", False, False)])
def test_which_names_say_that_somebody_slept_there(name, anywhere, near):
    assert (nights.is_bed(name), nights.is_bed(name, near=True)) == (anywhere, near)


def test_the_stalker_learns_nothing_from_the_zones():
    """The attack finds the bed within 250 m through a plain cut and gets no nearer than a
    blind guess through the zones. Four trips: the best of twenty guesses is lucky once."""
    path = Path(__file__).resolve().parent.parent / "scripts/stalker.py"
    spec = importlib.util.spec_from_file_location("stalker", path)
    stalker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stalker)
    tries = [stalker.attack(300, seed) for seed in (1, 2, 3, 4)]
    best = {way: [min(t[way][0].values()) for t in tries] for way in tries[0]}
    blind = statistics.mean(t["hidden zones"][1] for t in tries)
    assert max(best["nights shown"]) < 0.001 and max(best["1 km around the bed, true km"]) < 0.25
    assert statistics.mean(best["hidden zones"]) > 0.93 * blind and min(best["hidden zones"]) > 0.6


def test_every_place_in_a_zone_is_as_likely():
    rng = random.Random(5)
    far = [nights.gap_km(BED, nights._draw(BED, 2.0, 1.5, rng)) for _ in range(4000)]
    assert max(far) <= 1.5 and statistics.mean(d < 0.75 for d in far) == pytest.approx(0.25, abs=0.03)


def test_an_archive_from_before_learns_where_its_days_end(tmp_path):
    path = tmp_path / "archive.db"
    old = sqlite3.connect(path)
    for n, step in enumerate(db.MIGRATIONS[:11]):
        step(old) if callable(step) else old.executescript(step)
        old.execute(f"PRAGMA user_version = {n + 1}")
    lines = [[[1.0, 2.0], [3.0, 4.0]], [[5.0, 6.0], [7.0, 8.0]]]
    old.execute("INSERT INTO geo_routes (collection_id, day, geojson) VALUES (1, 1, ?)",
                (zlib.compress(json.dumps({"type": "MultiLineString", "coordinates": lines}).encode()),))
    old.commit()
    old.close()
    conn = db.connect(path)
    assert json.loads(conn.execute("SELECT ends FROM geo_routes").fetchone()[0]) == [[1.0, 2.0], [7.0, 8.0]]
    conn.close()


def test_an_export_right_after_an_upgrade_hides_the_nights_too(stay):
    root, cfg, conn = stay
    run(stay)
    before = drawn(stay)
    conn.execute("DELETE FROM hidden_zones")                        # what an older version left behind
    conn.commit()
    export.export(conn, cfg, root, today=datetime.date(2024, 6, 1))
    after = drawn(stay)
    assert conn.execute("SELECT count(*) FROM hidden_zones").fetchone() == (3,)
    for x, y, km in conn.execute("SELECT spot_lng, spot_lat, km FROM hidden_zones"):
        assert min(nights.gap_km(p, (x, y)) for p in after["routes"]) > nights.SAME_KM
    assert before != after


def test_a_zone_at_the_date_line_hides_both_sides(tmp_path):
    conn = db.connect(tmp_path / "x.db")
    home = (179.98, 10.0)
    conn.execute("INSERT INTO hidden_zones (kind, spot_lng, spot_lat, reach, lng, lat, km, used) VALUES ('private', ?, ?, 3, ?, ?, 5, 1)", home * 2)
    zones = nights.Zones(conn)
    assert zones.holds((179.99, 10.0)) and zones.holds((-179.99, 10.0)) and not zones.holds((-179.9, 10.0))
    assert nights.same((180.0, 10.0), (-180.0, 10.0)) and nights.gap_km((179.99, 0), (-179.99, 0)) == pytest.approx(0.02 * nights.KM_PER_DEGREE)
    over = zones.cut([[179.5, 10.0], [-179.5, 10.0]], "way")                 # one step across the line
    assert len(over) == 2 and all(nights.gap_km(p, home) >= 5 for part in over for p in part)
    assert over[0][0] == [179.5, 10.0] and over[1][-1] == [-179.5, 10.0] and all(179.5 <= abs(p[0]) <= 180 for part in over for p in part)
    east = zones.cut([[-179.999, 10.0], [-179.5, 10.0]], "east")             # a line that lies on the other side alone
    assert len(east) == 1 and nights.gap_km(east[0][0], home) >= 5
    centres = [nights._draw(home, 5, 4, random.Random(n)) for n in range(40)]
    assert all(-180 <= lon <= 180 and nights.gap_km((lon, lat), home) <= 4.001 for lon, lat in centres) and {lon > 0 for lon, _ in centres} == {True, False}
