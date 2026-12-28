"""The desk's page "Year" (T-095, D-144): moments proposed month by month, words of a year, and what is
missing. Everything it writes is taken back byte for byte."""

import json

import pytest

from tests.helpers import A, B, C, write_srt
from tests.test_admin import arch, desk, files, pages  # noqa: F401  (fixtures)
from vodlore import db, indexer, moments, proposals, recap, twitch, yearly
from vodlore.door import Refused

CHAPTERS = {A: [(300, "Eating a big scorpion"), (900, "The scorpion swing"), (2000, "A swing over a river")], B: [(200, "The big swing over a river")],
            C: [(150, "Scorpion over a river")]}


def change(root, *steps):
    conn = db.connect(root / "archive.db")
    for sql, *values in steps:
        conn.execute(sql, values)
    conn.commit()
    conn.close()


@pytest.fixture
def full(desk, arch):  # noqa: F811
    """The desk of an archive with chapters, of which A has three to propose."""
    conn = db.connect(arch / "archive.db")
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    conn.execute("DELETE FROM chapters")
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(ids[y], i, t, n) for y, cs in CHAPTERS.items() for i, (t, n) in enumerate(cs)])
    conn.execute("UPDATE videos SET held=NULL")
    conn.commit()
    conn.close()
    return desk


def names(said):
    return [p["name"] for p in said["list"]]


# --- what may be proposed ----------------------------------------------------------------------

def test_a_month_proposes_only_its_own_streams_and_one_of_each(full):
    march = full.years.month({"m": "2024-03"})
    assert {p["video"] for p in march["list"]} == {A, B} and march["of"] == 2
    assert [p["video"] for p in full.years.month({"m": "2023-06"})["list"]] == [C]
    assert full.years.month({"m": "2024-04"}) == {"month": "2024-04", "list": [], "of": 0, "found": 0}


def test_a_minute_that_somebody_asked_to_keep_out_is_never_proposed(full, arch):  # noqa: F811
    """Also when the operator left it on the site: that is about the archive, not about a show."""
    write_srt(arch / f"data/subs/{B}.en.srt", [(2, "bear world"), (240, "please don't clip this"), (300, "bear")])
    clip = {"title": "Swing", "views": 5, "at": 1, "seconds": 20, "video": B, "t": 230}
    conn = db.connect(arch / "archive.db")
    assert B in {p["video"] for p in proposals.find(conn, set())} and proposals.of_clips(conn, {"1": clip}, set())
    conn.execute("UPDATE videos SET index_dirty=1 WHERE youtube_id=?", (B,))
    conn.commit()
    indexer.index(conn, full.cfg(), arch)
    conn.execute("UPDATE videos SET held=NULL")
    conn.commit()
    full.edits.leave(f"{B}:210")
    assert B not in {p["video"] for p in proposals.find(conn, set())}
    assert B not in {p["video"] for p in proposals.find(conn, set(), month="2024-03")}
    assert not proposals.of_clips(conn, {"1": clip}, set()) and proposals.of_clips(conn, {"1": clip | {"t": 900}}, set()), "only that minute"
    conn.close()


def test_a_kept_moment_does_not_read_the_streams_again(full, arch, monkeypatch):  # noqa: F811
    """Each reading takes seconds on some hundred streams; twenty moments are kept in a row."""
    read = []
    monkeypatch.setattr(proposals, "find", lambda *a, _find=proposals.find, **k: (read.append(k.get("month")), _find(*a, **k))[1])
    p = full.years.month({"m": "2024-03"})["list"][0]
    first = full.proposed()["of"]
    assert read == ["2024-03", None]
    full.years.pick({"video": p["video"], "chapter": p["chapter"], "t": p["t"], "title": "Mine", "keep": True})
    assert full.proposed()["of"] == first - 1 and read == ["2024-03", None]
    change(arch, ("UPDATE videos SET cuts='[[290, 400]]' WHERE youtube_id=?", A))
    assert "Eating a big scorpion" not in names(full.years.month({"m": "2024-03"})) + names(full.proposed()) and len(read) == 4, "a cut is looked at"


# --- moments ------------------------------------------------------------------------------------

def test_a_moment_of_march_stands_in_march_and_goes_again(full, arch):  # noqa: F811
    before, p = files(arch), next(p for p in full.years.month({"m": "2024-03"})["list"] if p["video"] == B)
    said = full.years.pick({"video": B, "chapter": p["chapter"], "t": p["t"], "title": "Over the river", "keep": True})
    months = {m["month"]: m for m in said["months"]}
    assert [m["name"] for m in months["03"]["chosen"]] == ["Over the river"] and months["03"]["streams"] == 2
    assert sum(len(m["chosen"]) for m in said["months"]) == 1 and B not in {p["video"] for p in said["proposed"]["list"]}
    assert moments.read(arch)[B, p["t"]]["title"] == "Over the river"
    pages(arch)
    assert "Over the river" in (arch / "site/data/moments.json").read_text(encoding="utf-8")
    full.undo({"ids": [said["saved"]]})
    assert files(arch) == before
    assert B in {p["video"] for p in full.years.month({"m": "2024-03"})["list"]}, "it is proposed again"


