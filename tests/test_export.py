"""export.py - tree emit, determinism, incremental scenarios, deletion pass (M3)."""

import gzip
import json
import sqlite3
from pathlib import Path

import pytest

from tests.helpers import (A, B, C, SEED_NOW as NOW, colliding_pair, old_slug,
                           seed_archive, write_srt)
from vodlore import cli, db, export, indexer


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


def run(arch, **kw):
    root, cfg, conn = arch
    return export.export(conn, cfg, root, **kw)


def j(root, rel):
    return json.loads((root / "site" / rel).read_text(encoding="utf-8"))


def word_file(root, word):
    hits = list((root / "site" / "data" / "words").glob(f"{word}_*.json"))
    return json.loads(hits[0].read_text()) if hits else None


def test_first_export_emits_full_tree(arch):
    root, cfg, conn = arch
    run(arch)
    videos = j(root, "data/videos.json")
    assert {v["yt"] for v in videos.values()} == {A, B, C}
    assert videos["1"]["date"] == "2024-03-01" and videos["1"]["dur"] == 3600
    assert [videos[i]["lang"] for i in ("1", "2", "3")] == ["en", "en", "ko"]  # D-066
    assert j(root, "data/timeline.json")["2024-03-01"]["n"] == 1
    assert j(root, "data/titles.json") == [[1, [[5, "intro"]]]]
    meta = j(root, "data/meta.json")
    assert meta["tokenizer_rev"] >= 1 and "the" in meta["stopwords"]
    bear = word_file(root, "bear")
    assert bear["n"] == 2
    assert [o[0] for o in bear["occ"]] == [3, 2]      # 2023 sweep before 2024
    assert all((root / "site" / f"data/tokens/{i}.json").exists() for i in (1, 2, 3))
    assert (root / "site" / "wordlib.js").exists()     # shell copied (pages: step 9/10)
    vendor = root / "site" / "vendor"                  # the map page's library, with folders
    assert (vendor / "maplibre-gl.js").exists() and (vendor / "sprites" / "dark.png").exists()
    assert (vendor / "fonts" / "Noto Sans Medium" / "0-255.pbf").exists()


def test_second_export_writes_nothing(arch):
    root, cfg, conn = arch
    run(arch)
    assert run(arch) == 0
    assert run(arch, dry=True) == []                   # dry agrees: no work


