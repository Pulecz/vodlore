"""Subtitles corrected by hand (T-071): the layer over the captions, and what the index makes of it."""

import json

import pytest

from tests.helpers import A, B, seed_archive
from vodlore import fixes, indexer, search, tokens
from vodlore.fixes import Fix

RIDE = [(10.0, "so"), (10.3, "on"), (10.6, "Thursday"), (11.0, "we"), (11.2, "ride"), (11.5, "from"), (11.9, "cove"), (12.3, "lens"),
        (12.8, "up"), (13.0, "to"), (13.2, "Bonn"), (20.0, "thank"), (20.2, "you"), (20.4, "for"), (20.6, "watching")]


def said(words, *asked):
    out, lost = fixes.apply(words, [Fix(*f) for f in asked])
    return " ".join(w for _, w in out), lost


def test_two_wrong_words_become_the_right_one_at_their_time():
    out, lost = fixes.apply(RIDE, [Fix(11.9, "cove lens", "Koblenz")])
    assert (11.9, "Koblenz") in out and not lost and len(out) == len(RIDE) - 1
    assert out[:6] == RIDE[:6] and out[7:] == RIDE[8:], "every other word keeps its time"


def test_words_that_nobody_said_go_and_more_words_share_the_time():
    text, lost = said(RIDE, (20.0, "thank you for watching", ""))
    assert text.endswith("up to Bonn") and not lost
    out, _ = fixes.apply(RIDE, [Fix(11.5, "from", "from the old town of")])
    times = [t for t, w in out if w in ("from", "the", "old", "town", "of")]
    assert times == sorted(times) and times[0] == 11.5 and times[-1] < 11.9


def test_a_fix_is_found_near_its_time_and_never_elsewhere():
    twice = RIDE + [(400.0, "cove"), (400.4, "lens")]
    assert said(twice, (13.5, "cove lens", "Koblenz"))[0].count("cove lens") == 1, "captions that moved a little"
    text, lost = said(twice, (100.0, "cove lens", "Koblenz"))
    assert text.count("cove lens") == 2 and [f.at for f in lost] == [100.0]


def test_two_fixes_never_share_a_word():
    text, lost = said(RIDE, (11.9, "cove lens", "Koblenz"), (12.3, "lens up", "lens cap"))
    assert "Koblenz up" in text and [f.was for f in lost] == ["lens up"]


def test_a_whole_line_of_an_srt_stays_one_entry():
    words = [(5.0, "we ride from cove lens up to Bonn"), (9.0, "yes")]
    assert fixes.apply(words, [Fix(5.0, "cove lens", "Koblenz")])[0] == [(5.0, "we ride from Koblenz up to Bonn"), (9.0, "yes")]


@pytest.mark.parametrize("text, want", [
    ("so on Thursday we ride from Koblenz up to Bonn", [("cove lens", "Koblenz")]),
    ("so on Friday we ride from Koblenz up to Bonn", [("Thursday", "Friday"), ("cove lens", "Koblenz")]),
    ("so on Thursday we all ride from cove lens up to Bonn", [("we", "we all")]),
    ("and so on Thursday we ride from cove lens up to Bonn", [("so", "and so")]),
    ("so on Thursday we ride from cove lens up", [("to Bonn", "")]),
    ("", [("so on Thursday we ride from cove lens up to Bonn", "")]),
    ("so on Thursday we ride from cove lens up to Bonn", []),
])
def test_an_edited_line_becomes_the_shortest_fixes_and_reads_as_typed(text, want):
    pieces = fixes.split(RIDE)
    new = fixes.of_line(pieces, 0, 11, text)
    assert [(f.was, f.now) for f in new] == want
    out, lost = fixes.apply(RIDE, new)
    assert " ".join(w for t, w in out if t < 15).split() == text.split() and not lost


def test_lines_name_what_stood_there():
    rows = fixes.lines(RIDE, [Fix(11.9, "cove lens", "Koblenz")])
    assert [r["was"] for r in rows] == ["so on Thursday we ride from cove lens up to", "Bonn", "thank you for watching"]
    assert rows[0]["now"] == "so on Thursday we ride from Koblenz up to" and "now" not in rows[2]
    assert [(r["from"], r["to"]) for r in rows] == [(0, 10), (10, 11), (11, 15)]
    long = [(i * 0.2, f"w{i}") for i in range(12)]
    rows = fixes.lines(long, [Fix(1.8, "w9 w10", "nine")])
    assert rows[0]["was"].endswith("w9 w10"), "a fix is never split between two lines"


def test_everywhere_keeps_signs_and_leaves_what_was_corrected():
    words = [(1.0, "Cove"), (1.4, "lens,"), (5.0, "a"), (5.2, "cove"), (5.4, "lens?"), (9.0, "cove-lens-ish"), (12.0, "cove"), (12.3, "lens")]
    have = [Fix(12.0, "cove lens", "covalent")]
    new = fixes.everywhere(fixes.split(words), "cove lens", "Koblenz", have)
    assert [(f.at, f.was, f.now) for f in new] == [(1.0, "Cove lens,", "Koblenz,"), (5.2, "cove lens?", "Koblenz?")]
    assert fixes.apply(words, [*new, *have])[1] == []


