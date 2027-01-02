"""The small things of the panel's round eleven (T-157), each in the page that has it."""

import json
import re

import pytest

from tests.test_browser import (altered, assert_clean, browser, goto, map_ready, moment_site, page, searched,  # noqa: F401  (fixtures)
                                talk_site, told_site, trip_site)
from tests.test_year_page import year_site  # noqa: F401

pytestmark = pytest.mark.browser


def index_files(page):  # noqa: F811
    return [u.split("/data/words/")[1] for u in page.log["requests"] if "/data/words/index-" in u]


def test_a_search_asks_for_the_one_index_file_that_is_there(page, told_site):  # noqa: F811
    goto(page, told_site, "words.html?q=ferry")
    searched(page)
    assert index_files(page) == ["index-f.json"] and page.inner_text("#summary").startswith("12 times")
    page.log["requests"].clear()
    goto(page, told_site, "words.html?q=quartz")
    searched(page)
    assert index_files(page) == [] and page.inner_text("#summary") == "not said (or not indexed yet)"
    assert_clean(page)


def test_a_site_whose_meta_is_older_finds_its_words(page, told_site):  # noqa: F811
    """While an upload runs, the new page can meet the old data."""
    altered(page, told_site, "meta", lambda m: {k: v for k, v in m.items() if k != "index"})
    goto(page, told_site, "words.html?q=ferry")
    searched(page)
    assert index_files(page) == ["index-fe.json", "index-f.json"] and page.inner_text("#summary").startswith("12 times")


def test_two_words_in_one_line_are_one_line(page, talk_site):  # noqa: F811
    """The numbers count each word (as `vodlore search` does), the list shows a line once."""
    goto(page, talk_site, "words.html?q=road|end")
    searched(page)
    times = int(page.inner_text("#summary").split(" ")[0].replace(",", ""))
    more = page.locator("#more button", has_text="Show")
    while more.count():
        shown = page.locator("#results > li").count()
        more.first.click()
        page.wait_for_function("(n) => document.querySelectorAll('#results > li').length > n || !document.querySelector('#more button')", arg=shown)
    rows = page.evaluate("""() => [...document.querySelectorAll('#results > li')].map((li) => {
      const [, yid, t] = li.querySelector('a.at').href.match(/v=([^&]+)(?:&t=(\\d+))?/); return [yid, Number(t || 0), li.querySelectorAll('mark').length]; })""")
    assert len(rows) < times and max(n for *_, n in rows) > 1, "some lines hold both"
    for (yid, t, _), (other, before, _) in zip(rows, rows[1:]):
        assert yid != other or t - before >= 1, "no line stands in the one above it"
    assert_clean(page)


@pytest.mark.parametrize("asked, told", [("\uace0\uc591\uc774", True), ("cat", False), ("2024", False), ("cat|\uace0\uc591\uc774", False)])
def test_a_word_in_other_letters_says_which_language_is_spoken_here(page, talk_site, asked, told):  # noqa: F811
    goto(page, talk_site, f"words.html?q={asked}")
    searched(page)
    hint = page.locator("#asked-in")
    assert hint.is_visible() == told
    if told:
        assert hint.inner_text() == "Most streams here are spoken in English (47 of 48): try the word in that language, too."
        page.fill("#q", "")
        page.keyboard.press("Enter")
        page.locator("#before").wait_for()
        assert hint.is_hidden()


def test_a_trip_is_called_a_trip_and_a_bar_has_only_its_number(browser, page, told_site):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    ctx.add_init_script("localStorage.setItem('language', 'ko')")
    pg = ctx.new_page()
    pg.goto(told_site["url"] + "/words.html?q=ferry|world|hello")
    pg.locator("#bars button").first.wait_for()
    assert pg.locator("#bars .plot-names span").all_inner_texts() == ["2023", "2024", "2025"]
    assert pg.locator("#bars button").first.get_attribute("aria-label").startswith("2023\ub144")
    pg.locator("#f-show").click()
    assert "\uc5ec\ud589" in pg.locator("#fits .kinds button").all_inner_texts()
    ctx.close()
    goto(page, told_site, "words.html")
    page.locator("#before").wait_for()
    assert "Trip" in page.locator("#fits .kinds button").all_inner_texts() and page.locator("#suggestions").is_hidden()


def test_a_random_moment_shows_its_picture_and_the_picture_plays(page, year_site):  # noqa: F811
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<title>player</title>player", content_type="text/html"))
    altered(page, year_site, "videos", lambda v: {k: x | {"pic": 1} for k, x in v.items()})
    page.route("**/data/pictures/*.jpg", lambda r: r.fulfill(body=b"\xff\xd8\xff", content_type="image/jpeg"))
    goto(page, year_site, "words.html")
    page.locator("#random-moment").click()
    tile = page.locator(".player button.best-one")
    tile.wait_for()
    said = tile.inner_text().split("\n")
    assert said[0] and " 20" in said[1] and "-0" not in said[1], "its name, and a day in words"
    assert page.locator(".player img").count() == 1 and page.locator(".player .play").count() == 0
    tile.click()
    page.locator(".player iframe").wait_for()


@pytest.mark.parametrize("path, most", [("index.html", 1632), ("words.html?q=ferry", 1632), ("moments.html", 1632), ("trip.html", 1632),
                                        ("map.html", 3100), ("country.html", 3100), ("year.html?y=2025", 3100)])
def test_lists_end_at_1600_and_maps_do_not(page, told_site, path, most):  # noqa: F811
    page.set_viewport_size({"width": 3100, "height": 1200})
    goto(page, told_site, path)
    page.wait_for_load_state("networkidle")
    box = page.locator(".page, main").first.bounding_box()
    assert (box["width"], box["x"]) == (most, (3100 - most) / 2)


def test_a_town_on_the_map_has_one_name(page, trip_site):  # noqa: F811
    """The map library writes a second one in local letters, for which most fonts are not here."""
    altered(page, trip_site, "meta", lambda m: m | {"world_tiles": "world.pmtiles"})
    page.route("**/data/tiles/world.pmtiles", lambda r: r.fulfill(status=404))
    goto(page, trip_site, "map.html")
    page.wait_for_function("document.getElementById('map').map?.getStyle?.()?.layers?.some((l) => l.id === 'places_locality')")
    fields = page.evaluate("""() => document.getElementById('map').map.getStyle().layers.filter((l) => l.source === 'globe' && l.type === 'symbol' && l.layout['text-field'])
      .map((l) => [l.id, JSON.stringify(l.layout['text-field'])])""")
    towns = dict(fields)["places_locality"]
    assert towns.startswith('["coalesce",["get","name:en"],["get","name:en"],["case"') and not [i for i, f in fields if "pgf:name" in f or "name2" in f]


def test_the_busiest_week_has_no_more_hours_than_a_week(page, year_site):  # noqa: F811
    stats = json.loads((year_site["root"] / "site/data/stats.json").read_text())
    assert all(h <= 168 for _, h in stats["weeks"])
    altered(page, year_site, "timeline", lambda t: {d: x | {"hours": 217} if d == max(k for k in t if k != "undated") else x for d, x in t.items()})
    goto(page, year_site, "index.html")
    titles = page.locator(".hm-cell[data-week]").evaluate_all("(all) => all.map((e) => e.title)")
    hours = [float(re.search(r", ([0-9.,]+) h", t)[1].replace(",", "")) for t in titles]
    assert max(hours) <= 168 and max(hours) > 24
