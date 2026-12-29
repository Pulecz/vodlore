"""`vodlore listen` (T-069, D-133) with a made-up yt-dlp and a made-up vid2text."""

import json
import shutil
import sys
from collections import namedtuple

import pytest

from tests.helpers import A, FakeYtdlp, seed_archive, write_srt
from vodlore import archive, cli, export, fetch, indexer, listen, report, settle, sounds

D, E, F = "D" * 11, "E" * 11, "F" * 11
NOW = 1_735_000_000                      # 2024-12-24
DAY = 86400

YTDLP = """#!{python} -I
import json, sys, pathlib
home = pathlib.Path({home!r})
with open(home / "asked.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
yid = sys.argv[-1].split("=")[-1]
plan = json.loads((home / "plan.json").read_text())
left = plan.get(yid, [])
said = left.pop(0) if left else ""
(home / "plan.json").write_text(json.dumps(plan))
if said:
    print("[info] " + yid + ": Downloading 1 format(s): 139")          # the last line of all, as yt-dlp says it
    sys.exit("WARNING: x\\nERROR: " + said)
out = sys.argv[sys.argv.index("-o") + 1].replace("%(ext)s", "m4a")
pathlib.Path(out).write_bytes(b"sound of " + yid.encode())
"""

VID2TEXT = """#!{python} -I
import json, sys, pathlib
home = pathlib.Path({home!r})
if sys.argv[1:] == ["--version"]:
    print("vid2text " + (home / "version").read_text())
    sys.exit()
with open(home / "heard.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
sound = pathlib.Path(sys.argv[1])
yid = sound.read_bytes().split()[-1].decode()
text = json.loads((home / "words.json").read_text()).get(yid)
if text is None:
    sys.exit("RuntimeError: no graphics card")
print("live text with every repeat in it")
if "--lang" not in sys.argv:
    print("whisper: auto-detected language: ko (p = 0.55)", file=sys.stderr)
cues = ["%d\\n00:00:%02d,000 --> 00:00:%02d,500\\n%s\\n" % (i + 1, i, i, w) for i, w in enumerate(text.split())]
sound.with_suffix(".srt").write_text("\\n".join(cues))
"""


class Home:
    """The two made-up programs, what they answer and what they were asked."""

    def __init__(self, path):
        self.path = path
        path.mkdir()
        for name, text in (("yt-dlp", YTDLP), ("vid2text", VID2TEXT)):
            (path / name).write_text(text.format(python=sys.executable, home=str(path)))
            (path / name).chmod(0o755)
        self.says(version="0.4.0", plan={}, words={y: WORDS for y in (D, E, F)})

    def says(self, version=None, plan=None, words=None):
        if version is not None:
            (self.path / "version").write_text(version)
        for name, what in (("plan.json", plan), ("words.json", words)):
            if what is not None:
                (self.path / name).write_text(json.dumps(what))

    def lines(self, name):
        f = self.path / name
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


WORDS = "we walk to the hotel and then we look for a tiny umbrella shop together"


