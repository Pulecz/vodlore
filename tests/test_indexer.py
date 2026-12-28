"""indexer.py - postings/words/blob/fts writes, re-hash re-dirty, dirty_words (M2)."""

import json

import pytest

from vodlore import archive, db, indexer, tokens

NOW = 1_700_000_000


def write_srt(path, entries):
    """entries = [(start_seconds, text_line), ...] -> minimal SRT."""
    def ts(s):
        h, rem = divmod(int(s), 3600)
        m, sec = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{sec:02d},000"
    cues = [f"{i+1}\n{ts(s)} --> {ts(s + 1)}\n{text}\n"
            for i, (s, text) in enumerate(entries)]
    path.write_text("\n".join(cues), encoding="utf-8")


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=db.fts_supported())
    conn = db.connect(root / "archive.db")
    cfg = archive.Config()
    yield root, cfg, conn
    conn.close()


def add_video(root, conn, yid, entries):
    sub = root / "data" / "subs" / f"{yid}.en.srt"
    write_srt(sub, entries)
    conn.execute("INSERT INTO videos (youtube_id, title, subs_path, subs_status, "
                 "subs_sha1) VALUES (?,?,?,'fetched','stale')",
                 (yid, f"t-{yid[:2]}", f"data/subs/{yid}.en.srt"))
    conn.commit()
    return sub


def postings_by_word(conn, vid=None):
    sql = ("SELECT w.word, p.n FROM postings p JOIN words w ON w.id=p.word_id"
           + (f" WHERE p.video_id={int(vid)}" if vid else ""))
    return dict(conn.execute(sql))


def test_index_writes_words_postings_blob(arch):
    root, cfg, conn = arch
    add_video(root, conn, "A" * 11, [(1, "hello world"), (10, "hello again")])
    assert indexer.index(conn, cfg, root, now=NOW) == 1
    assert postings_by_word(conn) == {"hello": 2, "world": 1, "again": 1}
    assert dict(conn.execute("SELECT word, total FROM words"))["hello"] == 2
    (blob,) = conn.execute("SELECT blob FROM tokens").fetchone()
    decoded = tokens.decode(blob)
    assert [r for _, r in decoded] == ["hello world", "hello again"]
    row = conn.execute("SELECT index_dirty, export_dirty, indexed_at, subs_sha1 "
                       "FROM videos").fetchone()
    assert row[0] == 0 and row[1] == 1 and row[2] == NOW and row[3] != "stale"


def write_json3(path, text):
    path.write_text(json.dumps({"events": [{"tStartMs": 1000, "segs": [{"utf8": text}]}]}),
                    encoding="utf-8")


def test_index_moves_a_row_to_the_dropped_in_srt(arch, capsys):
    """MANUAL: a corrected .srt dropped into data/subs/ is picked up by the next index."""
    root, cfg, conn = arch
    yid = "A" * 11
    write_json3(root / "data" / "subs" / f"{yid}.en-orig.json3", "auto words")
    conn.execute("INSERT INTO videos (youtube_id, subs_path, subs_status, subs_sha1) "
                 "VALUES (?,?,'fetched','stale')", (yid, f"data/subs/{yid}.en-orig.json3"))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW)
    assert postings_by_word(conn) == {"auto": 1, "words": 1}
    write_srt(root / "data" / "subs" / f"{yid}.en.srt", [(1, "fixed words")])
    assert indexer.index(conn, cfg, root, now=NOW) == 1
    assert "1 video(s) moved to another caption file" in capsys.readouterr().out
    assert conn.execute("SELECT subs_path FROM videos").fetchone()[0].endswith(".en.srt")
    assert postings_by_word(conn) == {"fixed": 1, "words": 1}
    assert indexer.index(conn, cfg, root, now=NOW) == 0          # settled: no churn


