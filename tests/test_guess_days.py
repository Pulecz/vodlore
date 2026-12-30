"""The ten pictures of each day of the game (T-148, D-197): drawn once, and the same after every export."""

import datetime
import json
from collections import Counter
from pathlib import Path

import pytest

from tests.helpers import give_pictures, seed_archive
from vodlore import db, export, guess, indexer, places

DAY = datetime.date(2026, 2, 1)
LANDS = ("NO", "CH", "DE", "JP", "KR", "FR", "PE", "KE")


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "archive.db")
    conn.executemany("INSERT INTO videos (id, youtube_id, title) VALUES (?, ?, 'x')", [(n, f"v{n:010}") for n in range(1, 2001)])
    conn.execute("UPDATE site_secret SET value='made up'")       # each archive draws its own days, a test the same ones each time
    conn.commit()
    yield conn
    conn.close()


def rows(per, lands=LANDS):
    """Rows of places.json: `per` streams in each country, with ids of their own."""
    return [[code, code, "x", 1, list(range(c * per + 1, (c + 1) * per + 1)), []] for c, code in enumerate(lands)]


def ids(countries):
    return {vid for c in countries for vid in c[4]}


def drawn(conn, countries, day=DAY, **more):
    have = ids(countries)
    return guess.build(conn, countries, **{"small": have, "large": set(), "today": day} | more)


def test_ten_for_each_of_thirty_days_and_none_twice_in_ninety(conn):
    countries = rows(150)
    of = {vid: c[0] for c in countries for vid in c[4]}
    last, seen = {}, 0
    for start in range(0, 121, 30):
        day = DAY + datetime.timedelta(start)
        got = drawn(conn, countries, day)
        assert got["from"] == day.isoformat() and len(got["days"]) == 30
        for n, ten in enumerate(got["days"]):
            assert len(ten) == len({v for v, _ in ten}) == 10 and all(of[v] == code for v, code in ten)
            assert set(Counter(code for _, code in ten).values()) <= {1, 2}, "every country once before one comes twice"
            for v, _ in ten:
                assert start + n - last.get(v, -90) >= 90, "a stream again within 90 days"
                last[v] = start + n
                seen += 1
    assert seen == 1500


def test_what_was_drawn_stays_whatever_comes(conn):
    countries = rows(60)
    first = drawn(conn, countries)
    assert drawn(conn, countries) == first
    more = [[*c[:4], c[4] + [1000 + n], []] for n, c in enumerate(countries)] + [["SE", "SE", "x", 1, [1500, 1501], []]]
    assert drawn(conn, more, large=set(range(1, 2000, 2))) == first, "new streams, a new country, large pictures"
    later = drawn(conn, more, DAY + datetime.timedelta(3))
    assert later["days"][:27] == first["days"][3:], "three days later the same days are the same"
    assert conn.execute("SELECT count(*), count(DISTINCT day) FROM guess_days").fetchone() == (330, 33)


@pytest.mark.parametrize("why", ["hidden", "no picture", "gone from YouTube", "in two countries", "another country"])
def test_only_a_picture_that_is_gone_is_replaced(conn, why):
    countries = rows(60)
    first = drawn(conn, countries)
    vid, code = first["days"][0][4]
    small = ids(countries)
    if why == "hidden" or why == "another country":
        next(c for c in countries if c[0] == code)[4].remove(vid)
    if why == "in two countries" or why == "another country":
        next(c for c in countries if c[0] != code)[4].append(vid)
    if why == "no picture":
        small = small - {vid}
    if why == "gone from YouTube":
        conn.execute("UPDATE videos SET yt_removed_at='2026-01-01' WHERE id=?", (vid,))
    again = drawn(conn, countries, small=small)
    assert again["days"][0][:4] + again["days"][0][5:] == first["days"][0][:4] + first["days"][0][5:]
    assert again["days"][0][4] != [vid, code] and again["days"][1:] == first["days"][1:]
    assert drawn(conn, countries, small=small) == again


