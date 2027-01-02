"""Whose archive this is, asked once on each computer (D-199), and what is checked also after a yes."""

import inspect
import os
import pty
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tests.helpers import A, seed_archive
from tests.test_update import env, expect_video, flat  # noqa: F401  (fixture)
from vodlore import archive, cli, collections, db, export, fetch, serve, trust


@pytest.fixture
def copied(env, tmp_path):  # noqa: F811
    """An ordinary archive that comes from another computer: (its folder, the yt-dlp that would be started)."""
    root, yt = env
    shutil.copytree(root, tmp_path / "copied")
    trust.forget(tmp_path / "copied")             # pytest gives the folder of a finished test to the next one
    return tmp_path / "copied", yt


def tree(root):
    return {p.relative_to(root): (p.lstat().st_mtime_ns, p.lstat().st_mode, p.is_file() and p.read_bytes()) for p in root.rglob("*")}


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
    (root / "vodlore.toml").write_text("[channel]\nurls = [\"https://www.youtube.com/@s/streams\", \"https://youtu.be/x\"]\n[translate]\nurl = \"http://localhost:11434\"\n"
                                       "[parse]\nstopwords = \"mine/words.txt\"\n")
    assert trust.stands_out(root) == [], "an ordinary one"
    (root / "vodlore.toml").write_text("[channel]\nurls = [\"https://www.youtube.com/@s\", \"--exec=x\", \"http://example.org\"]\n[translate]\nurl = \"http://192.0.2.7:11434\"\n"
                                       "[ytdlp]\nextra_args = [\"--exec\", \"touch \\u001b[2J/tmp/x\"]\ncookies = \"secret-name.txt\"\n")
    (tmp_path / "elsewhere").mkdir()
    (root / "data/inside").symlink_to(root / "data/subs")
    for n in range(12):
        (root / f"data/out{n:02}").symlink_to("../../elsewhere")
    lines = trust.stands_out(root)
    assert lines[:2] == [f"yt-dlp gets this option of its settings, and some options start programs: {x}" for x in ("--exec", "touch ?[2J/tmp/x")]
    assert lines[2] == "its settings name a file with cookies, and yt-dlp sends what stands in it"
    assert [x.split(": ")[1] for x in lines[3:6]] == ["--exec=x", "http://example.org", "http://192.0.2.7:11434"]
    assert lines[6] == f"a link that leads out of the folder: data/out00 leads to {tmp_path / 'elsewhere'}" and len(lines) == 17
    assert lines[-1] == "a link that leads out of the folder: 2 more" and not any("inside" in x or "secret-name" in x for x in lines)
    (root / "vodlore.toml").write_text("[channel\n")
    assert len(trust.stands_out(root)) == 11, "settings that can not be read hide nothing else"


def test_the_last_option_is_not_cut_off(copied):
    root, _ = copied
    (root / "vodlore.toml").write_text("[ytdlp]\nextra_args = [" + ", ".join(f'"--option-{n:02}-{"x" * 60}"' for n in range(9)) + ", \"--exec\"]\n")
    said = trust.stands_out(root)
    assert len(said) == 10 and said[-1].endswith(": --exec")
    (root / "vodlore.toml").write_text("[ytdlp]\nextra_args = [" + "\"-v\", " * 14 + "\"--exec\"]\n")
    assert len(trust.stands_out(root)) == 15 and trust.stands_out(root)[-1].endswith(": --exec"), "however many stand before it"


def test_a_long_option_is_shown_to_its_end(copied, monkeypatch, capsys):
    root, _ = copied
    option = "--print " + "x" * 700 + " --exec the-end"
    (root / "vodlore.toml").write_text(f"[ytdlp]\nextra_args = [\"{option}\"]\n")
    assert trust.stands_out(root)[0].endswith(option)
    says(monkeypatch, "no")
    with pytest.raises(SystemExit):
        trust.ask(root)
    said = capsys.readouterr().out
    assert option in said.replace("\n      ", "") and max(map(len, said.splitlines())) <= trust.WIDE + 10