@pytest.fixture
def arch(tmp_path):
    """The three streams of the shared archive, and three without captions: D old, E newer, F of yesterday."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    for yid, day in ((D, "2022-05-01"), (E, "2024-06-01"), (F, "2024-12-23")):
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_status) VALUES (?,?,?,7200,'none')",
                     (yid, f"t-{yid[:2]}", day))
    conn.commit()
    home = Home(tmp_path / "programs")
    naps = []

    def run(*ids, **kw):
        return listen.listen(conn, cfg, root, ids=ids, ytdlp=str(home.path / "yt-dlp"),
                             vid2text=str(home.path / "vid2text"), sleeper=naps.append, now=NOW, **kw)
    run.naps, run.home, run.root, run.conn, run.cfg = naps, home, root, conn, cfg
    yield run
    conn.close()


def row(run, yid):
    return run.conn.execute("SELECT subs_status, subs_path, index_dirty FROM videos WHERE youtube_id=?", (yid,)).fetchone()


def left_behind(root):
    """What lies beside the sounds that are kept."""
    return sorted(p.name for p in (root / "data/heard").iterdir() if p.name != "sound")


def here(root):
    return sorted(p.name for p, _ in sounds.kept(root))


def test_the_newest_is_heard_first_and_nothing_of_the_run_is_left(arch, capsys):
    done = arch(limit=1)
    assert (done["heard"], done["left"], done["why"]) == (1, 1, "")       # F is of yesterday: YouTube may still caption it
    assert row(arch, E) == ("fetched", f"data/heard/{E}.ko.srt", 1) and row(arch, D)[0] == "none"
    assert left_behind(arch.root) == [f"{E}.ko.srt"]                       # no folder of the run
    asked = arch.home.lines("asked.jsonl")[0]
    assert "--ignore-config" in asked
    heard = arch.home.lines("heard.jsonl")[0]
    assert {"--words", "--no-vad", "--no-keep-audio"} <= set(heard) and "--lang" not in heard
    said = capsys.readouterr().out
    assert "only 55% sure of the language" in said and "1 left" in said


def test_a_cookies_line_of_the_archive_is_not_used(arch, tmp_path):
    arch.cfg.cookies = tmp_path / "cookies.txt"
    arch.cfg.extra_args = ["--cookies-from-browser", "x"]
    arch(limit=1)
    assert not [a for a in arch.home.lines("asked.jsonl")[0] if a.startswith("--cookies")]


def test_the_second_run_goes_on_where_the_first_ended(arch):
    arch(limit=1)
    assert arch(limit=5)["heard"] == 1 and arch(limit=5)["heard"] == 0
    assert [a[-1][-11:] for a in arch.home.lines("asked.jsonl")] == [E, D]


def test_heard_words_are_found_and_the_site_says_who_heard_them(arch, tmp_path):
    arch(lang="en")
    arch.cfg.site["hold_returns"] = False                    # nobody wrote down where these streams were
    indexer.index(arch.conn, arch.cfg, arch.root, now=NOW)
    export.export(arch.conn, arch.cfg, arch.root)
    videos = {v["yt"]: v for v in json.loads((arch.root / "site/data/videos.json").read_text()).values()}
    assert videos[E]["heard"] == 1 and videos[E]["lang"] == "en" and "heard" not in videos[A]
    (n,) = arch.conn.execute("SELECT count(*) FROM postings p JOIN words w ON w.id=p.word_id WHERE w.word='umbrella'").fetchone()
    assert n == 2


def test_what_is_held_back_in_captions_is_held_back_here_too(arch):
    """A heard stream of ten days ago says "hotel": found only after the delay (D-123)."""
    arch.conn.execute("UPDATE videos SET stream_date=date('now', '-10 days') WHERE youtube_id=?", (E,))
    arch.conn.commit()
    arch(E)
    indexer.index(arch.conn, arch.cfg, arch.root)
    export.export(arch.conn, arch.cfg, arch.root)
    (held,) = arch.conn.execute("SELECT held FROM videos WHERE youtube_id=?", (E,)).fetchone()
    assert held and json.loads(held)["spans"]
    index = "".join(p.read_text() for p in (arch.root / "site/data").rglob("*.json"))
    assert "hotel" not in index


def test_refused_is_asked_again_after_a_while_then_passed_by_and_at_last_the_run_stops(arch, capsys):
    no = "unable to download video data: HTTP Error 403: Forbidden"
    arch.home.says(plan={E: [no, no]})
    assert arch(limit=1)["heard"] == 1 and arch.naps == [20, 60]
    arch.naps.clear()
    arch.conn.execute("UPDATE videos SET subs_status='none', subs_path=NULL WHERE youtube_id=?", (E,))
    arch.cfg.halt_after_consecutive_rate_limits = 2
    arch.home.says(plan={E: [no] * 3, D: [no] * 3})
    capsys.readouterr()
    done = arch()
    said = capsys.readouterr().out
    assert said.count(f"refused  ERROR: {no}") == 2 and "Downloading" not in said
    assert done["heard"] == 0 and "refused 2 streams in a row" in done["why"]
    assert row(arch, E)[0] == row(arch, D)[0] == "none" and left_behind(arch.root) == [f"{E}.ko.srt"]


def test_a_stream_that_is_not_to_be_had_is_left_out_for_a_month(arch, capsys):
    arch.home.says(plan={E: ["Sign in to confirm your age"]}, words={E: WORDS, D: "la la"})
    assert arch()["heard"] == 0
    left = json.loads((arch.root / listen.LEFT_OUT).read_text())
    assert "without cookies" in left[E][1] and left[D][1] == "nobody speaks in it" and arch.naps == []
    assert [r[1] for r in listen.wanted(arch.conn, arch.cfg, arch.root, now=NOW)] == []
    assert [r[1] for r in listen.wanted(arch.conn, arch.cfg, arch.root, now=NOW + 31 * DAY)] == [F, E, D]
    arch.home.says(words={D: WORDS})
    assert arch(D)["heard"] == 1                       # by its name at once
    assert list(json.loads((arch.root / listen.LEFT_OUT).read_text())) == [E]


def test_the_run_stops_before_the_disk_is_full(arch, monkeypatch):
    disk = namedtuple("disk", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda p: disk(10**12, 0, listen.KEEP_FREE + 10**8))
    done = arch()
    assert done["heard"] == 0 and "GB free" in done["why"] and arch.home.lines("asked.jsonl") == []


# --- the sound that stays (D-142) -----------------------------------------------------------

def test_the_sound_stays_and_the_oldest_goes_first(arch, capsys):
    arch()
    assert here(arch.root) == [f"{D}.m4a", f"{E}.m4a"] and sounds.of(arch.root, E).read_bytes() == b"sound of " + E.encode()
    assert "The sound of 2 stream(s) is here" in capsys.readouterr().out
    arch.cfg.keep_sound = 45                                               # bytes: two of these files
    arch(F)
    assert here(arch.root) == [f"{D}.m4a", f"{F}.m4a"], "E was heard first, so its sound is the oldest"
    arch.cfg.keep_sound = 0
    arch(E)
    assert f"{E}.m4a" not in here(arch.root) and row(arch, E)[0] == "fetched"


def test_a_full_disk_takes_the_kept_sound_before_the_run_stops(arch, monkeypatch):
    arch(E)
    disk, need = namedtuple("disk", "total used free"), listen.KEEP_FREE + 2 * listen.PER_HOUR
    monkeypatch.setattr(shutil, "disk_usage", lambda p: disk(10**12, 0, need - 5))
    assert arch(D)["heard"] == 1 and here(arch.root) == [f"{D}.m4a"], "the oldest one was enough"
    monkeypatch.setattr(shutil, "disk_usage", lambda p: disk(10**12, 0, need - 500))
    done = arch(F)
    assert done["heard"] == 0 and "GB free" in done["why"] and here(arch.root) == []


def test_only_the_sound_comes_again(arch, monkeypatch, capsys):
    arch(E)
    sounds.drop(arch.root, E)
    sounds.check(arch.root, E)
    before, heard = (arch.root / f"data/heard/{E}.ko.srt").read_bytes(), len(arch.home.lines("heard.jsonl"))
    monkeypatch.setenv("PATH", f"{arch.home.path}:/usr/bin:/bin")
    with archive.Lock(arch.root, listen.LOCK), pytest.raises(SystemExit) as e:     # beside a run of many hours
        cli.main(["-C", str(arch.root), "listen", "--sound", E, A])
    assert e.value.code == 0 and here(arch.root) == [f"{A}.m4a", f"{E}.m4a"] and sounds.checked(arch.root) == {}
    assert (arch.root / f"data/heard/{E}.ko.srt").read_bytes() == before and len(arch.home.lines("heard.jsonl")) == heard
    assert "sound is here" in capsys.readouterr().out and not list((arch.root / "data/heard").glob(".load-*"))
    for ids, why in ((D, "no words to check"), ("x" * 11, "not in the archive"), (None, "needs the ids")):
        with pytest.raises(SystemExit, match=why):
            listen.load_sounds(arch.conn, arch.cfg, arch.root, [ids] if ids else [])
    arch.home.says(plan={E: ["HTTP Error 403: Forbidden"] * 3})
    assert listen.load_sounds(arch.conn, arch.cfg, arch.root, [E], ytdlp=str(arch.home.path / "yt-dlp"), sleeper=arch.naps.append) == 0
    assert "no sound  ERROR: HTTP Error 403" in capsys.readouterr().out and sounds.of(arch.root, E), "the one that is here stays"
    arch.cfg.keep_sound = 0
    with pytest.raises(SystemExit, match="no sound stays"):
        listen.load_sounds(arch.conn, arch.cfg, arch.root, [E])


def test_the_sound_of_a_stream_that_leaves_the_site_goes_and_none_is_ever_on_it(arch):
    arch(D, E, lang="en")
    indexer.index(arch.conn, arch.cfg, arch.root, now=NOW)
    export.export(arch.conn, arch.cfg, arch.root)
    assert not [p for p in (arch.root / "site").rglob("*") if p.suffix in sounds.TYPES or b"sound of" in (p.read_bytes() if p.is_file() else b"")]
    (arch.root / "data/overrides.toml").write_text(f"[videos.{E}]\nhidden = true\n")
    settle.corrections(arch.conn, arch.cfg, arch.root)
    assert here(arch.root) == [f"{D}.m4a"]


@pytest.mark.parametrize("said, got", [("", 5_000_000_000), ("keep_sound_gb = 0", 0), ("keep_sound_gb = 1.5", 1_500_000_000),
                                       ("keep_sound_gb = -1", None), ("keep_sound_gb = true", None), ("keep_sound_gb = '5'", None)])
def test_the_setting(tmp_path, said, got):
    (tmp_path / "vodlore.toml").write_text(f"[listen]\n{said}\n")
    if got is None:
        with pytest.raises(SystemExit, match="keep_sound_gb is a number"):
            archive.load_config(tmp_path / "vodlore.toml")
    else:
        assert archive.load_config(tmp_path / "vodlore.toml").keep_sound == got


def test_an_old_or_missing_vid2text_and_one_that_fails(arch):
    arch.home.says(version="0.3.0")
    with pytest.raises(SystemExit, match="0.4 or newer is needed"):
        arch()
    assert arch.home.lines("asked.jsonl") == []
    arch.home.says(version="0.4.0", words={})
    with pytest.raises(SystemExit, match="no graphics card"):
        arch()
    assert row(arch, E)[0] == "none" and left_behind(arch.root) == []
    with pytest.raises(SystemExit, match="is not installed"):
        listen.tool(str(arch.root / "nothing-here"))


def test_captions_of_youtube_win_whenever_they_come(arch, tmp_path):
    arch()
    indexer.index(arch.conn, arch.cfg, arch.root, now=NOW)
    yt = FakeYtdlp(tmp_path)
    # asked again in vain, by a run that was killed after it: still a heard stream
    info = json.dumps({"id": E, "title": "t-EE", "duration": 7200, "formats": [{"vcodec": "x"}]})
    subs, infos = arch.root / "data/subs", arch.root / "data/info"
    yt.expect(files={infos / f"{E}.info.json": info})
    yt.expect(files={infos / f"{D}.info.json": info.replace(E, D), subs / f"{D}.en-orig.vtt":
                     "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nreal captions here\n"})
    arch.conn.execute("DELETE FROM videos WHERE youtube_id=?", (F,))
    arch.conn.execute("UPDATE videos SET meta_fetched_at=1")
    arch.conn.commit()
    order = [y for (y,) in arch.conn.execute("SELECT youtube_id FROM videos WHERE subs_path LIKE 'data/heard/%' ORDER BY id")]
    assert order == [D, E]
    yt.dir.joinpath("1.json").rename(yt.dir / "x")
    yt.dir.joinpath("2.json").rename(yt.dir / "1.json")
    yt.dir.joinpath("x").rename(yt.dir / "2.json")
    fetch.fetch(arch.conn, arch.cfg, arch.root, retry_none=True, ytdlp=str(yt.bin), now=NOW, sleeper=lambda s: None)
    assert row(arch, E)[:2] == ("fetched", f"data/heard/{E}.ko.srt")
    assert row(arch, D)[:2] == ("fetched", f"data/subs/{D}.en-orig.vtt")
    with pytest.raises(SystemExit, match="has captions of YouTube's"):
        arch(D)
    # and a file that somebody puts there by hand
    write_srt(arch.root / f"data/subs/{E}.en.srt", [(1, "written by hand")])
    indexer.index(arch.conn, arch.cfg, arch.root, now=NOW)
    assert row(arch, E)[1] == f"data/subs/{E}.en.srt"


def test_captions_that_came_while_it_listened_stay(arch):
    arch.conn.execute("UPDATE videos SET subs_status='fetched', subs_path='data/subs/x.en.vtt' WHERE youtube_id=?", (E,))
    (vid,) = arch.conn.execute("SELECT id FROM videos WHERE youtube_id=?", (E,)).fetchone()
    assert listen._keep(arch.conn, arch.root, vid, E, None, "en", NOW) is False
    assert row(arch, E)[1] == "data/subs/x.en.vtt"


def test_heard_again_in_another_language_leaves_one_file(arch):
    arch(E)
    arch(E, lang="en")
    assert left_behind(arch.root) == [f"{E}.en.srt"] and row(arch, E)[1] == f"data/heard/{E}.en.srt"
    assert arch.home.lines("heard.jsonl")[1][-2:] == ["--lang", "en"]


def test_a_folder_of_a_killed_run_goes_and_the_command_line(arch, capsys, monkeypatch):
    (arch.root / "data/heard/.sound-old").mkdir(parents=True)
    (arch.root / "data/heard/.sound-old/sound.wav").write_bytes(b"x")
    monkeypatch.setenv("PATH", f"{arch.home.path}:/usr/bin:/bin")
    with pytest.raises(SystemExit) as e:
        cli.main(["-C", str(arch.root), "listen", "--dry-run", "--year", "2022"])
    said = capsys.readouterr().out
    assert e.value.code is None and D in said and E not in said and arch.home.lines("asked.jsonl") == []
    with pytest.raises(SystemExit) as e:
        cli.main(["-C", str(arch.root), "listen", "--limit", "1", "--lang", "en"])
    assert e.value.code is None and len(left_behind(arch.root)) == 1
    with archive.Lock(arch.root, listen.LOCK), pytest.raises(SystemExit, match="held by running pid"):
        cli.main(["-C", str(arch.root), "listen"])
    capsys.readouterr()
    report.status(arch.conn)
    assert "heard:  1 of the fetched" in capsys.readouterr().out


def test_only_refusals_in_a_row_end_the_run(arch):
    no = "unable to download video data: HTTP Error 403: Forbidden"
    arch.cfg.halt_after_consecutive_rate_limits = 2
    arch.home.says(plan={E: [no] * 3, F: [no] * 3})
    done = arch(E, D, F)
    assert (done["heard"], done["why"]) == (1, "")
