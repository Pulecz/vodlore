"""wishes.py and the desk's page "Ideas" (T-127): found by words, listened to by a person, one block for each yes."""

import sqlite3
import threading

import pytest

from tests.helpers import write_srt
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_where import desk, readable, refused, yid  # noqa: F401  (fixture)
from vodlore import admin, indexer, places, wishes, wishlist
from vodlore.door import Refused


def words(text, step=1.0):
    return [(10 + i * step, w) for i, w in enumerate(text.split(" "))]


@pytest.mark.parametrize("text, code, strong", [
    ("so I want to go to Peru one day", "PE", 0), ("i really want to visit Peru", "PE", 1), ("next time I come to Peru", "PE", 1),
    ("next time we visit I bring my mother", "", 1), ("it is on my bucket list you know Peru", "PE", 1), ("I will definitely come back to Peru", "PE", 1),
    ("I've never been to Peru", "PE", 0), ("we'll come back to Peru", "PE", 1), ("I want to go to chad", "TD", 0)])
def test_the_phrases_and_the_country_behind_them(text, code, strong):
    [(t, c, said, s)] = wishes.find(words("hello everybody " + text))
    assert (c, s) == (code, strong) and said.endswith(text)
    assert t == 12 + {"so": 1, "it": 3}.get(text.split()[0], 0), "the second of the phrase, not of what stands before it"


@pytest.mark.parametrize("text", ["I want to go to the toilet", "I want to see what you think chad", "I'll come back", "we were in Peru and I want to see the menu", "I want to visit my grandmother",
                                  "I want to go to bed because tomorrow we will all get up at six and fly to Peru"])
def test_what_is_no_wish_for_a_country(text):
    assert wishes.find(words(text)) == []


def test_pieces_with_spaces_two_in_a_row_and_a_letter_that_grows():
    said = wishes.find([(5, "I want"), (6, " to visit"), (7, " Peru \u0130\u0130\u0130 I want to"), (8, "visit Japan")])
    assert [(t, c) for t, c, *_ in said] == [(5, "PE")], "the second one is too near to be another"
    late = wishes.find([(5, "\u0130\u0130\u0130\u0130"), (6, "I"), (7, "want"), (8, "to visit Peru"), (400, "I want to visit Japan")])
    assert [(t, c) for t, c, *_ in late] == [(6, "PE"), (400, "JP")]


@pytest.fixture
def said(arch):  # noqa: F811
    """Three lines: one in Japan about Peru, one in Taiwan about "next time", one at home about Japan."""
    root, cfg, conn = arch
    for day, text in ((12, "I want to visit Peru and walk the old road"), (16, "next time I come I will eat all of it"), (19, "I want to go to Japan again")):
        write_srt(root / f"data/subs/{yid(day)}.en.srt", [(5, "hello chat how are you"), (65, text), (125, "good night")])
        conn.execute("UPDATE videos SET index_dirty=1, subs_sha1=NULL WHERE id=?", (day,))
    (root / places.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / places.FILE).write_text(f'[[visit]]\ncountry = "TW"\nvideos = ["{yid(16)}"]\n', encoding="utf-8")
    places.apply(conn, root)
    conn.commit()
    indexer.index(conn, cfg, root)
    yield root, cfg, conn


def lines(conn, codes=None):
    return {c: [(vid, t) for vid, t, *_ in found] for c, found in wishes.lines(conn, codes or {}).items()}


def test_index_reads_each_stream_once_and_again_when_its_words_change(said, monkeypatch):
    root, cfg, conn = said
    assert lines(conn) == {"PE": [(12, 65)], "JP": [(19, 65)]} and lines(conn, {16: ["TW"]})["TW"] == [(16, 65)]
    read = []
    monkeypatch.setattr(wishes, "find", lambda *_: read.append(1) or [])
    assert wishes.unread(conn) == [] and wishes.refresh(conn) == 0 and not read
    conn.execute("UPDATE tokens SET n_tokens=n_tokens+1 WHERE video_id=12")
    conn.execute("DELETE FROM tokens WHERE video_id=19")
    assert wishes.refresh(conn) == 2 and len(read) == 1 and lines(conn) == {}, "one is read again, one is gone"


def test_a_minute_that_is_taken_out_shows_nothing(said):
    conn = said[2]
    conn.execute("UPDATE videos SET cuts='[[60, 80]]' WHERE id=12")
    conn.execute("UPDATE videos SET off_site=1 WHERE id=19")
    assert lines(conn) == {}


def countries(said):
    return [(c["code"], c["been"], c["n"], c["kept"]) for c in said["countries"]]


