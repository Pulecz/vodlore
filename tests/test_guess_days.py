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
