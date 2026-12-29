"""collections.py - toml import (safety contract), seed variants, sync, suggestions."""

import json
import tomllib

import pytest

from tests.helpers import A, FakeYtdlp, seed_archive
from vodlore import archive, collections, db

NOW = 1_700_000_000


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    for i, (yid, title, date) in enumerate([
            ("A" * 11, "DAY 1 KOREA", "2024-03-01"),
            ("B" * 11, "DAY 2 KOREA pt1", "2024-03-02"),
            ("C" * 11, "DAY 2 KOREA pt2", "2024-03-02"),
            ("D" * 11, "chat qna café", "2024-05-01")]):
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, stream_ts, "
                     "export_dirty) VALUES (?,?,?,?,0)", (yid, title, date, NOW + i))
    conn.commit()
    (root / "data" / "collections").mkdir()
    yield root, conn
    conn.close()


def write_toml(root, slug, text):
    p = root / "data" / "collections" / f"{slug}.toml"
    p.write_text(text, encoding="utf-8")
    return p


def members(conn):
    return {(y, s, d, p) for y, s, d, p in conn.execute(
        "SELECT v.youtube_id, c.slug, vc.day, vc.part FROM video_collections vc "
        "JOIN videos v ON v.id=vc.video_id JOIN collections c ON c.id=vc.collection_id")}


def dirty(conn):
    return {y for (y,) in conn.execute(
        "SELECT youtube_id FROM videos WHERE export_dirty=1")}


TOML = f"""\
title = "Korea Trip"
kind = "trip"
[[videos]]
youtube_id = "{'A' * 11}"
day = 1
[[videos]]
youtube_id = "{'B' * 11}"
day = 2
part = 1
"""


def test_import_basic_and_membership_diff_dirty(arch):
    root, conn = arch
    write_toml(root, "korea", TOML)
    n_cols, n_members, n_broken = collections.import_all(conn, root)
    assert (n_cols, n_members, n_broken) == (1, 2, 0)
    assert members(conn) == {("A" * 11, "korea", 1, None), ("B" * 11, "korea", 2, 1)}
    assert dirty(conn) == {"A" * 11, "B" * 11}

    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    write_toml(root, "korea", TOML.replace(f'youtube_id = "{"B" * 11}"',
                                           f'youtube_id = "{"C" * 11}"'))
    collections.import_all(conn, root)
    assert dirty(conn) == {"B" * 11, "C" * 11}  # leaver AND joiner dirtied, A not


def test_import_noop_rerun_no_dirty(arch):
    root, conn = arch
    write_toml(root, "korea", TOML)
    collections.import_all(conn, root)
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    collections.import_all(conn, root)
    assert dirty(conn) == set()


def test_file_removed_deletes_collection_dirties_members(arch):
    root, conn = arch
    p = write_toml(root, "korea", TOML)
    collections.import_all(conn, root)
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    p.unlink()
    collections.import_all(conn, root)
    assert members(conn) == set()
    assert conn.execute("SELECT count(*) FROM collections").fetchone() == (0,)
    assert dirty(conn) == {"A" * 11, "B" * 11}


def test_broken_file_keeps_previous_state(arch, capsys):
    root, conn = arch
    write_toml(root, "korea", TOML)
    collections.import_all(conn, root)
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    write_toml(root, "korea", "kind = \"voyage\"\n")  # invalid kind
    n_cols, _, n_broken = collections.import_all(conn, root)
    assert n_broken == 1
    assert "SKIPPED" in capsys.readouterr().err
    assert members(conn) == {("A" * 11, "korea", 1, None), ("B" * 11, "korea", 2, 1)}
    assert dirty(conn) == set()  # broken file causes no churn


def test_bad_slug_filename_skipped(arch, capsys):
    root, conn = arch
    write_toml(root, "Bad_Slug", TOML)
    assert collections.import_all(conn, root)[2] == 1
    assert "must match" in capsys.readouterr().err


def test_unknown_video_warns_applies_later(arch, capsys):
    root, conn = arch
    write_toml(root, "korea", '[[videos]]\nyoutube_id = "Z12345678zZ"\n')
    collections.import_all(conn, root)
    assert "1 video(s) not in the archive: Z12345678zZ;" in capsys.readouterr().err
    conn.execute("INSERT INTO videos (youtube_id) VALUES ('Z12345678zZ')")
    conn.commit()
    collections.import_all(conn, root)
    assert ("Z12345678zZ", "korea", None, None) in members(conn)


def test_seed_date_range_day_numbering(arch):
    root, conn = arch
    cfg = archive.Config()
    path = collections.seed(conn, cfg, root, "korea",
                            date_range="2024-03-01..2024-03-02", now=NOW)
    text = path.read_text()
    assert text.index("A" * 11) < text.index("B" * 11) < text.index("C" * 11)
    assert "day = 1" in text and text.count("day = 2") == 2
    assert "part = 1" in text and "part = 2" in text  # only the multi-video day
    import tomllib
    tomllib.loads(text)  # starter must be valid TOML as written


def test_seed_title_match_accent_folded(arch):
    root, conn = arch
    path = collections.seed(conn, archive.Config(), root, "qna",
                            title_match="CAFE", now=NOW)  # matches "café"
    assert ("D" * 11) in path.read_text()