def test_a_yes_is_one_block_and_a_no_is_not_asked_again(desk, said):  # noqa: F811
    root = said[0]
    before = files(root)
    shown = desk.wishlist.list()
    assert countries(shown) == [("JP", False, 1, 0), ("PE", False, 1, 0), ("TW", True, 1, 0)] and shown["unread"] == 0, "never been there comes first"
    [line] = desk.wishlist.list({"country": "PE"})["lines"]
    assert (line["video"], line["t"], line["what"]) == (yid(12), 65, "I want to visit Peru and walk the old road good night")
    out = desk.wishlist.wish({"video": yid(12), "t": 65, "country": "PE", "what": " Walk the\told road ", "page": "PE"})
    assert out["lines"] == [] and [(k["what"], k["t"]) for k in out["kept"]] == [("Walk the old road", 65)]
    assert (root / wishes.FILE).read_text(encoding="utf-8") == wishes.FIRST + f'\n\n[[wish]]\ncountry = "PE"\nvideo = "{yid(12)}"\nt = "0:01:05"\nwhat = "Walk the old road"\n'
    assert desk.edits.today()[0]["what"] == "Wish for Peru: Walk the old road"
    with pytest.raises(Refused, match="kept already"):
        desk.wishlist.wish({"video": yid(12), "t": 65, "country": "PE", "what": "Again"})
    away = desk.wishlist.wish({"away": out["kept"][0]["ref"], "page": "PE"})
    assert away["kept"] == [] and len(away["lines"]) == 1
    desk.undo({"ids": [away["saved"]]})
    desk.undo({"ids": [out["saved"]]})
    assert files(root) == before
    assert countries(desk.wishlist.nowish({"video": yid(12), "t": 65})) == [("JP", False, 1, 0), ("TW", True, 1, 0)]
    assert len(desk.wishlist.nowish({"video": yid(12), "t": 65, "aside": False})["countries"]) == 3


@pytest.mark.parametrize("bad, why", [
    ({"country": "XX"}, "name of a country"), ({"country": ""}, "name of a country"), ({"what": " "}, "Write what it is"), ({"what": "x" * 201}, "Write what it is"), ({"what": None}, "Write what it is"),
    ({"t": -1}, "no such second"), ({"t": True}, "no such second"), ({"t": 999999}, "in no stream"), ({"video": "nothinghere"}, "in no stream"), ({"video": 3}, "in no stream"),
    ({"what": "See the secretword"}, "never appears"), ({"t": 70, "video": "day00000011"}, "taken out")])
def test_what_is_refused(desk, said, bad, why):  # noqa: F811
    root, _, conn = said
    conn.execute("INSERT INTO blocked_words VALUES ('secretword')")
    conn.execute("UPDATE videos SET cuts='[[60, 80]]' WHERE id=11")
    conn.commit()
    before = files(root)
    with pytest.raises(Refused, match=why):
        desk.wishlist.wish({"video": yid(12), "t": 65, "country": "PE", "what": "Walk"} | bad)
    assert files(root) == before


GOOD = f'[[wish]]\ncountry = "PE"\nvideo = "{yid(12)}"\nt = "1:05"\nwhat = "Walk"\n'


@pytest.mark.parametrize("text, why", [(GOOD.replace('"PE"', '"XX"'), "wish 1"), (GOOD.replace('"Walk"', '""'), "sentence"), (GOOD.replace(yid(12), "short"), "11-letter"),
                                       (GOOD.replace('"1:05"', '"soon"'), "time in the stream"), (GOOD + "day = 3\n", "day")])
def test_a_broken_file_is_said_and_not_written_over(desk, said, text, why):  # noqa: F811
    path = said[0] / wishes.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(Refused, match="Correct it by hand first") as e:
        desk.wishlist.wish({"video": yid(12), "t": 65, "country": "PE", "what": "Walk"})
    assert why in str(e.value) and path.read_text(encoding="utf-8") == text
    assert [name for name, _ in admin.broken_files(said[0])] == [str(wishes.FILE)]


def test_the_field_begins_with_the_phrase():
    assert wishlist.proposed("oh well i want to visit Peru " + "x " * 30) == "I want to visit Peru " + " ".join("x" * 9)


# --- in a real browser ------------------------------------------------------------------------------

@pytest.mark.browser
def test_a_wish_is_kept_refused_and_taken_back(page, said):  # noqa: F811
    root = said[0]
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address)
        page.get_by_role("link", name="Ideas", exact=True).click()
        page.get_by_role("link", name="Peru 1").click()
        page.locator("#wishes-land h2", has_text="Peru").wait_for()
        assert page.locator("#wishes-lines li").count() == 1
        readable(page)
        page.fill("#wish-country", "nowhere")
        page.click("#wishes-lines button.go")
        refused(page, "wish", "name of a country from the list")
        page.fill("#wish-country", "peru")
        page.fill("#wish-what", "Walk the old road")
        page.locator("#wish-what").press("Enter")
        page.locator("#wishes-kept", has_text="Walk the old road").wait_for()
        assert wishes.read(root)[0]["what"] == "Walk the old road"
        page.locator("#said button", has_text="Undo").click()
        page.locator("#wishes-lines li").wait_for()
        assert not (root / wishes.FILE).exists()
        page.get_by_role("button", name="No: 12 May").click()
        page.locator("#wishes-land", has_text="No line is left here.").wait_for()
        page.locator("#said button", has_text="Undo").click()
        page.locator("#wishes-lines li").wait_for()
        with sqlite3.connect(root / "archive.db") as conn:
            conn.execute("DELETE FROM read_wished WHERE video_id IN (11, 13)")
        page.reload()
        page.locator("#wishes-unread", has_text="2 streams were not searched yet").wait_for()
        assert_clean(page)
    finally:
        server.shutdown()
        server.server_close()
        server.desk.close()
