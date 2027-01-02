"""The globe of the countries from cold to hot (T-182, D-223), and the journey from one to the next (T-183, D-224)."""

import json
from pathlib import Path

import pytest

from tests.test_browser import LIT, SMALL, altered, assert_clean, browser, goto, map_ready, page, pressed, setting, world_site, world_trip_site  # noqa: F401  (fixtures)
from tests.test_year_picture import SPIED, painted, saved

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
HEATS = """() => { const m = document.getElementById('map').map, out = {};
  for (const f of m.querySourceFeatures('countries')) out[f.properties.c] = m.getFeatureState({ source: 'countries', id: f.id }).heat;
  return Object.fromEntries(Object.entries(out).filter(([, n]) => n)); }"""
CARDS = """window.cards = [];
  document.addEventListener("DOMContentLoaded", () => new MutationObserver(() => {
    const box = document.getElementById("arrival"), at = document.querySelector('.visit[data-age="0"] .visit-text');
    const text = [...(at ? at.children : []), ...box.children].filter((e) => e.tagName !== "BUTTON").map((e) => [...e.childNodes].map((c) => c.textContent).filter(Boolean).join(" ")).join(" | ");
    if (!box.hidden && text && text !== window.cards.at(-1)) window.cards.push(text);
  }).observe(document.getElementById("arrival"), { childList: true, attributes: true }));"""
THREE = ["South Korea new | 1 June 2023 | 1/3 countries", "Japan new | 1 March 2024 | 2/3 countries", "Germany new | 1 February 2025 | 3/3 countries"]


def opened(page, site, address="map.html?v=countries", speed=None):  # noqa: F811
    page.set_viewport_size(SMALL)
    page.add_init_script(CARDS)
    painted(page)
    altered(page, site, "videos", lambda videos: {k: v | {"pic": 1} for k, v in videos.items()})
    if speed is not None:
        page.add_init_script(f"localStorage.setItem('journey-speed', localStorage.getItem('journey-speed') || '{speed}')")
    goto(page, site, address)
    map_ready(page)


