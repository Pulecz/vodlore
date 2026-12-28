"""archive.py - config load, root resolve, lock, init (M1)."""

import os
import tomllib

import pytest

from vodlore import archive, db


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
    with archive.Lock(tmp_path):
        assert (tmp_path / archive.LOCK_NAME).exists()
    assert not (tmp_path / archive.LOCK_NAME).exists()


def test_lock_held_by_live_pid_refuses(tmp_path):
    (tmp_path / archive.LOCK_NAME).write_text(str(os.getpid()))
    with pytest.raises(SystemExit, match="held by running pid"):
        with archive.Lock(tmp_path):
            pass


def test_lock_stale_pid_reacquires(tmp_path, capsys):
    (tmp_path / archive.LOCK_NAME).write_text("999999999")  # beyond pid_max
    with archive.Lock(tmp_path):
        assert (tmp_path / archive.LOCK_NAME).read_text() == str(os.getpid())
    assert "stale lock" in capsys.readouterr().err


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
