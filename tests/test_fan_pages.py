"""A fan's map on the pages (D-146): a dashed way between its pins, no kilometres, who marked it.

Day 1 goes Mill - Castle - Mill, so the way passes one place twice; day 2 has one pin beside
a harbour and ends in an inn, which no page may know."""

import json

import pytest

from tests.helpers import A, C, seed_archive, write_srt
from tests.test_browser import _served, assert_clean, browser, goto, map_ready, on_screen, page  # noqa: F401
from tests.test_fanmap import kml, pin, put
from vodlore import collections, export, geo, indexer, recap

pytestmark = pytest.mark.browser
MILL, CASTLE = (16.1, 48.1), (16.4, 48.4)


@pytest.fixture(scope="module")
def fan_site(tmp_path_factory):
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    write_srt(root / f"data/subs/{A}.en.srt", [(900, "hello"), (1860, "hello again")])
    conn.execute("UPDATE videos SET index_dirty=1")
    conn.execute("UPDATE videos SET stream_date='2024-03-02' WHERE youtube_id=?", (C,))         # the day after: the page opens days
    conn.commit()
    toml = root / collections.DIR / "trip1.toml"
    toml.parent.mkdir(parents=True, exist_ok=True)
    toml.write_text(f'title = "Trip One"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n[[videos]]\nyoutube_id = "{C}"\nday = 2\n')
    put(root, kml([pin("Mill", 48.1, 16.1, A, "10:00"), pin("Castle", 48.4, 16.4, A, "30:00"), pin("Mill", 48.1, 16.1, A, "35:00")],
                  [pin("Harbour <b>", 48.5, 16.6, C, "15:00"), pin("Lake Inn", 48.6, 16.7, C, "58:00")]))
    recap.add_challenge(conn, root, "trip1", "Swim", link=None)
    collections.import_all(conn, root)
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def test_the_map_draws_the_way_dashed_and_plays_a_pin(page, fan_site):  # noqa: F811
    goto(page, fan_site, "map.html?c=trip1")
    map_ready(page)
    kinds = """(id) => [...new Set(document.getElementById('map').map.queryRenderedFeatures({ layers: [id] }).map((f) => f.properties.day))].sort()"""
    assert page.evaluate(kinds, "guess") == ["1"] and page.evaluate(kinds, "route") == []
    assert page.locator("#guess-key").is_visible() and page.locator("#route-key").is_hidden()
    side = page.inner_text("#days")
    assert "Places marked by a fan. The dashed line joins them; nobody recorded the way between." in side
    assert " km" not in side and "no route" not in side and "Inn" not in side
    assert page.locator('#days [data-day="1"] .moments li').all_inner_texts() == ["0:10:00\nMill", "0:30:00\nCastle", "0:35:00\nMill"]
    page.mouse.click(*on_screen(page, *CASTLE))
    pop = page.locator(".place")
    pop.wait_for()
    assert pop.locator(".place-name").inner_text() == "Castle"
    assert pop.locator("a").get_attribute("href") == f"https://youtu.be/{A}?t=1800"
    page.keyboard.press("Escape")
    page.click("#days .badge >> nth=1")                          # a day with one pin that shows can be opened too
    page.wait_for_function("location.search === '?c=trip1&d=2'")
    map_ready(page)
    assert "Harbour <b>" in page.inner_text('#days [data-day="2"]')
    assert_clean(page)


def test_a_word_stands_between_the_right_two_pins(page, fan_site):  # noqa: F811
    """0:15 is a quarter of the way to the castle, 0:31 a fifth of the way back from it."""
    goto(page, fan_site, "words.html?q=hello")
    page.locator("#route .dot").first.wait_for()
    x0, x1 = page.evaluate("""() => {
      const [a, b] = document.querySelector('#route .way .guess').getAttribute('d').split('M')[1].split('L').map((p) => Number(p.split(' ')[0]));
      return [a, b]; }""")
    at = sorted((float(d.get_attribute("cx")) - x0) / (x1 - x0) for d in page.locator("#route .dot").all())
    assert at == pytest.approx([0.25, 0.8], abs=0.02)
    assert page.locator("#route .dot title").all_text_contents() == ["on the way, day 1: 1 time"] * 2
    assert "2 of 2 said during a trip on the map" in page.inner_text("#route") and "Places marked by a fan." in page.inner_text("#route")
    assert_clean(page, allow_404_under="/data/words/")


@pytest.mark.parametrize("width", [390, 1280])
def test_no_page_has_kilometres_for_it(page, fan_site, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    goto(page, fan_site, "index.html")
    page.locator("#trips .guess").wait_for(state="attached")
    dashes = "(e) => getComputedStyle(e).strokeDasharray"
    assert page.locator("#trips .way .guess").evaluate(dashes) != "none"
    assert " km" not in page.inner_text("#trips") and "marked by" not in page.inner_text("#trips")
    page.locator("#trips .trip").first.click()
    page.locator("#trips .fan").wait_for()
    goto(page, fan_site, "trip.html?c=trip1")
    page.locator(".box-route .today.guess").wait_for(state="attached")
    text = page.inner_text("main")
    assert "Travelled" not in text and " km" not in text and "Places marked by a fan." in text
    assert page.locator(".box-route .today").evaluate(dashes) != "none" and page.locator(".box-route .today").get_attribute("d")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    goto(page, fan_site, "stats.html")
    page.wait_for_load_state("networkidle")
    assert " km" not in page.inner_text("main")
    assert_clean(page)


def test_a_name_that_was_given_stands_there_and_korean_has_it_all(page, fan_site):  # noqa: F811
    trips = json.loads((fan_site["root"] / "site/data/trips.json").read_text())
    trips["trips"]["1"]["fan"] = "Ann <i>"
    page.route("**/data/trips.json", lambda r: r.fulfill(json=trips))
    goto(page, fan_site, "map.html?c=trip1")
    page.locator("#days .fan").wait_for()
    assert page.inner_text("#days .fan").startswith("Places marked by Ann <i>.")
    page.evaluate("localStorage.setItem('language', 'ko')")
    page.reload()
    page.locator("#days .fan").wait_for()
    said = page.inner_text("#days .fan") + page.inner_text("#guess-key")
    assert "Ann <i>" in said and "\uc810\uc120" in said and "dashed" not in said and "joins" not in said
