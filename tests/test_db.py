"""db.py - migrations, fts probe, write_if_changed, stream_date derivation (M1)."""

import sqlite3
from datetime import date

import pytest

from vodlore import archive, db


def test_migrate_idempotent(tmp_path):
    p = tmp_path / "a.db"
    db.connect(p).close()
    conn = db.connect(p)  # second open: migrations are a no-op
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"videos", "chapters", "collections", "video_collections", "words",
            "tokens", "postings", "dirty_words", "export_state"} <= names
    conn.close()


def test_migrate_v1_to_current_preserves_data(tmp_path):
    """A real v1 archive (pre-export_snapshot) must migrate in place, data intact."""
    p = tmp_path / "a.db"
    conn = sqlite3.connect(p)
    conn.executescript(db.MIGRATIONS[0])
    conn.execute("PRAGMA user_version = 1")
    conn.execute("INSERT INTO videos (youtube_id, title) VALUES ('AAAAAAAAAAA', 'keep me')")
    conn.commit()
    conn.close()
    conn = db.connect(p)  # auto-migrates v1 -> current
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT title, export_snapshot FROM videos").fetchone() == \
        ("keep me", None)
    conn.close()


def test_migrate_v3_to_v4_adds_points_table_and_geo_fingerprint(tmp_path):
    """v4 (D-058): geo_pois keyed by order (names repeat in real trips) and
    collections.geo_sha1; an existing collection keeps its row, fingerprint NULL."""
    p = tmp_path / "a.db"
    conn = sqlite3.connect(p)
    conn.executescript(db.MIGRATIONS[0])
    conn.executescript(db.MIGRATIONS[1])
    db.MIGRATIONS[2](conn)
    conn.execute("PRAGMA user_version = 3")
    conn.execute("INSERT INTO collections (slug, kind) VALUES ('trip1', 'trip')")
    conn.commit()
    conn.close()
    conn = db.connect(p)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT slug, has_geo, geo_sha1 FROM collections").fetchone() == \
        ("trip1", 0, None)
    conn.executemany("INSERT INTO geo_pois (collection_id, seq, name, lat, lng) "
                     "VALUES (1, ?, 'Camp', 1.0, 2.0)", [(0,), (1,)])  # a repeated name
    assert conn.execute("SELECT count(*) FROM geo_pois").fetchone() == (2,)
    conn.close()


def test_migrate_v2_to_v3_separates_colliding_slugs(tmp_path):
    """Two words that shared one slug under the old rule (defect D9) get distinct
    slugs, a UNIQUE index guards the column, and every word is marked dirty."""
    from tests.helpers import colliding_pair, old_slug
    one, two = colliding_pair()
    p = tmp_path / "a.db"
    conn = sqlite3.connect(p)
    conn.executescript(db.MIGRATIONS[0])
    conn.executescript(db.MIGRATIONS[1])
    conn.execute("PRAGMA user_version = 2")
    conn.executemany("INSERT INTO words (word, slug) VALUES (?,?)",
                     [(w, old_slug(w)) for w in (one, two, "bear")])
    conn.commit()
    conn.close()
    conn = db.connect(p)
    slugs = [s for (s,) in conn.execute("SELECT slug FROM words")]
    assert len(set(slugs)) == 3 and all(len(s.split("_")[-1]) == 12 for s in slugs)
    assert conn.execute("SELECT count(*) FROM dirty_words").fetchone() == (3,)
    with pytest.raises(sqlite3.IntegrityError):        # a collision is loud now
        conn.execute("INSERT INTO words (word, slug) VALUES ('x', ?)", (slugs[0],))
    conn.close()


def test_migrate_refuses_newer_schema(tmp_path):
    p = tmp_path / "a.db"
    conn = sqlite3.connect(p)
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    conn.close()
    try:
        db.connect(p)
        assert False, "should refuse a newer schema"
    except SystemExit as e:
        assert "upgrade vodlore" in str(e)


