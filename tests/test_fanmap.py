"""fanmap.py and what geo.py makes of it: a map that a fan made becomes a trip (D-146, DESIGN 21).

The trip is made up. Its pins lie around 48 N, 16 E, where no grid is shifted."""

import http.server
import json
import subprocess
import threading
import time
from html import escape

import pytest

from tests.helpers import A, B, C, seed_archive
from vodlore import cli, collections, fanmap, geo, nights, places, tiles, trips

MID = "1madeUpMapOfNobody_0123456789-ab"
LINK = f"https://www.google.com/maps/d/u/0/viewer?mid={MID}&ll=48.1%2C16.2&z=7"
OLD = {"place_delay_days": 0, "hide_nights": True}


def pin(name, lat, lng, video=None, clock=None):
    """A placemark as the makers of such maps write it: picture, link, time."""
    link = (f'<a href="http://www.youtube.com/watch?v={video}"><img src="http://img.youtube.com/vi/{video}/hq.jpg" /></a>'
            f'<br><br><a href="http://www.youtube.com/embed/{video}">http://www.youtube.com/embed/{video}</a>') if video else ""
    return (f"<Placemark><name>{escape(name)}</name><description><![CDATA[{link}<br><br>{clock or ''} ]]></description>"
            f"<Point><coordinates>\n {lng},{lat},0\n </coordinates></Point></Placemark>")


def kml(*folders, head=""):
    return (f'<?xml version="1.0" encoding="UTF-8"?>{head}<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
            + "".join(f"<Folder><name>Part</name>{''.join(f)}</Folder>" for f in folders) + "</Document></kml>")