def test_a_small_archive_takes_those_that_were_longest_away(conn):
    got = drawn(conn, rows(3, LANDS[:4]))["days"]
    assert all(len({v for v, _ in ten}) == 10 for ten in got)
    assert {v for v, _ in got[0]} | {v for v, _ in got[1]} == set(range(1, 13)), "the two that were left out come the next day"
    assert len({tuple(map(tuple, ten)) for ten in got}) > 25


def test_a_country_with_many_streams_comes_more_often_but_not_as_much_more(conn):
    countries = [["NO", "NO", "x", 1, list(range(1, 1001)), []]] + [[f"X{n}", "", "x", 1, list(range(1001 + n * 25, 1026 + n * 25)), []] for n in range(40)]
    of = {vid: c[0] for c in countries for vid in c[4]}
    n = Counter(of[v] for ten in drawn(conn, countries)["days"] for v, _ in ten)
    assert 20 <= n["NO"] <= 30 and len(n) >= 38, "every day at most once while others wait"


@pytest.mark.parametrize("countries", [[], rows(50, LANDS[:3]), rows(2, LANDS[:4]), [*rows(50, LANDS[:3]), ["KE", "KE", "x", 1, [], [900]]]])
def test_no_game(conn, countries):
    assert drawn(conn, countries) is None and conn.execute("SELECT count(*) FROM guess_days").fetchone() == (0,)


def test_a_dry_run_says_the_same_and_writes_nothing(conn):
    countries = rows(60)
    said = drawn(conn, countries, dry=True)
    assert conn.execute("SELECT count(*) FROM guess_days").fetchone() == (0,)
    assert drawn(conn, countries) == said


def test_two_archives_have_other_days(conn, tmp_path):
    other = db.connect(tmp_path / "other.db")
    other.executemany("INSERT INTO videos (id, youtube_id, title) VALUES (?, ?, 'x')", [(n, f"v{n:010}") for n in range(1, 2001)])
    assert drawn(conn, rows(60)) != drawn(other, rows(60))
    other.close()


def test_the_days_to_come_are_asked_with_pictures_of_the_place(conn):
    """Today's ten were seen with one picture each, so they stay; from tomorrow on only streams with two or three are asked."""
    countries = rows(60)
    first = drawn(conn, countries)
    seen = {v: [100, 2000, 9000] if v % 4 else [100, 2000] for v in range(2, 481, 2)}
    got = drawn(conn, countries, seen=seen)
    assert [q[:2] for q in got["days"][0]] == first["days"][0], "the same streams today"
    assert all(q[2:] == ([seen[q[0]]] if q[0] in seen else []) for q in got["days"][0])
    assert all(len(q) == 3 and q[2] == seen[q[0]] for ten in got["days"][1:] for q in ten)
    had = {q[0] for ten in first["days"][1:] for q in ten if q[0] in seen}
    assert had <= {q[0] for ten in got["days"][1:] for q in ten}, "who has them already keeps the day"
    assert drawn(conn, countries, seen=seen) == got


def test_three_pictures_come_before_two(conn):
    """800 streams of each kind for 300 questions: three times the lots for the better ones, so about 220 of 300."""
    seen = {v: [100, 2000, 9000] if v % 2 else [100, 2000] for v in range(1, 1601)}
    n = Counter(len(q[2]) for ten in drawn(conn, rows(200), seen=seen)["days"] for q in ten)
    assert n[2] + n[3] == 300 and n[3] > 180, n


def test_without_enough_pictures_of_places_the_game_is_as_before(conn):
    countries = rows(60)
    few = {v: [5, 900] for v in range(1, 121)}                         # of two countries
    got = drawn(conn, countries, seen=few)
    assert {code for ten in got["days"] for _, code, *_ in ten} == set(LANDS)
    assert all(q[2:] == ([few[q[0]]] if q[0] in few else []) for ten in got["days"] for q in ten)


def test_which_pictures_a_stream_is_asked_with(tmp_path):
    """One of each third of the stream, that with the most detail; none that somebody took out; a single one is no question."""
    own = {}
    for vid, sizes in ((1, [5, 9, 3, 4, 8, 2]), (2, [5, 4]), (3, [7])):
        for n, size in enumerate(sizes):
            path = tmp_path / f"v{vid:010}_{n * 100}_{n * 100 + 7}.jpg"
            path.write_bytes(b"x" * size)
            own[vid, n * 100] = path
    assert guess.shots(own) == {1: [100, 300, 400], 2: [0, 100]}
    assert guess.shots(own, {("v0000000001", 100): "game", ("v0000000002", 0): "site"}) == {1: [0, 300, 400]}


