"""elsewhere.py - streams that YouTube does not have, and where a stream is at Twitch and Kick (T-188, D-227)."""

import json
import sys

import pytest

from tests.helpers import A, B, seed_archive
from tests.test_browser import _served, assert_clean, browser, page  # noqa: F401  (fixtures)
from vodlore import archive, db, elsewhere, export, fetch, indexer, listen, recordings, settle

KEY = "240302.ab12"
BLOCK = f'''[[stream]]
key = "{KEY}"
day = "2024-03-02"
began = "2024-03-02T10:00:00Z"
seconds = 7200
title = "Walk along the river"
from = "vodfrogs"
'''


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path)
    (root / "data/diary").mkdir(parents=True, exist_ok=True)
    yield root, cfg, conn
    conn.close()


def put(arch, text):
    root, cfg, conn = arch
    (root / elsewhere.FILE).write_text(text, encoding="utf-8")
    settle.corrections(conn, cfg, root)
    settle.files(conn, root)
    return conn


def row(conn, key=KEY):
    return conn.execute("SELECT id, title, stream_date, duration, off_site, subs_status FROM videos WHERE youtube_id=?", (key,)).fetchone()


def test_a_key_tells_the_day_and_is_never_a_youtube_id():
    k = elsewhere.key("2017-06-28", 1498638517)
    assert k.startswith("170628.") and len(k) == 11 and elsewhere.is_own(k) and not elsewhere.is_own(A)
    assert elsewhere.key("2017-06-28", 1498638517) == k != elsewhere.key("2017-06-28", 1498638517, {k})


@pytest.mark.parametrize("wrong, says", [
    (BLOCK.replace(KEY, "AAAAAAAAAAA"), "key is the day"), (BLOCK + BLOCK, "stands there twice"), (BLOCK.replace("2024-03-02\"\nbegan", "March\"\nbegan"), "day is like"),
    (BLOCK.replace("7200", "-1"), "seconds is how long"), (BLOCK.replace("7200", "true"), "seconds is how long"), (BLOCK.replace("title =", "name ="), "name")])
def test_a_broken_file_is_said(wrong, says):
    with pytest.raises(elsewhere.Broken, match=says):
        elsewhere.parse(wrong)


def test_a_stream_comes_with_its_block_and_goes_with_it_and_keeps_its_number(arch):
    conn = put(arch, BLOCK)
    first = row(conn)
    assert first[1:] == ("Walk along the river", "2024-03-02", 7200.0, 0, "unavailable")
    put(arch, "")
    assert row(conn)[4] == 1, "off the site"
    put(arch, BLOCK.replace("7200", "7300"))
    assert row(conn) == (*first[:3], 7300.0, *first[4:])
    put(arch, "[[stream")
    assert row(conn)[4] == 0, "a broken file changes nothing"


def test_no_run_asks_youtube_for_it(arch):
    conn = put(arch, BLOCK)
    conn.execute("UPDATE videos SET subs_status='pending'")
    rows = conn.execute(fetch.BATCH_SQL, {"retry_unavailable": 1, "retry_none": 1, "none_cutoff": 0}).fetchall()
    assert rows and not any(elsewhere.is_own(y) for _, y, _ in rows)


@pytest.mark.parametrize("video, recording, want", [
    ((0, ()), (0, ()), [[0, 0]]), ((60, ()), (0, ()), [[0, 60]]), ((0, [(100, 30), (500, 10)]), (0, ()), [[0, 0], [100, 30], [500, 40]]),
    ((0, [(100, 30), (500, 10)]), (0, [(300, 9)]), [[0, 0], [100, 30]])])
def test_a_second_of_the_video_lies_later_in_a_recording_without_gaps(video, recording, want):
    assert elsewhere.pieces(video, recording) == want


