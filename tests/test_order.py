"""The order of the lists: by day, by place from east to west, and by how often or how long (T-221, D-257)."""

import re

import pytest

from tests.helpers import seed_archive, tick_all, write_srt
from tests.test_browser import _served, altered, assert_clean, browser, goto, page, searched  # noqa: F401  (fixtures)
from vodlore import export, indexer, places, report, towns

# name, day, country, town, its position, how often "zebra" is said, seconds
STREAMS = [("auckland000", "2024-02-01", "NZ", "Auckland", (-36.8, 174.8), 3, 4000), ("rotorua0000", "2023-02-01", "NZ", "Rotorua", (-38.1, 176.3), 1, 9000),
           ("somewhere00", "2022-05-01", "JP", None, None, 6, 5000), ("honolulu000", "2021-05-01", "US", "Honolulu", (21.3, -157.9), 2, 6000),
           ("noplace0000", "2020-05-01", None, None, None, 4, 7000)]
EAST = ["New Zealand", "Japan", "United States of America", "place not known"]


def made(root_dir):
    root, cfg, conn = seed_archive(root_dir)
    blocks = []
    for name, day, code, town, at, n, long in STREAMS:
        # ten seconds between two of them: closer ones are one line
        write_srt(root / "data" / "subs" / f"{name}.en.srt", [(5 + 60 * i, "big zebra here") for i in range(n)])
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_path, subs_status) VALUES (?,?,?,?,?,'fetched')",
                     (name, f"t-{name}", day, long, f"data/subs/{name}.en.srt"))
        conn.commit()
        if code:
            places.add(conn, root, code, [name])
        if town:
            blocks += towns.block(town, code, at, [(name, "")], "x")
    (root / towns.FILE).write_text("\n".join(blocks) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    tick_all(conn, root)
    indexer.index(conn, cfg, root, now=1_700_000_000)
    return root, cfg, conn


def test_a_country_without_a_town_says_where_it_is(tmp_path):
    _, _, conn = made(tmp_path / "arch")
    said = places.build(conn)
    assert list(said["lon"]) == ["JP"] and 130 < said["lon"]["JP"] < 142, "only the one that has no town"
    assert 165 < places.middle("NZ") < 180 and -130 < places.middle("US") < -80, "the largest outline, not the islands over the date line"
    conn.close()


@pytest.fixture(scope="module", params=["rare", "common"])
def site(request, tmp_path_factory):
    """The same archive twice: a word with all its places in one file, and one with a file for each year."""
    root, cfg, conn = made(tmp_path_factory.mktemp("order") / "arch")
    with pytest.MonkeyPatch.context() as patch:
        if request.param == "common":
            patch.setattr(export, "COLD_MAX", 3)
        export.export(conn, cfg, root)
    if request.param == "common":                                  # the page has the same number
        code = (root / "site/said.js").read_text(encoding="utf-8")
        assert code.count(f"COLD_MAX = {export.COLD_MAX};") == 1
        (root / "site/said.js").write_text(code.replace(f"COLD_MAX = {export.COLD_MAX};", "COLD_MAX = 3;"), encoding="utf-8")
    with _served(root, conn, cfg) as s:
        yield s


def heads(pg, box="#results"):
    return [t.split("\n") for t in pg.locator(f"{box} > .part > .part-head").all_inner_texts()]


def days(pg, box="#results"):
    return pg.locator(f"{box} .when").all_inner_texts()


def press(pg, name):
    pg.locator("#order").get_by_role("button", name=name, exact=True).click()


@pytest.mark.browser
def test_a_word_from_east_to_west_and_back(page, site):  # noqa: F811
    goto(page, site, "words.html?q=zebra")
    searched(page)
    page.locator("#results > li").nth(15).wait_for()
    assert days(page)[0] == "2024-02-01" and days(page)[-1] == "2020-05-01"
    press(page, "East to west")
    page.locator("#results > .part").nth(3).wait_for()
    page.locator("#results .said").nth(3).wait_for()
    said = heads(page)
    assert [name for name, _ in said] == EAST and page.url.endswith("o=east")
    all_of = report.search(site["conn"], site["cfg"], "zebra")
    assert sum(int(told.split()[0]) for _, told in said) == all_of == 16, "the headings count what the command line counts"
    assert days(page) == ["2023-02-01"] + 3 * ["2024-02-01"], "Rotorua is east of Auckland, and only the first country is open"
    assert page.locator("#results .nth").all_inner_texts() == ["Rotorua"] + 3 * ["Auckland"]
    offered = page.locator("#play-note")
    assert offered.inner_text() == "8 seconds each", "four lines, and those are what plays"
    page.locator(".part-head", has_text="Japan").click()
    page.locator(".part", has_text="Japan").locator(".said").nth(5).wait_for()
    assert offered.inner_text() == "the first 10, 8 seconds each, about 1 minute", "in the order of the list"
    page.locator(".part-head", has_text="New Zealand").click()
    assert page.locator(".part", has_text="New Zealand").locator(".said").first.is_hidden()
    page.reload()                                                  # the address keeps it
    page.locator("#results > .part").nth(3).wait_for()
    assert [name for name, _ in heads(page)] == EAST
    press(page, "East to west")
    page.wait_for_url("**o=west")
    page.wait_for_function("document.querySelector('#results .part-head')?.innerText.startsWith('United States')")
    assert [name for name, _ in heads(page)] == [EAST[2], EAST[1], EAST[0], EAST[3]], "what has no place stays last"
    assert page.locator("#order [aria-pressed=true]").inner_text() == "West to east"
    assert_clean(page)


@pytest.mark.browser
def test_a_word_by_how_often_and_by_day(page, site):  # noqa: F811
    goto(page, site, "words.html?q=zebra&o=most")
    page.locator("#results .said").nth(5).wait_for()
    said = heads(page)
    assert [told for _, told in said] == ["6 times", "4 times", "3 times", "2 times", "1 time"] and "t-somewhere" in said[0][0]
    top = report.search(site["conn"], site["cfg"], "zebra", year=2022)
    assert said[0][1] == f"{top} times"
    assert page.locator("#results .at").all_inner_texts() == [f"0:0{m}:05" for m in range(6)], "inside a stream as it was said"
    assert page.locator("#results .stream-name").first.is_hidden(), "the heading has the title"
    press(page, "Most said first")
    page.wait_for_function("document.querySelector('#results .part-head .side-meta')?.innerText === '1 time'")
    press(page, "Newest first")
    page.locator("#results > li").nth(15).wait_for()
    assert "o=" not in page.url
    press(page, "Newest first")
    page.wait_for_function("document.querySelector('#results .when')?.innerText === '2020-05-01'")
    page.locator("#results > li").nth(15).wait_for()
    assert days(page) == sorted(days(page)) and page.locator("#results .at").all_inner_texts()[:4] == [f"0:0{m}:05" for m in range(4)]
    page.select_option("#f-year", "2024")
    page.wait_for_function("document.querySelectorAll('#results > li').length === 3")
    press(page, "East to west")
    page.wait_for_function("document.querySelectorAll('#results > .part').length === 1")
    assert heads(page) == [["New Zealand", "3 times"]], "a filter stays on"
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("order", ["", "&o=east"])
def test_on_a_phone_the_pencil_stands_beside_the_play_button(page, site, order):  # noqa: F811
    """D-258: no wide "Suggest a change" in each line; who listens still hears the words."""
    page.set_viewport_size({"width": 390, "height": 844})
    altered(page, site, "meta", lambda m: m | {"features": m["features"] | {"suggest_changes": True}})
    goto(page, site, f"words.html?q=zebra{order}")
    row = page.locator("#results li:has(> .said)").first
    row.wait_for()
    pencil, play, said = (row.locator(x).bounding_box() for x in (".change", ".play", ".said"))
    assert pencil["width"] >= 40 and pencil["height"] >= 36, "for a finger"
    assert play["x"] + play["width"] <= pencil["x"] and pencil["x"] + pencil["width"] <= 390 and pencil["y"] + pencil["height"] <= said["y"] + 1
    row.get_by_role("button", name="Suggest a change").click()
    row.locator(".change-form").wait_for()
    assert row.locator(".change-form").bounding_box()["y"] > said["y"], "the form opens below what was said"
    assert_clean(page)


@pytest.mark.browser
def test_after_a_minute_without_a_server_the_same_press_works(page, site):  # noqa: F811
    """31 December 2026: the machine with the files started anew, and a press stayed dead until the page was loaded again."""
    goto(page, site, "words.html?q=zebra")
    page.locator("#results > li").first.wait_for()
    page.route("**/player.js", lambda r: r.fulfill(status=502))
    page.locator("#play-them").click()
    page.locator("#play-note", has_text="player.js: the server did not send it").wait_for()
    page.unroute("**/player.js")
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<title>player</title>", content_type="text/html"))
    page.locator("#play-them").click()
    page.locator(".player").wait_for()


@pytest.mark.browser
def test_a_sentence_in_another_order(page, site):  # noqa: F811
    goto(page, site, "words.html?q=big+zebra&o=east")
    page.wait_for_function("document.querySelectorAll('#results > .part').length === 4 && !document.getElementById('more').textContent")
    said = heads(page)
    assert [name for name, _ in said] == EAST and sum(int(told.split()[0]) for _, told in said) == report.search(site["conn"], site["cfg"], "big zebra")
    assert_clean(page)


@pytest.mark.browser
def test_the_streams_by_place_and_by_length(page, site):  # noqa: F811
    goto(page, site, "index.html?o=long")
    assert re.findall(r"t-(\w+)", " ".join(page.locator("#videos .name").all_inner_texts()))[:5] == ["rotorua0000", "noplace0000", "honolulu000", "somewhere00", "auckland000"]
    press(page, "East to west")
    page.locator("#videos > .part").nth(3).wait_for()
    assert [h[0] for h in heads(page, "#videos")] == EAST and heads(page, "#videos")[3][1] == "4 streams", "three more of the archive have no place"
    assert page.locator("#videos .name").all_inner_texts() == ["t-rotorua0000", "t-auckland000"]
    assert page.inner_text("#f-count") == "8 videos"
    page.select_option("#f-place", "JP")
    page.wait_for_function("document.querySelectorAll('#videos > .part').length === 1")
    assert page.locator("#order").is_hidden() and heads(page, "#videos") == [["Japan", "1 stream"]], "one stream has no order"
    assert_clean(page)


@pytest.mark.browser
def test_the_countries_beside_the_globe(page, site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 1000, "height": 700})
    goto(page, site, "map.html?v=countries")
    names = lambda: page.locator("#days .lands a > span:first-child").all_inner_texts()  # noqa: E731
    page.locator("#days .orders").wait_for()
    assert names() == ["New Zealand", "Japan", "United States of America"], "two streams, then by name"
    for button, turned, want in (("East to west", "West to east", EAST[:3]), ("Last visited", "Longest ago", EAST[:3]), ("A to Z", "Z to A", ["Japan", EAST[0], EAST[2]])):
        page.locator("#days .orders").get_by_role("button", name=button).click()
        assert names() == want, button
        page.locator("#days .orders").get_by_role("button", name=button).click()
        assert names() == want[::-1] and page.locator("#days [aria-pressed=true]").inner_text() == turned
    assert "o=name-back" in page.url
    page.reload()
    page.locator("#days .orders").wait_for()
    assert names() == [EAST[2], EAST[0], "Japan"]
