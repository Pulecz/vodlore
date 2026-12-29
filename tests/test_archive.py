"""archive.py - config load, root resolve, lock, init (M1)."""

import fcntl
import os
import shutil
import subprocess
import sys
import tomllib

import pytest

from tests.test_suggestions import MOMENT, send
from vodlore import admin, archive, cli, db, nights


# --- config ---------------------------------------------------------------

def write_cfg(tmp_path, text=""):
    p = tmp_path / "vodlore.toml"
    p.write_text(text, encoding="utf-8")
    return p


def test_config_defaults(tmp_path):
    cfg = archive.load_config(write_cfg(tmp_path))
    assert cfg.urls == [] and cfg.sub_lang == ".*-orig"
    assert cfg.collapse_gap == 0.5 and cfg.censor_token == "[censored]"
    assert cfg.sleep_min == 0.5 and cfg.sleep_max == 2.0
    assert cfg.retry_none_days == 14 and cfg.error_attempts == 5


def test_config_template_parses_to_defaults(tmp_path):
    cfg = archive.load_config(write_cfg(tmp_path, archive.CONFIG_TEMPLATE))
    assert cfg.collapse_gap == 0.5 and cfg.halt_after_consecutive_rate_limits == 3
    assert cfg.max_height == 1080


def test_config_clips_max_height(tmp_path):
    cfg = archive.load_config(write_cfg(tmp_path, "[clips]\nmax_height = 0\n"))
    assert cfg.max_height == 0


def test_config_unknown_key_did_you_mean(tmp_path, capsys):
    archive.load_config(write_cfg(tmp_path, "[ytdlp]\nslep_min = 1.0\n"))
    err = capsys.readouterr().err
    assert "unknown key ytdlp.slep_min" in err and "sleep_min" in err


def test_config_unknown_section_warns(tmp_path, capsys):
    archive.load_config(write_cfg(tmp_path, "[chanel]\nurls = []\n"))
    err = capsys.readouterr().err
    assert "unknown section [chanel]" in err and "channel" in err


def test_config_invalid_toml_names_file(tmp_path):
    with pytest.raises(SystemExit, match="invalid TOML"):
        archive.load_config(write_cfg(tmp_path, "urls = [\n"))


def test_config_swaps_inverted_sleep_window(tmp_path, capsys):
    cfg = archive.load_config(write_cfg(tmp_path, "[ytdlp]\nsleep_min = 3.0\nsleep_max = 1.0\n"))
    assert (cfg.sleep_min, cfg.sleep_max) == (1.0, 3.0)
    assert "sleep_min > sleep_max" in capsys.readouterr().err


# --- root resolve ----------------------------------------------------------

def test_find_root_requires_config(tmp_path):
    with pytest.raises(SystemExit, match="vodlore init"):
        archive.find_root(tmp_path)


def test_find_root_via_dash_c(tmp_path):
    write_cfg(tmp_path)
    assert archive.find_root(tmp_path) == tmp_path.resolve()


# --- lock -------------------------------------------------------------------

def test_lock_acquire_release(tmp_path):
    lock = archive.Lock(tmp_path)
    with lock:
        assert lock.path.read_text() == f"+{os.getpid()}" and archive.Lock(tmp_path).busy()
        with pytest.raises(SystemExit, match=f"held by running pid {os.getpid()}"), archive.Lock(tmp_path):
            pass
    assert lock.path.read_text() == "" and not lock.busy(), "the file stays, and says that nobody has it"
    with lock:
        pass


def test_a_killed_command_holds_nothing(tmp_path):
    """Its pid still stands in the file, and may belong to another program by now."""
    code = f"from vodlore import archive; import sys, time\nwith archive.Lock({str(tmp_path)!r}):\n  print(1, flush=True)\n  time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    try:
        assert p.stdout.readline() == b"1\n"
        with pytest.raises(SystemExit, match=f"held by running pid {p.pid}"), archive.Lock(tmp_path):
            pass
    finally:
        p.kill()
        p.wait()
        p.stdout.close()
    lock = archive.Lock(tmp_path)
    assert lock.path.read_text() == f"+{p.pid}"
    lock.path.write_text(f"+{os.getppid()}")                       # a pid that lives, of somebody else
    with lock:
        pass


