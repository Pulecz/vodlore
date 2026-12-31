"""The page of one stream (T-205, D-241): its video, and beside it what was said, line by line. The text of a line is read with
text_content: the browser lays out only the lines near the screen, and one that is not laid out has no inner text."""

import json
from pathlib import Path
from urllib.parse import urlparse

import pytest

from tests.helpers import A, B, C, give_pictures, seed_archive, write_srt
from tests.test_admin import arch, desk, line_of  # noqa: F401  (fixtures)
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_corrections import crew, sent
from tests.test_desk import SPEAKS, tube
from vodlore import archive, db, export, indexer, moments, places, subs
from vodlore.frames import DIR

ANA = ("Ana", "1" * 17, True)
SAID = [(1, "hello world"), (10, "hello again"), (60, "the boat leaves at noon"), (90, "so we wait here"), (3000, "good night")]


def of(root, vid):
    return json.loads((root / f"site/data/streams/{vid}.json").read_text(encoding="utf-8"))


def test_a_line_ends_where_it_ends_on_the_command_line():
    cases = json.loads((Path(__file__).parent / "fixtures/lines_parity.json").read_text(encoding="utf-8"))["cases"]
    for c in cases:
        assert [[t, text] for t, _, text in subs.group_cues([tuple(w) for w in c["words"]])] == c["lines"], c["what"]


