"""landing.py - what the Words page offers before a search (T-063)."""

import json

import pytest

from tests.helpers import write_srt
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
    fill.shown, fill.cfg, fill.conn = shown, cfg, conn
    yield fill
    conn.close()


def words(top):
    return [w for w, _ in top["most"]]


def test_a_word_of_half_the_streams_and_a_word_of_one_evening_are_not_offered(forty):
    top = forty(lambda n: ["basically"] * 9 + ["harbour lantern"] * (n < 19) + ["filler"] * (n < 20)
                + ["glitch " * 90] * (n == 0) + ["seldom"] * (n < 2) + ["ferry", "goat"] * (n < 10))
    assert words(top) == ["harbour", "lantern", "ferry", "goat", "seldom"]
    assert top["word"] == ["harbour", 19, 19] and top["either"] == "lantern|ferry"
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
    assert top["sentence"] == "we never saw Norway again"
    assert set(top) == {"words", "different", "most", "word", "sentence", "either"}


def test_without_full_stops_the_most_common_run_of_words_is_the_sentence(forty):
    top = forty(lambda n: ["so then we never saw the harbour", "lantern"])
    assert len(top["sentence"].split()) == 4 and top["sentence"] in "so then we never saw the harbour"


def test_no_sentence_where_none_comes_twice(forty):
    top = forty(lambda n: [f"harbour{n} lantern{n} ferry{n} goat{n}."], streams=3)
    assert "sentence" not in top


def test_words_somebody_took_out_are_nowhere_on_the_page(forty):
    """First names of people who only came along, and what never comes up by chance (D-114)."""
    def says(n):
        return ["Alex goat ferry harbour lantern candle"] * (n < 10) + ["stalker"] * (n < 12) + ["you met Alex again today."] * (n < 15)
    top = forty(says)
    assert "Alex" in words(top) and "Alex" in top["sentence"] and "stalker" not in words(top)
    assert top["word"][0] != "Alex", "a capital may be a name: no example"
    forty.cfg.site = {"not_said_most": ["alex"]}
    top = forty.shown()
    assert "Alex" not in json.dumps(top) and "goat" in words(top)
    meta = export.dumps(forty.cfg.site)
    assert "alex" in meta and "not_said_most" in archive.SITE_PRIVATE
    forty.cfg.site = {"not_said_most": "alex"}
    with pytest.raises(SystemExit, match="not_said_most must be a list of words"):
        forty.shown()


def test_captions_that_say_nothing_offer_nothing(forty):
    assert forty(lambda n: ["[Music]"], streams=2)["most"] == []
    assert landing.newest_talk(forty.conn)