def test_new_video_touches_only_its_scope(arch):
    root, cfg, conn = arch
    run(arch)
    old_file = next((root / "site" / "data" / "words").glob("old_*.json"))
    mtime = old_file.stat().st_mtime_ns
    d = "D" * 11
    write_srt(root / "data" / "subs" / f"{d}.en.srt", [(1, "hello mars")])
    conn.execute("INSERT INTO videos (youtube_id, stream_date, subs_path, subs_status) "
                 "VALUES (?,?,?,'fetched')", (d, "2024-04-01", f"data/subs/{d}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW + 10)
    run(arch)
    assert word_file(root, "mars")["occ"] == [[4, 10, "hello mars"]]
    assert word_file(root, "hello")["n"] == 3
    assert old_file.stat().st_mtime_ns == mtime        # untouched word: not regenerated


def test_hidden_flip_removes_video_everywhere(arch):
    root, cfg, conn = arch
    run(arch)
    conn.execute("UPDATE videos SET hidden=1, export_dirty=1 WHERE youtube_id=?", (B,))
    conn.commit()
    run(arch)
    assert B not in {v["yt"] for v in j(root, "data/videos.json").values()}
    assert word_file(root, "bear")["n"] == 1           # count excludes hidden
    assert [o[0] for o in word_file(root, "bear")["occ"]] == [3]
    assert not (root / "site" / "data" / "tokens" / "2.json").exists()  # deleted
    assert conn.execute("SELECT 1 FROM export_state WHERE path='data/tokens/2.json'"
                        ).fetchone() is None


def test_date_override_move_regenerates_old_year(arch, monkeypatch):
    monkeypatch.setattr(export, "COLD_MAX", 0)         # every word hot -> year pages
    root, cfg, conn = arch
    run(arch)
    world = next((root / "site" / "data" / "words").glob("world_*"))
    page24 = json.loads((world / "2024-0.json").read_text())
    assert {o[0] for o in page24} == {1, 2}            # A and B in 2024
    conn.execute("UPDATE videos SET date_override='2023-07-01', export_dirty=1 "
                 "WHERE youtube_id=?", (B,))
    conn.commit()
    run(arch)
    assert {o[0] for o in json.loads((world / "2024-0.json").read_text())} == {1}
    assert {o[0] for o in json.loads((world / "2023-0.json").read_text())} == {2}


def test_title_date_move_regenerates_old_year(arch, monkeypatch):
    # same mechanism as an override move: the title pass rewrites stream_date
    monkeypatch.setattr(export, "COLD_MAX", 0)
    root, cfg, conn = arch
    run(arch)
    world = next((root / "site" / "data" / "words").glob("world_*"))
    assert {o[0] for o in json.loads((world / "2024-0.json").read_text())} == {1, 2}
    conn.execute("UPDATE videos SET title='2023 07 01 - re-upload' WHERE youtube_id=?", (B,))
    conn.commit()
    from vodlore import db
    assert db.apply_title_dates(conn, cfg, root) == 1
    run(arch)
    assert {o[0] for o in json.loads((world / "2024-0.json").read_text())} == {1}
    assert {o[0] for o in json.loads((world / "2023-0.json").read_text())} == {2}


def test_corrected_away_word_file_deleted(arch):
    root, cfg, conn = arch
    run(arch)
    assert word_file(root, "again") is not None
    write_srt(root / "data" / "subs" / f"{A}.en.srt", [(1, "hello world"), (10, "hello anew")])
    indexer.index(conn, cfg, root, now=NOW + 10)       # re-hash picks it up
    run(arch)
    assert word_file(root, "again") is None            # deletion pass removed it
    assert word_file(root, "anew")["n"] == 1
    shard = j(root, "data/words/index-a.json")
    assert "again" not in shard and "anew" in shard


def test_long_and_colliding_words_get_their_own_short_files(arch):
    # defects D8 + D9: a 649-letter word was a 656-byte file name (ENAMETOOLONG),
    # and two Hangul words shared one slug, so one file overwrote the other
    root, cfg, conn = arch
    long_word = "for" + "ow" * 323
    one, two = colliding_pair()
    assert old_slug(one) == old_slug(two) and len(old_slug(long_word)) > 255
    d = "D" * 11
    write_srt(root / "data" / "subs" / f"{d}.en.srt", [(1, f"{long_word} {one} {two}")])
    conn.execute("INSERT INTO videos (youtube_id, stream_date, subs_path, subs_status) "
                 "VALUES (?,?,?,'fetched')", (d, "2024-04-01", f"data/subs/{d}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW + 10)
    run(arch)
    slugs = dict(conn.execute("SELECT word, slug FROM words WHERE word IN (?,?,?)",
                              (long_word, one, two)))
    assert len(set(slugs.values())) == 3
    for word, slug in slugs.items():
        assert len(slug) <= 53 and slug.isascii()
        assert j(root, f"data/words/{slug}.json")["w"] == word


def test_slug_migration_leaves_no_file_under_an_old_name(arch):
    # schema v2 -> v3 (D-046): slugs recomputed, every word re-exported under its
    # new name, and the orphan rule deletes the files of the old names
    root, cfg, conn = arch
    cfg.site["hold_returns"] = False                   # videos.held is of a later version
    run(arch)
    words_dir = root / "site" / "data" / "words"
    for wid, word, slug in conn.execute("SELECT id, word, slug FROM words").fetchall():
        old = old_slug(word)                           # rewind this archive to v2
        (words_dir / f"{slug}.json").rename(words_dir / f"{old}.json")
        conn.execute("UPDATE export_state SET path=? WHERE path=?",
                     (f"data/words/{old}.json", f"data/words/{slug}.json"))
        conn.execute("UPDATE words SET slug=? WHERE id=?", (old, wid))
    conn.execute("DROP INDEX words_slug")
    for column in ("found", "ko", "auto"):             # and v29's (D-283)
        conn.execute(f"ALTER TABLE collections DROP COLUMN {column}")
    conn.execute("DROP TABLE geo_ways")                # and v28's (D-278)
    conn.execute("ALTER TABLE geo_routes DROP COLUMN hand")
    conn.execute("DROP TABLE borders")                 # and v27's (D-232)
    conn.execute("DROP TABLE translations")            # and v5's additions (D-093)
    conn.execute("DROP TABLE tr_tokens")               # and v9's (T-033)
    conn.execute("DROP TABLE tr_postings")
    conn.execute("DROP TABLE challenges")              # and v10's (T-045)
    conn.execute("DROP TABLE trip_words")
    conn.execute("DROP TABLE moments")                 # and v8's (T-042)
    conn.execute("DROP TABLE visits")                  # and v7's (D-050)
    conn.execute("DROP TABLE blocked_words")           # and v6's (D-104, D-106)
    conn.execute("DROP TABLE runs")                    # and v13's (D-129)
    conn.execute("ALTER TABLE videos DROP COLUMN chapters_sha1")
    conn.execute("ALTER TABLE videos DROP COLUMN fixes")
    conn.execute("DROP TABLE hidden_zones")            # and v12's (D-123)
    conn.execute("DROP TABLE happened")                # and v20's (T-116)
    conn.execute("DROP TABLE towns")                   # and v21's (D-164)
    conn.execute("DROP TABLE wished")                  # and v22's (T-127)
    conn.execute("DROP TABLE site_secret")             # and v23's (D-170)
    conn.execute("ALTER TABLE videos DROP COLUMN missed")   # and v24's (D-191)
    conn.execute("ALTER TABLE videos DROP COLUMN unlisted")  # and v26's (D-227)
    conn.execute("DROP TABLE recordings")
    conn.execute("DROP TABLE guess_days")              # and v25's (D-197, D-198)
    conn.execute("DROP TABLE team_pictures")
    conn.execute("DROP TABLE read_wished")
    conn.execute("DROP TABLE read_happened")
    conn.execute("DROP TABLE read_where")              # and v19's (D-160)
    conn.execute("DROP TABLE checks")                  # and v18's (D-159)
    conn.execute("DROP TABLE geo_beds")                # and v17's (D-146)
    conn.execute("ALTER TABLE geo_anchors DROP COLUMN pin")
    conn.execute("ALTER TABLE collections DROP COLUMN marked_by")
    for what in ("TRIGGER counted_new", "TRIGGER counted_other", "TRIGGER counted_gone",
                 "TABLE counters", "TABLE counts", "TABLE counted", "TABLE year_words"):     # and v15's, v16's (D-143, D-144)
        conn.execute(f"DROP {what}")
    conn.execute("ALTER TABLE geo_routes DROP COLUMN ends")
    for col in ("off_site", "cuts", "taken_out", "no_picture", "held"):    # and v11's (D-119)
        conn.execute(f"ALTER TABLE videos DROP COLUMN {col}")
    conn.execute("DROP TABLE geo_pois")                # and v4's additions (D-058)
    conn.execute("ALTER TABLE collections DROP COLUMN geo_sha1")
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    old_names = {p.name for p in words_dir.glob("*_*.json")}
    assert old_names and all(len(n.split("_")[-1]) == len("abcdef.json") for n in old_names)

    db.migrate(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    (n_words,) = conn.execute("SELECT count(*) FROM words").fetchone()
    assert conn.execute("SELECT count(*) FROM dirty_words").fetchone() == (n_words,)
    run(arch)
    names = {p.name for p in words_dir.glob("*_*.json")}
    assert not names & old_names                       # nothing left under an old name
    assert word_file(root, "bear")["n"] == 2 and len(names) == len(old_names)
    tracked = {p for (p,) in conn.execute("SELECT path FROM export_state")}
    assert not tracked & {f"data/words/{n}" for n in old_names}
    assert run(arch) == 0 and run(arch, dry=True) == []


def add_video(arch, yid, date, entries, now=NOW + 10):
    root, cfg, conn = arch
    write_srt(root / "data" / "subs" / f"{yid}.en.srt", entries)
    conn.execute("INSERT INTO videos (youtube_id, stream_date, subs_path, subs_status) "
                 "VALUES (?,?,?,'fetched')", (yid, date, f"data/subs/{yid}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root, now=now)


def test_fragment_bytes_equal_dumps():
    # the sweep joins pre-encoded fragments; the result must be the exact bytes
    # dumps() gives for the same data, or every sha (and the JS reader) is off
    ctxs = ["plain", 'quote " and \\ backslash', "tab\there\nnewline", "\x01 control",
            "한국어 ünïcödé 😀", "</script>", ""]
    times = [0.0, 1.26, 3599.94, 12.05, 5.0, 6.0, 7.0]
    entries = [[7, round(t * 10), c] for t, c in zip(times, ctxs)]
    frags = [export.occ_fragment(7, t, c) for t, c in zip(times, ctxs)]
    assert b"[" + b",".join(frags) + b"]" == export.dumps(entries).encode("utf-8")
    word = 'wo"rd한'
    assert export.cold_word_bytes(word, 7, [b",".join(frags[:3]), b",".join(frags[3:])]) \
        == export.dumps({"w": word, "n": 7, "occ": entries}).encode("utf-8")
    assert export.cold_word_bytes("x", 0, []) \
        == export.dumps({"w": "x", "n": 0, "occ": []}).encode("utf-8")


def test_pages_split_at_page_size(arch, monkeypatch):
    monkeypatch.setattr(export, "COLD_MAX", 0)         # every word hot
    monkeypatch.setattr(export, "PAGE_OCC", 2)
    root, cfg, conn = arch
    add_video(arch, "D" * 11, "2024-04-01", [(i, "hello") for i in range(1, 4)])
    run(arch)
    hello = next((root / "site" / "data" / "words").glob("hello_*"))
    pages = [json.loads((hello / f"2024-{i}.json").read_text()) for i in range(3)]
    assert [len(pg) for pg in pages] == [2, 2, 1]      # 2 seeded + 3 new
    assert [o[0] for pg in pages for o in pg] == [1, 1, 4, 4, 4]
    assert not (hello / "2024-3.json").exists()


def test_common_words_are_spelled_as_they_are_written(arch):
    """The page finds a word by its key and shows it like this: accents and the capital of a
    name come back, the capital of a sentence's beginning does not, and a mark in brackets,
    which nobody said, is left out."""
    root, cfg, conn = arch
    lines = ["Schön, schön und heute schön.", "Heute schon wieder", "Heute heute. Köln!", "in Köln, I’m da", "[Musik]", "»Köln«"]
    write_srt(root / "data/subs" / f"{A}.en.srt", [(i * 5 + 1, t) for i, t in enumerate(lines)])
    conn.execute("UPDATE videos SET subs_status='fetched' WHERE youtube_id=?", (A,))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW + 60)
    run(arch)
    top = dict(j(root, "data/words/top.json")["most"])
    assert top["schön"] == 4 and top["Köln"] == 3 and top["heute"] == 4
    assert top["I'm"] == 1 and not {"musik", "Musik", "schon", "Schön", "Heute"} & set(top)
    assert word_file(root, "musik")["n"] == 1, "still there for whoever searches it"


def test_a_day_of_a_trip_has_its_chapters_in_a_small_file(tmp_path):
    """One file per trip on the site (T-059), without what never comes up by chance (D-114), and
    gone with the trip."""
    root, cfg, conn = arch = seed_archive(tmp_path / "arch", collection=True)
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)",
                     [(1, 1, 9.0, "The stalker is back"), (2, 0, 1.0, "not in the trip"), (3, 0, 1.0, "A creep")])
    conn.commit()
    run(arch)
    assert list(j(root, "data/recap.json")) == ["1"]
    assert j(root, "data/chapters/1.json") == {"1": [[5, "intro"]]}
    conn.execute("DELETE FROM video_collections")
    conn.execute("DELETE FROM collections")
    conn.commit()
    run(arch)
    assert not (root / "site/data/chapters/1.json").exists()
    conn.close()


def test_stopwords_get_no_word_files(arch):
    # defect D10: the page cannot reach a stopword's files (the index shards
    # leave stopwords out), yet they were exported: 47% of all occurrences
    root, cfg, conn = arch
    add_video(arch, "D" * 11, "2024-04-01", [(1, "the bear and the end")])
    run(arch)
    assert word_file(root, "the") is None and word_file(root, "and") is None
    assert word_file(root, "end")["occ"] == [[4, 10, "the bear and the end"]]
    assert "end" in j(root, "data/words/index-e.json")
    assert not (root / "site" / "data" / "words" / "index-t.json").exists()
    assert run(arch) == 0 and run(arch, dry=True) == []


def test_stopword_list_change_adds_and_removes_word_files(arch):
    root, cfg, conn = arch
    run(arch)
    assert word_file(root, "bear")["n"] == 2
    (root / "stop.txt").write_text("the\nbear\n", encoding="utf-8")
    cfg.stopwords = "stop.txt"
    run(arch)                                          # 'bear' entered the list
    assert word_file(root, "bear") is None
    assert not (root / "site" / "data" / "words" / "index-b.json").exists()
    assert j(root, "data/meta.json")["stopwords"] == ["bear", "the"]
    (root / "stop.txt").write_text("the\n", encoding="utf-8")
    run(arch)                                          # ... and left it again
    assert word_file(root, "bear")["n"] == 2
    assert "bear" in j(root, "data/words/index-b.json")
    assert run(arch) == 0 and run(arch, dry=True) == []


def test_stopword_change_survives_a_crashed_export(arch, monkeypatch):
    # meta.json holds the exported list and is written last: a crash before it
    # must leave the old list on disk, or the next run cannot see the change
    root, cfg, conn = arch
    (root / "stop.txt").write_text("the\nbear\n", encoding="utf-8")
    cfg.stopwords = "stop.txt"
    run(arch)
    assert word_file(root, "bear") is None
    (root / "stop.txt").write_text("the\n", encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("crash before meta.json")
    with monkeypatch.context() as m:
        m.setattr(export, "_emit_word_index", boom)
        with pytest.raises(RuntimeError):
            run(arch)
    assert j(root, "data/meta.json")["stopwords"] == ["bear", "the"]
    run(arch)
    assert word_file(root, "bear")["n"] == 2
    assert j(root, "data/meta.json")["stopwords"] == ["the"]


def test_state_rows_follow_their_files_in_batches(arch, monkeypatch):
    monkeypatch.setattr(export, "STATE_BATCH", 2)      # many flushes in one run
    root, cfg, conn = arch
    written = run(arch)
    tracked = {p for (p,) in conn.execute("SELECT path FROM export_state")}
    assert len(tracked) == written
    assert all((root / "site" / p).exists() for p in tracked)


def test_killed_export_is_repaired_without_rewriting(arch, monkeypatch):
    # a hard kill loses the queued state rows: the files are on disk, their rows
    # are not, and the dirty flags still stand. The next run must compare those
    # files instead of rewriting them, and leave a complete state behind.
    root, cfg, conn = arch

    def boom(*a, **k):
        raise RuntimeError("killed")
    with monkeypatch.context() as m:
        m.setattr(export.Writer, "flush", lambda self: None)   # nothing reaches the DB
        m.setattr(export, "_emit_word_index", boom)
        with pytest.raises(RuntimeError):
            run(arch)
    assert conn.execute("SELECT count(*) FROM export_state").fetchone() == (0,)
    bear = next((root / "site" / "data" / "words").glob("bear_*.json"))
    mtime = bear.stat().st_mtime_ns
    written = run(arch)
    assert bear.stat().st_mtime_ns == mtime            # compared, not rewritten
    tracked = {p for (p,) in conn.execute("SELECT path FROM export_state")}
    assert written < len(tracked) and f"data/words/{bear.name}" in tracked
    assert run(arch) == 0 and run(arch, dry=True) == []


def test_missing_file_is_rewritten_and_full_verifies_content(arch):
    root, cfg, conn = arch
    run(arch)
    videos = root / "site" / "data" / "videos.json"
    good = videos.read_bytes()
    videos.unlink()
    assert run(arch) == 1 and videos.read_bytes() == good      # row there, file not
    videos.write_bytes(b"tampered")
    assert run(arch) == 0 and videos.read_bytes() == b"tampered"  # sha gate trusts state
    assert run(arch, full=True) >= 1 and videos.read_bytes() == good


def test_export_holds_under_a_small_sql_variable_limit(arch):
    # defect D13: one SQL variable per dirty word; SQLite allows 250,000 here and
    # the vocabulary was 123,000 at a quarter of the backlog
    root, cfg, conn = arch
    add_video(arch, "D" * 11, "2024-04-01",
              [(i, " ".join(f"word{i}x{k}" for k in range(10))) for i in range(1, 9)])
    conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 50)
    assert conn.execute("SELECT count(*) FROM dirty_words").fetchone()[0] > 50
    run(arch)
    assert word_file(root, "word3x7")["n"] == 1
    conn.execute("UPDATE videos SET hidden=1, export_dirty=1 WHERE youtube_id=?", ("D" * 11,))
    conn.commit()
    run(arch)                                          # incremental path, same limit
    assert word_file(root, "word3x7") is None


def test_dry_run_writes_nothing(arch):
    root, cfg, conn = arch
    would = run(arch, dry=True)
    assert ("write", "data/videos.json") in would
    assert not (root / "site" / "data").exists()
    assert conn.execute("SELECT count(*) FROM export_state").fetchone() == (0,)
    assert conn.execute("SELECT count(*) FROM videos WHERE export_dirty=1"
                        ).fetchone()[0] > 0            # flags untouched by dry-run


def test_gzip_siblings_deterministic(arch):
    root, cfg, conn = arch
    run(arch, gz=True)
    plain = (root / "site" / "data" / "videos.json").read_bytes()
    gzp = (root / "site" / "data" / "videos.json.gz").read_bytes()
    assert gzip.decompress(gzp) == plain
    assert gzp[4:8] == b"\x00\x00\x00\x00"             # mtime=0 -> stable bytes


def test_shard_counts_match_db(arch):
    root, cfg, conn = arch
    run(arch)
    stopwords = set(j(root, "data/meta.json")["stopwords"])
    shard_counts = {}
    for f in (root / "site" / "data" / "words").glob("index-*.json"):
        for word, (n, _, videos) in json.loads(f.read_text()).items():
            shard_counts[word] = n, videos
    db_counts = {w: (n, videos) for w, n, videos in conn.execute(
        "SELECT w.word, SUM(p.n), COUNT(DISTINCT p.video_id) FROM words w JOIN postings p ON p.word_id=w.id "
        "JOIN videos v ON v.id=p.video_id WHERE v.hidden=0 GROUP BY w.word")
        if w not in stopwords}
    assert shard_counts == db_counts


def test_shard_names_match_the_shared_fixture(fixtures):
    """The page's shardNames runs the same fixture (tests/js/wordlib.test.js)."""
    from vodlore.search import slugify
    cases = json.loads((fixtures / "shard_parity.json").read_text())["cases"]
    assert len(cases) >= 10
    for c in cases:
        names = [f"index-{n}" for n in export.shard_names(c["word"], slugify(c["word"]))]
        assert names == c["names"], c["word"]


def test_since_is_said_only_when_the_days_are_known(arch):
    root, cfg, conn = arch
    n, first = conn.execute("SELECT COUNT(*), substr(MIN(stream_date), 1, 4) FROM videos WHERE off_site=0").fetchone()
    for said in (f"{n} videos since {first}, by day", f"{n} videos, by day"):
        export.export(conn, cfg, root)
        assert said in (root / "site/index.html").read_text(encoding="utf-8")
        conn.execute("UPDATE videos SET stream_date=NULL WHERE id=1")


def test_a_shared_link_says_what_the_page_is(arch):
    """Chat programs run no JavaScript: name, sentence and icon stand in the file itself."""
    root, cfg, conn = arch
    cfg.site = {"preview": "extra/preview.jpg"}
    with pytest.raises(SystemExit, match="site.preview"):
        export.export(conn, cfg, root)
    assert not (root / "site/app.css").exists(), "a wrong address writes nothing"
    cfg.site = {}
    export.export(conn, cfg, root)
    n = conn.execute("SELECT COUNT(*) FROM videos WHERE off_site=0").fetchone()[0]
    words = (root / "site/words.html").read_text(encoding="utf-8")
    assert "<title>Words \u2014 Archive</title>" in words and f"said in {n} videos" in words
    assert 'rel="icon" href="icon.svg"' in words and "#4ea1ff" in (root / "site/icon.svg").read_text()
    assert "og:image" not in words
    cfg.site = {"title": 'The "Best" <VODs>', "preview": "https://example.org/a.jpg?x=1&y=2",
                "colors": {"dark": {"accent": "#e0a030"}}}
    export.export(conn, cfg, root)
    for page in (root / "site").glob("*.html"):
        head = page.read_text(encoding="utf-8")
        assert 'content="The &quot;Best&quot; &lt;VODs&gt;"' in head, page.name
        assert 'property="og:image" content="https://example.org/a.jpg?x=1&amp;y=2"' in head
        assert "<VODs>" not in head
    assert "#e0a030" in (root / "site/icon.svg").read_text()
    assert "example.org" not in (root / "site/data/meta.json").read_text()


def test_split_shards_keep_one_char_and_hangul_words_reachable(arch, monkeypatch):
    """Defect D14: a split shard used to file one-char-clean words under `<c>_` while
    the page asked for `<c>`, and all Hangul words shared one `w_` shard. Every
    word must sit in the shard the page's first candidate names."""
    root, cfg, conn = arch
    sub = root / "data" / "subs" / "H0000000000.ko.srt"
    write_srt(sub, [(1, "안녕 가다 你好 a")])
    conn.execute("INSERT INTO videos (youtube_id, stream_date, subs_path, subs_status) "
                 "VALUES ('H0000000000','2024-05-01','data/subs/H0000000000.ko.srt','fetched')")
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW)
    monkeypatch.setattr(export, "SHARD_SPLIT", 0)        # every shard splits
    run(arch)
    words_dir = root / "site" / "data" / "words"
    files = {f.name for f in words_dir.glob("index-*.json")}
    assert {"index-w_c5.json", "index-w_ac.json", "index-w_4f.json"} <= files
    assert "index-w.json" not in files and "index-w_.json" not in files
    for f in words_dir.glob("index-*.json"):
        for word, (_, slug, _) in json.loads(f.read_text()).items():
            assert f.name == f"index-{export.shard_names(word, slug)[0]}.json", word


def test_cli_page_count_parity(arch, capsys):
    """The invariant, M3 edition: counts a page derives from exported files must
    equal what the CLI answers from the DB (rev-9 finding 13)."""
    from vodlore import report
    root, cfg, conn = arch
    run(arch)
    capsys.readouterr()
    for word in ("bear", "hello", "world"):
        f = word_file(root, word)
        cli_count = report.search(conn, cfg, word)
        assert f["n"] == len(f["occ"]) == cli_count, word


def test_check_validates_collection_tomls(arch, capsys):
    from vodlore import report
    root, cfg, conn = arch
    cdir = root / "data" / "collections"
    cdir.mkdir()
    (cdir / "trip.toml").write_text("kind = \"voyage\"\n")
    assert report.check(root) >= 1
    assert "FAIL  collections/trip.toml" in capsys.readouterr().out


def test_phrase_file_of_an_older_export_goes_away(arch):
    """D-085: ngrams.json is no longer written; an archive that has one loses it on its
    next export, a dry run says so first, and nothing brings it back."""
    root, cfg, conn = arch
    run(arch)
    ng = root / "site" / "data" / "ngrams.json"
    assert not ng.exists()
    ng.write_text("{}")
    with conn:
        conn.execute("INSERT INTO export_state SELECT 'data/ngrams.json', sha1, exported_at "
                     "FROM export_state WHERE path='data/meta.json'")
    assert run(arch, dry=True) == [("delete", "data/ngrams.json")]
    assert ng.exists()
    run(arch)
    assert not ng.exists()
    run(arch, full=True)
    assert not ng.exists()


# --- relocatable archive (D-040): move the folder, refetch nothing -----------------

def test_archive_moves_as_a_folder(arch, tmp_path, capsys):
    import shutil
    from vodlore import archive, db, report
    root, _, conn = arch
    cfg = archive.load_config(root / archive.CONFIG_NAME)   # the config ON DISK moves too
    export.export(conn, cfg, root)                 # a fully exported archive
    n_bear = report.search(conn, cfg, "bear")
    conn.close()
    moved = tmp_path / "elsewhere" / "real-archive"
    moved.parent.mkdir()
    shutil.move(str(root), str(moved))                      # the whole "command"
    assert not root.exists()

    assert report.check(moved) == 0             # config, tomls, DB, dirs all resolve
    conn2 = db.connect(moved / "archive.db")
    cfg2 = archive.load_config(moved / archive.CONFIG_NAME)
    assert report.search(conn2, cfg2, "bear") == n_bear     # ids and index intact
    indexer.index(conn2, cfg2, moved, now=NOW)              # re-hash still finds the subs
    assert conn2.execute("SELECT count(*) FROM videos WHERE index_dirty=1").fetchone() == (0,)
    assert export.export(conn2, cfg2, moved, dry=True) == []   # nothing to rewrite
    conn2.close()
    capsys.readouterr()


def test_no_file_of_the_site_names_the_tool():
    """D-003. The browser test of the same sees only what a page happens to load."""
    files = [p for p in Path("site").iterdir() if p.suffix in (".js", ".css", ".html")]
    assert len(files) > 12
    assert [p.name for p in files if any(v in p.read_text(encoding="utf-8").lower() for v in ("vodlore", "wayword"))] == []


def test_a_packed_file_that_a_killed_run_left_old_is_written_again(arch):
    root, cfg, conn = arch
    cfg.gzip = True
    export.export(conn, cfg, root)
    packed, plain = root / "site/data/videos.json.gz", (root / "site/data/videos.json").read_bytes()
    packed.write_bytes(gzip.compress(b"old words"))
    conn.execute("DELETE FROM export_state WHERE path LIKE 'data/videos.json%'")      # killed before it noted either
    conn.commit()
    export.export(conn, cfg, root)
    assert gzip.decompress(packed.read_bytes()) == plain and not list((root / "site").rglob("*.part"))
    for bad in (gzip.compress(b"old words"), b"no gz at all", packed.read_bytes()[:-9]):         # noted as right by the program of before
        packed.write_bytes(bad)
        export.export(conn, cfg, root, full=True)
        assert gzip.decompress(packed.read_bytes()) == plain


def test_only_keys_the_pages_read_are_published(arch):
    root, cfg, conn = arch
    cfg.site = {"title": "Mine", "footer": "Hi", "made_by": "Sam", "hold_word": ["the cabin at the lake"], "hide_nights": True}
    export.export(conn, cfg, root)
    assert json.loads((root / "site/data/meta.json").read_text())["site"] == {"title": "Mine", "footer": "Hi", "made_by": "Sam"}


@pytest.mark.parametrize("made, stops", [("0.6.0.dev25", False), ("0.6.0.dev26", True), ("0.6.0", True), ("0.5.9", False), ("0.10.0.dev1", True), ("no version", False), ("", False)])
def test_an_older_version_never_writes_over_newer_pages(tmp_path, monkeypatch, made, stops):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    monkeypatch.setattr(export, "__version__", "0.6.0.dev25")
    export.export(conn, cfg, root)
    page = root / "site/index.html"
    page.write_text("of the newer one")
    (root / export.MADE_BY).write_text(made + "\n")
    if not stops:
        export.export(conn, cfg, root)
        return
    with pytest.raises(SystemExit, match=f"a newer version, {made}, wrote this site, and this is 0.6.0.dev25. Nothing was written"):
        export.export(conn, cfg, root, full=True)
    assert page.read_text() == "of the newer one" and (root / export.MADE_BY).read_text() == made + "\n"
    export.export(conn, cfg, root, dry=True)
    asked = []
    monkeypatch.setattr(cli.fetch_mod, "discover", lambda *a, **k: asked.append(a))
    with pytest.raises(SystemExit, match="a newer version"):
        cli.main(["-C", str(root), "update"])
    assert asked == []