def test_each_stream_has_one_small_file(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=65", "Fish market")])
    (root / DIR).mkdir(parents=True)
    (root / DIR / f"{A}_65.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"frame" * 40)
    conn.execute("DELETE FROM tokens WHERE video_id=3")
    export.export(conn, cfg, root)
    assert of(root, 1) == {"chapters": [[5, "intro"]], "shots": [65], "moments": [[65, "Fish market"]], "said": 1}
    assert of(root, 2) == {"said": 1} and of(root, 3) == {}, "no words: the page asks for no file of them"
    conn.execute("UPDATE videos SET cuts='[[0,100]]' WHERE id=1")
    conn.execute("UPDATE videos SET hidden=1, index_dirty=1 WHERE id=2")
    conn.commit()
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert "chapters" not in of(root, 1) and "shots" not in of(root, 1) and "moments" not in of(root, 1), "a cut minute is in no list"
    assert not (root / "site/data/streams/2.json").exists(), "a hidden stream has no file"


def test_a_correction_of_the_team_says_what_the_captions_had(desk):  # noqa: F811
    """The owner's own corrections are never listed: with one of them a name goes out of the subtitles."""
    crew(desk.root, ANA)
    sent(desk, {"kind": "subtitle", "video": A, "t": 1.0, "was": "hello world", "now": "hello Koblenz"},
         {"kind": "subtitle", "video": A, "t": 10.0, "was": "hello again", "now": "again"}, number=ANA[1], name="Ana")
    assert desk.inbox.take() == 2
    desk.fix(line_of(desk, B, "bear world") | {"text": "bear Bonn"})

    conn = db.connect(desk.root / "archive.db")

    def shown(vid):
        indexer.index(conn, desk.cfg(), desk.root)
        export.export(conn, desk.cfg(), desk.root)
        return of(desk.root, vid).get("fixed")
    assert shown(1) == [[1.0, "world", "Koblenz"]], "a word that somebody took out is not told: it may be a name"
    assert shown(2) is None
    conn.execute("INSERT INTO blocked_words (word) VALUES ('world')")
    conn.execute("UPDATE videos SET cuts='[[9,12]]' WHERE id=1")
    assert export._corrected(conn, desk.root, []) == {}, "a blocked word and a cut minute stay out"
    conn.close()


# --- in the browser ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def stream_site(tmp_path_factory):
    """A with lines, chapters, a picture, a moment and a country; B without a word; C beside them. All of it in a list of the team."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    write_srt(root / f"data/subs/{A}.en.srt", SAID)
    conn.execute("UPDATE videos SET index_dirty=1, title='Boat day <b>' WHERE id=1")
    conn.execute("INSERT INTO chapters (video_id, seq, t, title) VALUES (1, 1, 60.0, 'On the boat')")
    conn.execute("UPDATE videos SET subs_path=NULL, subs_status='none', index_dirty=0 WHERE id=2")
    for table in ("tokens", "postings"):
        conn.execute(f"DELETE FROM {table} WHERE video_id=2")
    conn.commit()
    places.add(conn, root, "NO", [A])
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=60", "The boat")])
    give_pictures(root, A, B)
    (root / DIR).mkdir(parents=True, exist_ok=True)
    (root / DIR / f"{A}_60.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"frame" * 40)
    cfg.features["suggest_changes"] = True
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    of_a = root / "site/data/streams/1.json"
    of_a.write_text(json.dumps(json.loads(of_a.read_text()) | {"fixed": [[60, "goat", "boat"]]}), encoding="utf-8")
    with _served(root, conn, cfg) as s:
        yield s


def opened(page, site, path):  # noqa: F811
    goto(page, site, path)
    page.locator("#stream-lines > *").first.wait_for()


NOW = "#stream-lines [aria-current] .words"


@pytest.mark.browser
def test_the_lines_run_along_with_the_video(page, stream_site):  # noqa: F811
    asked = tube(page, SPEAKS)
    opened(page, stream_site, f"stream.html?v={A}")
    assert page.inner_text("#stream-title") == "Boat day <b>" and page.title().startswith("Boat day <b> \u2014 ")
    assert page.locator("#stream-lines li .words").all_text_contents() == [t for _, t in SAID]
    assert page.locator("#stream-lines h3").all_text_contents() == ["intro", "On the boat"]
    assert page.locator("#stream-facts").inner_text().split("\n") == ["Country", "Norway", "Trip", "Trip One", "Moments", "0:01:00 The boat"]
    assert asked == [] and {urlparse(u).hostname for u in page.log["requests"]} == {"127.0.0.1"}, "YouTube is asked by the press"
    page.get_by_role("button", name="Play", exact=True).click()
    page.locator(NOW, has_text="hello again").wait_for()                 # the player says where it is, and the line moves on by itself
    assert len(asked) == 1 and f"/embed/{A}?" in asked[0]
    page.locator("#stream-lines li", has_text="so we wait here").locator(".words").click()
    page.locator(NOW, has_text="so we wait here").wait_for()
    page.locator("#stream-parts button").nth(1).click()
    page.locator(NOW, has_text="the boat leaves at noon").wait_for()
    assert page.locator("#stream-parts [aria-current]").inner_text().endswith("On the boat")
    page.locator("#stream-shots button").click()
    page.locator(NOW, has_text="the boat leaves").wait_for()
    assert len(asked) == 1, "it jumps in the video that plays"


@pytest.mark.browser
def test_a_link_with_a_second_opens_its_line(page, stream_site):  # noqa: F811
    asked = tube(page, SPEAKS)
    opened(page, stream_site, f"stream.html?v={A}&t=3000")
    page.locator(NOW, has_text="good night").wait_for()
    line = page.locator("#stream-lines li.chosen")
    assert line.locator(".tools button").count() >= 3 and line.locator(".words").first.text_content() == "good night"
    assert page.get_by_role("link", name="Open on YouTube").get_attribute("href") == f"https://youtu.be/{A}?t=3000"
    page.get_by_role("button", name="Play from 0:50:00").first.click()
    page.wait_for_function("document.querySelector('#stream-video iframe')")
    assert "start=3000" in asked[0]


@pytest.mark.browser
def test_the_search_looks_in_this_stream(page, stream_site):  # noqa: F811
    opened(page, stream_site, "stream.html?v=1")
    page.fill("#stream-q", "hello")
    page.get_by_text("1 of 2").wait_for()
    assert page.locator("#stream-lines mark").all_text_contents() == ["hello", "hello"]
    page.get_by_role("button", name="The next one").click()
    assert page.inner_text("#stream-hits") == "2 of 2" and page.locator(".hit.on .words").text_content() == "hello again"
    page.press("#stream-q", "Enter")
    assert page.inner_text("#stream-hits") == "1 of 2", "round to the first"
    page.fill("#stream-q", "bear")
    page.get_by_text("not said").wait_for()
    page.fill("#stream-q", "")
    page.wait_for_function("document.getElementById('stream-hits').textContent === ''")
    assert page.locator("#stream-lines mark").count() == 0
    assert_clean(page)


@pytest.mark.browser
def test_a_corrected_line_can_be_put_back(page, stream_site):  # noqa: F811
    opened(page, stream_site, f"stream.html?v={A}&t=60")
    line = page.locator("#stream-lines li.chosen")
    assert "Corrected by the team. The captions had: goat" in line.text_content()
    line.get_by_role("button", name="Put it back").click()
    assert page.get_by_label("What was said").input_value() == "goat"
    page.get_by_role("button", name="Keep this suggestion").click()
    page.get_by_text("Suggested").wait_for()
    (c,) = page.evaluate("suggestions().list")
    assert {k: c[k] for k in ("kind", "video", "t", "was", "now")} == {"kind": "subtitle", "video": A, "t": 60, "was": "boat", "now": "goat"}


@pytest.mark.browser
def test_a_stream_without_words_and_one_that_is_not_here(page, stream_site):  # noqa: F811
    opened(page, stream_site, f"stream.html?v={B}")
    assert "This stream has no subtitles." in page.inner_text("#stream-lines") and page.locator("#stream-find").is_hidden()
    assert page.locator("#stream-chapters").is_hidden() and page.locator("#stream-shots").is_hidden()
    assert page.locator("#stream-beside a").evaluate_all("(all) => all.map((a) => a.getAttribute('href'))") == [f"stream.html?v={A}"], "it is the newest one"
    goto(page, stream_site, "stream.html?v=nobodyhasit")
    page.get_by_text("This stream is not in the archive.").wait_for()
    assert page.locator("#stream-page").is_hidden()
    assert_clean(page)


@pytest.mark.browser
def test_a_translated_line_stands_below_its_line(page, stream_site):  # noqa: F811
    page.route("**/data/videos.json", lambda r: r.fulfill(json={"1": {"yt": A, "title": "Boat day", "date": "2024-03-01", "dur": 3600, "cols": [], "tr": ["en"]}}))
    page.route("**/data/tr/en/1.json", lambda r: r.fulfill(json=[[602, 640, "It sails at twelve", "x"]]))
    opened(page, stream_site, f"stream.html?v={A}")
    page.locator(".tr-line").wait_for(state="attached")
    assert page.locator("#stream-lines li", has=page.locator(".tr-line")).locator("span").all_text_contents() == ["the boat leaves at noon", "It sails at twelve"]
    assert "translated by a program" in page.inner_text("#stream-note")


@pytest.mark.browser
def test_on_a_phone_one_of_three_lists_is_below_the_video(page, stream_site):  # noqa: F811
    page.set_viewport_size({"width": 360, "height": 740})
    opened(page, stream_site, f"stream.html?v={A}")
    words, chapters, about = (page.locator(f"#stream-{x}") for x in ("words", "chapters", "about"))
    assert words.is_visible() and chapters.is_hidden() and about.is_hidden()
    page.get_by_role("button", name="Chapters").click()
    assert words.is_hidden() and chapters.is_visible()
    page.get_by_role("button", name="About").click()
    assert about.is_visible() and "Norway" in about.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth") == 360


@pytest.mark.browser
def test_where_nothing_plays_here_the_times_are_links(page, tmp_path):  # noqa: F811
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg = archive.Config()
    cfg.features = {**cfg.features, "play_here": False}
    conn.execute("UPDATE videos SET yt_removed_at='2024-05-01' WHERE id=2")
    conn.commit()
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        opened(page, s, f"stream.html?v={A}")
        assert page.locator("#stream-lines a.at").first.get_attribute("href") == f"https://youtu.be/{A}?t=1"
        assert page.locator("#stream-video button").count() == 0
        opened(page, s, f"stream.html?v={C}")
        assert_clean(page)