def test_fts_create_and_detect(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    assert not db.has_fts(conn)
    if db.fts_supported():
        db.create_fts(conn)
        assert db.has_fts(conn)
    conn.close()


def test_write_if_changed(tmp_path):
    p = tmp_path / "out" / "x.json"
    assert db.write_if_changed(p, b"abc") is True       # new file (mkdir -p)
    assert db.write_if_changed(p, b"abc") is False      # identical -> skip
    assert db.write_if_changed(p, b"abcd") is True      # changed -> rewrite
    assert p.read_bytes() == b"abcd"


# --- stream_date chain: release_timestamp ?? timestamp ?? upload_date ?? NULL ---

def test_date_release_timestamp_wins():
    ts, date, src = db.stream_date_from_info(
        {"release_timestamp": 1700000000, "timestamp": 1600000000, "upload_date": "20260101"})
    assert (ts, date, src) == (1700000000, "2023-11-14", "stream")


def test_date_bare_timestamp_is_upload_time():
    # an uploaded file (VOD re-upload channel): timestamp = upload, NOT the stream
    ts, date, src = db.stream_date_from_info({"timestamp": 1600000000})
    assert (ts, date, src) == (1600000000, "2020-09-13", "upload-approx")
    ts, date, src = db.stream_date_from_info(
        {"timestamp": 1600000000, "live_status": "not_live", "was_live": False})
    assert src == "upload-approx"


def test_date_timestamp_of_a_live_stream_is_stream():
    assert db.stream_date_from_info({"timestamp": 1600000000, "was_live": True})[2] == "stream"
    assert db.stream_date_from_info(
        {"timestamp": 1600000000, "live_status": "was_live"})[2] == "stream"


def test_date_upload_approx():
    ts, date, src = db.stream_date_from_info({"upload_date": "20240305"})
    assert (ts, date, src) == (None, "2024-03-05", "upload-approx")


def test_date_undated():
    assert db.stream_date_from_info({}) == (None, None, None)


def test_date_midnight_crossing_uses_start_day():
    # 2024-03-01 23:30 UTC start; a 5-hour stream still dates to 03-01.
    ts, date, src = db.stream_date_from_info({"release_timestamp": 1709335800})
    assert date == "2024-03-01" and src == "stream"


# --- title dates (D-038): date_override > title > stream > upload-approx -----------

def test_title_date_parser():
    assert db.title_date("2017 05 14 - Lake walk [ Part 2 ]") == "2017-05-14"
    assert db.title_date("BACK AT THE HARBOUR 2023 08 14") == "2023-08-14"
    assert db.title_date("2023-08-14 x") == "2023-08-14"
    assert db.title_date("x 2023.08.14 ") == "2023-08-14"
    assert db.title_date("Trip 2023 08 14 recap") is None      # mid-title: not trusted
    assert db.title_date("2024 13 01 x") is None               # not a calendar date
    assert db.title_date("2024 02 30 x") is None
    assert db.title_date("x 20241125") is None                 # separators required
    assert db.title_date("2001 01 01 x") is None               # before YouTube existed
    assert db.title_date("no date") is None and db.title_date(None) is None


@pytest.mark.parametrize("title, day", [
    ("\u30102024/07/06\u3011A long evening", "2024-07-06"), ("[2024-07-06] A long evening", "2024-07-06"),
    ("Evening [2024.07.06]", "2024-07-06"), ("Evening 2024 07 06 [ Part 2 ]", "2024-07-06"),
    ("Evening - DECEMBER 22 2026", "2026-12-22"), ("Evening - DECEMBER 05 2026 PART 1", "2026-12-05"),
    ("Evening, Sept. 3rd, 2025", "2025-09-03"), ("Evening 3 May 2025 (part 1/2)", "2025-05-03"),
    ("Evening (Jan 31, 2025)", "2025-01-31"), ("Evening 21st june 2025", "2025-06-21"),
    ("Evening 1/8/2024", None), ("Evening - FEBRUARY 30 2026", None), ("The best of December 2026", None),
    ("December 22 2026 was a good day", None), ("Dismay 22 2026", None), ("Evening 2024 07 06 again, part 2", None)])
def test_title_dates_as_other_channels_write_them(title, day):
    assert db.title_date(title) == day


@pytest.fixture
def dated(tmp_path):
    conn = db.connect(tmp_path / "archive.db")
    yield conn, archive.Config(), tmp_path
    conn.close()


def _add(conn, yid, title, **cols):
    keys = "".join(f", {k}" for k in cols)
    conn.execute(f"INSERT INTO videos (youtube_id, title{keys}) VALUES (?, ?{', ?' * len(cols)})",
                 (yid, title, *cols.values()))
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()


def _row(conn, yid):
    return conn.execute("SELECT stream_date, date_source, export_dirty FROM videos "
                        "WHERE youtube_id=?", (yid,)).fetchone()


TODAY = date(2026, 10, 1)
UP_2026 = 1781950159   # 2026-06-20 UTC: a re-upload's timestamp


def test_title_date_dates_an_unfetched_row(dated):
    conn, cfg, root = dated
    _add(conn, "A" * 11, "2017 05 14 - Lake walk")           # no metadata at all
    assert db.apply_title_dates(conn, cfg, root, today=TODAY) == 1
    assert _row(conn, "A" * 11) == ("2017-05-14", "title", 1)


def test_title_date_outranks_upload_time_and_is_idempotent(dated):
    conn, cfg, root = dated
    _add(conn, "A" * 11, "2017 05 14 - Lake walk", stream_ts=UP_2026,
         stream_date="2026-06-20", date_source="upload-approx")
    assert db.apply_title_dates(conn, cfg, root, today=TODAY) == 1
    assert _row(conn, "A" * 11)[:2] == ("2017-05-14", "title")
    conn.execute("UPDATE videos SET export_dirty=0")
    assert db.apply_title_dates(conn, cfg, root, today=TODAY) == 0   # nothing to do
    assert _row(conn, "A" * 11)[2] == 0                              # and nothing re-dirtied


def test_title_date_guard_rejects_a_date_after_the_upload(dated):
    conn, cfg, root = dated
    # title says 2027, uploaded 2026: not a recording date -> the upload date stays
    _add(conn, "A" * 11, "COUNTDOWN TO 2027 01 01", stream_ts=UP_2026,
         stream_date="2026-06-20", date_source="upload-approx")
    # one day of slack: the streamer's timezone can be a day ahead of UTC
    _add(conn, "B" * 11, "x 2026 06 21", stream_ts=UP_2026,
         stream_date="2026-06-20", date_source="upload-approx")
    _add(conn, "C" * 11, "2030 01 01 from the future")               # unfetched, > tomorrow
    db.apply_title_dates(conn, cfg, root, today=TODAY)
    assert _row(conn, "A" * 11)[:2] == ("2026-06-20", "upload-approx")
    assert _row(conn, "B" * 11)[:2] == ("2026-06-21", "title")
    assert _row(conn, "C" * 11)[:2] == (None, None)


def test_title_date_falls_back_when_the_title_loses_its_date(dated):
    conn, cfg, root = dated
    (root / "data" / "info").mkdir(parents=True)
    (root / "data" / "info" / "a.info.json").write_text('{"timestamp": %d}' % UP_2026)
    _add(conn, "A" * 11, "renamed, no date now", stream_ts=UP_2026, stream_date="2017-05-14",
         date_source="title", info_path="data/info/a.info.json")
    _add(conn, "B" * 11, "renamed too", stream_date="2017-05-14", date_source="title")
    assert db.apply_title_dates(conn, cfg, root, today=TODAY) == 2
    assert _row(conn, "A" * 11)[:2] == ("2026-06-20", "upload-approx")   # from info.json
    assert _row(conn, "B" * 11)[:2] == (None, None)                      # undated bucket


def test_title_date_off_by_config(dated):
    conn, cfg, root = dated
    cfg.title_date = False
    _add(conn, "A" * 11, "2017 05 14 - x")
    _add(conn, "B" * 11, "2017 05 14 - y", stream_date="2017-05-14", date_source="title")
    db.apply_title_dates(conn, cfg, root, today=TODAY)
    assert _row(conn, "A" * 11)[:2] == (None, None)        # never title-dated
    assert _row(conn, "B" * 11)[:2] == (None, None)        # switched off: falls back


def test_title_date_never_touches_date_override(dated):
    conn, cfg, root = dated
    _add(conn, "A" * 11, "2017 05 14 - x", date_override="2019-01-01")
    db.apply_title_dates(conn, cfg, root, today=TODAY)
    assert conn.execute("SELECT date_override, COALESCE(date_override, stream_date) "
                        "FROM videos").fetchone() == ("2019-01-01", "2019-01-01")