def test_a_recording_is_noted_once(arch):
    conn = arch[2]
    assert elsewhere.keep(conn, 1, "twitch", "123456", [[0, 5]]) and not elsewhere.keep(conn, 1, "twitch", "123456", [[0, 5]])
    assert elsewhere.keep(conn, 1, "kick", "0a-b", [[0, 0]], closed=1)
    assert elsewhere.of_site(conn) == {1: {"twitch": ["123456", [[0, 5]]], "kick": ["0a-b", [[0, 0]], 1]}}
    conn.execute("UPDATE recordings SET gone=1 WHERE place='twitch'")
    assert list(elsewhere.of_site(conn)[1]) == ["kick"]


def test_an_entry_becomes_its_video_and_keeps_its_number_and_its_files(arch):
    root, _, _ = arch
    conn = put(arch, BLOCK)
    (root / "data/diary/places.toml").write_text(f'[[visit]]\ncountry = "JP"\nvideos = [\n  "{KEY}",  # a note\n]\n', encoding="utf-8")
    number, new = row(conn)[0], "N" * 11
    assert elsewhere.twin(conn, "2024 03 02 A walk along the river!", "2024-03-03") == (number, KEY)
    assert elsewhere.twin(conn, "2024 03 02 Cooking noodles", "2024-03-02") is None and elsewhere.twin(conn, "Walk along the river", "2024-03-05") is None
    elsewhere.became(conn, root, KEY, new, 7200)
    conn.commit()
    assert row(conn) is None and row(conn, new)[0] == number and row(conn, new)[5] == "pending"
    assert KEY not in (root / elsewhere.FILE).read_text() and f'"{new}"' in (root / "data/diary/places.toml").read_text()
    settle.corrections(conn, arch[1], root)
    assert row(conn, new)[4] == 0 and conn.execute("SELECT country FROM visits WHERE video_id=?", (number,)).fetchall() == [("JP",)]


def test_an_archive_from_before_gets_the_tables(tmp_path):
    root, _, conn = seed_archive(tmp_path)
    for sql in ("DROP TABLE recordings", "DROP TABLE borders", "DROP TABLE geo_ways", "ALTER TABLE geo_routes DROP COLUMN hand", *(f"ALTER TABLE collections DROP COLUMN {c}" for c in ("found", "ko", "auto")), "PRAGMA user_version=25"):
        conn.execute(sql)
    conn.commit()
    names = {r[1] for r in conn.execute("PRAGMA table_info(videos)")}
    conn.close()
    if "unlisted" in names:
        import sqlite3
        c = sqlite3.connect(root / "archive.db")
        c.execute("ALTER TABLE videos DROP COLUMN unlisted")
        c.execute("ALTER TABLE towns DROP COLUMN source")
        c.commit()
        c.close()
    conn = db.connect(root / "archive.db")
    assert conn.execute("SELECT COUNT(*) FROM recordings").fetchone() == (0,) and conn.execute("SELECT COUNT(*) FROM videos WHERE unlisted=0").fetchone() == (3,)
    assert row(conn, B)[1] == "t-BB"
    conn.close()


# --- what the site shows ----------------------------------------------------------------------

@pytest.fixture
def shown(arch):
    """The seed's three videos, one of them at Twitch and Kick, too; a stream that nobody kept, and one that only Twitch has."""
    root, cfg, _ = arch
    conn = put(arch, BLOCK + BLOCK.replace(KEY, "240306.zz99").replace("2024-03-02", "2024-03-06").replace("Walk along the river", "Last night"))
    elsewhere.keep(conn, 1, "twitch", "123456", [[0, 60], [100, 90]])
    elsewhere.keep(conn, 1, "kick", "0a-b", [[0, 0]], closed=1)
    elsewhere.keep(conn, row(conn, "240306.zz99")[0], "twitch", "777777", [[0, 0]])
    conn.commit()
    cfg.recordings = {"kick": "somebody"}
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    return root, conn


def data(root, name):
    return json.loads((root / "site/data" / name).read_text(encoding="utf-8"))