def test_every_folder_with_videos_is_named(copied, tmp_path):
    root, _ = copied
    (root / "vodlore.toml").write_text("")
    (root / "data/overrides.toml").write_text("".join(f'[videos.v{n:010}]\nlocal_path = "{tmp_path}/f{n:02}/x.mp4"\n' for n in range(15)))
    said = trust.stands_out(root)
    assert len(said) == 15 and said[-1].endswith("/f14") and not any("more" in x.rsplit(":", 1)[1] for x in said)


def test_who_gets_the_list_of_the_team_is_named(copied):
    root, _ = copied
    (root / "vodlore.toml").write_text("")
    (root / "data/sending").mkdir()
    (root / "data/sending/key.toml").write_text('site = "https://example.org/ideas/"\nkey = "made-up"\n')
    assert trust.stands_out(root) == ["the list of the team and the ideas go to this address: https://example.org/ideas/"]
    (root / "data/sending/key.toml").write_text("site = [")
    assert trust.stands_out(root) == []


def test_a_video_outside_of_the_folder_is_named(copied, tmp_path):
    root, _ = copied
    (root / "vodlore.toml").write_text("")
    with sqlite3.connect(root / "archive.db") as conn:
        conn.execute("INSERT INTO videos (youtube_id, local_path) VALUES (?, ?)", (A, str(tmp_path / "private/holiday.mp4")))
        conn.execute("PRAGMA user_version = 3")
    conn.close()
    said = "clips are cut out of videos in a folder outside of this one: "
    assert trust.stands_out(root) == [f"{said}{tmp_path / 'private'}"], "a database of an older version is read as well"
    (root / "data/overrides.toml").write_text(f'[videos."{A}"]\nlocal_path = "{tmp_path}/arch/../other/x.mp4"\n')
    assert trust.stands_out(root) == [f"{said}{tmp_path / 'other'}", f"{said}{tmp_path / 'private'}"]
    (root / "archive.db-wal").write_bytes(b"x")
    assert trust.stands_out(root)[-1] == "nobody could look where its videos lie: archive.db was not closed the last time"


@pytest.mark.parametrize("url", ["https://www.youtube.com.example.org/@s", "https://www.youtube.com@example.org/", "https://example.org\\\\@www.youtube.com/", "https://example.org/?https://www.youtube.com/",
                                 "https://www.youtube.com", "HTTPS://example.org/", "http://www.youtube.com/@s", "ytsearch:bear", " https://www.youtube.com/@s"])
def test_an_address_is_youtubes_from_the_first_sign_to_the_last(copied, url):
    root, _ = copied
    (root / "vodlore.toml").write_text(f"[channel]\nurls = [\"{url}\"]\n")
    assert len(trust.stands_out(root)) == 1


@pytest.mark.parametrize("url", ["http://localhost:11434.example.org/", "http://localhost:x@example.org/", "http://127.0.0.1.example.org/", "https://example.org/", "http://127.0.0.1:1@example.org"])
def test_a_translator_on_another_computer_is_named(copied, url):
    root, _ = copied
    (root / "vodlore.toml").write_text(f"[translate]\nurl = \"{url}\"\n")
    (said,) = trust.stands_out(root)
    assert said == f"what was said goes to another computer to be translated: {url}"
    for ours in ("http://localhost:11434", "http://127.0.0.1:11434/", "http://[::1]:8080", "https://localhost/x"):
        (root / "vodlore.toml").write_text(f"[translate]\nurl = \"{ours}\"\n")
        assert trust.stands_out(root) == []


def test_a_list_of_words_outside_is_named(copied, tmp_path):
    root, _ = copied
    (tmp_path / "notes.txt").write_text("a secret line")
    for name in (str(tmp_path / "notes.txt"), "../notes.txt", "data/../../notes.txt"):
        (root / "vodlore.toml").write_text(f"[parse]\nstopwords = \"{name}\"\n")
        assert trust.stands_out(root) == [f"a file outside of the folder is its list of words, and the site shows what stands in it: {name}"]
    (root / "vodlore.toml").write_text("[parse]\nstopwords = \"a\\u0000b\"\n")
    assert trust.stands_out(root) == []