def test_seed_playlist_private_skip_and_adopt(arch, tmp_path, capsys):
    root, conn = arch
    yt = FakeYtdlp(tmp_path)
    flat = "".join(json.dumps(e) + "\n" for e in [
        {"id": "A" * 11, "title": "DAY 1 KOREA"},
        {"id": "P" * 11, "title": "[Private video]"},
        {"id": "X" * 11, "title": "collab on other channel", "channel": "Other"}])
    yt.expect(stdout=flat)
    path = collections.seed(conn, archive.Config(), root, "trip",
                            playlist="https://yt/pl", ytdlp=str(yt.bin), now=NOW)
    err = capsys.readouterr().err
    assert "[Private video]" in err and "--adopt" in err
    text = path.read_text()
    assert "A" * 11 in text and "X" * 11 not in text and "P" * 11 not in text
    assert 'playlist = "https://yt/pl"' in text

    path.unlink()
    yt.expect(stdout=flat)
    collections.seed(conn, archive.Config(), root, "trip",
                     playlist="https://yt/pl", adopt=True, ytdlp=str(yt.bin), now=NOW)
    assert conn.execute("SELECT channel_name FROM videos WHERE youtube_id=?",
                        ("X" * 11,)).fetchone() == ("Other",)


def test_seed_sync_appends_commented_never_touches_curated(arch, tmp_path):
    root, conn = arch
    write_toml(root, "korea", TOML + "# my precious hand-written comment\n")
    path = collections.seed(conn, archive.Config(), root, "korea",
                            date_range="2024-03-01..2024-05-01", now=NOW)
    text = path.read_text()
    assert "my precious hand-written comment" in text        # curated part untouched
    assert text.count(f'youtube_id = "{"A" * 11}"') == 1     # known id NOT re-suggested
    assert f'# youtube_id = "{"D" * 11}"' in text            # new id commented
    # second sync: no growth
    collections.seed(conn, archive.Config(), root, "korea",
                     date_range="2024-03-01..2024-05-01", now=NOW)
    assert path.read_text() == text


def test_seed_sync_false_refuses(arch, capsys):
    root, conn = arch
    write_toml(root, "korea", "sync = false\n" + TOML)
    before = (root / "data" / "collections" / "korea.toml").read_text()
    collections.seed(conn, archive.Config(), root, "korea",
                     date_range="2024-03-01..2024-05-01", now=NOW)
    assert (root / "data" / "collections" / "korea.toml").read_text() == before
    assert "sync = false" in capsys.readouterr().out


@pytest.mark.parametrize("row", [
    {"collection": "../../vodlore"}, {"collection": "a/b"}, {"collection": "/tmp/x"}, {"collection": "korea\n"}, {"collection": 5},
    {"youtube_id": "D" * 11 + "\n[ytdlp]"}, {"youtube_id": "D" * 12}, {"youtube_id": None}, []])
def test_a_suggestion_that_is_more_than_two_names_is_refused(arch, tmp_path, row):
    root, _ = arch
    write_toml(root, "korea", TOML)
    before = {p: p.read_bytes() for p in root.rglob("*.toml")}
    jl = tmp_path / "sugg.jsonl"
    good = {"youtube_id": "D" * 11, "collection": "korea"}
    jl.write_text(json.dumps(good) + "\n" + json.dumps(good | row if row else row), encoding="utf-8")
    with pytest.raises(SystemExit, match="sugg.jsonl:2: "):
        collections.import_suggestions(root, jl)
    assert {p: p.read_bytes() for p in root.rglob("*.toml")} == before


def test_a_note_stays_a_comment(arch, tmp_path):
    root, _ = arch
    write_toml(root, "korea", TOML)
    jl = tmp_path / "sugg.jsonl"
    jl.write_text(json.dumps({"youtube_id": "D" * 11, "collection": "korea", "confidence": "1\n[a]", "note": "x\nkind = \"list\"\r[ytdlp]\u2028y"}), encoding="utf-8")
    assert collections.import_suggestions(root, jl) == 1
    text = (root / "data/collections/korea.toml").read_text(encoding="utf-8")
    assert tomllib.loads(text) == tomllib.loads(TOML) and all(x.startswith("#") or not x for x in text.split("imported suggestion")[1].splitlines()[1:])


def test_suggestions_import_dedupe(arch, tmp_path, capsys):
    root, conn = arch
    write_toml(root, "korea", TOML)
    jl = tmp_path / "sugg.jsonl"
    jl.write_text("\n".join(json.dumps(r) for r in [
        {"youtube_id": "A" * 11, "collection": "korea"},          # already curated
        {"youtube_id": "D" * 11, "collection": "korea", "confidence": 0.9,
         "note": "same city mentioned"},
        {"youtube_id": "D" * 11, "collection": "nope"}]))         # unknown collection
    assert collections.import_suggestions(root, jl) == 1
    text = (root / "data" / "collections" / "korea.toml").read_text()
    assert f'# youtube_id = "{"D" * 11}"' in text and "confidence=0.9" in text
    assert "does not exist" in capsys.readouterr().err
    assert collections.import_suggestions(root, jl) == 0          # re-run = no-op


def test_a_title_can_not_leave_its_comment(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", ("x\n[[videos]]\nyoutube_id = \"y\"\r\x85", A))
    conn.commit()
    path = collections.seed(conn, cfg, root, "trip9", title_match="[[videos]]")
    assert [v["youtube_id"] for v in tomllib.loads(path.read_text(encoding="utf-8"))["videos"]] == [A]
