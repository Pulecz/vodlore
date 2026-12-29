"""year.py - every number of a year's page equals a query of its own (T-094, D-144)."""

import json

import pytest

from tests.helpers import A, seed_archive, tick_all
from tests.test_geo import write
from vodlore import export, indexer, recap, year

DAY = "COALESCE(date_override, stream_date)"


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = {"place_delay_days": 0}
    yield root, cfg, conn
    conn.close()


def add(conn, vid, date, title="t", hours=1.0, hidden=0):
    conn.execute("INSERT INTO videos (id, youtube_id, title, stream_date, duration, hidden) VALUES (?,?,?,?,?,?)",
                 (vid, f"y{vid:010d}", title, date, hours * 3600, hidden))


def test_every_number_equals_a_query(arch):
    root, cfg, conn = arch
    for n, (date, title, hours) in enumerate((("2024-03-01", "Lake (1/2)", 3), ("2024-03-01", "Lake (2/2)", 4), ("2024-03-02", "Hill", 5),
                                              ("2024-12-31", "Snow", 2), ("2025-01-01", "New year", 2), (None, "When?", 9)), 10):
        add(conn, n, date, title, hours)
    add(conn, 30, "2024-07-07", "hidden", 50, hidden=1)
    conn.commit()
    indexer.index(conn, cfg, root)                        # a stream without a date is a new one, and only the index calls it so
    export.export(conn, cfg, root)
    out = json.loads((root / "site" / year.NAME).read_text(encoding="utf-8"))
    assert sorted(out) == ["2023", "2024", "2025"], "a video without a date is in no year"
    stats = json.loads((root / "site/data/stats.json").read_text(encoding="utf-8"))
    for y, o in out.items():
        here = f"FROM videos WHERE off_site=0 AND {DAY} LIKE '{y}%'"

        def one(sql):
            return conn.execute(sql).fetchone()[0]
        assert o["videos"] == one(f"SELECT count(*) {here}") and o["days"] == one(f"SELECT count(DISTINCT {DAY}) {here}")
        assert o["hours"] == round(one(f"SELECT total(duration)/3600 {here}"), 1)
        assert (o["first"], o["last"]) == (one(f"SELECT min({DAY}) {here}"), one(f"SELECT max({DAY}) {here}"))
        for m, (hours, days) in enumerate(o["months"], 1):
            month = f"{here} AND substr({DAY}, 6, 2)='{m:02d}'"
            assert hours == round(one(f"SELECT total(duration)/3600 {month}"), 1) and days == one(f"SELECT count(DISTINCT {DAY}) {month}")
        said = f"FROM postings WHERE video_id IN (SELECT id {here})"
        assert o.get("words", 0) == one(f"SELECT total(n) {said}") and o.get("different", 0) == one(f"SELECT count(DISTINCT word_id) {said}")
        assert o.get("silent", 0) == one(f"SELECT count(*) {here} AND id NOT IN (SELECT video_id FROM tokens)")
        same = next(s for s in stats["years"] if s[0] == y)
        assert [o["hours"], o["videos"], o.get("words", 0)] == same[1:4], "the stats page says the same"
    assert out["2024"]["longest"][0] == [10, 7 * 3600, 2] and out["2024"]["streams"] == 5, "two parts are one stream"
    assert out["2024"]["runs"] == [2, [["2024-03-01", "2024-03-02"]]], "New Year's Eve and New Year are of two years"


def test_runs_of_equal_length_are_all_named():
    assert year._runs(["2024-02-28", "2024-02-29", "2024-03-01", "2024-05-01", "2024-06-01", "2024-06-02", "2024-06-03", "2024-06-05"]) == [
        3, [["2024-02-28", "2024-03-01"], ["2024-06-01", "2024-06-03"]]]
    assert year._runs(["2024-01-05"]) == [1, [["2024-01-05", "2024-01-05"]]]


def test_countries_stand_in_the_order_of_this_year(arch):
    conn = arch[2]
    add(conn, 4, "2024-01-02")
    conn.executemany("INSERT INTO visits VALUES (?,?,?)", [(3, "KR", "stream"), (1, "JP", "stream"), (1, "KR", "stream"), (2, "JP", "stream"),
                                                          (4, "TW", "stream"), (2, "DE", "transit")])
    tick_all(conn, arch[0])
    conn.executemany("UPDATE videos SET duration=? WHERE id=?", [(3600, 1), (9000, 2), (7200, 3), (None, 4)])
    HOURS = {1: 1, 3: 2, 4: 0, (1, 2): 4}
    out = year.build(conn)
    assert out["2023"]["countries"] == [["KR", "South Korea", 1, "2023-06-01", [6], 3, 1, HOURS[3], "2023-06-01"]]
    assert out["2024"]["countries"] == [["TW", "Taiwan", 2, "2024-01-02", [1], 4, 1, HOURS[4], "2024-01-02"], ["JP", "Japan", 3, "2024-03-01", [3], 2, 2, HOURS[1, 2], "2024-03-05"],
                                        ["KR", "South Korea", 0, "2024-03-01", [3], 1, 1, HOURS[1], "2024-03-01"]], "0: an earlier year had been there; the picture is of a stream in one country"
    wait = year.build(conn, waiting={1, 2})["2024"]
    assert [c[0] for c in wait["countries"]] == ["TW"] and len(wait["later"]) == 2
    assert wait["hours"] == out["2024"]["hours"], "hours tell no place"