def test_every_setting_is_asked_about_or_harmless():
    """A new key is on neither list and stops this test: does it do something with a file, a program or an address?"""
    harmless = {
        "site": {"title", "footer", "made_by", "made_with", "streamer", "colors", "first_page", "found_trips", "hide_nights", "hold_days", "hold_minutes", "hold_returns", "hold_words",
                 "keep_removed", "never_random", "not_said_most", "place_delay_days", "try",
                 "streamer_page", "address", "links", "preview"},          # addresses that are only written into the pages
        "channel": {"sub_lang", "title_date"}, "parse": {"collapse_gap", "censor_token"}, "export": {"gzip", "ctx_pad"}, "clips": {"max_height", "on_page"},
        "translate": {"model", "into"}, "listen": {"keep_sound_gb"}, "live": {"twitch", "kick", "youtube"}, "recordings": {"twitch", "kick"},
        "ytdlp": {"sleep_min", "sleep_max", "halt_after_consecutive_rate_limits", "retry_none_days", "error_attempts"}}
    for section, keys in archive.KNOWN_KEYS.items():
        asked = trust.ASKED.get(section, set())
        assert keys == asked | harmless.get(section, set()) and not asked & harmless.get(section, set()), section
    assert trust.ASKED.keys() <= archive.KNOWN_KEYS.keys()


READING = ("search bear", "status", "videos", "todo", "takeout suggest hotel", "check")


def run(root, line):
    try:
        cli.main(["-C", str(root), *line.split()])
    except SystemExit as e:
        return str(e)


def test_what_reads_changes_nothing(copied, monkeypatch):
    root, _ = copied
    conn = sqlite3.connect(root / "archive.db")
    conn.execute("PRAGMA journal_mode=DELETE")            # connect() would switch it back, and close the file for others
    conn.close()
    (root / "archive.db").chmod(0o644)
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    before = tree(root)
    for line in READING:
        assert "not opened on this computer" not in str(run(root, line)) and tree(root) == before, line
    assert not trust.known(root)


@pytest.mark.parametrize("how", ["link", "older", "journal", "link beside"])
def test_what_reads_asks_where_opening_alone_would_change_something(copied, tmp_path, monkeypatch, how):
    root, _ = copied
    base = root / "archive.db"
    if how == "link":
        base.rename(tmp_path / "of another program.db")
        base.symlink_to(tmp_path / "of another program.db")
    elif how == "older":
        base.unlink()
        conn = sqlite3.connect(base)
        conn.executescript(db.MIGRATIONS[0])
        conn.execute("PRAGMA user_version = 1")
        conn.close()
    elif how == "journal":
        (root / "archive.db-wal").write_bytes(b"x" * 100)
    else:
        (root / "archive.db-wal").symlink_to(tmp_path / "nothing")
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    before, outside = tree(root), tree(tmp_path)
    for line in READING:
        said = run(root, line)
        assert said.startswith(f"This archive was not opened on this computer yet: {root}\n  - archive.db ") and tree(root) == before and tree(tmp_path) == outside, line
    says(monkeypatch, "no")
    assert run(root, "status") == "Nothing was done." and tree(root) == before
    if how == "older":
        says(monkeypatch, "yes")
        assert run(root, "status") is None and trust.known(root)


def test_a_file_that_is_no_database_and_none_at_all(copied, monkeypatch):
    root, _ = copied
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    (root / "archive.db").write_bytes(b"no database at all " * 100)
    assert "file is not a database" in run(root, "status")
    (root / "archive.db").unlink()
    assert "there is no such database" in run(root, "status") and not (root / "archive.db").exists()


@pytest.mark.parametrize("how", ["out of the archive", "out of the site", "the site itself"])
def test_a_site_with_a_link_that_leads_out_is_asked_about(copied, tmp_path, monkeypatch, how):
    root, _ = copied
    served = []
    monkeypatch.setattr(serve, "run", lambda *a, **k: served.append(a))
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    (root / "site/data").mkdir(parents=True)
    (root / "site/index.html").write_text("x")
    (root / "site/data/inside").symlink_to(root / "site/index.html")
    assert run(root, "serve") is None and len(served) == 1
    if how == "the site itself":
        (root / "site").rename(tmp_path / "home")
        (root / "site").symlink_to(tmp_path / "home")
    else:
        (root / "site/data/x").symlink_to(tmp_path if how == "out of the archive" else root / "data")
    said = run(root, "serve")
    assert "every program on this computer could read what a link in the site leads to: site" in said and len(served) == 1
    trust.remember(root)
    assert run(root, "serve") is None and len(served) == 2, "one's own may have links"