@pytest.mark.parametrize("t, text", [(4363.2, "1:12:43.2"), (43, "0:00:43"), (3599.9996, "1:00:00"), (0.05, "0:00:00.05")])
def test_a_time_is_written_and_read_the_same(t, text):
    assert fixes.clock(t) == text
    assert fixes.parse(f"[[fix]]\nat = \"{text}\"\nwas = \"a\"\nnow = \"b\"\n")[0].at == pytest.approx(t, abs=0.001)


@pytest.mark.parametrize("text, said", [
    ("[[fix]]\nat = 5\nwas = \"a\"\nnow = \"b\"\n", "at looks like"),
    ("[[fix]]\nat = \"0:05\"\nwas = \" \"\nnow = \"b\"\n", "was is empty"),
    ("[[fix]]\nat = \"0:05\"\nwas = \"a\"\n", "now must be text"),
    ("[[fix]]\nat = \"0:05\"\nwas = \"a\"\nnow = \"" + "x" * 401 + "\"\n", "at most 400"),
    ("[[fixes]]\nat = \"0:05\"\n", "fixes"), ("[[fix]", "invalid TOML"),
])
def test_a_broken_file_says_what_is_wrong(text, said):
    with pytest.raises(fixes.Broken, match=said):
        fixes.parse(text)


# --- the index ------------------------------------------------------------------------------

@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    indexer.index(conn, cfg, root)                   # the seed is of 2023: what it held back then may show now
    yield root, cfg, conn
    conn.close()


def give(root, yid, *asked):
    p = fixes.path_of(root, yid)
    p.parent.mkdir(exist_ok=True)
    p.write_text("".join(f"[[fix]]\nat = \"{at}\"\nwas = \"{was}\"\nnow = \"{now}\"\n" for at, was, now in asked), encoding="utf-8")
    return p


def words_of(conn, yid):
    return [w for _, w in tokens.decode(conn.execute("SELECT blob FROM tokens t JOIN videos v ON v.id=t.video_id "
                                                     "WHERE youtube_id=?", (yid,)).fetchone()[0])]


def test_a_corrected_word_is_found_and_the_caption_file_keeps_its_bytes(arch):
    root, cfg, conn = arch
    srt = root / f"data/subs/{A}.en.srt"
    before = srt.read_bytes()
    assert search.candidates(conn, "hello world") and not search.candidates(conn, "koblenz")
    p = give(root, A, ("0:01", "hello world", "Koblenz"))
    assert indexer.index(conn, cfg, root) == 1, "only the stream that changed"
    assert words_of(conn, A) == ["Koblenz", "hello again"]
    assert search.candidates(conn, "koblenz") == {1} and not search.candidates(conn, "hello world")
    assert srt.read_bytes() == before
    assert indexer.index(conn, cfg, root) == 0, "read once"
    p.rename(p.with_suffix(".off"))
    assert indexer.index(conn, cfg, root) == 1 and words_of(conn, A) == ["hello world", "hello again"]


def test_a_fix_that_fits_no_more_is_named_and_not_applied(arch, capsys):
    root, cfg, conn = arch
    give(root, A, ("0:01", "goodbye", "hello"), ("0:10", "again", "a gain"))
    indexer.index(conn, cfg, root)
    assert words_of(conn, A) == ["hello world", "hello a gain"]
    assert [(y, f.was) for y, _, _, f in fixes.lost(conn)] == [(A, "goodbye")]
    err = capsys.readouterr().err
    assert "\"goodbye\" does not stand at 0:00:01 any more" in err


def test_a_broken_file_leaves_what_the_index_read_before(arch, capsys):
    root, cfg, conn = arch
    p = give(root, A, ("0:01", "world", "Bonn"))
    indexer.index(conn, cfg, root)
    p.write_text("[[fix]", encoding="utf-8")
    assert indexer.index(conn, cfg, root) == 0
    assert "SKIPPED" in capsys.readouterr().err
    conn.execute("UPDATE videos SET index_dirty=1")
    conn.commit()
    indexer.index(conn, cfg, root)
    assert words_of(conn, A)[0] == "hello Bonn"


def test_a_corrected_hotel_is_held_back_like_any_other(arch):
    """The layer lies under everything that protects: a fix can not carry a word past it."""
    root, cfg, conn = arch
    conn.execute("INSERT INTO blocked_words (word) VALUES (\"secret\")")
    conn.commit()
    give(root, B, ("0:02", "bear", "secret"))
    indexer.index(conn, cfg, root)
    assert "secret" not in " ".join(words_of(conn, B)) and not search.candidates(conn, "secret")


def test_a_stream_that_is_not_there_waits(arch, capsys):
    root, cfg, conn = arch
    give(root, "Q" * 11, ("0:01", "a", "b"))
    assert indexer.index(conn, cfg, root) == 0
    assert "no such stream" in capsys.readouterr().err


def test_what_the_index_keeps_is_what_it_applied(arch):
    root, cfg, conn = arch
    give(root, A, ("0:01", "world", "Bonn"))
    indexer.index(conn, cfg, root)
    kept = json.loads(conn.execute("SELECT fixes FROM videos WHERE youtube_id=?", (A,)).fetchone()[0])
    assert kept["fixes"] == [[1.0, "world", "Bonn"]] and kept["lost"] == []

