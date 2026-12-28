"""moments.py - chosen moments: the links people paste, what the file says, what the site gets
(T-042, D-106, D-107)."""

import io
import json
import tomllib

import pytest

from tests.helpers import A, B, C, seed_archive
from tests.test_geo import write
from vodlore import cli, db, export, moments


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = {"place_delay_days": 0}
    yield root, cfg, conn
    conn.close()


def link(yid, t):
    return f"https://youtu.be/{yid}?t={t}"


def on_site(root):
    p = root / "site/data/moments.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


@pytest.mark.parametrize("text,t", [
    (f"https://youtu.be/{A}?t=3765", 3765), (f"https://youtu.be/{A}?si=x&t=3765s", 3765),
    (f"https://www.youtube.com/watch?v={A}&t=1h2m45s", 3765), (f"https://m.youtube.com/watch?t=9&v={A}", 9),
    (f"https://www.youtube.com/live/{A}?t=2m", 120), (f"https://www.youtube.com/watch?v={A}#t=1:02:45", 3765),
    (f"https://www.youtube-nocookie.com/embed/{A}?start=77", 77)])
def test_links_with_a_time(text, t):
    assert moments.parse_link(text) == (A, t)


@pytest.mark.parametrize("text,says", [
    (f"https://youtu.be/{A}", "no time in the link"), ("https://example.org/x?t=3", "not a YouTube link"),
    ("https://youtu.be/short?t=3", "no video in the link"), (f"https://youtu.be/{A}?t=soon", "a time looks like"),
    ("just words", "not a YouTube link")])
def test_links_that_do_not_do(text, says):
    with pytest.raises(ValueError, match=says):
        moments.parse_link(text)


def test_add_writes_a_block_that_reads_back(arch, capsys):
    root, cfg, conn = arch
    nasty = 'The "wrong" bus \\ $(twice)\t'
    assert moments.add(conn, root, [(link(A, 65), nasty)], tags=["fails", "food"], start=True, clip=20) == 1
    raw = tomllib.loads((root / moments.FILE).read_text(encoding="utf-8"))
    assert raw == {"moment": [{"video": A, "t": "0:01:05", "title": 'The "wrong" bus \\ $(twice)',
                               "tags": ["fails", "food"], "start": True, "clip": 20}]}
    assert conn.execute("SELECT * FROM moments").fetchall() == [
        (1, 65, 'The "wrong" bus \\ $(twice)', '["fails", "food"]', 1, 20)]
    before = (root / moments.FILE).read_text(encoding="utf-8")
    assert moments.add(conn, root, [(link(A, 65), "again")]) == 0
    assert moments.add(conn, root, [(link(B, 5), "later")], dry=True) == 1
    assert (root / moments.FILE).read_text(encoding="utf-8") == before


@pytest.mark.parametrize("item,says", [
    (("https://youtu.be/ZZZZZZZZZZZ?t=3", "x"), "not in the archive"), ((link(A, 3), " "), "give it a title"),
    ((link(A, 3600), "x"), "after the end"), ((link(A, 11), "x"), "taken out"), (("nonsense", "x"), "not a YouTube link")])
def test_add_checks_everything_before_it_writes(arch, item, says):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET cuts='[[10, 20]]' WHERE id=1")
    with pytest.raises(SystemExit, match=says):
        moments.add(conn, root, [(link(B, 2), "good"), item])
    assert not (root / moments.FILE).exists()


@pytest.mark.parametrize("text,says", [
    ('[[moment]]\nvideo = "x"\n', "11-letter"), (f'[[moment]]\nvideo = "{A}"\nt = "later"\ntitle = "x"\n', "a time looks"),
    (f'[[moment]]\nvideo = "{A}"\nt = 3\n', "needs a title"), (f'[[moment]]\nvideo = "{A}"\nt = 3\ntitel = "x"\n', "did you mean 'title'"),
    (f'[[moment]]\nvideo = "{A}"\nt = 3\ntitle = "x"\ntags = "food"\n', "tags look like"),
    (f'[[moment]]\nvideo = "{A}"\nt = 3\ntitle = "x"\nclip = 90\n', "from 1 to 60"),
    (f'[moment]\nvideo = "{A}"\n', "two brackets")])
def test_a_broken_file_keeps_the_last_good_moments(arch, capsys, text, says):
    root, cfg, conn = arch
    moments.add(conn, root, [(link(A, 3), "kept")])
    write(root / moments.FILE, text)
    assert moments.apply(conn, root) is False and says in capsys.readouterr().err
    assert conn.execute("SELECT title FROM moments").fetchall() == [("kept",)]
    with pytest.raises(SystemExit, match="fix the file first"):
        moments.add(conn, root, [(link(A, 4), "x")])


def test_a_line_left_open_by_hand_is_closed_first(arch):
    root, cfg, conn = arch
    write(root / moments.FILE, f'[[moment]]\nvideo = "{A}"\nt = 3\ntitle = "by hand"')
    moments.add(conn, root, [(link(A, 4), "by command")])
    assert [m["title"] for m in moments.read(root).values()] == ["by hand", "by command"]


def test_the_site_gets_what_may_be_shown(arch):
    root, cfg, conn = arch
    moments.add(conn, root, [(link(A, 3), "hello"), (link(C, 7), "old one")], tags=["food"])
    moments.add(conn, root, [(link(B, 5), "Old Bear waves")], start=True)
    export.export(conn, cfg, root)
    assert on_site(root) == [{"v": 2, "t": 5, "title": "Old Bear waves", "start": 1},
                             {"v": 1, "t": 3, "title": "hello", "tags": ["food"]},
                             {"v": 3, "t": 7, "title": "old one", "tags": ["food"]}], "newest stream first"
    assert json.loads((root / "site/data/meta.json").read_text())["moments"] == 3
    conn.execute("INSERT INTO blocked_words VALUES ('bear')")
    conn.execute("UPDATE videos SET cuts='[[0, 10]]', taken_out='x' WHERE id=1")
    conn.execute("UPDATE videos SET yt_removed_at=5 WHERE id=3")
    db.apply_visibility(conn, cfg)
    assert moments.build(conn) == [{"v": 2, "t": 5, "title": "Old waves", "start": 1}], (
        "a blocked word, a cut minute, a removed stream")
    cfg.site = {"keep_removed": True}
    db.apply_visibility(conn, cfg)
    assert [m["v"] for m in moments.build(conn)] == [2, 3]
    assert [m["v"] for m in moments.build(conn, waiting={2})] == [3], "a fresh stream waits"


def test_no_moment_no_file(arch):
    root, cfg, conn = arch
    moments.add(conn, root, [(link(A, 3), "hello")])
    export.export(conn, cfg, root)
    write(root / moments.FILE, "")
    moments.apply(conn, root)
    assert export.diary_pending(conn, root / "site", None), "update sees the edited file"
    export.export(conn, cfg, root)
    assert not (root / "site/data/moments.json").exists()
    assert "moments" not in json.loads((root / "site/data/meta.json").read_text())


def test_the_command_takes_a_link_or_pasted_lines(arch, monkeypatch, capsys):
    root, cfg, conn = arch
    cli.main(["-C", str(root), "moments", "add", link(A, 3), "hello", "--tag", "food", "--tag", "people"])
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{link(B, 5)} Bear & `friends`\n\n  {link(C, 7)}\tLate\n"))
    cli.main(["-C", str(root), "moments", "add"])
    assert conn.execute("SELECT video_id, title, tags FROM moments").fetchall() == [
        (1, "hello", '["food", "people"]'), (2, "Bear & `friends`", "[]"), (3, "Late", "[]")]