def test_index_moves_only_the_dubbed_video_to_its_original_track(arch, capsys):
    root, cfg, conn = arch
    dub, plain = "D" * 11, "P" * 11
    subs = root / "data" / "subs"
    write_json3(subs / f"{dub}.de-DE-orig.json3", "hallo")
    write_json3(subs / f"{dub}.en-orig.json3", "hello")
    write_json3(subs / f"{plain}.en.json3", "plain")
    (root / "data" / "info" / f"{dub}.info.json").write_text('{"language": "en-US"}')
    for yid, tag in ((dub, "de-DE-orig"), (plain, "en")):  # the old alphabetical pick
        conn.execute("INSERT INTO videos (youtube_id, subs_path, subs_status, subs_sha1) "
                     "VALUES (?,?,'fetched','stale')", (yid, f"data/subs/{yid}.{tag}.json3"))
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW)
    assert "1 video(s) moved" in capsys.readouterr().out
    assert dict(conn.execute("SELECT youtube_id, subs_path FROM videos")) == {
        dub: f"data/subs/{dub}.en-orig.json3", plain: f"data/subs/{plain}.en.json3"}
    assert postings_by_word(conn) == {"hello": 1, "plain": 1}


def test_index_second_run_is_noop(arch, capsys):
    root, cfg, conn = arch
    add_video(root, conn, "A" * 11, [(1, "hello")])
    indexer.index(conn, cfg, root, now=NOW)
    assert indexer.index(conn, cfg, root, now=NOW + 1) == 0


def test_rehash_redirties_and_dirty_words_keeps_corrected_away_word(arch):
    root, cfg, conn = arch
    sub = add_video(root, conn, "A" * 11, [(1, "hello wrogn")])
    indexer.index(conn, cfg, root, now=NOW)
    conn.execute("DELETE FROM dirty_words")  # export consumed them (simulated)
    conn.commit()
    write_srt(sub, [(1, "hello wrong")])     # the SRT correction
    assert indexer.index(conn, cfg, root, now=NOW + 10) == 1
    assert postings_by_word(conn) == {"hello": 1, "wrong": 1}
    words = dict(conn.execute("SELECT word, total FROM words"))
    assert words["wrogn"] == 0               # row kept, total recomputed to 0
    dirty = {w for (w,) in conn.execute(
        "SELECT w.word FROM dirty_words d JOIN words w ON w.id=d.word_id")}
    assert "wrogn" in dirty                  # old-only word marked for page rebuild
    assert "wrong" in dirty and "hello" in dirty


def test_parse_fp_change_reindexes(arch):
    root, cfg, conn = arch
    add_video(root, conn, "A" * 11, [(1, "hello")])
    indexer.index(conn, cfg, root, now=NOW)
    cfg.censor_token = "[bleep]"             # config tweak -> new parse_fp
    assert indexer.index(conn, cfg, root, now=NOW + 10) == 1
    (fp,) = conn.execute("SELECT parse_fp FROM tokens").fetchone()
    assert "ct=[bleep]" in fp


def test_missing_subs_file_warns_keeps_index(arch, capsys):
    root, cfg, conn = arch
    sub = add_video(root, conn, "A" * 11, [(1, "hello")])
    indexer.index(conn, cfg, root, now=NOW)
    sub.unlink()
    conn.execute("UPDATE videos SET index_dirty=1")
    conn.commit()
    indexer.index(conn, cfg, root, now=NOW + 10)
    assert "missing" in capsys.readouterr().out
    assert postings_by_word(conn) == {"hello": 1}  # previous index intact


def test_unicode_words_indexed_folded(arch):
    root, cfg, conn = arch
    add_video(root, conn, "A" * 11, [(1, "Über Über kočka")])
    indexer.index(conn, cfg, root, now=NOW)
    assert postings_by_word(conn) == {"uber": 2, "kocka": 1}


@pytest.mark.skipif(not db.fts_supported(), reason="no FTS5 contentless_delete")
def test_fts_doc_replaced_on_reindex(arch):
    root, cfg, conn = arch
    sub = add_video(root, conn, "A" * 11, [(1, "hello world")])
    indexer.index(conn, cfg, root, now=NOW)
    (vid,) = conn.execute("SELECT id FROM videos").fetchone()
    hit = conn.execute("SELECT rowid FROM fts WHERE fts MATCH '\"hello world\"'").fetchone()
    assert hit == (vid,)
    write_srt(sub, [(1, "goodbye world")])
    indexer.index(conn, cfg, root, now=NOW + 10)
    assert conn.execute("SELECT rowid FROM fts WHERE fts MATCH 'hello'").fetchone() is None
    assert conn.execute("SELECT rowid FROM fts WHERE fts MATCH 'goodbye'").fetchone() == (vid,)
