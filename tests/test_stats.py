"""stats.py - every number of the stats page equals a query on the database (T-040)."""

import json
from pathlib import Path

import pytest

from tests.helpers import A, B, C, seed_archive
from vodlore import db, export, indexer, stats

FIXTURES = Path(__file__).parent / "fixtures"
YEAR = "COALESCE(substr(COALESCE(date_override, stream_date), 1, 4), 'undated')"


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path)
    yield root, cfg, conn
    conn.close()


def on_site(root):
    return json.loads((root / "site/data/stats.json").read_text(encoding="utf-8"))


def one(conn, sql, *args):
    return conn.execute(sql, args).fetchone()[0]


def check(root, conn):
    """Every number against its own plain query."""
    s = on_site(root)
    here = "FROM videos WHERE off_site=0"
    said = "FROM postings p JOIN videos v ON v.id=p.video_id WHERE off_site=0"
    assert s["videos"] == one(conn, f"SELECT count(*) {here}")
    assert s["hours"] == round(one(conn, f"SELECT total(duration)/3600 {here}"), 1)
    assert s["first"] == one(conn, f"SELECT min(COALESCE(date_override, stream_date)) {here}")
    assert s["last"] == one(conn, f"SELECT max(COALESCE(date_override, stream_date)) {here}")
    assert s["words"] == one(conn, f"SELECT total(p.n) {said}")
    assert s["different"] == one(conn, f"SELECT count(DISTINCT word_id) {said}")
    assert s["silent"] == one(conn, f"SELECT count(*) {here} AND id NOT IN (SELECT video_id FROM tokens)")
    assert [y[0] for y in s["years"]] == [y for (y,) in conn.execute(
        f"SELECT DISTINCT {YEAR} {here} ORDER BY 1")]
    for y, hours, n, words, heard in s["years"]:
        assert hours == round(one(conn, f"SELECT total(duration)/3600 {here} AND {YEAR}=?", y), 1)
        assert n == one(conn, f"SELECT count(*) {here} AND {YEAR}=?", y)
        assert words == one(conn, f"SELECT total(p.n) {said} AND {YEAR}=?", y)
        assert heard == round(one(conn, f"SELECT total(duration)/3600 {here} AND {YEAR}=? AND id IN "
                                  "(SELECT video_id FROM tokens)", y), 1)
    for y, row in s["months"].items():
        for m, hours in enumerate(row, 1):
            assert hours == round(one(conn, f"SELECT total(duration)/3600 {here} AND "
                                      "substr(COALESCE(date_override, stream_date), 1, 7)=?",
                                      f"{y}-{m:02d}"), 1)
    return s


def test_every_number_equals_a_query(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET duration=5400 WHERE youtube_id=?", (A,))
    conn.execute("UPDATE videos SET duration=30000 WHERE youtube_id=?", (B,))
    conn.commit()
    export.export(conn, cfg, root)
    s = check(root, conn)
    assert s["longest"][0] == [2, 30000, 1] and s["weeks"][:2] == [["2024-9", 8.3], ["2024-8", 1.5]]
    assert export.export(conn, cfg, root, dry=True) == [], "nothing changed, nothing written"


def test_a_hidden_stream_is_in_no_number(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET hidden=1, export_dirty=1 WHERE youtube_id=?", (C,))
    db.apply_visibility(conn, cfg)
    export.export(conn, cfg, root)
    assert check(root, conn)["videos"] == 2 and "2023" not in on_site(root)["months"]


def test_a_video_without_a_date_has_no_month(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET stream_date=NULL, export_dirty=1 WHERE youtube_id=?", (C,))
    conn.commit()
    indexer.index(conn, cfg, root)               # without a day it counts as new, so its minutes wait
    export.export(conn, cfg, root)
    s = check(root, conn)
    assert s["years"][-1][0] == "undated" and "undated" not in s["months"]


def test_the_parts_of_a_stream_are_one_stream(arch):
    root, cfg, conn = arch
    for yid, title in ((A, "Long day [ Part 2 ] 2024 03 01"), (B, "Long day [ Part 1 ] 2024 03 01"),
                       (C, "Long day 2024 03 01")):
        conn.execute("UPDATE videos SET title=?, stream_date='2024-03-01', duration=7200, "
                     "export_dirty=1 WHERE youtube_id=?", (title, yid))
    conn.commit()
    export.export(conn, cfg, root)
    s = check(root, conn)
    assert (s["streams"], s["videos"]) == (2, 3)
    assert s["longest"] == [[2, 14400, 2], [3, 7200, 1]], "the link goes to part 1"


@pytest.mark.parametrize("title,part", [
    ("A walk [ Part 12 ]", 12), ("A walk (2/4)", 2), ("Spaziergang Teil 3", 3), ("A walk pt. 2", 2),
    ("A walk [Part 1/3] home", 1), ("The best part of 2024", None), ("Party 3", None),
    ("Walk 3/4 done", None)])
def test_part_markers(title, part):
    assert stats.stream_of(7, title, "2024-01-01")[1] == (part or 0)
    assert (stats.stream_of(7, title, "2024-01-01")[0] == 7) is (part is None)


def test_the_page_and_the_export_know_the_same_parts():
    for title, date, _, part in json.loads((FIXTURES / "titles.json").read_text(encoding="utf-8")):
        assert stats.stream_of(7, title, date)[1] == part, title


def test_a_year_without_captions_is_not_a_silent_one(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET duration=7200, export_dirty=1")
    conn.execute("DELETE FROM tokens WHERE video_id=(SELECT id FROM videos WHERE youtube_id=?)", (C,))
    conn.execute("DELETE FROM postings WHERE video_id=(SELECT id FROM videos WHERE youtube_id=?)", (C,))
    conn.commit()
    export.export(conn, cfg, root)
    years = {y: (words, heard) for y, _, _, words, heard in check(root, conn)["years"]}
    assert years["2023"] == (0, 0.0) and years["2024"][0] > 0 and years["2024"][1] == 4.0


def test_no_week_has_more_hours_than_a_week():
    """A stream of nine days filled the week it began in with 217 hours; the same cases are in tests/js."""
    hours = {"2024-01-06": 217, "2024-01-20": 5, "2024-02-26": 30}
    out = {w: s / 3600 for w, s in stats.weeks_of({d: h * 3600 for d, h in hours.items()}).items()}
    assert out == {"2024-0": 48, "2024-2": 5 + 1, "2024-8": 30}, "a week in which none began opens no list"
    assert stats.weeks_of({}) == {} and max(stats.weeks_of({f"2024-01-0{d}": 90 * 3600 for d in range(1, 8)}).values()) == 168 * 3600


def test_the_weeks_are_the_calendars_weeks():
    assert [stats.week_of(d) for d in ("2024-01-01", "2024-01-07", "2024-01-08", "2024-12-31")] == [
        "2024-0", "2024-0", "2024-1", "2024-52"]