def test_the_export_has_them_without_a_video(shown):
    root, conn = shown
    videos, stats, meta = data(root, "videos.json"), data(root, "stats.json"), data(root, "meta.json")
    own = {v["title"]: v for v in videos.values() if "yt" not in v}
    assert set(own) == {"Walk along the river", "Last night"} and "at" not in own["Walk along the river"] and own["Last night"]["at"] == {"twitch": ["777777", [[0, 0]]]}
    assert videos["1"]["at"] == {"twitch": ["123456", [[0, 60], [100, 90]]], "kick": ["0a-b", [[0, 0]], 1]}
    assert (stats["videos"], stats["absent"], stats["silent"], stats["hours"]) == (5, 2, 0, 7.0)
    assert meta["from"] == [["VODFrogs", "https://vodfrogs.com"]] and meta["kick"] == "somebody"
    assert KEY not in "".join(p.read_text(encoding="utf-8") for p in (root / "site/data").glob("*.json")), "the key is ours alone"


@pytest.mark.browser
def test_the_page_says_no_video_and_leads_to_twitch_at_the_same_second(shown, page):  # noqa: F811
    root, conn = shown
    with _served(root, conn, archive.Config()) as site:
        address = site["url"]
        page.goto(f"{address}/index.html")
        line = page.locator("li.stream", has_text="Walk along the river")
        line.wait_for()
        assert "no video" in line.inner_text() and line.locator("a[href*='youtu'], a[href*='twitch'], button.play").count() == 0
        night = page.locator("li.stream", has_text="Last night")
        assert night.locator("a.name").get_attribute("href").startswith("stream.html?v=") and "no video" not in night.inner_text()
        both = page.locator("li.stream", has_text="t-AA")
        assert [a.get_attribute("href") for a in both.locator("a.at-place").all()] == ["https://www.twitch.tv/videos/123456?t=0h1m0s", "https://kick.com/somebody/videos/0a-b"]
        assert both.locator("a.name").get_attribute("href") == f"stream.html?v={A}"
        assert "3 videos and 2 streams without one" in page.inner_text("#f-count") and page.locator("#site-footer a", has_text="VODFrogs").count() == 1
        assert page.evaluate("placeLink({at: {twitch: ['5', [[0, 60], [100, 90]]]}}, 'twitch', 3600)") == "https://www.twitch.tv/videos/5?t=1h1m30s"
        for path in ("year.html?y=2024", "stats.html", "map.html", "words.html?q=hello", "moments.html", "help.html"):
            page.goto(f"{address}/{path}")
            page.wait_for_load_state("networkidle")
        assert_clean(page)


# --- the lists of Twitch and Kick ----------------------------------------------------------------

NOW = 1_710_000_000                  # 2024-03-09 16:00 UTC
LAST = NOW - 6 * 3600
UUID = "01a2c5e4-f048-7ed6-81de-233e3dd05f4"
ASK = """#!{python} -I
import json, sys, pathlib
home = pathlib.Path({home!r})
with open(home / "asked.jsonl", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
said = json.loads((home / "says.json").read_text())
url = sys.argv[-1]
if "-o" in sys.argv:
    pathlib.Path(sys.argv[sys.argv.index("-o") + 1].replace("%(ext)s", "mp4")).write_bytes(b"sound" * 9)
elif url in said:
    print(json.dumps(said[url]))
else:
    sys.exit("ERROR: 403")
"""
HEAR = """#!{python} -I
import sys, pathlib
if sys.argv[1:] == ["--version"]:
    print("vid2text 0.4.0")
    sys.exit()
print("whisper: auto-detected language: en (p = 0.95)", file=sys.stderr)
words = "good morning everybody this is the marvellous pelican harbour again today".split()
pathlib.Path(sys.argv[1]).with_suffix(".srt").write_text("\\n".join("%d\\n00:00:%02d,000 --> 00:00:%02d,500\\n%s\\n" % (i + 1, i, i, w) for i, w in enumerate(words)))
"""