def test_what_a_year_shows_large(arch):
    """The longest of each month and of the trip, a chosen moment, the longest stream, a new country: no other."""
    root, _, conn = arch
    conn.execute("DELETE FROM video_collections")
    for vid, date, title, hours in ((10, "2022-05-01", "Lake (1/2)", 3), (11, "2022-05-01", "Lake (2/2)", 4), (12, "2022-05-02", "Hill", 5), (13, "2022-05-03", "Moor", 1),
                                    (14, "2022-05-04", "Bog", 1), (15, "2022-05-05", "Fen", 1), (16, None, "When?", 9), (17, "2022-06-01", "New", 1), (18, "2022-06-02", "Old", 2)):
        add(conn, vid, date, title, hours)
    conn.execute("INSERT INTO visits VALUES (13, 'PT', 'stream')")
    conn.execute("INSERT INTO visits VALUES (15, 'PT', 'stream')")
    conn.execute("INSERT INTO moments (video_id, t, title, tags, start) VALUES (14, 60, 'Frogs', '[]', 0)")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) VALUES (17, 1)")
    every = set(range(1, 19))
    assert 13 not in year.pictured(conn, every), "nobody checked whether the country is new"
    tick_all(conn, root)
    assert year.pictured(conn, every) == [1, 3, 18, 17, 14, 13, 12, 10], "the newest first; none without a date"
    assert 14 not in year.pictured(conn, every, waiting={14}) and 13 not in year.pictured(conn, every, waiting={13})
    assert 15 in year.pictured(conn, every, waiting={13}), "the country is new with its next stream"
    assert year.pictured(conn, every - {12}) == [1, 3, 18, 17, 14, 13, 11, 10], "the next longest, when one has no picture"


def told(arch, text, **kw):
    root, _, conn = arch
    write(root / recap.FILE, text)
    assert recap.apply(conn, root)
    return year.build(conn, **kw)


def test_words_only_when_somebody_confirmed_them(arch):
    assert "said" not in year.build(arch[2])["2024"]
    out = told(arch, '[[words]]\nyear = 2024\nwords = ["Hello", "bear", "never"]\n[[words]]\ntrip = "trip1"\nwords = ["world"]\n')
    assert out["2024"]["said"] == [["Hello", 2, 0], ["bear", 1, 0.3]] and "said" not in out["2023"]
    assert told(arch, '[[words]]\nyear = 2024\nwords = ["Hello"]\n', waiting={1})["2024"].get("said") is None, "said only in a stream that waits"
    out = told(arch, "[[words]]\nyear = 2024\nwords = [\"bear\"]\n", waiting={1})
    assert out["2024"]["said"] == [["bear", 1, 1.0]], "1 of the 2 words that show, 1 of 2 elsewhere"
    assert "said" not in told(arch, "")["2024"]


@pytest.mark.parametrize("block", ['year = "2024"', "year = true", "year = 24", 'year = 2024\ntrip = "trip1"'])
def test_a_year_is_a_number_and_not_beside_a_trip(arch, capsys, block):
    root, _, conn = arch
    write(root / recap.FILE, f'[[words]]\n{block}\nwords = ["bear"]\n')
    assert recap.apply(conn, root) is False
    assert "words belong to a trip or to a year" in capsys.readouterr().err


def test_a_challenge_is_in_the_year_of_its_moment(arch):
    """Trip One has streams of 2023 and 2024; without a moment its last stream says the year."""
    def challenge(title, more=""):
        return f'[[challenge]]\ntrip = "trip1"\ntitle = "{title}"\n{more}\n'
    text = challenge("Tent", f'video = "{A}"\nt = "0:01:05"') + challenge("Old", 'video = "CCCCCCCCCCC"\nt = "0:00:05"') + challenge("Ride")
    out = told(arch, text)
    assert out["2024"]["challenges"] == [{"title": "Tent", "status": "open", "v": 1, "t": 65, "c": 1}, {"title": "Ride", "status": "open", "c": 1}]
    assert [c["title"] for c in out["2023"]["challenges"]] == ["Old"]
    assert [c["title"] for c in told(arch, text, waiting={1})["2024"]["challenges"]] == ["Ride"]


def test_update_notices_a_new_word_of_a_year(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    told(arch, '[[words]]\nyear = 2024\nwords = ["bear"]\n')
    assert export.diary_pending(conn, root / "site", None, cfg)