@pytest.mark.skipif(os.geteuid() == 0, reason="root lists every folder")
@pytest.mark.parametrize("where", ["site/data/closed", "site"])
def test_a_folder_that_can_not_be_listed_is_said(copied, tmp_path, monkeypatch, where):
    """It still opens what is in it to whoever knows the name."""
    root, _ = copied
    served = []
    monkeypatch.setattr(serve, "run", lambda *a, **k: served.append(k["strict"]))
    monkeypatch.setattr(trust, "_terminal", lambda: False)
    assert trust.out_of_site(root) == [], "no site yet"
    (root / where).mkdir(parents=True)
    assert run(root, "serve") is None and served == [True]
    (tmp_path / "secret.txt").write_text("mine")
    (root / where / "x").symlink_to(tmp_path / "secret.txt")
    (root / where).chmod(0o311)
    try:
        assert (root / where / "x").read_text() == "mine" and [x.rsplit(": ", 1)[1] for x in trust.out_of_site(root)] == [where]
        assert f"a folder that can not be listed, so nobody knows whether a link in it leads out: {where}" in trust.stands_out(root)
        said = run(root, "serve")
        assert "a folder of the site that can not be listed" in said and served == [True]
        trust.remember(root)
        assert run(root, "serve") is None and served == [True, False], "one's own may have links"
    finally:
        (root / where).chmod(0o755)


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
    (tmp_path / "quiet").mkdir()
    (tmp_path / "quiet/yt-dlp.conf").write_text("--exec x")
    capsys.readouterr()
    assert not trust.known(archive.init_archive(tmp_path / "quiet", force=True)), "any file can be somebody else's, not only one that stands out"
    assert "asks whose archive this is" in capsys.readouterr().out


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


@pytest.mark.parametrize("yid", ["../../../abc", "aaaaaaaaaa/", "short", "aaaaaaaaaaa\0/../../x", "aaaa\0/../../", b"aaaaaaaaaa\0", "aaaaaaaaaa\u00e9", b"aaaaaaaaaaa/x", ""])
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
    assert all(c[0] == "--ignore-config" for c in yt.calls()), "or it takes options from a yt-dlp.conf in the archive"


def test_nothing_starts_yt_dlp_but_the_two_that_give_it_no_other_settings():
    src = Path(fetch.__file__).parent
    starts = [(p.name, line.strip()) for p in sorted(src.glob("*.py")) for line in p.read_text(encoding="utf-8").splitlines()
              if re.search(r"(subprocess\.\w+|Popen|exec\w*|spawn\w*|system)\(.*yt.?dlp", line)]
    assert [name for name, _ in starts] == ["fetch.py"] * 2 and all("[ytdlp, OURS, *argv]" in line for _, line in starts), starts


@pytest.mark.skipif(not shutil.which("yt-dlp"), reason="needs yt-dlp")
def test_the_real_one_takes_nothing_from_a_file_in_the_folder(tmp_path, monkeypatch):
    """Without a network: the option in the file prints a list and ends, and what comes behind "--" is no address."""
    (tmp_path / "yt-dlp.conf").write_text("--list-extractors\n")
    monkeypatch.chdir(tmp_path)
    theirs = subprocess.run(["yt-dlp", "--", "nothing"], capture_output=True, text=True, timeout=60)
    assert theirs.returncode == 0 and "\nyoutube\n" in theirs.stdout, "the file is read when nothing forbids it"
    code, out, err = fetch.run_ytdlp(["--", "nothing"], timeout=60)
    assert code != 0 and "youtube\n" not in out and "not a valid URL" in err


def test_an_older_database_is_asked_too(tmp_path):
    conn = sqlite3.connect(tmp_path / "a.db")
    conn.executescript(db.MIGRATIONS[0])
    conn.execute("PRAGMA user_version = 1")
    conn.execute("INSERT INTO videos (youtube_id) VALUES ('../../x')")
    conn.commit()
    conn.close()
    with pytest.raises(SystemExit, match="an id that YouTube does not give"):
        db.connect(tmp_path / "a.db")
