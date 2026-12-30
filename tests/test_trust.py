"""Whose archive this is, asked once on each computer (D-199), and what is checked also after a yes."""

import inspect
import os
import pty
import shutil
import sqlite3
import subprocess
import sys

import pytest

from tests.helpers import A, seed_archive
from tests.test_update import env, expect_video, flat  # noqa: F401  (fixture)
from vodlore import archive, cli, collections, db, export, fetch, trust


@pytest.fixture
def copied(env, tmp_path):  # noqa: F811
    """An ordinary archive that comes from another computer: (its folder, the yt-dlp that would be started)."""
    root, yt = env
    shutil.copytree(root, tmp_path / "copied")
    return tmp_path / "copied", yt


def tree(root):
    return {p.relative_to(root): (p.lstat().st_mtime_ns, p.is_file() and p.read_bytes()) for p in root.rglob("*")}


def says(monkeypatch, answer):
    """A person at a terminal who types this, or closes it (None). Returns what they were asked."""
    asked = []

    def typed(prompt):
        asked.append(prompt)
        if answer is None:
            raise EOFError
        return answer
    monkeypatch.setattr(trust, "_terminal", lambda: True)
    monkeypatch.setattr("builtins.input", typed)
    return asked


def test_an_archive_from_elsewhere_starts_nothing_before_a_yes(copied, monkeypatch, capsys):
    root, yt = copied
    before = tree(root)
    monkeypatch.setattr(trust, "_terminal", lambda: False)          # as a timer runs it
    with pytest.raises(SystemExit) as e:
        cli.main(["-C", str(root), "update"])
    assert str(e.value).startswith(f"This archive was not opened on this computer yet: {root}\n") and f"vodlore -C {root} trust" in str(e.value)
    for answer in ("no", "", "ja", None):
        says(monkeypatch, answer)
        with pytest.raises(SystemExit, match="Nothing was done"):
            cli.main(["-C", str(root), "update"])
    assert yt.calls() == [] and tree(root) == before and not trust.known(root)
    yt.expect(stdout=flat(A))
    expect_video(yt, root, A)
    asked = says(monkeypatch, " Yes ")
    capsys.readouterr()
    cli.main(["-C", str(root), "update"])
    assert "Is it yours, or from somebody you trust?" in capsys.readouterr().out and (root / "site/data/videos.json").exists()
    yt.expect(stdout=flat(A))
    cli.main(["-C", str(root), "update"])
    assert len(asked) == 1, "once"


def test_a_real_terminal(copied, tmp_path):
    """With its own standard input, as a person starts it."""
    root, yt = copied
    ours, theirs = pty.openpty()
    p = subprocess.Popen([sys.executable, "-m", "vodlore.cli", "-C", str(root), "index"], stdin=theirs, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    os.close(theirs)
    os.write(ours, b"yes\n")
    out, _ = p.communicate(timeout=30)
    os.close(ours)
    assert p.returncode == 0 and b"yes or no: " in out and trust.known(root), out


def test_what_reads_asks_nothing_and_every_other_command_does(copied, monkeypatch):
    root, _ = copied
    commands = {f for name, f in inspect.getmembers(cli, inspect.isfunction) if name.startswith("cmd_")}
    assert {f.__name__ for f in cli.READS} == {"cmd_init", "cmd_subs", "cmd_search", "cmd_status", "cmd_videos", "cmd_todo", "cmd_check", "cmd_serve",
                                               "cmd_takeout_suggest", "cmd_trust"} and cli.READS < commands, "a new command asks unless somebody says that it only reads"
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    for line in ("search bear", "status", "videos", "todo", "takeout suggest hotel"):
        cli.main(["-C", str(root), *line.split()])
    for line in ("discover", "fetch", "index", "export", "export --dry-run", "admin --no-browser", "setup --no-browser", "super bear", "serve --lan", "receive sync",
                 "receive setup --site https://example.org/", "geo import trip1 a.gpx", "translate", "listen", "pictures", "clips"):
        with pytest.raises(SystemExit, match="not opened on this computer yet"):
            cli.main(["-C", str(root), *line.split()])
    assert not trust.known(root)


def test_what_stands_out_is_said(copied, tmp_path, monkeypatch):
    root, _ = copied
    assert trust.stands_out(root) == [], "an ordinary one"
    (root / "vodlore.toml").write_text("[channel]\nurls = [\"https://example.org/a\", \"--exec=x\", \"http://example.org\"]\n[translate]\nurl = \"http://192.0.2.7:11434\"\n"
                                       "[ytdlp]\nextra_args = [\"--exec\", \"touch \\u001b[2J/tmp/x\"]\ncookies = \"secret-name.txt\"\n")
    (tmp_path / "elsewhere").mkdir()
    (root / "data/inside").symlink_to(root / "data/subs")
    for n in range(12):
        (root / f"data/out{n:02}").symlink_to("../../elsewhere")
    lines = trust.stands_out(root)
    assert lines[0] == "yt-dlp gets options of its settings, and some options start programs: ['--exec', 'touch \\x1b[2J/tmp/x']"
    assert lines[1] == "its settings name a file with cookies, and yt-dlp sends what stands in it"
    assert [x.split(": ")[1] for x in lines[2:5]] == ["--exec=x", "http://example.org", "http://192.0.2.7:11434"]
    assert lines[5] == f"a link that leads out of the folder: data/out00 leads to {tmp_path / 'elsewhere'}" and len(lines) == 16
    assert lines[-1] == "a link that leads out of the folder: 2 more" and not any("inside" in x or "secret-name" in x for x in lines)
    (root / "vodlore.toml").write_text("[channel\n")
    assert len(trust.stands_out(root)) == 11, "settings that can not be read hide nothing else"


def test_the_yes_lies_outside_and_is_of_one_place(copied, tmp_path, monkeypatch):
    root, _ = copied
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    cli.main(["-C", str(root), "trust"])
    assert trust.known(root)
    (tmp_path / "by-link").symlink_to(root)
    assert trust.known(tmp_path / "by-link"), "the same place by another name"
    shutil.copytree(root, tmp_path / "again")
    assert not trust.known(tmp_path / "again")
    cli.main(["-C", str(root), "trust", "--forget"])
    assert not trust.known(root)
    monkeypatch.setenv("XDG_STATE_HOME", "state")          # an archive could bring such a folder along
    assert trust._file(root).is_relative_to(os.path.expanduser("~/.local/state/vodlore"))


def test_a_yes_that_can_not_be_kept_is_told(copied, tmp_path, monkeypatch, capsys):
    root, _ = copied
    (tmp_path / "full").write_text("")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "full"))
    says(monkeypatch, "y")
    cli.main(["-C", str(root), "index"])
    assert "the next command asks again" in capsys.readouterr().err


