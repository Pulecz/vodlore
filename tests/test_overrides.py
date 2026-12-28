"""overrides.py - full-sync semantics, loud broken-file skip, did-you-mean (M1)."""

import pytest

from vodlore import archive, db, overrides

YID = "dQw4w9WgXcQ"


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    conn.execute("INSERT INTO videos (youtube_id, title, export_dirty) VALUES (?,?,0)",
                 (YID, "orig"))
    conn.commit()
    yield root, conn
    conn.close()


def write(root, text):
    (root / "data" / "overrides.toml").write_text(text, encoding="utf-8")


def row(conn, cols):
    return conn.execute(f"SELECT {cols} FROM videos WHERE youtube_id=?", (YID,)).fetchone()


def test_apply_and_reset_roundtrip(arch):
    root, conn = arch
    write(root, f'[videos.{YID}]\nhidden = true\nreviewed = true\n'
                f'date = "2024-03-02"\ntitle = "fixed"\nnote = "re-upload"\n')
    assert overrides.apply(conn, root) is True
    assert row(conn, "hidden, reviewed, date_override, title_override, note, export_dirty") \
        == (1, 1, "2024-03-02", "fixed", "re-upload", 1)
    write(root, "")  # entry deleted -> full reset
    overrides.apply(conn, root)
    assert row(conn, "hidden, reviewed, date_override, title_override, note") \
        == (0, 0, None, None, None)
    assert row(conn, "title") == ("orig",)  # real title untouched throughout


def test_bare_toml_date_accepted(arch):
    root, conn = arch
    write(root, f"[videos.{YID}]\ndate = 2024-03-02\n")  # unquoted TOML date type
    overrides.apply(conn, root)
    assert row(conn, "date_override") == ("2024-03-02",)


def test_local_path_set_but_never_reset(arch):
    root, conn = arch
    write(root, f'[videos.{YID}]\nlocal_path = "/vods/x.mp4"\n')
    overrides.apply(conn, root)
    write(root, "")  # ingest owns local_path - removing the override keeps it
    overrides.apply(conn, root)
    assert row(conn, "local_path") == ("/vods/x.mp4",)


def test_missing_file_is_empty_sync(arch):
    root, conn = arch
    conn.execute("UPDATE videos SET hidden=1")
    conn.commit()
    assert overrides.apply(conn, root) is True
    assert row(conn, "hidden") == (0,)


def test_broken_toml_skipped_loudly_db_untouched(arch, capsys):
    root, conn = arch
    write(root, f"[videos.{YID}]\nhidden = true\n")
    overrides.apply(conn, root)
    write(root, "[videos\nbroken")
    assert overrides.apply(conn, root) is False
    err = capsys.readouterr().err
    assert "SKIPPED" in err and "previous overrides kept" in err
    assert row(conn, "hidden") == (1,)  # previous good state survives


def test_unknown_key_did_you_mean_skips_whole_file(arch, capsys):
    root, conn = arch
    write(root, f"[videos.{YID}]\nhiden = true\n")
    assert overrides.apply(conn, root) is False
    assert "did you mean 'hidden'" in capsys.readouterr().err
    assert row(conn, "hidden") == (0,)


def test_unknown_section_did_you_mean(arch, capsys):
    root, conn = arch
    write(root, "[video.x]\nhidden = true\n")
    assert overrides.apply(conn, root) is False
    assert "did you mean [videos]" in capsys.readouterr().err


def test_bad_date_named_precisely(arch, capsys):
    root, conn = arch
    write(root, f'[videos.{YID}]\ndate = "2024/03/02"\n')
    assert overrides.apply(conn, root) is False
    assert "date must be YYYY-MM-DD" in capsys.readouterr().err


def test_unknown_video_warns_and_stays_pending(arch, capsys):
    root, conn = arch
    write(root, "[videos.AAAAAAAAAAA]\nhidden = true\n")
    assert overrides.apply(conn, root) is True  # file is fine, entry just waits
    assert "1 video(s) not in the archive: " in capsys.readouterr().err
    conn.execute("INSERT INTO videos (youtube_id) VALUES ('AAAAAAAAAAA')")
    overrides.apply(conn, root)  # video appeared -> entry applies on next run
    assert conn.execute("SELECT hidden FROM videos WHERE youtube_id='AAAAAAAAAAA'"
                        ).fetchone() == (1,)


def test_noop_rerun_does_not_redirty(arch):
    root, conn = arch
    write(root, f"[videos.{YID}]\nhidden = true\n")
    overrides.apply(conn, root)
    conn.execute("UPDATE videos SET export_dirty=0")
    conn.commit()
    overrides.apply(conn, root)  # same file again -> no changes, no dirty churn
    assert row(conn, "export_dirty") == (0,)
