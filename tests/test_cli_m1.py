"""M1 end-to-end through the real CLI (fake yt-dlp on PATH) + report filters."""

import json
import os

import pytest

from tests.helpers import FakeYtdlp
from vodlore import archive, cli, db, report

NOW = 1_700_000_000  # 2023-11-14 UTC


def flat(*entries):
    return "".join(json.dumps(e) + "\n" for e in entries)


CONFIG = """\
[channel]
urls = ["https://www.youtube.com/@s/streams"]

[ytdlp]
sleep_max = 0.0   # tests: no pacing sleeps
"""


def test_end_to_end_init_discover_fetch_status_videos_check(tmp_path, monkeypatch, capsys):
    yt = FakeYtdlp(tmp_path)
    monkeypatch.setenv("PATH", str(yt.bin.parent) + os.pathsep + os.environ["PATH"])
    root = tmp_path / "arch"

    cli.main(["init", str(root)])
    (root / "vodlore.toml").write_text(CONFIG)

    a, b = "A" * 11, "B" * 11
    yt.expect(stdout=flat({"id": a, "title": "DAY 1 KOREA"}, {"id": b, "title": "chat qna"}))
    cli.main(["-C", str(root), "discover"])

    def ok(yid, title, subs):
        files = {root / "data" / "info" / f"{yid}.info.json": json.dumps(
            {"id": yid, "title": title, "release_timestamp": NOW,
             "chapters": [{"start_time": 5.0, "title": "airport arrival"}]})}
        if subs:
            files[root / "data" / "subs" / f"{yid}.en.json3"] = '{"events": []}'
        yt.expect(files=files)

    ok(a, "DAY 1 KOREA", subs=True)
    ok(b, "chat qna", subs=False)
    cli.main(["-C", str(root), "fetch"])

    (root / "data" / "overrides.toml").write_text(f"[videos.{b}]\nhidden = true\n")
    cli.main(["-C", str(root), "fetch"])  # empty batch; applies overrides

    capsys.readouterr()
    cli.main(["-C", str(root), "status"])
    out = capsys.readouterr().out
    assert "2 total" in out and "1 hidden" in out
    assert "1 fetched" in out and "1 none" in out and "2 stream" in out

    cli.main(["-C", str(root), "videos", "--title", "korea", "--year", "2023"])
    cap = capsys.readouterr()
    assert "DAY 1 KOREA" in cap.out and "chat qna" not in cap.out
    assert "1 video(s)" in cap.err

    # chapter titles are part of the title axis
    cli.main(["-C", str(root), "videos", "--title", "airport"])
    assert "DAY 1 KOREA" in capsys.readouterr().out

    yt.expect(stdout="2026.01.01\n")  # check probes `yt-dlp --version`
    with pytest.raises(SystemExit) as e:
        cli.main(["-C", str(root), "check"])
    assert e.value.code in (None, 0)
    assert "all good" in capsys.readouterr().out


@pytest.fixture
def arch(tmp_path):
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")
    rows = [("A" * 11, "seoul walk", "2024-03-01", None, 0),
            ("B" * 11, "tokyo walk", "2024-03-05", None, 0),
            ("C" * 11, "old vod", "2019-06-01", None, 1),
            ("D" * 11, "no date yet", None, "2024-03-02", 0)]
    for yid, t, date, override, hidden in rows:
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, date_override, "
                     "hidden) VALUES (?,?,?,?,?)", (yid, t, date, override, hidden))
    conn.commit()
    yield root, conn
    conn.close()


def test_videos_date_range_uses_effective_date(arch, capsys):
    root, conn = arch
    assert report.videos(conn, date_range="2024-03-01..2024-03-04") == 2
    out = capsys.readouterr().out          # D matches via its date OVERRIDE
    assert "seoul walk" in out and "no date yet" in out and "tokyo" not in out


def test_videos_undated_and_hidden_marker(arch, capsys):
    root, conn = arch
    assert report.videos(conn, undated=False, year=2019) == 1
    assert " H " in capsys.readouterr().out  # hidden rows listed, marked
    assert report.videos(conn, undated=True) == 0  # D has an override date


def test_videos_bad_range_names_format(arch):
    root, conn = arch
    with pytest.raises(SystemExit, match="A..B"):
        report.videos(conn, date_range="2024-03-01")


def test_todo_groups_by_month_and_respects_reviewed(arch, capsys):
    root, conn = arch
    conn.execute("UPDATE videos SET reviewed=1 WHERE youtube_id=?", ("B" * 11,))
    conn.execute("INSERT INTO collections (slug) VALUES ('t')")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) "
                 "SELECT id, 1 FROM videos WHERE youtube_id=?", ("A" * 11,))
    conn.commit()
    # A in collection, B reviewed, C hidden -> only D remains (override date 2024-03)
    assert report.todo(conn) == 1
    out = capsys.readouterr().out
    assert "2024-03  (1 unreviewed)" in out and "no date yet" in out
    assert report.todo(conn, year=2019) == 0  # C is hidden, not todo


def test_status_curation_stats(arch, capsys):
    root, conn = arch
    conn.execute("INSERT INTO collections (slug, kind) VALUES ('t', 'trip')")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) "
                 "SELECT id, 1 FROM videos WHERE youtube_id=?", ("A" * 11,))
    conn.commit()
    report.status(conn)
    out = capsys.readouterr().out
    assert "1 trips + 0 tags; 1 in collections" in out
    assert "todo by year:" in out and "2024: 2" in out


def test_check_reports_broken_overrides_as_failure(arch, capsys):
    root, conn = arch
    (root / "data" / "overrides.toml").write_text("[videos.x]\nbogus = 1\n")
    assert report.check(root) >= 1
    assert "FAIL  overrides.toml" in capsys.readouterr().out


def test_check_cookies_states(arch, capsys):
    root, conn = arch
    ck = root / "cookies.txt"
    cfg = archive.Config(cookies=ck)
    assert report.check(root, cfg) >= 1                       # missing file
    assert "cookies" in capsys.readouterr().out
    ck.write_text('[{"name": "SID", "value": "x"}]')          # the classic mistake
    assert report.check(root, cfg) >= 1
    assert "JSON export" in capsys.readouterr().out
    ck.write_text(".youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n")  # header missing
    assert report.check(root, cfg) >= 1
    assert "header" in capsys.readouterr().out
    ck.write_text("# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tx\n")
    ck.chmod(0o644)                                           # valid, loose mode -> warn only
    assert report.check(root, cfg) == 0
    assert "chmod 600" in capsys.readouterr().out
    ck.chmod(0o600)
    assert report.check(root, cfg) == 0
    assert "ok    cookies" in capsys.readouterr().out


def test_check_warns_on_fixed_sub_lang(arch, capsys):
    root, conn = arch
    assert report.check(root, archive.Config(sub_lang="en")) == 0  # warn, not fail
    out = capsys.readouterr().out
    assert "WARN  sub_lang" in out and ".*-orig" in out
    report.check(root, archive.Config())
    assert "WARN  sub_lang" not in capsys.readouterr().out


def test_status_counts_title_dates(arch, capsys):
    root, conn = arch
    conn.execute("INSERT INTO videos (youtube_id, title) VALUES (?, ?)",
                 ("T" * 11, "2017 05 14 - Lake walk"))
    conn.commit()
    db.apply_title_dates(conn, archive.Config(), root)
    report.status(conn)
    assert "1 title," in capsys.readouterr().out