@pytest.mark.parametrize("text, why", [('[[picture]]\nvideo = "short"\nt = "1:00"\noff = "game"', "video is the id"), ('[[picture]]\nvideo = "aaaaaaaaaaa"\nt = "x"\noff = "game"', "t is a time"),
                                       ('[[picture]]\nvideo = "aaaaaaaaaaa"\nt = "1:00"\noff = "all"', "off is"), ("[[pictures]]", "unknown section")])
def test_a_mistake_in_the_file_stops_the_export(tmp_path, text, why):
    (tmp_path / guess.FILE).parent.mkdir(parents=True)
    (tmp_path / guess.FILE).write_text(text)
    with pytest.raises(SystemExit, match=why):
        guess.taken_out(tmp_path)


def test_the_export_writes_it_and_a_stream_that_is_hidden_leaves_it(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yids = []
    for code in LANDS[:5]:
        for n in range(4):
            yids.append((f"{code.lower()}{n:09}", code))
            conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,3600,'2025-03-04','none')", (yids[-1][0], "A walk"))
    conn.commit()
    for yid, code in yids:
        places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, _ in yids])
    indexer.index(conn, cfg, root)
    path = root / "site/data/guess.json"

    def run():
        export.export(conn, cfg, root, today=DAY)
        return json.loads(path.read_text()) if path.exists() else None
    first = run()
    assert first["from"] == "2026-02-01" and len(first["days"]) == 30 and json.loads((root / "site/data/meta.json").read_text())["guess"] == 30
    assert run() == first
    vid = first["days"][0][0][0]
    conn.execute("UPDATE videos SET hidden=1 WHERE id=?", (vid,))
    conn.commit()
    second = run()
    assert vid not in {v for ten in second["days"] for v, _ in ten} and second["days"][0][1:] == first["days"][0][1:]
    cfg.features = {**cfg.features, "guess": False}
    assert run() is None and "guess" not in json.loads((root / "site/data/meta.json").read_text())


def test_a_picture_that_is_taken_out_is_gone_after_the_next_export(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yids = [(f"{code.lower()}{n:09}", code) for code in LANDS[:5] for n in range(4)]
    for yid, code in yids:
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,36000,'2025-03-04','none')", (yid, "A walk"))
        (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(vid, n, 6000 * n + 600, f"{x} Park") for n, x in enumerate(("Norwood", "Eastgate", "Hill", "Lower"))])
    conn.commit()
    for yid, code in yids:
        places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, _ in yids])
    at = root / "data/pictures/at"
    at.mkdir()
    for yid, _ in yids:
        for n in range(4):
            (at / f"{yid}_{6000 * n + 600}_{6000 * n + 900}.jpg").write_bytes(b"\xff\xd8\xff" + b"x" * (100 + n))
    indexer.index(conn, cfg, root)

    def run():
        export.export(conn, cfg, root, today=DAY)
        return json.loads((root / "site/data/guess.json").read_text())["days"], {p.name for p in (root / "site/data/pictures/at").iterdir()}
    days, files = run()
    assert all(at == [600, 6600, 18600] for ten in days for _, _, at in ten), "the last one is the larger of its third"
    vid, _, seen = days[1][0]
    yid = conn.execute("SELECT youtube_id FROM videos WHERE id=?", (vid,)).fetchone()[0]
    assert f"{vid}_{seen[-1]}.jpg" in files
    guess_file = Path(root / guess.FILE)
    guess_file.parent.mkdir(parents=True, exist_ok=True)
    guess_file.write_text(f'[[picture]]\nvideo = "{yid}"\nt = "5:10:00"\noff = "game"\n')
    assert export.diary_pending(conn, root / "site", 0, cfg), "update runs an export"
    days, files = run()
    assert all(18600 not in at for ten in days for v, _, at in ten if v == vid) and f"{vid}_18600.jpg" in files, "the page of its country still has it"
    assert [q[0] for ten in days for q in ten].count(vid), "three others are left"
    guess_file.write_text(f'[[picture]]\nvideo = "{yid}"\nt = "5:10:00"\noff = "site"\n')
    _, files = run()
    assert f"{vid}_18600.jpg" not in files and f"{vid}_12600.jpg" in files


