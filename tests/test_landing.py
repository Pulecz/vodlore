"""landing.py - what the Words page offers before a search (T-063)."""

import json

import pytest

from tests.helpers import give_pictures, seed_archive, write_srt
from vodlore import archive, db, export, indexer, landing


@pytest.fixture
def forty(tmp_path):
    """40 streams, 5 % of them is 2 and half of them is 20."""
    root = archive.init_archive(tmp_path / "arch", fts=False)
    conn = db.connect(root / "archive.db")

    def fill(says, streams=40):
        """`says(n)` = the lines of stream n; returns top.json."""
        for n in range(streams):
            yid = f"S{n:010d}"
            write_srt(root / "data/subs" / f"{yid}.en.srt", [(10 * i + 1, line) for i, line in enumerate(says(n))])
            conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_path, subs_status) "
                         "VALUES (?,?,?,3600,?,'fetched')",
                         (yid, f"stream {n}", f"2024-01-{n % 28 + 1:02d}", f"data/subs/{yid}.en.srt"))
        conn.commit()
        indexer.index(conn, cfg, root, now=1_700_000_000)
        return shown()

    def shown():
        export.export(conn, cfg, root)
        return json.loads((root / "site/data/words/top.json").read_text(encoding="utf-8"))
    cfg = archive.Config()
    fill.shown, fill.cfg, fill.conn, fill.root = shown, cfg, conn, root
    yield fill
    conn.close()


def words(top):
    return [w for w, _ in top["most"]]


def tries(top):
    return [e["q"] for e in top.get("try", ())]


def of_kind(top, n):
    return next((e["q"] for e in top.get("try", ()) if landing.kind(e["q"]) == n), None)


def test_a_word_of_half_the_streams_and_a_word_of_one_evening_are_not_offered(forty):
    top = forty(lambda n: ["basically"] * 9 + ["harbour lantern"] * (n < 19) + ["filler"] * (n < 20)
                + ["glitch " * 90] * (n == 0) + ["seldom"] * (n < 2) + ["ferry", "goat"] * (n < 10))
    assert words(top) == ["harbour", "lantern", "ferry", "goat", "seldom"]
    assert tries(top) == ["harbour", "lantern|ferry"] and (top["try"][0]["n"], top["try"][0]["in"]) == (19, 19)
    assert top["words"] == 40 * 9 + 38 + 20 + 90 + 2 + 20 and top["different"] == 8


def test_a_young_archive_shows_what_it_has(forty):
    top = forty(lambda n: ["harbour"] + ["lantern ferry goat candle anchor"] * (n < 5), streams=19)
    assert words(top)[0] == "harbour" and len(top["most"]) == 6, "the word that every stream says"


def test_a_word_everybody_says_comes_back_when_little_is_left(forty):
    top = forty(lambda n: ["basically harbour"] + ["ferry"] * (n < 10))
    assert words(top) == ["basically", "harbour", "ferry"]


def test_the_sentence_is_one_of_many_streams_with_its_own_spelling(forty):
    top = forty(lambda n: ["What a lovely Ferry this is!"] * (n < 9) + ["We never saw Norway again.", "then we rode"] * (n > 5)
                + ["it was one evening only."] * (n == 3) * 8)
    assert of_kind(top, 1) == "we never saw Norway again"
    assert set(top) == {"words", "different", "most", "try"}


def test_without_full_stops_the_most_common_run_of_words_is_the_sentence(forty):
    top = forty(lambda n: ["so then we never saw the harbour", "lantern"])
    assert len(of_kind(top, 1).split()) == 4 and of_kind(top, 1) in "so then we never saw the harbour"


def test_no_sentence_where_none_comes_twice(forty):
    top = forty(lambda n: [f"harbour{n} lantern{n} ferry{n} goat{n}."], streams=3)
    assert of_kind(top, 1) is None


def test_words_somebody_took_out_are_nowhere_on_the_page(forty):
    """First names of people who only came along, and what never comes up by chance (D-114)."""
    def says(n):
        return ["Alex goat ferry harbour lantern candle"] * (n < 10) + ["stalker"] * (n < 12) + ["you met Alex again today."] * (n < 15)
    top = forty(says)
    assert "Alex" in words(top) and "Alex" in of_kind(top, 1) and "stalker" not in words(top)
    assert of_kind(top, 0) != "Alex", "a capital may be a name: no example"
    forty.cfg.site = {"not_said_most": ["alex"]}
    top = forty.shown()
    assert "Alex" not in json.dumps(top) and "goat" in words(top)
    meta = export.dumps(forty.cfg.site)
    assert "alex" in meta and "not_said_most" in archive.SITE_PRIVATE
    forty.cfg.site = {"not_said_most": "alex"}
    with pytest.raises(SystemExit, match="not_said_most must be a list of words"):
        forty.shown()