@pytest.fixture
def lists(arch, tmp_path):
    root, cfg, conn = arch
    home = tmp_path / "programs"
    home.mkdir()
    for name, text in (("yt-dlp", ASK), ("vid2text", HEAR)):
        (home / name).write_text(text.format(python=sys.executable, home=str(home)))
        (home / name).chmod(0o755)
    cfg.recordings = {"twitch": "somebody", "kick": "somebody"}

    def says(twitch=(), kick=(), **more):
        """(number, title, began, seconds) each."""
        said = {"https://www.twitch.tv/somebody/videos?filter=archives&sort=time": {"entries": [{"id": f"v{n}", "title": t, "duration": float(s)} for n, t, _, s in twitch]},
                "https://kick.com/somebody/videos": {"entries": [{"id": UUID + n, "title": t, "timestamp": b, "duration": s, "availability": "subscriber_only"} for n, t, b, s in kick]}}
        said |= {f"https://www.twitch.tv/videos/{n}": {"id": f"v{n}", "title": t, "timestamp": b, "duration": s, "is_live": False} for n, t, b, s in twitch}
        (home / "says.json").write_text(json.dumps(said | more))

    def asked():
        f = home / "asked.jsonl"
        return [json.loads(line)[-1] for line in f.read_text().splitlines()] if f.exists() else []
    return says, lambda: recordings.look(conn, cfg, ytdlp=str(home / "yt-dlp"), now=NOW), asked, home


def noted(conn):
    return conn.execute("SELECT v.title, place, native, shifts, closed, gone FROM recordings r JOIN videos v ON v.id=video_id ORDER BY v.id, place DESC, native").fetchall()


def test_last_night_is_an_entry_with_both_links_and_no_place(arch, lists, capsys):
    conn, (says, look, asked, _) = arch[2], lists
    says([("111111", "Rain in the harbour", LAST, 7200)], [("a", "Rain in the harbour", LAST - 30, 7230)])
    assert look() == {"new": 1, "noted": 1, "gone": 0}
    [(k, day, vid)] = conn.execute("SELECT youtube_id, stream_date, id FROM videos WHERE youtube_id GLOB '*.*'").fetchall()
    assert day == "2024-03-09" and k.startswith("240309.")
    assert noted(conn) == [("Rain in the harbour", "twitch", "111111", "[[0, -30]]", 0, 0), ("Rain in the harbour", "kick", UUID + "a", "[[0, 0]]", 1, 0)]
    assert not conn.execute("SELECT 1 FROM visits WHERE video_id=?", (vid,)).fetchone() and not conn.execute("SELECT 1 FROM towns WHERE video_id=?", (vid,)).fetchone()
    before = len(asked())
    assert look() == {"new": 0, "noted": 0, "gone": 0} and len(asked()) == before + 2, "what is known is asked for no more"
    settle.corrections(conn, arch[1], arch[0])
    assert conn.execute("SELECT off_site FROM videos WHERE id=?", (vid,)).fetchone() == (0,), "it stands in no file, and is there"


def test_a_stream_that_still_runs_is_no_entry(arch, lists):
    conn, (says, look, *_) = arch[2], lists
    says([("111111", "Now", NOW - 3600, 3590)], [("a", "Now", NOW - 3600, 3600)])
    assert look() == {"new": 0, "noted": 0, "gone": 0} and noted(conn) == []


@pytest.mark.parametrize("seconds, shifts", [(3650, "[[0, 0]]"), (5000, "[]")])
def test_a_stream_that_youtube_has_gets_the_link(arch, lists, seconds, shifts):
    conn, (says, look, *_) = arch[2], lists
    conn.execute("UPDATE videos SET title='2024 03 08 Rain in the harbour', stream_date='2024-03-08' WHERE id=1")
    says([("111111", "Rain in the harbour | !vods", LAST, seconds)])
    assert look()["new"] == 0 and noted(conn) == [("2024 03 08 Rain in the harbour", "twitch", "111111", shifts, 0, 0)]


def test_a_recording_that_two_lists_do_not_have_is_gone(arch, lists, capsys):
    conn, (says, look, *_) = arch[2], lists
    one, two = ("111111", "Rain", LAST, 7200), ("222222", "Snow", LAST - 86400, 7200)
    says([one, two])
    look()
    says([one])
    assert look()["gone"] == 0
    says([one, two])
    look()
    says([one])
    assert look()["gone"] == 0, "the count begins anew"
    says([])
    assert look()["gone"] == 0 and "gave no list" in capsys.readouterr().err, "an empty list is not believed"
    says([one])
    assert look()["gone"] == 1 and [r[-1] for r in noted(conn)] == [0, 1]
    assert [v for v in elsewhere.of_site(conn)] == [conn.execute("SELECT id FROM videos WHERE title='Rain'").fetchone()[0]]