def test_no_brings_the_next_best_of_that_stream_and_is_taken_back(full):
    first = next(p for p in full.years.month({"m": "2024-03"})["list"] if p["video"] == A)
    said = full.years.pick({"video": A, "chapter": first["chapter"], "keep": False})
    second = next(p for p in said["proposed"]["list"] if p["video"] == A)
    assert second["name"] != first["name"] and said["saved"] is None and said["proposed"]["of"] == 2
    said = full.years.pick({"video": A, "chapter": first["chapter"], "again": True})
    assert next(p for p in said["proposed"]["list"] if p["video"] == A) == first


# --- words ----------------------------------------------------------------------------------------

def on(said):
    return [w["word"] for w in said["words"] if w["on"]]


def test_a_word_is_put_on_the_page_and_taken_off(full, arch):  # noqa: F811
    before = files(arch)
    first = full.years.word({"year": "2024", "word": "bear", "on": True})
    assert on(first) == ["bear"] and on(full.years.list({"y": "2023"})) == [], "each year has its own"
    pages(arch)
    assert json.loads((arch / "site/data/years.json").read_text())["2024"]["said"][0][0] == "bear"
    second = full.years.word({"year": "2024", "word": "World", "on": True})
    assert on(second) == ["World", "bear"] and (arch / recap.FILE).read_text().count("[[words]]") == 1, "one block for a year"
    assert on(full.years.word({"year": "2024", "word": "world", "on": False})) == ["bear"]
    last = full.years.word({"year": "2024", "word": "bear", "on": False})
    assert on(last) == [] and files(arch) == before, "a file that holds nothing any more is not kept"
    full.undo({"ids": [i["id"] for i in full.edits.today()]})
    assert files(arch) == before


def test_what_was_written_by_hand_stays_as_it_is(full, arch):  # noqa: F811
    text = "# mine\n\n[[words]]\ntrip = \"trip1\"\nwords = [\"hello\"]\n\n[[words]]\nyear = 2024   # this year\nwords = [\"hello\", \"bear\"]\n"
    (arch / recap.FILE).parent.mkdir(parents=True, exist_ok=True)
    (arch / recap.FILE).write_text(text)
    said = full.years.word({"year": "2024", "word": "hello", "on": False})
    assert (arch / recap.FILE).read_text() == text.replace("[\"hello\", \"bear\"]", "[\"bear\"]"), "the trip keeps its word"
    full.undo({"ids": [said["saved"]]})
    assert (arch / recap.FILE).read_text() == text
    assert full.years.word({"year": "2024", "word": "hello", "on": True})["saved"] is None, "it is there"


@pytest.mark.parametrize("word, why", [("old bear", "One word at a time"), ("xylophone", "never said"), ("", "A name of one line")])
def test_a_word_that_can_not_be_on_the_page(full, arch, word, why):  # noqa: F811
    before = files(arch)
    with pytest.raises(Refused, match=why):
        full.years.word({"year": "2024", "word": word, "on": True})
    assert files(arch) == before


def test_words_said_often_come_before_words_of_this_year_alone(full, monkeypatch, arch):  # noqa: F811
    """A word that stands in one year only is mostly misheard; blocked ones and sounds are not listed."""
    monkeypatch.setattr(recap, "unusual", lambda conn, vids, stop, least: [x for x in [(1e9, 20, "shikokko"), (9, 900, "windmill"), (5, 100, "throat"), (4, 80, "secret")] if x[2] not in stop])
    change(arch, ("INSERT INTO blocked_words VALUES ('secret')",))
    assert [(w["word"], w["ratio"]) for w in full.years.list({"y": "2024"})["words"]] == [("windmill", 9), ("shikokko", None)]


# --- what is missing --------------------------------------------------------------------------------

def test_what_is_missing_is_named(full, arch):  # noqa: F811
    change(arch, ("UPDATE videos SET title='Walking in \U0001f1eb\U0001f1ee' WHERE youtube_id=?", B), ("DELETE FROM tokens WHERE video_id=(SELECT id FROM videos WHERE youtube_id=?)", A),
           ("INSERT INTO visits (video_id, country, kind) SELECT id, 'NO', 'stream' FROM videos WHERE youtube_id=?", A))
    said = full.years.list()
    assert said["years"] == ["2024", "2023"] and said["year"] == "2024"
    lacks = {m["key"]: m for m in said["missing"]}
    assert [(x["video"], x["text"]) for x in lacks["named"]["list"]] == [(B, "Finland")]
    assert (lacks["nowhere"]["n"], lacks["nowhere"]["since"], lacks["silent"]["n"], lacks["newest"]["date"]) == (1, "2024-03-01", 1, "2024-03-05")
    assert "named" not in {m["key"] for m in full.years.list({"y": "2023"})["missing"]}


def test_years_that_are_not_there(full, arch):  # noqa: F811
    with pytest.raises(Refused, match="no stream of that year"):
        full.years.list({"y": "2019"})
    change(arch, ("UPDATE videos SET stream_date=NULL",))
    assert full.years.list() == {"years": []}


def test_clips_stay_proposals_of_the_first_page(full, arch):  # noqa: F811
    (arch / twitch.DIR).mkdir(parents=True)
    twitch._write(arch, {"1": {"title": "Boat", "views": 5, "at": 1, "seconds": 20, "video": A, "t": 300}})
    assert "clip" in full.proposed()["list"][0] and not any("clip" in p for p in full.years.month({"m": "2024-03"})["list"])
    assert yearly.SHOWN == 5
