"""`vodlore twitch` (T-080, D-141) with a made-up yt-dlp and a made-up vid2text: a clip is
found by what is said in it, never by its clock."""

import json
import random
import sys

import pytest

from tests.helpers import A, B, C, seed_archive, write_srt
from tests.test_admin import arch, desk  # noqa: F401  (fixtures)
from vodlore import archive, cli, db, indexer, listen, proposals, twitch

YTDLP = """#!{python} -I
import json, sys, pathlib
home = pathlib.Path({home!r})
with open(home / "asked.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
clips = json.loads((home / "clips.json").read_text())
if "-J" in sys.argv:
    if clips is None:
        sys.exit("ERROR: no such channel")
    print(json.dumps({{"entries": clips}}))
    sys.exit()
name = sys.argv[-1].split("/")[-1]
if name.startswith("Refused"):
    sys.exit("ERROR: 403")
out = sys.argv[sys.argv.index("-o") + 1].replace("%(ext)s", "mp4")
pathlib.Path(out).write_bytes(name.encode())
"""
VID2TEXT = """#!{python} -I
import json, sys, pathlib
home = pathlib.Path({home!r})
if sys.argv[1:] == ["--version"]:
    print("vid2text 0.4.0")
    sys.exit()
clip = pathlib.Path(sys.argv[1])
print("whisper: auto-detected language: en (p = 0.95)", file=sys.stderr)
words = json.loads((home / "words.json").read_text())[clip.read_bytes().decode()]
cues = ["%d\\n00:00:%02d,000 --> 00:00:%02d,500\\n%s\\n" % (i + 1, i, i, w) for i, w in enumerate(words.split())]
clip.with_suffix(".srt").write_text("\\n".join(cues))
"""
SAID = "we ride the tiny red boat under this old bridge and scream at every duck".split()
DAY = {A: "2024-03-05", B: "2024-03-06", C: "2024-06-01"}


def talk(seed, n=400):
    """`n` words of a stream, one a second; none of them three in a row of SAID."""
    pick = random.Random(seed)
    return [(i, pick.choice(["walk", "food", "street", "look", "nice", "people", "the", "we", "old", "and", "rain"])) for i in range(n)]


def with_clip(seed, at, words=SAID, heard=lambda i, w: w):
    out = talk(seed)
    out[at:at + len(words)] = [(at + i, heard(i, w)) for i, w in enumerate(words)]
    return out