# --- "Where exactly was this?" (T-195, D-236) -------------------------------------------------------

def placed(countries, but=()):
    """What guess.spots() gives: each stream in a town of its own country."""
    return {vid: (c[0], [100, 200, 300], [float(n), 40.0], f"Town {n}") for n, c in enumerate(countries) for vid in c[4] if vid not in but}


def vids(ten):
    return {q[0] for q in ten}


def test_the_second_game_has_ten_of_its_own_and_none_within_a_week_of_the_first(conn):
    countries = rows(150)
    got = drawn(conn, countries, exact=placed(countries))
    assert len(got["exact"]) == 30 and all(len(vids(ten)) == 10 for ten in got["exact"])
    assert got["exact"][0][0][2:] == [[100, 200, 300], [LANDS.index(got["exact"][0][0][1]), 40.0], f"Town {LANDS.index(got['exact'][0][0][1])}"]
    for n, ten in enumerate(got["exact"]):
        near = set().union(*(vids(got["days"][k]) for k in range(max(0, n - 7), min(30, n + 8))))
        assert not vids(ten) & near, "the answer of one tells the other"
    assert drawn(conn, countries, exact=placed(countries)) == got, "the same after another export"
    assert conn.execute("SELECT count(*), max(n) FROM guess_days").fetchone() == (600, 19)
    later = drawn(conn, countries, DAY + datetime.timedelta(3), exact=placed(countries))
    assert later["exact"][:27] == got["exact"][3:] and later["days"][:27] == got["days"][3:]
    for n in range(27, 30):
        assert not vids(later["days"][n]) & set().union(*map(vids, later["exact"][n - 7:])), "the first game looks at the second, too"


def test_the_first_game_is_the_same_with_the_second(conn, tmp_path):
    countries = rows(60)
    first = drawn(conn, countries, dry=True)
    assert drawn(conn, countries, dry=True, exact=placed(countries))["days"] == first["days"]


def test_only_a_place_that_is_gone_is_replaced_and_a_better_one_is_shown(conn):
    countries = rows(150)
    first = drawn(conn, countries, exact=placed(countries))
    vid = first["exact"][0][4][0]
    again = drawn(conn, countries, exact=placed(countries, but={vid}))
    assert again["exact"][0][:4] + again["exact"][0][5:] == first["exact"][0][:4] + first["exact"][0][5:] and again["exact"][0][4][0] != vid
    assert again["days"] == first["days"] and again["exact"][1:] == first["exact"][1:]
    moved = placed(countries, but={vid}) | {again["exact"][0][4][0]: (again["exact"][0][4][1], [7], [1.5, 2.5], "Elsewhere")}
    assert drawn(conn, countries, exact=moved)["exact"][0][4][2:] == [[7], [1.5, 2.5], "Elsewhere"], "a correction of the town counts today"


@pytest.mark.parametrize("some", [{}, dict(list(placed(rows(4)).items())[:9]), placed(rows(3, LANDS[:3]))])
def test_too_few_places_are_no_second_game(conn, some):
    got = drawn(conn, rows(4), exact=some)
    assert "exact" not in got and len(got["days"]) == 30
    assert conn.execute("SELECT max(n) FROM guess_days").fetchone() == (9,), "nothing of it is written down"


def test_a_small_archive_has_none_twice_on_one_day(conn):
    countries = rows(4)
    got = drawn(conn, countries, exact=placed(countries))
    assert all(not vids(a) & vids(b) for a, b in zip(got["days"], got["exact"], strict=True))