def test_a_file_that_names_nobody_yet_is_no_dead_lock(tmp_path):
    """Between making the file and writing the pid the lock is held already."""
    path = tmp_path / archive.LOCK_NAME
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    with pytest.raises(SystemExit, match="held by another program"), archive.Lock(tmp_path):
        pass
    os.close(fd)
    with archive.Lock(tmp_path):
        assert path.exists()


def test_a_program_from_before_is_respected(tmp_path):
    path = tmp_path / archive.LOCK_NAME
    path.write_text(str(os.getppid()))                             # it made the file and has no flock
    with pytest.raises(SystemExit, match="held by running pid"), archive.Lock(tmp_path):
        pass
    path.write_text("999999999")                                   # beyond pid_max
    with archive.Lock(tmp_path) as lock:
        assert int(path.read_text()) == os.getpid() == lock.holder(), "the old one reads the number, too"


def test_a_lock_file_that_was_removed_is_not_held_by_two(tmp_path, monkeypatch):
    path, taken = tmp_path / archive.LOCK_NAME, []
    def flock(fd, how):
        taken.append(fd)
        if len(taken) == 1:                                        # removed between opening and locking
            path.rename(tmp_path / "aside")
    monkeypatch.setattr(archive.fcntl, "flock", flock)
    with archive.Lock(tmp_path):
        assert len(taken) == 2 and path.read_text() == f"+{os.getpid()}" and (tmp_path / "aside").read_text() == ""


def test_a_lock_that_is_a_link_is_not_followed(tmp_path):
    (tmp_path / "mine").write_text("text")
    (tmp_path / archive.LOCK_NAME).symlink_to(tmp_path / "mine")
    with pytest.raises(OSError), archive.Lock(tmp_path):
        pass
    assert (tmp_path / "mine").read_text() == "text"


# --- init --------------------------------------------------------------------