def test_the_countries_go_from_cold_to_hot(page, world_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    opened(page, world_site)
    legend = page.locator("#country-legend")
    colour = "JSON.stringify(document.getElementById('map').map.getPaintProperty('country', 'fill-color'))"
    assert pressed(page, "colours") == "Visited" and "Streams in each country" not in legend.inner_text() and "heat" not in page.evaluate(colour)
    setting(page, "Most visited")
    assert pressed(page, "colours") == "Most visited" and "by=streams" in page.url and page.evaluate(HEATS) == {"KR": 1, "JP": 1, "DE": 1}
    assert [t for t in page.locator(".heat-bar span").all_inner_texts()] == ["1\u20132", "3\u20139", "10\u201329", "30\u201399", "100+"]
    assert not page.locator("#visited-key").is_visible()
    five = page.evaluate("[1, 2, 3, 4, 5].map((n) => getComputedStyle(document.documentElement).getPropertyValue(`--heat-${n}`).trim())")
    assert len(set(five)) == 5 and all(c in page.evaluate(colour) for c in five), "on the globe the colours of the legend"
    page.reload()
    map_ready(page)
    assert pressed(page, "colours") == "Most visited" and page.evaluate("document.getElementById('heat').children.length") == 2, "the address keeps it"
    setting(page, "Visited")
    assert "by=" not in page.url and "heat" not in page.evaluate(colour)
    assert_clean(page)


def test_the_journey_goes_from_country_to_country(page, world_site):  # noqa: F811
    opened(page, world_site, speed=100)
    page.get_by_role("button", name="Play the journey").click()
    page.locator(".visit.first").first.wait_for(state="attached")
    assert page.locator(".visit img").first.get_attribute("alt") == ""
    page.locator("#arrival button").wait_for()                                # it ends by itself
    assert page.evaluate("cards") == [*THREE, "3 countries | 3 arrivals"]
    assert page.locator(".visit").count() == 0 and not page.evaluate("Boolean(document.getElementById('map').map.getLayer('way'))")
    assert pressed(page, "colours") == "Most visited" and page.evaluate(LIT) == "DE JP KR"
    assert page.get_by_role("button", name="Play again").is_visible() and page.input_value("#year-pick") == ""
    assert_clean(page)


def test_the_slider_changes_the_speed_while_it_plays(page, world_site):  # noqa: F811
    opened(page, world_site)
    speed = page.get_by_role("slider", name="Speed")
    assert speed.get_attribute("aria-valuetext") == "1.0 seconds a picture"
    speed.fill("0")
    assert speed.get_attribute("aria-valuetext") == "3.0 seconds a picture"
    page.get_by_role("button", name="Play the journey").click()
    page.wait_for_function("cards.length === 1")                              # a new country: six seconds, and it does not wait for them
    speed.fill("100")
    page.wait_for_function("cards.length > 1", timeout=2500)
    page.locator("#arrival button").wait_for()
    page.reload()
    map_ready(page)
    assert speed.get_attribute("aria-valuetext") == "0.2 seconds a picture", "the browser keeps it"
    assert_clean(page)


def test_stop_and_go_on_and_another_year(page, world_site):  # noqa: F811
    opened(page, world_site)
    page.locator("#speed").fill("0")
    page.get_by_role("button", name="Play the journey").click()
    page.wait_for_function("cards.length === 1")
    assert page.get_by_role("button", name="one place back").is_visible() and page.get_by_role("button", name="Pause").is_visible()
    page.get_by_role("button", name="Pause").click()
    assert page.locator(".visit").count() == 1 and page.evaluate(LIT) == "KR", "it stands where it was"
    page.locator("#speed").fill("100")
    page.get_by_role("button", name="Go on").click()
    page.locator("#arrival button").wait_for()
    assert page.get_by_role("button", name="Play again").is_visible() and page.get_by_role("button", name="one place back").is_hidden()
    assert page.evaluate("cards") == [*THREE, "3 countries | 3 arrivals"], "it goes on, and not from the start"
    page.select_option("#year-pick", "2024")
    assert page.locator("#arrival").is_hidden() and page.locator(".visit").count() == 0
    page.evaluate("cards.length = 0")
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    assert page.evaluate("cards") == ["Japan new | 1 Mar | 1/1 countries", "1 country | 1 arrival"], "that year alone"
    assert_clean(page)


STANDS = """() => { const at = document.querySelector('.visit[data-age="0"] .visit-text b'); return at && !document.getElementById('map').map.isMoving() ? at.firstChild.textContent : ''; }"""


def test_one_place_back_and_forward(page, world_site):  # noqa: F811
    """What was counted goes back, too, and several quick presses turn the globe once."""
    opened(page, world_site)
    page.locator("#speed").fill("0")
    back, on, count = page.get_by_role("button", name="one place back"), page.get_by_role("button", name="one place forward"), lambda: page.inner_text("#arrival")
    assert back.is_hidden() and on.is_hidden(), "before the first press there is nothing to go back to"
    page.keyboard.press("ArrowRight")
    page.get_by_role("button", name="Play the journey").click()
    page.wait_for_function(f"({STANDS})() === 'South Korea'")
    page.get_by_role("button", name="Pause").click()
    page.evaluate("() => { window.turns = 0; document.getElementById('map').map.on('movestart', () => turns++); }")
    on.click()
    assert count() == "2/3 countries" and page.evaluate(LIT) == "JP KR", "at once"
    on.click()
    page.wait_for_function(f"({STANDS})() === 'Germany'")
    assert count() == "3/3 countries" and page.evaluate("turns") == 1 and page.get_by_role("button", name="Go on").is_visible(), "it waits there"
    back.click()
    assert count() == "2/3 countries" and page.evaluate(LIT) == "JP KR" and page.locator(".visit").count() == 0
    page.wait_for_function(f"({STANDS})() === 'Japan'")
    page.evaluate("document.activeElement.blur()")
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    page.wait_for_function(f"({STANDS})() === 'South Korea'")
    assert count() == "1/3 countries" and page.evaluate(LIT) == "KR" and page.locator(".visit").count() == 1, "not before the first"
    page.locator("#speed").focus()
    page.keyboard.press("ArrowRight")
    assert count() == "1/3 countries" and page.input_value("#speed") != "0", "in a field the keys are the field's"
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("Space")
    page.locator("#speed").fill("100")
    page.locator("#arrival button").wait_for()
    assert count().startswith("3 countries") and back.is_hidden()
    assert_clean(page)


def test_a_far_way_takes_its_time(page, world_site):  # noqa: F811
    """The globe turned 80 degrees in 0.8 seconds, and people saw nothing but a jerk (D-247)."""
    opened(page, world_site, speed=100)
    page.evaluate("""() => { window.ways = []; const m = document.getElementById('map').map; let from, began;
      m.on('movestart', () => { from = m.getCenter(); began = performance.now(); });
      m.on('moveend', () => ways.push([from.distanceTo(m.getCenter()) / 1000, performance.now() - began])); }""")
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    far = [(km, ms) for km, ms in page.evaluate("ways") if km > 5000]
    assert far and all(ms > km * 0.25 for km, ms in far), far


def test_one_year_alone_from_town_to_town(page, world_site):  # noqa: F811
    """T-193: the page of a year leads to it. Of two towns on one day the nearer one comes first."""
    def two_towns(places):
        japan = next(c for c in places["countries"] if c[0] == "JP")
        korea = next(c for c in places["countries"] if c[0] == "KR")
        japan[4] += korea[4]                                     # 2023 had Japan, too, so in 2024 it is not new
        return places | {"towns": [["JP", "Tokyo", 35.7, 139.7, japan[4][:1]], ["JP", "Osaka", 34.7, 135.5, japan[4][:1]], ["KR", "Seoul", 37.6, 127.0, korea[4]]]}
    altered(page, world_site, "places", two_towns)
    opened(page, world_site, "map.html?v=countries&y=2023", speed=100)
    fresh = """() => { const m = document.getElementById('map').map; return [...new Set(m.querySourceFeatures('countries')
      .filter((f) => m.getFeatureState({ source: 'countries', id: f.id }).fresh).map((f) => f.properties.c))].sort().join(' '); }"""
    assert page.evaluate(LIT) == page.evaluate(fresh) == "JP KR" and page.locator("#days").get_by_text("all of them new").is_visible()
    find, found = page.get_by_role("searchbox", name="Find one"), lambda: [t.split("\n") for t in page.locator(".lands a").all_inner_texts()]
    find.fill("germany")
    assert found() == [["Germany", "not this year"]], "a later year is another year, too"
    find.fill("peru")
    assert found() == [["Peru", "still to go"]]
    find.fill("")
    page.select_option("#year-pick", "2024")
    assert page.evaluate(LIT) == "JP" and page.evaluate(fresh) == "" and page.locator("#fresh-key").is_hidden() and "not this year" in page.inner_text("#left-key")
    assert page.locator(".lands a").all_inner_texts() == ["Japan\n1 stream"] and page.get_by_role("link", name="The whole year").get_attribute("href") == "year.html?y=2024"
    find.fill("korea")
    assert ["South Korea", "not this year"] in found()
    far = page.evaluate("document.getElementById('map').map.getZoom()")
    page.evaluate("() => { window.near = 0; window.dots = 0; const m = document.getElementById('map').map; m.on('move', () => { window.near = Math.max(window.near, m.getZoom()); });"
                  " const add = m.addLayer.bind(m); m.addLayer = (l, ...more) => { if (l.id === 'passed-towns') window.dots++; return add(l, ...more); }; }")
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    assert page.evaluate("cards") == ["Japan | Tokyo, Osaka | 1 Mar | 1/1 countries", "1 country | 2 towns, 1 arrival"], "two near towns are one stop"
    assert page.evaluate("near") > far + 1 and page.evaluate("dots") > 0 and not page.evaluate("Boolean(document.getElementById('map').map.getLayer('passed-towns'))")
    assert page.input_value("#year-pick") == "2024" and pressed(page, "colours") == "Visited"
    page.select_option("#year-pick", "")
    page.wait_for_function(f"({LIT})() === 'DE JP KR'")                        # Germany comes into sight with the whole globe
    assert "y=" not in page.url and page.input_value("#year-pick") == "", "the field is read before the journey puts it back"
    assert_clean(page)


def test_a_year_on_the_globe_has_the_countries_of_its_page(page, world_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    years = json.loads((world_site["root"] / "site/data/years.json").read_text(encoding="utf-8"))
    assert len(years) == 3
    for year, facts in years.items():
        goto(page, world_site, f"year.html?y={year}")
        page.get_by_role("link", name="on the map").click()
        map_ready(page)
        assert page.input_value("#year-pick") == year and page.inner_text("#days .big-count b") == str(len(facts["countries"])), year
        assert page.evaluate(LIT) == " ".join(sorted(c[0] for c in facts["countries"])), year
    assert_clean(page)


def test_with_less_motion_nothing_pops_up_or_turns(page, world_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    opened(page, world_site, speed=100)
    page.evaluate("""() => { window.most = 0; new MutationObserver(() => { window.most = Math.max(window.most, document.querySelectorAll('.visit').length); })
      .observe(document.getElementById('map'), { childList: true, subtree: true }); }""")
    middle = "(() => { const c = document.getElementById('map').map.getCenter(); return [c.lng, c.lat]; })()"
    before = page.evaluate(middle)
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    assert page.evaluate("cards") == [*THREE, "3 countries | 3 arrivals"] and page.evaluate("most") == 0 and page.evaluate(middle) == before
    assert_clean(page)


def test_nothing_of_it_stays_on_the_trips(page, world_trip_site):  # noqa: F811
    opened(page, world_trip_site)
    page.locator("#speed").fill("0")
    page.get_by_role("button", name="Play the journey").click()
    page.wait_for_function("cards.length === 1")
    setting(page, "Drawn")
    page.wait_for_function("document.getElementById('map').map.getSource('countries') && document.getElementById('map').map.isStyleLoaded()")
    assert page.evaluate(HEATS) == {"KR": 1}, "another background knows it, too"
    page.get_by_role("button", name="Trips", exact=True).click()
    assert page.locator(".visit").count() == 0 and page.locator("#arrival").is_hidden()
    page.get_by_role("button", name="Countries", exact=True).click()
    assert page.inner_text("#days .big-count b") == "3" and page.get_by_role("button", name="Play the journey").is_visible()
    assert_clean(page)


def test_the_heatmap_is_saved_as_a_picture(page, world_site, tmp_path):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    page.add_init_script(SPIED)
    opened(page, world_site, "map.html?v=countries&by=streams&y=2024")
    file = saved(page, tmp_path, "#heat-save button")
    assert file.name.endswith("-2024.png")
    said = page.evaluate("written")
    assert said[:3] == ["1", "country, 2024", "1 stream"] and "Streams in each country" in said and said[-2:] == ["1", "Japan"]
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 1366])
def test_it_fits_in_korean(page, world_site, width):  # noqa: F811
    page.add_init_script("localStorage.setItem('language', 'ko')")
    opened(page, world_site, "map.html?v=countries&by=streams")
    page.set_viewport_size({"width": width, "height": 768})
    assert page.locator("#most").text_content() == KO["Most visited"] and page.locator("#gear").get_attribute("title") == KO["Settings of the map"]
    page.locator("#speed").evaluate("(e) => { e.value = 0; e.dispatchEvent(new Event('input')); }")
    page.locator("#play-years").click()
    page.wait_for_function("cards.length === 1")
    assert page.locator("#step-back").get_attribute("title") == KO["one place back"]
    assert page.evaluate("cards[0]").endswith(KO["{n}/{all} countries"].replace("{n}", "1").replace("{all}", "3"))
    card, speed = (page.locator(s).bounding_box() for s in ("#arrival", "#speed"))
    assert card["x"] >= 0 and card["x"] + card["width"] <= width and speed["x"] + speed["width"] <= width and page.evaluate("document.documentElement.scrollWidth") <= width
    assert page.locator("#gear").is_visible() == (width > 700), "while it plays a phone has the card, the globe and one line"
    button = page.locator("#gear").bounding_box()
    assert not button or button["x"] + button["width"] <= card["x"] or button["y"] >= card["y"] + card["height"]
    assert page.locator("#years").bounding_box()["height"] < 60 and page.locator("#pull").is_hidden()
    assert not page.locator("#speed").bounding_box() or page.locator("#speed").bounding_box()["x"] + page.locator("#speed").bounding_box()["width"] <= page.locator("#years").bounding_box()["x"] + page.locator("#years").bounding_box()["width"]
    page.locator("#play-years").click()
    assert page.locator("#gear").is_visible() and page.locator("#pull").is_visible() == (width < 700)
    assert_clean(page)