def test_a_stream_without_pictures_of_the_place_or_that_waits_is_not_asked(conn):
    countries = rows(60)
    some = {vid: x if vid % 2 else (x[0], [], *x[2:]) for vid, x in placed(countries).items()}
    got = drawn(conn, countries, exact=some, skip=set(range(1, 100)))
    assert all(v % 2 and v >= 100 for ten in got["exact"] for v in vids(ten))


def test_where_a_stream_was(conn, tmp_path):
    """On a route the place of the moment beside the picture, elsewhere the one town that a person said."""
    def town(vid, name, lat, lon, source=""):
        conn.execute("INSERT INTO towns (video_id, country, name, lat, lon, source) VALUES (?, 'NO', ?, ?, ?, ?)", (vid, name, lat, lon, source))
    own = {}
    for vid in range(1, 10):
        for t in (100, 5000, 9000):
            own[vid, t] = tmp_path / f"v{vid:010}_{t}_{t + 60}.jpg"
            own[vid, t].write_bytes(b"x" * (10 + t // 1000))
    town(1, "Bergen", 60.39, 5.32)
    town(2, "Bergen", 60.39, 5.32, "vodfrogs")
    town(3, "Bergen", 60.39, 5.32)
    town(3, "Voss", 60.63, 6.42)
    town(4, "Bergen", 60.39, 5.32)
    town(5, "Bergen", 60.39, 5.32)
    town(6, "Bergen", 60.39, 5.32)
    towns = [["NO", "Bergen", 60.39, 5.32, [1, 2, 3, 4, 5, 6]], ["NO", "Voss", 60.63, 6.42, [3]]]
    visited = {"countries": [["NO", "Norway", "x", 1, [1, 2, 3, 4, 5, 6, 7, 8], []], ["SE", "Sweden", "x", 1, [6], []]], "towns": towns}
    marks = [{"name": "Fish market", "lat": 60.40, "lng": 5.33, "m": [[4, 5100], [4, 8900], [8, 30000]]}, {"name": "Waterfall", "lat": 61.5, "lng": 7.5, "m": [[5, 4900], [7, 90]]},
             {"name": "Bridge", "lat": 61.0, "lng": 7.0, "m": [[7, 5000], [7, 9100]]}, {"name": "Day 3", "lat": 1, "lng": 1, "m": [[8, 0]]}]
    assert guess.spots(conn, visited, {1: {"markers": marks}}, own) == {
        1: ("NO", [100, 5000, 9000], [5.32, 60.39], "Bergen"), 4: ("NO", [5000, 9000], [5.33, 60.40], "Bergen"), 5: ("NO", [5000], [7.5, 61.5], "Waterfall"), 7: ("NO", [5000, 9000], [7.0, 61.0], "Bridge")}
    hidden = visited | {"towns": []}
    assert 1 not in guess.spots(conn, hidden, {}, own), "a town in a private place is in no list that the site has"
    assert guess.spots(conn, visited, {}, own, {("v0000000001", 9000): "game"})[1][1] == [100, 5000]


def test_the_export_writes_the_second_game(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yids = [(f"{code.lower()}{n:09}", code) for code in LANDS[:5] for n in range(5)]
    for yid, code in yids:
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,36000,'2025-03-04','none')", (yid, "A walk"))
        (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(vid, n, 6000 * n + 600, f"{x} Park") for n, x in enumerate(("Norwood", "Eastgate"))])
        conn.execute("INSERT INTO towns (video_id, country, name, lat, lon) VALUES (?, ?, 'Midtown', 47.123456, 8.5)", (vid, code))
    conn.commit()
    for yid, code in yids:
        places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, _ in yids])
    (root / "data/pictures/at").mkdir()
    for yid, _ in yids:
        for n in range(2):
            (root / f"data/pictures/at/{yid}_{6000 * n + 600}_{6000 * n + 900}.jpg").write_bytes(b"\xff\xd8\xff" + b"x" * (100 + n))
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root, today=DAY)
    got = json.loads((root / "site/data/guess.json").read_text())
    assert all(q[2:] == [[600, 6600], [8.5, 47.1235], "Midtown"] for ten in got["exact"] for q in ten)
    assert all(not vids(a) & vids(b) for a, b in zip(got["days"], got["exact"], strict=True))