def test_a_word_about_beds_is_no_example_to_try(forty):
    """Its minutes wait or are hidden (D-196), so who presses it finds little; typing it works as before."""
    forty.cfg.site = {"hold_minutes": False}                         # else none of these minutes is there at all
    top = forty(lambda n: ["the Hotel goat ferry harbour lantern candle"] * (n < 10) + ["what a hotel this is again."] * (n < 15))
    assert "hotel" not in json.dumps(top).lower() and "goat" in words(top)
    root = forty.root
    index = json.loads((root / "site/data/meta.json").read_text())["index"]["words/"]
    assert "h" in index and "hotel" in json.loads((root / "site/data/words/index-h.json").read_text())


def test_captions_that_say_nothing_offer_nothing(forty):
    assert forty(lambda n: ["[Music]"], streams=2)["most"] == []
    assert landing.newest_talk(forty.conn)



def says_a_lot(n):
    return ["there was a goat on the ferry today"] * (n < 10) + ["your mom said that this is fine"] * (n in (3, 9)) + ["the hotel has a goat in it today"] * (n == 11) + ["lantern"] * (n < 12)


def test_an_example_goes_with_a_line_that_the_page_can_play(forty):
    """Of the newest stream that says it, of those with a picture first; never a line about beds."""
    forty.cfg.site = {"hold_minutes": False}
    top = forty(says_a_lot)
    goat = next(e for e in top["try"] if "goat" in e["q"])
    assert goat["text"] == "there was a goat on the ferry today" and goat["v"] == 10 and goat["t"] == 1, goat
    give_pictures(forty.root, "S0000000004", "S0000000005")
    top = forty.shown()
    assert next(e for e in top["try"] if "goat" in e["q"])["v"] == 6
    forty.conn.execute("UPDATE videos SET yt_removed_at='2024-02-01' WHERE id=6")
    forty.conn.commit()
    assert next(e for e in forty.shown()["try"] if "goat" in e["q"])["v"] == 5, "one that does not play is no example"


def test_the_operators_own_examples(forty, capsys):
    forty.cfg.site = {"try": ["your mom"]}
    top = forty(says_a_lot)
    assert of_kind(top, 1) == "your mom" and next(e for e in top["try"] if e["q"] == "your mom") == {"q": "your mom", "v": 10, "t": 11, "text": "your mom said that this is fine"}
    assert of_kind(top, 0) and len(top["try"]) == 3, "the others come from the archive"
    forty.cfg.site = {"try": ["goat|lantern", "ferry", "my dad"]}
    top = forty.shown()
    assert tries(top) == ["ferry", "goat|lantern"] and "'my dad' was never said" in capsys.readouterr().err
    assert top["try"][0]["n"] == 10 and top["try"][0]["in"] == 10
    for wrong in (["a b", "c d"], ["..."], "ferry", ["ferry", "goat", "a|b"]):
        forty.cfg.site = {"try": wrong}
        with pytest.raises(SystemExit, match="site.try is a list of at most three examples"):
            forty.shown()
    assert "try" in archive.SITE_PRIVATE


def test_the_examples_show_different_streams(tmp_path):
    """Three times the same picture says less than three pictures (D-209)."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    for n in range(3):
        yid = f"same{n:07d}"
        write_srt(root / f"data/subs/{yid}.en.srt", [(20 * i + 1, "the goat waits for the ferry over there") for i in range(9)])
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_path, subs_status) VALUES (?,?,7200,?,?,'fetched')",
                     (yid, yid, f"2026-01-0{n + 1}", f"data/subs/{yid}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root)
    ids = {v for (v,) in conn.execute("SELECT id FROM videos WHERE youtube_id LIKE 'same%'")}
    got = landing.build(conn, [], {"words": 1, "different": 1}, set(), [], {0: "goat", 1: "the ferry", 2: "goat|ferry"}, ids)["try"]
    assert len({e["v"] for e in got}) == 3 and got[0]["v"] == max(ids), "the first is of the newest"