def test_init_creates_layout(tmp_path, capsys):
    root = archive.init_archive(tmp_path / "arch")
    for d in archive.DATA_DIRS:
        assert (root / d).is_dir()
    assert (root / ".gitignore").read_text() == archive.GITIGNORE
    with open(root / "vodlore.toml", "rb") as f:
        tomllib.load(f)  # template must be valid TOML
    conn = db.connect(root / "archive.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    conn.close()


def seen(root):
    """What another user of this computer could read below `root`, outside site/."""
    out = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.parts[0] != "site" and p.lstat().st_mode & 0o077:
            out.append(str(rel))
    return out


def test_only_the_site_is_for_others(tmp_path, monkeypatch, capsys):
    root = tmp_path / "arch"
    before = os.umask(0o022)
    try:
        cli.main(["init", str(root)])
        conn = db.connect(root / "archive.db")
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration) VALUES (?, \"A day\", \"2024-05-01\", 60)", ("a" * 11,))
        conn.commit()
        conn.close()
        with archive.private():
            desk = admin.Desk(root)
            desk.edits.make("A private place added", [("private", nights.FILE, [], [{"name": "home", "lat": 1.5, "lng": 2.5, "radius_km": 3}])])
            send(desk, MOMENT)
            desk.close()
            (root / "data/pictures").mkdir(exist_ok=True)
            (root / "data/pictures" / ("a" * 11 + ".jpg")).write_bytes(b"jpg")
        cli.main(["-C", str(root), "index"])
        cli.main(["-C", str(root), "export"])
        assert (root / "data/private.toml").exists() and os.umask(0o022) == 0o022, "it is put back"
        assert [p for p in seen(root) if not p.endswith(".jpg")] == []
        site = [p for p in (root / "site").rglob("*")]
        assert len(site) > 10 and all(p.stat().st_mode & 0o777 == (0o755 if p.is_dir() else 0o644) for p in site)
        assert root.stat().st_mode & 0o777 == 0o755, "a web server goes through it"
        assert (root / "data").stat().st_mode & 0o077 == 0, "so the picture in it is seen on the site alone"
        for p in (root / "archive.db", root / "vodlore.toml"):              # as an archive from before
            p.chmod(0o644)
        (root / "data").chmod(0o755)
        capsys.readouterr()
        cli.main(["-C", str(root), "status"])
        assert "other users of this computer could read archive.db, vodlore.toml, data" in capsys.readouterr().err
        assert not [p for p in seen(root) if not p.endswith(".jpg")]
        cli.main(["-C", str(root), "status"])
        assert "other users" not in capsys.readouterr().err
    finally:
        os.umask(before)


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_no_private_place_gets_into_a_commit(tmp_path):
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout
    root = archive.init_archive(tmp_path / "arch")
    (root / "data/suggestions").mkdir()
    names = ["data/private.toml", "data/desk.json", "data/suggestions/a.json"]
    for name in names:
        (root / name).write_text("x", encoding="utf-8")
    assert archive.git_tells(root) == []
    git("init", "-q")
    git("add", "-A")
    assert "vodlore.toml" in git("ls-files").split() and not set(names) & set(git("ls-files").split())
    assert archive.git_tells(root) == []
    old = "\n".join(x for x in archive.GITIGNORE.splitlines() if x not in archive.PRIVATE)
    (root / ".gitignore").write_text(old, encoding="utf-8")                 # as `init` wrote it before
    (one,) = archive.git_tells(root)
    assert "each on a line of its own" in one and all(p in one for p in archive.PRIVATE)
    for version in ("2", "4"):
        git("add", "-A")
        git("update-index", "--index-version", version)
        held, _ = archive.git_tells(root)
        assert "git rm -r --cached data/private.toml data/desk.json data/suggestions " in held
    git("rm", "-r", "-q", "--cached", "data/private.toml", "data/desk.json", "data/suggestions")
    assert len(archive.git_tells(root)) == 1


def test_init_refuses_nonempty_without_force(tmp_path):
    (tmp_path / "junk.txt").write_text("x")
    with pytest.raises(SystemExit, match="--force"):
        archive.init_archive(tmp_path)
    archive.init_archive(tmp_path, force=True)  # with force it proceeds


def test_init_never_overwrites_existing_archive(tmp_path):
    archive.init_archive(tmp_path / "a")
    with pytest.raises(SystemExit, match="already an archive"):
        archive.init_archive(tmp_path / "a", force=True)


def test_init_keeps_existing_gitignore(tmp_path):
    d = tmp_path / "a"
    d.mkdir()
    (d / ".gitignore").write_text("mine\n")
    archive.init_archive(d, force=True)
    assert (d / ".gitignore").read_text() == "mine\n"


def test_init_no_fts(tmp_path):
    root = archive.init_archive(tmp_path / "a", fts=False)
    conn = db.connect(root / "archive.db")
    assert not db.has_fts(conn)
    conn.close()


def test_config_cookies_resolves_against_archive_root(tmp_path):
    cfg = archive.load_config(write_cfg(tmp_path, '[ytdlp]\ncookies = "cookies.txt"\n'))
    assert cfg.cookies == (tmp_path / "cookies.txt").resolve()


def test_config_cookies_default_off(tmp_path):
    assert archive.load_config(write_cfg(tmp_path)).cookies is None


def test_a_key_of_the_site_that_is_written_wrong_is_said(tmp_path, capsys):
    (tmp_path / "vodlore.toml").write_text("[site]\ntitle = \"x\"\nhold_word = [\"cabin\"]\n")
    archive.load_config(tmp_path / "vodlore.toml")
    err = capsys.readouterr().err
    assert "unknown key site.hold_word" in err and "site.hold_words" in err and "site.title" not in err