class Run:
    def __init__(self, tmp_path):
        self.root, self.cfg, self.conn = seed_archive(tmp_path / "arch")
        self.home = tmp_path / "programs"
        self.home.mkdir()
        for name, text in (("yt-dlp", YTDLP), ("vid2text", VID2TEXT)):
            (self.home / name).write_text(text.format(python=sys.executable, home=str(self.home)))
            (self.home / name).chmod(0o755)
        self.streams({A: with_clip(1, 200), B: talk(2), C: talk(3)})
        self.clips(Boat=SAID)

    def streams(self, said):
        for yid, words in said.items():
            (path,) = self.conn.execute("SELECT subs_path FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            write_srt(self.root / path, words)
            self.conn.execute("UPDATE videos SET index_dirty=1, date_override=?, duration=3600 WHERE youtube_id=?", (DAY[yid], yid))
        self.conn.commit()
        indexer.index(self.conn, self.cfg, self.root)

    def clips(self, at=1709640000, **words):           # 2024-03-05 12:00 UTC
        rows = [{"id": f"1{i}", "url": f"https://www.twitch.tv/somebody/clip/{n}", "title": f"{n} \n ride", "view_count": 100 - i,
                 "timestamp": at, "duration": 14.0} for i, n in enumerate(words)]
        (self.home / "clips.json").write_text(json.dumps(rows))
        (self.home / "words.json").write_text(json.dumps({n: " ".join(w) for n, w in words.items()}))

    def __call__(self, channel="somebody", **kw):
        return twitch.run(self.conn, self.cfg, self.root, channel, ytdlp=str(self.home / "yt-dlp"), vid2text=str(self.home / "vid2text"), **kw)

    def asked(self):
        f = self.home / "asked.jsonl"
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []

    def places(self):
        return {c["title"].split()[0]: (c["video"], c["t"]) for c in twitch.read(self.root).values()}


@pytest.fixture
def run(tmp_path):
    r = Run(tmp_path)
    yield r
    r.conn.close()


def test_a_clip_is_found_by_its_words_and_deleted(run, capsys):
    assert run() == {"heard": 1, "found": 1, "why": ""}
    assert run.places() == {"Boat": (A, 200)}
    assert sorted(p.name for p in (run.root / twitch.DIR).iterdir()) == ["10.srt", "clips.json"], "the clip is gone, its words stay"
    assert twitch.read(run.root)["10"]["title"] == "Boat ride"
    before = len(run.asked())
    assert run()["heard"] == 0 and len(run.asked()) == before + 1, "only the list is asked for again"
    for argv in run.asked():
        assert "--ignore-config" in argv and not any("cookie" in a for a in argv)


@pytest.mark.parametrize("heard, found", [
    (lambda i, w: w if i % 7 else "[Music]", True), (lambda i, w: w if i % 3 else "hm", False)])
def test_captions_that_mishear(run, heard, found):
    run.streams({A: with_clip(1, 200, heard=heard)})
    assert run()["found"] == found


def test_the_cut_between_moves_nothing(run):
    """Twenty words of the live video before the clip were cut out: it is found where it is now."""
    run.streams({A: with_clip(1, 180)})
    run()
    assert run.places() == {"Boat": (A, 180)}


def test_a_minute_that_was_cut_out_finds_nothing_until_it_is_there(run):
    run.streams({A: talk(1)})
    assert run()["found"] == 0 and run.places() == {"Boat": (None, None)}
    run.streams({A: with_clip(1, 90)})
    assert run() == {"heard": 0, "found": 1, "why": ""}, "looked for again, not loaded again"


def test_the_first_day_wins_over_the_day_on_which_the_streamer_watched_the_clip(run):
    run.streams({A: with_clip(1, 200, heard=lambda i, w: w if i % 9 else "hm"), B: with_clip(2, 50)})
    run()
    assert run.places()["Boat"] == (A, 200)


def test_only_the_days_around_the_clip_count(run):
    run.streams({A: talk(1), C: with_clip(3, 50)})
    assert run()["found"] == 0


def test_words_that_are_scattered_or_few_are_no_place(run):
    """Every run of three stands in the stream, but never at one shift."""
    words = talk(1)
    for n in range(0, len(SAID) - 2):
        words[20 * n + 5:20 * n + 8] = [(20 * n + 5 + k, w) for k, w in enumerate(SAID[n:n + 3])]
    run.streams({A: words})
    assert twitch.agree(twitch.runs(list(enumerate(SAID))), words)[0] == 1
    run.clips(Boat=SAID, Short=SAID[:6])
    run.streams({B: with_clip(2, 50, words=SAID[:6])})
    assert run()["found"] == 0, "four runs of three are too few, even when all agree"


def test_one_sentence_of_a_long_clip_is_no_place(run):
    """Seven words that agree are enough of a short clip, and not of a minute of talk."""
    long = [w for _, w in talk(9, 40)]
    run.clips(Boat=long[:20] + SAID[:7] + long[20:])
    run.streams({A: with_clip(1, 200, words=SAID[:7])})
    assert run()["found"] == 0


def test_a_stream_that_is_not_on_the_site_is_no_place(run):
    run.conn.execute("UPDATE videos SET off_site=1 WHERE youtube_id=?", (A,))
    assert run()["found"] == 0


def test_an_unusable_list_or_name(run):
    with pytest.raises(SystemExit, match="is not the name of a channel"):
        run("../clips?x=1")
    assert run.asked() == []
    (run.home / "clips.json").write_text("null")
    with pytest.raises(SystemExit, match="no list of clips: ERROR: no such channel"):
        run()
    rows = [{"id": "../../x", "url": "https://www.twitch.tv/a/clip/Boat", "timestamp": 1}, {"id": "5", "url": "https://example.org/Boat", "timestamp": 1},
            {"id": "6", "url": "https://www.twitch.tv/a/clip/Boat", "timestamp": None}]
    (run.home / "clips.json").write_text(json.dumps(rows))
    assert run() == {"heard": 0, "found": 0, "why": ""} and len(run.asked()) == 2


def test_refused_three_times_it_stops_and_keeps_what_it_has(run):
    run.clips(Boat=SAID, **{f"Refused{n}": SAID for n in range(4)}, Late=SAID)
    done = run()
    assert (done["heard"], done["found"]) == (1, 1) and "3 clips in a row" in done["why"]
    assert run.places() == {"Boat": (A, 200)} and len(run.asked()) == 1 + 1 + 3


def test_limit_and_dry_run(run, capsys):
    run.clips(Boat=SAID, Late=SAID)
    run(dry=True)
    assert len(run.asked()) == 1 and not (run.root / twitch.DIR).exists()
    assert "Boat ride" in capsys.readouterr().out
    assert run(limit=1)["heard"] == 1


def test_the_command(run, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["vodlore", "-C", str(run.root), "twitch", "somebody", "--range", "30d", "--dry-run"])
    monkeypatch.setenv("PATH", str(run.home))
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code is None
    assert run.asked()[0][-1] == "https://www.twitch.tv/somebody/clips?filter=clips&range=30d"
    with archive.Lock(run.root, listen.LOCK), pytest.raises(SystemExit, match="held by running pid"):
        cli.main()


HIDE = [("UPDATE videos SET cuts=? WHERE youtube_id=?", "[[205, 210]]"), ("UPDATE videos SET held=? WHERE youtube_id=?", json.dumps({"spans": [[100, 201]]})),
        ("UPDATE videos SET off_site=? WHERE youtube_id=?", 1), ("INSERT INTO blocked_words SELECT ? WHERE ?!=0", "boat")]


@pytest.mark.parametrize("sql, value", HIDE)
def test_nothing_hidden_is_proposed(run, sql, value):
    run()
    offered = lambda: proposals.of_clips(run.conn, twitch.read(run.root), set())  # noqa: E731
    assert [(p["video"], p["t"], p["name"], p["clip"]) for p in offered()] == [(A, 200, "", {"title": "Boat ride", "views": 100})]
    run.conn.execute(sql, (value, A))
    assert offered() == []


def test_clips_on_the_desk(desk, arch):  # noqa: F811
    (arch / twitch.DIR).mkdir(parents=True)
    clip = {"title": "Boat", "views": 5, "at": 1, "seconds": 20, "video": A, "t": 300}
    twitch._write(arch, {"1": clip, "2": clip | {"title": "The same", "views": 4, "t": 320}, "3": clip | {"title": "Nowhere", "video": None, "t": None},
                              "4": clip | {"title": "In the hotel room", "t": 900}, "5": clip | {"title": "Later", "views": 3, "t": 500}})
    ps = [p for p in desk.proposed()["list"] if "clip" in p]
    assert [p["clip"]["title"] for p in ps] == ["Boat", "Later"]
    s = desk.propose({"video": A, "chapter": 300, "t": 300, "title": "Under the bridge", "keep": True})
    assert [p["clip"]["title"] for p in s["proposed"]["list"] if "clip" in p] == ["Later"], "a kept one takes away only its own minute"
    s = desk.propose({"video": A, "chapter": 500, "keep": False})
    assert not [p for p in s["proposed"]["list"] if "clip" in p]
    assert not [p for p in desk.proposed()["list"] if "clip" in p]
    twitch._write(arch, twitch.read(arch) | {"6": clip | {"title": "Came meanwhile", "views": 1, "t": 800}})
    assert [p["clip"]["title"] for p in desk.proposed()["list"] if "clip" in p] == ["Came meanwhile"]
    conn = db.connect(arch / "archive.db")
    assert proposals.of_clips(conn, twitch.read(arch), {proposals.key(A, 300)}, [(A, 500)])[0]["clip"]["title"] == "The same"
    conn.close()


def deaf(run, *names):
    """vid2text ends with an error for these clips."""
    path = run.home / "vid2text"
    path.write_text(path.read_text().replace("words = json", f"if clip.read_bytes().decode() in {names!r}:\n    sys.exit('no speech')\nwords = json", 1))


def test_a_clip_that_can_not_be_heard_does_not_end_every_run(run, capsys):
    run.clips(Noise=[], Boat=SAID, Hum=[])
    deaf(run, "Noise", "Hum")
    assert run() == {"heard": 1, "found": 1, "why": ""}
    assert "not heard" in capsys.readouterr().out and {i: c.get("deaf") for i, c in twitch.read(run.root).items()} == {"10": 1, "11": None, "12": 1}
    run(), run()
    before = len(run.asked())
    assert run()["heard"] == 0 and len(run.asked()) == before + 1, "three times are enough"


def test_three_in_a_row_are_the_program_and_not_the_clips(run):
    run.clips(One=[], Two=[], Three=[], Boat=SAID)
    deaf(run, "One", "Two", "Three", "Boat")
    done = run()
    assert done["heard"] == 0 and "3 clips in a row could not be heard" in done["why"] and "no speech" in done["why"]
    assert "13" not in twitch.read(run.root), "the next ones are not even loaded"
    good = (run.home / "vid2text").read_text().replace(", 'Boat'", "")
    (run.home / "vid2text").write_text(good)
    assert run()["found"] == 1, "those three do not stand before the next one again"


def test_a_clip_that_is_too_large_is_refused(run, monkeypatch):
    monkeypatch.setattr(twitch, "CLIP_BYTES", 3)
    assert run()["heard"] == 0 and "3" in run.asked()[-1]
    assert twitch.read(run.root) == {}
