"""A day that nobody recorded on the pages (D-278): a fan's map (D-146) and a trip that has only towns. Places with
their days, how it went on from each, no line, no kilometres, and who marked them.

Day 1 goes Mill - Castle - Mill, so the way passes one place twice; day 2 has one pin beside
a harbour and ends in an inn, which no page may know."""

import json

import pytest

from tests.helpers import A, C, seed_archive, write_srt
from tests.test_browser import _served, assert_clean, browser, goto, map_ready, on_screen, page  # noqa: F401
from tests.test_fanmap import kml, pin, put
from tests.test_roadtrip import ROAD, on_trip
from tests.test_ways import at, by_hand, chapters, was_in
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


@pytest.fixture(scope="module")
def town_site(tmp_path_factory):
    """Bonn and Aachen on day 1, then from there, the nearer one, by plane to Lisbon; the way from Bonn to Aachen was drawn by hand."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    conn.execute("UPDATE videos SET stream_date='2024-03-02' WHERE youtube_id=?", (C,))
    conn.commit()
    was_in((root, cfg, conn), A=["Aachen", "Bonn"], C=["Lisbon"])
    recap.add_challenge(conn, root, "trip1", "Swim", link=None)
    by_hand(root, {"day": 1, "from": at("Bonn"), "to": at("Aachen"), "by": "bike", "line": [at("Bonn"), [6.5, 50.9], at("Aachen")]})
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root)
    chapters(conn, (1, 1200, "Walking in Bonn"), (3, 60, "Flying to Lisbon"))
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


NAMES = """(id) => [...new Set(document.getElementById('map').map.queryRenderedFeatures({ layers: [id] }).map((f) => `${f.properties.name} ${f.properties.days}`))].sort()"""


def test_a_trip_of_towns_has_a_dot_for_each_and_a_plane_between_two(page, town_site):  # noqa: F811
    goto(page, town_site, "map.html?c=trip1")
    map_ready(page)
    assert page.evaluate(NAMES, "start") == ["Aachen Day 1", "Bonn Day 1", "Lisbon Day 2"]
    lines = page.evaluate("document.getElementById('map').map.querySourceFeatures('routes').map((f) => f.properties.day)")
    assert set(lines) == {"1"}, "only what was drawn by hand is a line"
    assert page.locator("#route-key").is_visible() and page.locator("#stop-key").is_visible() and page.locator("#moment-key").is_hidden()
    one, two = (page.locator(f'#days [data-day="{d}"] .went-line') for d in (1, 2))
    assert [x.get_attribute("title") for x in one.locator(".went-by").all()] == ["by bike"] and two.locator(".went-by").get_attribute("title") == "by plane"
    inside = page.evaluate("wentLine({ places: [[`Bonn`]], ways: { 1: [[0, ``, `boat`]] } }, 1).textContent")
    assert inside == "Bonn (with a boat trip)", "what happened in one town is no way to it"
    assert " ".join(two.inner_text().split()).startswith("Aachen") and "Lisbon" in two.inner_text()
    assert "Nobody recorded the way between the places." in page.inner_text("#days") and "marked by" not in page.inner_text("#days")
    page.get_by_role("group", name="Show a town on the map").get_by_role("button", name="Lisbon").click()
    page.locator(".place .place-name", has_text="Lisbon").wait_for()
    page.wait_for_function("() => { const m = document.getElementById('map').map; return !m.isMoving() && m.getZoom() > 9; }")
    assert page.locator(".place a").first.get_attribute("href").startswith(f"stream.html?v={C}&t=60")
    assert_clean(page)


def test_the_page_of_such_a_trip_names_its_towns(page, town_site):  # noqa: F811
    goto(page, town_site, "trip.html?c=trip1")
    page.locator(".box-route .stop").first.wait_for()
    assert sorted(page.locator(".box-route .stop-name").all_text_contents()) == ["Aachen 1", "Bonn 1", "Lisbon 2"]
    page.locator('[data-day="2024-03-02"]').first.click()
    page.locator(".went-line .went-by").wait_for()
    assert [d.get_attribute("data-days") for d in page.locator(".box-route .stop.on").all()] == ["2"]
    assert_clean(page)


def test_the_journey_goes_from_town_to_town_without_a_trail(page, town_site):  # noqa: F811
    on_trip(page, town_site, "map.html?c=trip1&d=2", speed=100)
    page.evaluate(f"() => {{ window.most = 0; setInterval(() => {{ const road = ({ROAD})('riding'); if (road) most = Math.max(most, road.length); }}, 5); }}")
    page.get_by_role("button", name="Play this trip").click()
    page.wait_for_function(f"() => {{ const road = ({ROAD})('ridden'); return road && road.length === 1; }}")
    page.wait_for_function("cards.length === 1")
    assert page.locator(".visit-text .went-by").last.get_attribute("title") == "by plane" and "Lisbon" in page.evaluate("cards")[0]
    page.get_by_role("button", name="Play again").wait_for()
    assert page.evaluate("most") == 0, "a flight has no trail, the day before has the line that was drawn"


def test_the_map_has_no_line_of_a_fans_map_and_plays_a_pin(page, fan_site):  # noqa: F811
    goto(page, fan_site, "map.html?c=trip1")
    map_ready(page)
    assert page.evaluate("document.getElementById('map').map.queryRenderedFeatures({ layers: ['route'] }).length") == 0
    assert page.locator("#moment-key").is_visible() and page.locator("#route-key").is_hidden()
    side = page.inner_text("#days")
    assert "Places marked by a fan. Nobody recorded the way between the places." in side
    assert " km" not in side and "no route" not in side and "Inn" not in side
    assert page.locator('#days [data-day="1"] .moments li').all_inner_texts() == ["0:10:00\nMill", "0:30:00\nCastle", "0:35:00\nMill"]
    page.mouse.click(*on_screen(page, *CASTLE))
    pop = page.locator(".place")
    pop.wait_for()
    assert pop.locator(".place-name").inner_text() == "Castle"
    assert pop.locator("a").get_attribute("href") == f"stream.html?v={A}&t=1800"
    page.keyboard.press("Escape")
    page.click("#days .badge >> nth=1")                          # a day with one pin that shows can be opened too
    page.wait_for_function("location.search === '?c=trip1&d=2'")
    map_ready(page)
    assert "Harbour <b>" in page.inner_text('#days [data-day="2"]')
    assert_clean(page)


def test_a_word_stands_at_the_last_place_before_it(page, fan_site):  # noqa: F811
    """0:15 is at the mill and 0:31 at the castle: nobody knows when they left."""
    goto(page, fan_site, "words.html?q=hello")
    page.locator("#route .dot").first.wait_for()
    assert sorted(page.locator("#route .dot title").all_text_contents()) == ["Castle, day 1: 1 time", "Mill, day 1: 1 time"]
    assert "2 of 2 said during a trip on the map" in page.inner_text("#route") and "Places marked by a fan." in page.inner_text("#route")
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 1280])
def test_no_page_has_kilometres_for_it(page, fan_site, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    goto(page, fan_site, "index.html")
    page.locator("#trips .way .stop").first.wait_for(state="attached")
    assert " km" not in page.inner_text("#trips") and "marked by" not in page.inner_text("#trips")
    page.locator("#trips .trip").first.click()
    page.locator("#trips .fan").wait_for()
    goto(page, fan_site, "trip.html?c=trip1")
    page.locator(".box-route .stop.on").first.wait_for(state="attached")
    text = page.inner_text("main")
    assert "Travelled" not in text and " km" not in text and "Places marked by a fan." in text
    assert not page.locator(".box-route .today").get_attribute("d") and not page.locator(".box-route .way path").first.get_attribute("d")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    goto(page, fan_site, "year.html")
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
    said = page.inner_text("#days .fan") + page.locator("#stop-key").text_content()
    assert "Ann <i>" in said and "\uae30\ub85d" in said and "Nobody" not in said and "town" not in said
