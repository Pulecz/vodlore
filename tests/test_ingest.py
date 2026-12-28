"""ingest.py - file-based discover: muxed preference, warnings, ownership (M1)."""

import json

import pytest

from vodlore import archive, db, ingest

YID = "dQw4w9WgXcQ"
NOW = 1_700_000_000


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    src = tmp_path / "vods"
    src.mkdir()
    yield root, conn, src
    conn.close()


def run(conn, root, src, **kw):
    return ingest.ingest(conn, root, src, now=NOW, **kw)


def row(conn, cols, yid=YID):
    return conn.execute(f"SELECT {cols} FROM videos WHERE youtube_id=?", (yid,)).fetchone()


def test_ingest_full_ytdlp_dir(arch):
    root, conn, src = arch
    (src / f"DAY 1 KOREA [{YID}].mp4").write_bytes(b"fake video")
    (src / f"DAY 1 KOREA [{YID}].en.vtt").write_text("WEBVTT\n")
    (src / f"DAY 1 KOREA [{YID}].info.json").write_text(json.dumps(
        {"id": YID, "title": "DAY 1 KOREA", "channel": "S", "duration": 5.0,
         "release_timestamp": NOW - 1000,
         "chapters": [{"start_time": 0.0, "title": "intro"}]}))
    stats = run(conn, root, src)
    assert stats == {"videos": 1, "subs": 1, "vods": 1, "warnings": 0}
    r = row(conn, "title, local_path, subs_path, subs_status, stream_date, meta_fetched_at")
    assert r[0] == "DAY 1 KOREA"
    assert r[1].endswith(".mp4") and r[1].startswith("/")        # local_path absolute
    assert r[2] == f"data/subs/{YID}.en.vtt"                     # subs copied, root-relative
    assert r[3] == "fetched" and r[4] == "2023-11-14"
    assert r[5] == NOW                                            # nothing left for `fetch`
    assert (root / "data" / "info" / f"{YID}.info.json").exists()
    assert conn.execute("SELECT count(*) FROM chapters").fetchone() == (1,)


def test_ingest_subs_only_leaves_meta_for_fetch(arch):
    root, conn, src = arch
    (src / f"walk [{YID}].en.json3").write_text('{"events": []}')
    stats = run(conn, root, src)
    assert stats["subs"] == 1 and stats["vods"] == 0
    r = row(conn, "title, subs_status, meta_fetched_at, local_path")
    assert r == ("walk", "fetched", None, None)  # filename title as last resort


def test_ingest_prefers_muxed_over_split_dash(arch):
    root, conn, src = arch
    (src / f"walk [{YID}].f251.webm").write_bytes(b"audio only")
    (src / f"walk [{YID}].mp4").write_bytes(b"muxed")
    run(conn, root, src)
    assert row(conn, "local_path")[0].endswith(f"[{YID}].mp4")


def test_ingest_split_dash_only_warns(arch, capsys):
    root, conn, src = arch
    (src / f"walk [{YID}].f251.webm").write_bytes(b"audio only")
    stats = run(conn, root, src)
    assert stats["warnings"] == 1
    assert "split-DASH" in capsys.readouterr().err
    assert row(conn, "local_path")[0].endswith(".f251.webm")  # still usable for audio


def test_ingest_incomplete_download_warns(arch, capsys):
    root, conn, src = arch
    (src / f"walk [{YID}].mp4").write_bytes(b"x")
    (src / f"walk [{YID}].mp4.part").write_bytes(b"y")
    stats = run(conn, root, src)
    assert stats["warnings"] == 1
    assert "incomplete download" in capsys.readouterr().err


def test_ingest_never_clobbers_fetch_columns(arch):
    root, conn, src = arch
    conn.execute("INSERT INTO videos (youtube_id, title, stream_date, date_source, "
                 "meta_fetched_at) VALUES (?,?,?,?,?)",
                 (YID, "canonical title", "2020-01-01", "stream", 42))
    (src / f"other name [{YID}].mp4").write_bytes(b"x")
    (src / f"other name [{YID}].info.json").write_text(json.dumps(
        {"id": YID, "title": "different", "upload_date": "20240101"}))
    run(conn, root, src)
    r = row(conn, "title, stream_date, date_source, meta_fetched_at, local_path")
    assert r[:4] == ("canonical title", "2020-01-01", "stream", 42)
    assert r[4].endswith(".mp4")  # ingest-owned column still updated


def test_ingest_sub_precedence_srt_wins(arch):
    root, conn, src = arch
    (src / f"walk [{YID}].en.vtt").write_text("WEBVTT\n")
    (src / f"walk [{YID}].en.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    run(conn, root, src)
    assert row(conn, "subs_path")[0].endswith(".en.srt")


def test_ingest_symlink_mode(arch):
    root, conn, src = arch
    f = src / f"walk [{YID}].en.vtt"
    f.write_text("WEBVTT\n")
    run(conn, root, src, symlink=True)
    dst = root / "data" / "subs" / f"{YID}.en.vtt"
    assert dst.is_symlink() and dst.resolve() == f.resolve()


def test_ingest_skips_unmarked_files_with_warning(arch, capsys):
    root, conn, src = arch
    (src / "no id here.mp4").write_bytes(b"x")
    stats = run(conn, root, src)
    assert stats["videos"] == 0
    assert "no [youtube_id]" in capsys.readouterr().err


def test_ingest_broken_info_json_leaves_meta_for_fetch(arch, capsys):
    root, conn, src = arch
    (src / f"walk [{YID}].en.vtt").write_text("WEBVTT\n")
    (src / f"walk [{YID}].info.json").write_text("{broken")
    run(conn, root, src)
    assert "unreadable info.json" in capsys.readouterr().err
    assert row(conn, "meta_fetched_at, subs_status") == (None, "fetched")


def test_ingest_missing_dir_errors(arch):
    root, conn, src = arch
    with pytest.raises(SystemExit, match="not a directory"):
        ingest.ingest(conn, root, src / "nope")