def test_without_a_name_nothing_is_asked(arch, lists):
    arch[1].recordings = {}
    assert lists[1]() == {"new": 0, "noted": 0, "gone": 0} and lists[2]() == []


# --- words from Twitch ----------------------------------------------------------------------------

def found(root, word):
    return [json.loads(p.read_text(encoding="utf-8")) for p in (root / "site/data").rglob(f"{word}*.json")]


@pytest.fixture
def heard(arch, lists):
    root, cfg, conn = arch
    says, look, _, home = lists
    says([("111111", "Rain in the harbour", LAST, 7200)])
    look()
    settle.corrections(conn, cfg, root)

    def hear():
        return listen.listen(conn, cfg, root, ytdlp=str(home / "yt-dlp"), vid2text=str(home / "vid2text"), sleeper=lambda s: pytest.fail("it was refused"), now=NOW)
    assert hear()["heard"] == 1 and hear()["heard"] == 0
    indexer.index(conn, cfg, root)
    return root, cfg, conn, home


def words_of(conn, vid):
    return conn.execute("SELECT COUNT(*) FROM postings p JOIN words w ON w.id=p.word_id WHERE video_id=? AND word='pelican'", (vid,)).fetchone()[0]


def test_the_words_come_from_twitch_the_same_day(heard):
    root, cfg, conn, _ = heard
    vid, k, path = conn.execute("SELECT id, youtube_id, subs_path FROM videos WHERE youtube_id GLOB '*.*'").fetchone()
    assert path == f"data/heard/{k}.en.srt" and words_of(conn, vid) == 1
    assert "https://www.twitch.tv/videos/111111" in (heard[3] / "asked.jsonl").read_text()
    export.export(conn, cfg, root)
    entry = data(root, "videos.json")[str(vid)]
    assert entry["heard"] == 1 and entry["lang"] == "en" and "yt" not in entry


@pytest.mark.parametrize("seconds, stay", [(7210, True), (5000, False)])
def test_the_video_on_youtube_keeps_the_words_only_when_nothing_was_cut(heard, seconds, stay, tmp_path):
    root, cfg, conn, home = heard
    vid, k = conn.execute("SELECT id, youtube_id FROM videos WHERE youtube_id GLOB '*.*'").fetchone()
    new = "N" * 11
    (home / "scan").write_text(f"#!{sys.executable} -I\nimport json\nfor i, t, d in ((\"{new}\", \"2024 03 09 Rain in the harbour\", {seconds}), (\"{A}\", \"t-AA\", 3600)):\n"
                               "    print(json.dumps({'id': i, 'title': t, 'duration': d}))\n")
    (home / "scan").chmod(0o755)
    cfg.urls = ["https://www.youtube.com/@somebody"]
    fetch.discover(conn, cfg, root, ytdlp=str(home / "scan"), now=NOW + 7200)
    assert conn.execute("SELECT id FROM videos WHERE youtube_id=?", (new,)).fetchone() == (vid,) and not conn.execute("SELECT 1 FROM videos WHERE youtube_id=?", (k,)).fetchone()
    assert words_of(conn, vid) == int(stay) and (root / f"data/heard/{new}.en.srt").exists() == stay and not (root / f"data/heard/{k}.en.srt").exists()
    assert elsewhere.of_site(conn)[vid] == {"twitch": ["111111", [[0, 0]] if stay else []]}
    listen.keep_heard(conn)
    rows = conn.execute(fetch.BATCH_SQL, {"retry_unavailable": 0, "retry_none": 0, "none_cutoff": NOW - 14 * 86400}).fetchall()
    assert vid in [r[0] for r in rows], "YouTube is asked for its captions"
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert data(root, "videos.json")[str(vid)]["yt"] == new