@pytest.fixture
def seeded(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = dict(OLD)
    yield root, cfg, conn
    conn.close()


def put(root, text, name="map.kml", slug="trip1"):
    path = root / geo.DIR / slug / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def markers(conn, hide=True, limit=None, cid=1):
    """{name: its moments} as the site gets them."""
    return {m["name"]: m["m"] for m in geo.build(conn, limit, hide).get(cid, {"markers": []})["markers"]}


# --- the link ------------------------------------------------------------------------------

def test_only_the_link_of_a_google_map_is_taken():
    assert fanmap.map_id(LINK) == MID == fanmap.map_id(f"https://www.google.com/maps/d/edit?mid={MID}")
    assert fanmap.map_id("my.kml") is None and fanmap.map_id("dir/https.kml") is None
    for bad in (f"https://evil.example/maps/d/viewer?mid={MID}", f"https://google.com.evil.example/maps/d/viewer?mid={MID}",
                "https://www.google.com/maps/d/viewer?mid=../../x", "https://www.google.com/maps/place/x", "http://[::1",
                f"https://www.google.com@evil.example/maps/d/viewer?mid={MID}"):
        with pytest.raises(fanmap.MapError):
            fanmap.map_id(bad)
    assert fanmap.file_name(MID) == "map-1madeUpMapOfNobo.kml"


@pytest.fixture
def google(tmp_path, monkeypatch):
    """A server in the place of Google, asked by the real curl. `answer` is what it sends."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        answer = (200, b"")

        def do_GET(self):
            asked.append((self.path, dict(self.headers)))
            code, body = self.answer
            self.send_response(code)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass                                 # curl was stopped at the limit

        def log_message(self, *a):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    start = subprocess.Popen

    def redirected(args, **kw):
        assert args[-1].startswith("https://www.google.com/maps/d/kml?mid=")
        assert ("--proto", "=https") == tuple(args[args.index("--proto"):][:2]) and "--max-time" in args and args[1] == "-q"
        args = [a.replace("https://www.google.com", f"http://127.0.0.1:{server.server_port}").replace("=https", "=http") for a in args]
        return start(args, **kw)
    monkeypatch.setattr(subprocess, "Popen", redirected)
    yield Handler, asked
    server.shutdown()
    server.server_close()


def test_a_link_loads_the_map_and_sends_nothing_but_its_id(seeded, google):
    root, _, _ = seeded
    handler, asked = google
    handler.answer = (200, kml([pin("Old mill", 48.1, 16.1, A, "10:00")]).encode())
    assert geo.import_files(root, "trip1", [LINK]) == ["map-1madeUpMapOfNobo.kml"]
    assert (root / geo.DIR / "trip1" / "map-1madeUpMapOfNobo.kml").read_bytes() == handler.answer[1]      # as it came
    (path, headers), = asked
    assert path == f"/maps/d/kml?mid={MID}&forcekml=1" and set(headers) <= {"Host", "User-Agent", "Accept"}
    geo.import_files(root, "trip1", [LINK])                                       # again: the same file
    assert len(list((root / geo.DIR / "trip1").iterdir())) == 1


@pytest.mark.parametrize("answer, says", [
    ((403, b"no"), "Can everybody who has the link open it"),
    ((200, b"<!DOCTYPE html><title>Sign in</title>"), "a page and no map"),
    ((200, b"<kml>" + b" " * (fanmap.PIN_LIMIT + 1)), "larger than 8 MB"),
])
def test_an_answer_that_is_no_map_copies_nothing(seeded, google, answer, says):
    root, _, _ = seeded
    google[0].answer = answer
    with pytest.raises(SystemExit) as e:
        geo.import_files(root, "trip1", [LINK])
    assert says in str(e.value) and "nothing copied" in str(e.value)
    assert not (root / geo.DIR / "trip1").exists()


def test_without_curl_it_says_what_to_do(monkeypatch):
    with pytest.raises(fanmap.MapError, match="save the map as KML"):
        fanmap.load(MID, curl="/nowhere/curl")


# --- the pins ------------------------------------------------------------------------------

@pytest.mark.parametrize("text, stream, second", [
    ("<a href='http://www.youtube.com/watch?v=AAAAAAAAAAA'>x</a><br><br>http://www.youtube.com/embed/AAAAAAAAAAA<br><br>1:21:32 ", A, 4892),
    ("at 75:10 https://youtu.be/AAAAAAAAAAA?t=9", A, 4510),
    ("https://www.youtube.com/watch?a=1&amp;v=AAAAAAAAAAA&amp;t=1h2m3s", A, 3723),
    ("https://youtu.be/AAAAAAAAAAA?t=95", A, 95),
    ("open 9:00 to 17:00, seen at 0:12 https://www.youtube.com/live/AAAAAAAAAAA", A, 12),
    ("https://youtu.be/AAAAAAAAAAA https://youtu.be/BBBBBBBBBBB 3:00", None, 180),
    ("12:99 and 1:75:00", None, None),
    ("", None, None),
])
def test_what_a_description_says(text, stream, second):
    assert (fanmap.stream_of(text), fanmap.second_of(text)) == (stream, second)


def test_a_pin_becomes_a_moment_and_one_without_a_link_takes_its_folder(seeded):
    root, _, conn = seeded
    put(root, kml([pin("Old\u00a0mill \x85", 48.1, 16.1, A, "10:00"), pin("Ferry", 48.2, 16.2, None, "0:20:00"), pin("Viewpoint", 48.3, 16.3)],
                  [pin("Harbour", 48.4, 16.4, C, "5:00"), pin("Late", 48.4, 16.5, C, "1:00:01"), pin("Not here", 48.4, 16.6, "ZZZZZZZZZZZ", "5:00")]))
    geo.import_all(conn, root)
    assert markers(conn, hide=None) == {"Old mill": [[1, 600.0]], "Ferry": [[1, 1200.0]], "Harbour": [[3, 300.0]], "Viewpoint": []}
    assert conn.execute("SELECT count(*), sum(pin) FROM geo_anchors").fetchone() == (3, 3)


def test_what_is_wrong_with_a_map_is_said(seeded, capsys):
    root, _, conn = seeded
    put(root, kml([pin("Mill", 48.1, 16.1, A, "10:00"), pin("Again", 48.2, 16.2, A, "10:00"), pin("Late", 48.2, 16.2, A, "2:00:00"),
                   pin("Not here", 48.4, 16.6, "ZZZZZZZZZZZ", "5:00"), pin("Other", 48.4, 16.6, B, "5:00")]))
    geo.import_files(root, "trip1", [root / geo.DIR / "trip1" / "map.kml"])
    err = " ".join(capsys.readouterr().err.split())
    assert "1 pin(s) name a second that has a place already" in err and "2 stream(s) of the map are not in trip1.toml" in err
    geo.import_all(conn, root)
    err = " ".join(capsys.readouterr().err.split())
    assert "1 pin(s) name a second after the end of their stream" in err and "ZZZZZZZZZZZ" in err


def test_two_maps_make_one_trip_and_the_same_map_twice_changes_nothing(seeded):
    root, _, conn = seeded
    put(root, kml([pin("Mill", 48.1, 16.1, A, "10:00")]), "one.kml")
    put(root, kml([pin("Harbour", 48.4, 16.4, C, "10:00")]), "two.kml")
    geo.import_all(conn, root)
    first = markers(conn, hide=None)
    assert set(first) == {"Mill", "Harbour"}
    put(root, kml([pin("Mill", 48.1, 16.1, A, "10:00")]), "three.kml")
    geo.import_all(conn, root)
    assert markers(conn, hide=None) == first


def test_a_map_without_streams_reads_as_before(tmp_path):
    path = tmp_path / "m.kml"
    path.write_text(kml([pin("Cafe\u00a0X", 48.1, 16.1, None, "10:00")]), encoding="utf-8")
    got = geo.read_file(path)
    assert got.points == [("Cafe\u00a0X", 48.1, 16.1)] and not got.pins


def test_a_trip_with_a_map_has_a_limit_of_pins(tmp_path, monkeypatch):
    """Asked before any pin is held against another one, for the files of a trip together."""
    monkeypatch.setattr(fanmap, "MOST", 3)
    files = {"a.kml": kml([pin("Mill", 48.1, 16.1, A, "10:00"), pin("Bridge", 48.2, 16.2, A, "11:00")]), "b.kml": kml([pin("Harbour", 48.3, 16.3, C, "5:00")])}
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    assert len(geo.read_trip(tmp_path)["pins"]) == 3
    monkeypatch.setattr(fanmap, "together", lambda pins: pytest.fail("compared"))
    (tmp_path / "c.kml").write_text(kml([pin("Hill", 48.4, 16.4)]), encoding="utf-8")
    with pytest.raises(geo.GeoError, match="4 pins and places are too many for one trip with a fan's map: 3 at most"):
        geo.read_trip(tmp_path)
    for name in files:
        (tmp_path / name).write_text(kml([pin(f"{name} {i}", 48.1, 16.1 + i) for i in range(5)]), encoding="utf-8")
    monkeypatch.undo()
    monkeypatch.setattr(fanmap, "MOST", 3)
    assert len(geo.read_trip(tmp_path)["points"]) == 11, "places alone are not compared, so they have no limit"


def test_a_trip_that_is_too_much_is_said_before_the_slow_part(tmp_path, monkeypatch):
    """Each position is looked up in the outlines of all countries, so a file of 8 MB would take minutes."""
    monkeypatch.setattr(fanmap, "true_place", lambda *at: pytest.fail("looked up"))
    monkeypatch.setattr(fanmap, "MOST", 3)
    (tmp_path / "a.kml").write_text(kml([pin(f"Mill {n}", 48.1, 16.1 + n, A, f"{n}:00") for n in range(4)]), encoding="utf-8")
    with pytest.raises(geo.GeoError, match="4 pins and places are too many for one trip with a fan's map: 3 at most"):
        geo.read_trip(tmp_path)
    monkeypatch.setattr(fanmap, "POSITIONS", 5)
    line = "<Placemark><name>Road</name><LineString><coordinates>" + " ".join(f"16.{n},48.1" for n in range(1, 8)) + "</coordinates></LineString></Placemark>"
    (tmp_path / "a.kml").write_text(kml([pin("Mill", 48.1, 16.1, A, "1:00"), line]), encoding="utf-8")
    with pytest.raises(geo.GeoError, match="a.kml: lines with 7 positions are too many to move to where they are in China: 5 at most"):
        geo.read_trip(tmp_path)


def test_a_doctype_is_refused(tmp_path):
    path = tmp_path / "m.kml"
    for head in ('<!DOCTYPE kml [<!ENTITY a "aaaa">]>', '<!-- <a --><!DOCTYPE kml>', '<!-- x - >\n--><!DOCTYPE\n kml SYSTEM "file:///etc/passwd">'):
        path.write_text(kml([pin("x", 48.1, 16.1)], head=head), encoding="utf-8")
        with pytest.raises(geo.GeoError, match="no DOCTYPE"):
            geo.read_file(path)
    path.write_text(kml([pin("<!DOCTYPE x>", 48.1, 16.1)]), encoding="utf-8")      # as a name it is text
    assert geo.read_file(path).points[0][0] == "<!DOCTYPE x>"


def test_one_place_pinned_twice_by_hand_is_one_dot(seeded):
    root, _, conn = seeded
    put(root, kml([pin("Mill", 48.1, 16.1, A, "10:00"), pin("Bridge", 48.1, 16.1, A, "15:00")], [pin("mill", 48.1003, 16.1002, C, "20:00"), pin("Mill", 48.101, 16.1, C, "30:00")]))
    geo.import_all(conn, root)
    marks = {(m["name"], m["lat"], m["lng"]): len(m["m"]) for m in geo.build(conn, hide=None)[1]["markers"]}
    assert marks == {("Mill", 48.1, 16.1): 2, ("Bridge", 48.1, 16.1): 1, ("Mill", 48.101, 16.1): 1}, "111 m away is another place"


# --- the new trip --------------------------------------------------------------------------

def test_new_makes_the_trip_from_the_streams_of_the_map(seeded, tmp_path, capsys):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET stream_date='2024-03-01' WHERE youtube_id=?", (B,))
    conn.commit()
    path = tmp_path / "fan.kml"
    path.write_text(kml([pin("Mill", 48.1, 16.1, B, "10:00")], [pin("Bridge", 48.1, 16.2, A, "10:00")],
                        [pin("Harbour", 48.4, 16.4, C, "10:00"), pin("Gone", 48.4, 16.4, "ZZZZZZZZZZZ", "10:00")]), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        cli.main(["-C", str(root), "geo", "import", "river", str(path)])
    assert "--new" in str(e.value)
    cli.main(["-C", str(root), "geo", "import", "river", str(path), "--new", 'The "long"\nriver'])
    toml = root / collections.DIR / "river.toml"
    data = collections.parse_text(toml.read_text(encoding="utf-8"))
    assert data["title"] == 'The "long" river' and data["kind"] == "trip"
    assert data["videos"] == [{"youtube_id": C, "day": 1}, {"youtube_id": B, "day": 2, "part": 1}, {"youtube_id": A, "day": 2, "part": 2}]
    assert "ZZZZZZZZZZZ" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="leave out --new"):
        cli.main(["-C", str(root), "geo", "import", "river", str(path), "--new", "x"])


@pytest.mark.parametrize("titles, first", [(("Ride [Part 10]", "Ride [Part 9]"), B), (("Ride [Part 10]", "Ride"), A)])
def test_parts_of_a_day_go_by_their_titles_when_all_say_it(seeded, tmp_path, titles, first):
    root, _, conn = seeded
    conn.executemany("UPDATE videos SET stream_date='2024-03-01', title=? WHERE youtube_id=?", zip(titles, (A, B)))
    conn.commit()
    path = tmp_path / "fan.kml"
    path.write_text(kml([pin("Bridge", 48.1, 16.2, A, "10:00")], [pin("Mill", 48.1, 16.1, B, "10:00")]), encoding="utf-8")
    cli.main(["-C", str(root), "geo", "import", "river", str(path), "--new", "River"])
    videos = collections.parse_text((root / collections.DIR / "river.toml").read_text(encoding="utf-8"))["videos"]
    assert [(v["youtube_id"], v["part"]) for v in videos] == [(first, 1), ({A: B, B: A}[first], 2)]


def test_new_without_a_stream_of_this_archive_writes_nothing(seeded, tmp_path):
    root, _, conn = seeded
    path = tmp_path / "fan.kml"
    path.write_text(kml([pin("Gone", 48.4, 16.4, "ZZZZZZZZZZZ", "10:00")]), encoding="utf-8")
    with pytest.raises(SystemExit, match="no pin names a stream of this archive"):
        geo.import_files(root, "river", [path], new="River", conn=conn)
    assert not (root / collections.DIR / "river.toml").exists() and not (root / geo.DIR / "river").exists()


# --- the shifted grid ----------------------------------------------------------------------

def test_the_shift_of_chinese_maps_is_taken_back(seeded):
    # the pair that the published programs for this grid test themselves with
    d_lat, d_lng = fanmap._shift(39.915, 116.404)
    assert (39.915 + d_lat, 116.404 + d_lng) == pytest.approx((39.91640428150164, 116.41024449916938), abs=1e-9)
    assert fanmap.true_place(39.91640428150164, 116.41024449916938) == (39.915, 116.404)
    for outside in ((22.32, 114.17), (22.19, 113.55), (25.03, 121.5), (48.0, 16.0), (37.5, 127.0)):
        assert fanmap.true_place(*outside) == outside                # Hong Kong, Macau, Taipei, Austria, Seoul
    root, _, conn = seeded
    text = kml([pin("Gate", 39.91640428, 116.4102445, A, "10:00"), pin("Hill", 39.91640428, 116.4102445)])
    put(root, text)
    where = "SELECT lat, lng FROM geo_anchors"
    geo.import_all(conn, root)
    for table in ("geo_anchors", "geo_pois"):
        assert conn.execute(f"SELECT lat, lng FROM {table}").fetchone() == pytest.approx((39.915, 116.404), abs=2e-6)
    assert (root / geo.DIR / "trip1" / "map.kml").read_text(encoding="utf-8") == text
    (root / geo.DIR / "trip1" / geo.DAYS_FILE).write_text("china_shift = false\n")
    geo.import_all(conn, root)
    assert conn.execute(where).fetchone() == pytest.approx((39.916404, 116.410244), abs=2e-6)
    (root / geo.DIR / "trip1" / geo.DAYS_FILE).write_text("china_shift = 1\n")
    with pytest.raises(geo.GeoError, match="china_shift is true or false"):
        geo.read_trip(root / geo.DIR / "trip1")


# --- the nights ----------------------------------------------------------------------------

NEAR = 0.001        # about 100 m


def nights_map():
    """A sleeps at the "Blue Door" (its name says nothing) and C gets up there; an inn between."""
    return kml([pin("Mill", 48.10, 16.10, A, "10:00"), pin("Lake Inn", 48.20, 16.20, A, "29:00"), pin("Soup", 48.20 + NEAR, 16.20, A, "31:00"),
                pin("Bakery", 48.20 + NEAR, 16.20, A, "0:59:00"), pin("Castle", 48.40, 16.40, A, "30:30"), pin("Blue Door", 48.30, 16.30, A, "58:00")],
               [pin("Blue Door", 48.30 + NEAR, 16.30, C, "0:30"), pin("Tram", 48.30, 16.30 + NEAR, C, "20:00"), pin("Harbour", 48.50, 16.50, C, "30:10")])


def test_the_beds_of_a_map_go_and_what_was_pinned_around_them(seeded):
    root, _, conn = seeded
    put(root, nights_map())
    geo.import_all(conn, root)
    assert {r[0] for r in conn.execute("SELECT name FROM geo_beds WHERE bed=1")} == {"Lake Inn", "Blue Door", "Tram"}     # doubt hides
    assert set(markers(conn)) == {"Mill", "Castle", "Harbour"}
    assert "Blue Door" in markers(conn, hide=False)                 # [site] hide_nights = false, the operator's word
    spots = conn.execute("SELECT spot_lat, spot_lng, lat, lng, km FROM hidden_zones WHERE used=1").fetchall()
    assert len(spots) == 2
    for lat, lng, x, y, km in spots:                                # the circle's centre is not the bed
        assert 0 < nights.gap_km((lng, lat), (y, x)) <= km - nights.SAME_KM + 1e-6


def test_a_pin_near_a_bed_shows_when_it_belongs_to_another_hour(seeded):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET duration=36000")
    conn.commit()
    put(root, kml([pin("Lake Inn", 48.20, 16.20, A, "2:00:00"), pin("Soup", 48.20 + NEAR, 16.20, A, "2:29:00"),
                   pin("Market", 48.20 + NEAR, 16.20, A, "5:00:00"), pin("Night market", 48.60, 16.60, A, "4:00:00")]))
    geo.import_all(conn, root)
    assert set(markers(conn)) == {"Market", "Night market"}


def test_a_person_says_what_is_a_bed(seeded):
    root, _, conn = seeded
    put(root, nights_map())
    hand = root / geo.DIR / "trip1" / geo.HAND_PLACES
    hand.write_text(f'[[place]]\nof = "Blue Door"\nat = [{48.30 + NEAR}, 16.3]\nbed = false\n\n'
                    '[[place]]\nof = "Mill"\nat = [48.1, 16.1]\nbed = true\n')
    geo.import_all(conn, root)
    got = markers(conn)
    assert {"Blue Door", "Tram", "Castle"} <= set(got) and "Mill" not in got and "Lake Inn" not in got
    assert conn.execute("SELECT count(*) FROM geo_beds WHERE bed=0").fetchone() == (1,)
    hand.write_text('[[place]]\nof = "Mill"\nat = [48.1, 16.1]\nbed = "yes"\n')
    with pytest.raises(geo.GeoError, match="bed is true or false"):
        geo.read_trip(hand.parent)


def test_a_bed_that_was_pinned_again_goes_each_time(seeded):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET duration=36000")
    conn.commit()
    again = [pin("Blue Door", 48.30, 16.30, A, "9:58:00"), pin("blue door", 48.30 + NEAR, 16.30, A, "5:00:00"), pin("Blue Door", 48.80, 16.80, A, "5:10:00")]
    inn = [pin("Lake Inn", 48.20, 16.20, A, "3:00:00"), pin("Lake Inn", 48.20 + NEAR, 16.20, A, "4:00:00")]
    put(root, kml(again + inn, [pin("Blue Door", 48.30, 16.30, C, "0:10")]))
    geo.import_all(conn, root)
    beds = "SELECT name, lat FROM geo_beds WHERE bed=1 ORDER BY lat"
    assert conn.execute(beds).fetchall() == [("Lake Inn", 48.20), ("Lake Inn", 48.201), ("Blue Door", 48.30), ("blue door", 48.301)]
    (root / geo.DIR / "trip1" / geo.HAND_PLACES).write_text('[[place]]\nof = "Lake Inn"\nat = [48.2, 16.2]\nbed = false\n')
    geo.import_all(conn, root)
    assert {n for n, _ in conn.execute(beds)} == {"Blue Door", "blue door"}         # one word for the spot is enough


def test_the_start_of_each_stream_counts_and_not_only_of_the_day(seeded):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET duration=36000")
    conn.execute("INSERT INTO video_collections (video_id, collection_id, day, part) VALUES (2, 1, 1, 2)")
    conn.commit()
    put(root, kml([pin("Lake Inn", 48.20, 16.20, A, "5:00:00")], [pin("Stairs", 48.20 + NEAR, 16.20, B, "10:00"), pin("Soup", 48.20 + NEAR, 16.20, B, "2:00:00")]))
    geo.import_all(conn, root)
    assert set(markers(conn)) == {"Soup"}


def test_a_place_of_another_trip_can_be_a_bed_too(seeded):
    root, _, conn = seeded
    conn.execute("UPDATE videos SET duration=36000")
    conn.commit()
    put(root, "lat,lng,youtube_id,timestamp,label\n48.0,16.0," + A + ",5:00:00,Grandma\n48.1,16.1," + A + ",6:00:00,Hotel museum\n", "anchors.csv")
    (root / geo.DIR / "trip1" / geo.HAND_PLACES).write_text(
        '[[place]]\nof = "Grandma"\nat = [48.0, 16.0]\nbed = true\n\n[[place]]\nof = "Hotel museum"\nat = [48.1, 16.1]\nbed = false\n')
    geo.import_all(conn, root)
    assert set(markers(conn)) == {"Hotel museum"}
    assert conn.execute("SELECT count(*) FROM hidden_zones WHERE used=1").fetchone() == (1,)


def test_the_whole_trip_waits_for_its_newest_stream(seeded):
    root, _, conn = seeded                                           # C 2023-06-01, A 2024-03-01
    put(root, nights_map())
    geo.import_all(conn, root)
    assert not geo.build(conn, "2024-02-29") and geo.fresh(conn, "2024-02-29") >= {1, 3}
    assert "Harbour" in markers(conn, limit="2024-03-01")
    # a day with a drawn route goes by its route, the rest still waits
    put(root, json.dumps({"type": "Feature", "properties": {"name": "Day 2"}, "geometry": {
        "type": "LineString", "coordinates": [[16.5, 48.5], [16.9, 48.5]]}}), "route.geojson")
    geo.import_all(conn, root)
    assert 1 in geo.fresh(conn, "2024-02-29")


def test_a_trip_without_pins_keeps_its_print(seeded):
    """Another print would write every trip of every archive anew."""
    trip = {"routes": {}, "points": [("X", 48.0, 16.0)], "anchors": [], "track": [], "pins": set()}
    assert geo._fingerprint(trip, set(), {}) == "7b95101722e075afb0e4b6517d0a4827b2d10466"


def test_a_name_from_a_map_can_not_write_to_the_terminal(seeded, capsys):
    root, _, conn = seeded
    put(root, kml([pin("Inn &#27;]0;x&#7;", 48.1, 16.1, A, "40:00")]).replace("&amp;#", "\\"))
    put(root, kml([pin("Inn \u009b31m\u202e", 48.2, 16.2, A, "41:00")]), "b.kml")
    geo.import_files(root, "trip1", [root / geo.DIR / "trip1" / "map.kml"])
    geo.import_all(conn, root)
    out = capsys.readouterr()
    assert not [c for c in out.out + out.err if not c.isprintable() and c != "\n"]
    assert {r[0] for r in conn.execute("SELECT label FROM geo_anchors")} == {"Inn \\27;]0;x\\7;", "Inn 31m"}


# --- the way between the pins --------------------------------------------------------------

def way_map():
    """Mill, Castle and the Mill again on day 1, an inn on the way; one pin on day 2."""
    return kml([pin("Mill", 48.1, 16.1, A, "10:00"), pin("Lake Inn", 48.9, 16.9, A, "20:00"), pin("Castle", 48.4, 16.4, A, "30:00"), pin("Mill", 48.1, 16.1, A, "35:00")],
               [pin("Harbour", 48.5, 16.5, C, "15:00")])


def test_the_way_joins_what_shows_in_the_order_of_the_stream(seeded):
    root, _, conn = seeded
    put(root, way_map())
    geo.import_all(conn, root)
    built = geo.build(conn)
    t = trips.build(conn, built)["trips"]["1"]
    (line,), (alone,) = t["days"]["1"], t["days"]["2"]
    assert [p[:2] for p in line] == [[16.1, 48.1], [16.4, 48.4], [16.1, 48.1]] and [p[:2] for p in alone] == [[16.5, 48.5]] * 2
    assert t["guess"] == [1, 2] and t["fan"] == 1 and "km" not in t and "cut" not in t
    half = line[1][2]
    assert line[2][2] == pytest.approx(2 * half, abs=0.02)
    assert t["videos"]["1"]["a"] == [[0, 0.0], [600, 0.0], [1800, half], [2100, line[2][2]], [3600, line[2][2]]] and t["videos"]["1"]["by"] == "places"
    feats = built[1]["routes"]["features"]
    assert [f["properties"] for f in feats] == [{"day": 1, "guess": 1}, {"day": 2, "guess": 1}] and "16.9" not in json.dumps(feats)
    assert tiles.trip_inputs(built[1]) == ([], [(m["lng"], m["lat"]) for m in built[1]["markers"]])         # no tiles along a flight
    assert places.of_route(t) == {}                                  # and no country for one that a straight line crosses


def test_there_and_back_do_not_lie_on_each_other(seeded):
    """Two dashed lines over each other look like a road that somebody recorded."""
    root, _, conn = seeded
    put(root, kml([pin("Mill", 48.0, 16.0, A, "10:00"), pin("Far", 52.0, 16.0, A, "30:00"), pin("Mill", 48.0, 16.0, A, "50:00")]))
    geo.import_all(conn, root)
    t = trips.build(conn, geo.build(conn))["trips"]["1"]
    (line,) = t["days"]["1"]
    box = geo.build(conn)[1]["bbox"]
    assert box[0] < 15.6 and box[2] > 16.4, "the bow is inside"
    there, back = line[:17], line[16:]
    assert (there[0][:2], there[-1][:2], back[-1][:2]) == ([16.0, 48.0], [16.0, 52.0], [16.0, 48.0]) and len(line) == 33
    assert there[8][0] == pytest.approx(16 + 4 * 0.07 / 0.643, abs=0.01) and back[8][0] == pytest.approx(16 - 4 * 0.07 / 0.643, abs=0.01)
    assert [s for s, _ in t["videos"]["1"]["a"]] == [0, 600, 1800, 3000, 3600]
    assert [at for _, at in t["videos"]["1"]["a"]] == pytest.approx([0, 0, line[16][2], line[32][2], line[32][2]]), "a pin stands at its own corner"


def test_a_day_with_a_route_keeps_it_and_its_kilometres(seeded):
    root, _, conn = seeded
    put(root, way_map())
    put(root, json.dumps({"type": "Feature", "properties": {"name": "Day 1"}, "geometry": {
        "type": "LineString", "coordinates": [[15.0, 48.0], [16.1, 48.1], [17.0, 48.0]]}}), "route.geojson")
    geo.import_all(conn, root)
    built = geo.build(conn, hide=False)
    t = trips.build(conn, built)["trips"]["1"]
    assert t["guess"] == [2] and t["km"] == round(built[1]["spines"][1].cum[-1]) and len(t["days"]["1"][0]) == 3
    assert list(places.of_route(t)) == [1]


def test_who_made_the_map_is_said_when_they_want_it(seeded, capsys):
    root, _, conn = seeded
    put(root, way_map())
    toml = root / collections.DIR / "trip1.toml"
    toml.parent.mkdir(parents=True, exist_ok=True)
    text = f"title = \"T\"\nkind = \"trip\"\n[[videos]]\nyoutube_id = \"{A}\"\nday = 1\n"
    for line, fan in (("marked_by = \"Ann\"\n", "Ann"), ("", 1), ("marked_by = \"\"\n", 1)):
        toml.write_text(line + text)
        collections.import_all(conn, root)
        geo.import_all(conn, root)
        assert trips.build(conn, geo.build(conn))["trips"]["1"]["fan"] == fan
    toml.write_text("marked_by = 3\n" + text)
    collections.import_all(conn, root)
    assert "marked_by is the name" in " ".join(capsys.readouterr().err.split())


def test_a_trip_without_pins_has_no_dashes_and_no_credit(seeded):
    root, _, conn = seeded
    put(root, "lat,lng,youtube_id,timestamp,label\n48.0,16.0," + A + ",30:00,Mill\n48.1,16.1," + A + ",31:00,Castle\n", "anchors.csv")
    geo.import_all(conn, root)
    t = trips.build(conn, geo.build(conn))["trips"]["1"]
    assert not {"guess", "fan", "days"} & set(t)


@pytest.mark.parametrize("link, clock, fits", [
    ("&amp;t=999999s", "", True), ("&amp;t=1000000s", "", False), ("&amp;t=" + "9" * 30, "", False), ("&amp;t=" + "9" * 5000, "", False), ("&amp;t=" + "9" * 5000 + "h1m", "", False),
    ("", "277:46:39", True), ("", "277:46:40", False)])
def test_a_second_of_a_pin_has_a_limit(tmp_path, link, clock, fits):
    path = tmp_path / "m.kml"
    path.write_text(kml([pin("x", 48.1, 16.1, A + link, clock)]), encoding="utf-8")
    if fits:
        assert geo.read_file(path).pins[0][1] == 999999
        return
    with pytest.raises(geo.GeoError, match="later than any stream"):
        geo.read_file(path)


@pytest.mark.parametrize("piece", ["watch?", "<", "t=1", "http://", "?t=", "1:", "<a", "watch?;", "&t=1h"])
def test_a_long_description_takes_no_long_time(piece):
    text = piece * (300_000 // len(piece))
    began = time.process_time()
    fanmap.stream_of(text), fanmap.second_of(text)
    assert time.process_time() - began < 2, "300 KB in one description"
