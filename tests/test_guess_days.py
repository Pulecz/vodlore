"""The ten pictures of each day of the game (T-148, D-197): drawn once, and the same after every export."""

import datetime
import json
from collections import Counter

import pytest

from tests.helpers import give_pictures, seed_archive
from vodlore import db, export, guess, indexer, places

DAY = datetime.date(2026, 2, 1)
LANDS = ("NO", "CH", "DE", "JP", "KR", "FR", "PE", "KE")


@pytest.fixture
def conn(tmp_path):
    conn = db.connect(tmp_path / "archive.db")
    conn.executemany("INSERT INTO videos (id, youtube_id, title) VALUES (?, ?, 'x')", [(n, f"v{n:010}") for n in range(1, 2001)])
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