def test_an_archive_made_here_is_ones_own_unless_a_link_was_there(tmp_path, capsys):
    assert trust.known(archive.init_archive(tmp_path / "mine"))
    (tmp_path / "theirs").mkdir()
    (tmp_path / "theirs/data").symlink_to(tmp_path)
    assert not trust.known(archive.init_archive(tmp_path / "theirs", force=True))


# --- also after a yes -------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["data/tr/../../../x.json", "data/words/../../x", "/etc/x", "data//x", "", "data/\0", "..", "data/tr/en/./x", None])
def test_no_name_of_the_database_leads_out_of_the_site(tmp_path, name):
    root, _, conn = seed_archive(tmp_path / "arch")
    w = export.Writer(conn, root / "site")
    for put in (lambda: w.emit(name, "x"), lambda: w.link(name, root / "vodlore.toml")):
        with pytest.raises(SystemExit, match="would lead out of site/"):
            put()
    conn.close()
    assert not (root / "site").exists() and not (tmp_path / "x.json").exists()


@pytest.mark.parametrize("change", ["UPDATE words SET slug='../../../../x' WHERE word='bear'", "UPDATE words SET slug='/../../x' WHERE word='bear'"])
def test_a_word_that_is_a_path_stops_the_export(tmp_path, change):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    conn.execute(change)
    conn.commit()
    with pytest.raises(SystemExit, match="would lead out of site/"):
        export.export(conn, cfg, root, full=True)
    conn.close()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["arch"] and not list(root.glob("x*"))


@pytest.mark.parametrize("yid", ["../../../abc", "aaaaaaaaaa/", "short", "aaaaaaaaaaa\0/../../x", "aaaaaaaaaa\u00e9", b"aaaaaaaaaaa/x", ""])
def test_an_id_that_is_none_stops_every_command(tmp_path, yid):
    root, _, conn = seed_archive(tmp_path / "arch")
    db.connect(root / "archive.db").close()
    conn.execute("INSERT INTO videos (youtube_id) VALUES (?)", (yid,))
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit, match="1 stream.s. with an id that YouTube does not give"):
        db.connect(root / "archive.db")


def test_an_address_is_never_an_option(env, monkeypatch):  # noqa: F811
    """yt-dlp takes everything after "--" as an address."""
    root, yt = env
    cfg, conn = archive.Config(urls=["--exec=x"], sleep_max=0.0, sleep_min=0.0, extra_args=["--quiet"]), db.connect(root / "archive.db")
    yt.expect(stdout=flat(A))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin))
    expect_video(yt, root, A)
    fetch.fetch(conn, cfg, root, ytdlp=str(yt.bin), sleeper=lambda s: None)
    yt.expect(stdout=flat(A))
    collections._playlist_candidates(conn, "--exec=x", False, str(yt.bin), cfg, 1)
    yt.expect(files={root / f"data/clips/{A}_1-3.mp4": "x"})
    fetch.fetch_clip(cfg, root, A, 1, 3, ytdlp=str(yt.bin))
    conn.close()
    assert len(yt.calls()) == 4 and all(c[-2] == "--" and "--quiet" in c[:-2] for c in yt.calls()), yt.calls()


def test_an_older_database_is_asked_too(tmp_path):
    conn = sqlite3.connect(tmp_path / "a.db")
    conn.executescript(db.MIGRATIONS[0])
    conn.execute("PRAGMA user_version = 1")
    conn.execute("INSERT INTO videos (youtube_id) VALUES ('../../x')")
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit, match="an id that YouTube does not give"):
        db.connect(tmp_path / "a.db")
