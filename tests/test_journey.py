"""The globe of the countries from cold to hot (T-182, D-223), and the journey from one to the next (T-183, D-224)."""

import json
from pathlib import Path

import pytest

from tests.test_browser import LIT, SMALL, altered, assert_clean, browser, goto, map_ready, page, world_site, world_trip_site  # noqa: F401  (fixtures)
from tests.test_year_picture import SPIED, painted, saved

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
HEATS = """() => { const m = document.getElementById('map').map, out = {};
  for (const f of m.querySourceFeatures('countries')) out[f.properties.c] = m.getFeatureState({ source: 'countries', id: f.id }).heat;
  return Object.fromEntries(Object.entries(out).filter(([, n]) => n)); }"""
CARDS = """window.cards = [];
  document.addEventListener("DOMContentLoaded", () => new MutationObserver(() => {
    const box = document.getElementById("arrival"), text = [...box.children].filter((e) => e.tagName !== "BUTTON").map((e) => e.textContent).join(" | ");
    if (!box.hidden && text && text !== window.cards.at(-1)) window.cards.push(text);
  }).observe(document.getElementById("arrival"), { childList: true, attributes: true }));"""
THREE = ["South Korea | 1 June 2023 | new, country 1", "Japan | 1 March 2024 | new, country 2", "Germany | 1 February 2025 | new, country 3"]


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
    button, legend = page.get_by_role("button", name="Most visited"), page.locator("#country-legend")
    colour = "JSON.stringify(document.getElementById('map').map.getPaintProperty('country', 'fill-color'))"
    assert button.get_attribute("aria-pressed") == "false" and "Streams in each country" not in legend.inner_text() and "heat" not in page.evaluate(colour)
    button.click()
    assert button.get_attribute("aria-pressed") == "true" and "by=streams" in page.url and page.evaluate(HEATS) == {"KR": 1, "JP": 1, "DE": 1}
    assert [t for t in page.locator(".heat-bar span").all_inner_texts()] == ["1\u20132", "3\u20139", "10\u201329", "30\u201399", "100+"]
    assert not page.locator("#visited-key").is_visible()
    five = page.evaluate("[1, 2, 3, 4, 5].map((n) => getComputedStyle(document.documentElement).getPropertyValue(`--heat-${n}`).trim())")
    assert len(set(five)) == 5 and all(c in page.evaluate(colour) for c in five), "on the globe the colours of the legend"
    page.reload()
    map_ready(page)
    assert button.get_attribute("aria-pressed") == "true" and page.evaluate("document.getElementById('heat').children.length") == 2, "the address keeps it"
    button.click()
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
    assert page.get_by_role("button", name="Most visited").get_attribute("aria-pressed") == "true" and page.evaluate(LIT) == "DE JP KR"
    assert page.get_by_role("button", name="Play the journey").is_visible() and page.inner_text("#year-at") == "2025"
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
    page.get_by_role("button", name="Stop", exact=True).click()
    assert page.locator(".visit").count() == 1 and page.evaluate(LIT) == "KR", "it stands where it was"
    page.locator("#speed").fill("100")
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    assert page.evaluate("cards") == [*THREE, "3 countries | 3 arrivals"], "it goes on, and not from the start"
    page.locator("#year").fill("1")
    assert page.locator("#arrival").is_hidden() and page.locator(".visit").count() == 0
    page.evaluate("cards.length = 0")
    page.get_by_role("button", name="Play the journey").click()
    page.locator("#arrival button").wait_for()
    assert page.evaluate("cards") == [*THREE[1:], "3 countries | 3 arrivals"], "from the year of the slider"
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
    assert page.evaluate("cards.length") == 4 and page.evaluate("most") == 0 and page.evaluate(middle) == before
    assert_clean(page)


def test_nothing_of_it_stays_on_the_trips(page, world_trip_site):  # noqa: F811
    opened(page, world_trip_site)
    page.locator("#speed").fill("0")
    page.get_by_role("button", name="Play the journey").click()
    page.wait_for_function("cards.length === 1")
    page.get_by_role("button", name="Drawn").click()
    page.wait_for_function("document.getElementById('map').map.getSource('countries') && document.getElementById('map').map.isStyleLoaded()")
    assert page.evaluate(HEATS) == {"KR": 1}, "another background knows it, too"
    page.get_by_role("button", name="Trips", exact=True).click()
    assert page.locator(".visit").count() == 0 and page.locator("#arrival").is_hidden() and page.locator("#most").is_hidden()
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
    assert said[:3] == ["2", "countries, 2024", "2 streams"] and "Streams in each country" in said and said[-4:] == ["1", "Japan", "1", "South Korea"]
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 1366])
def test_it_fits_in_korean(page, world_site, width):  # noqa: F811
    page.add_init_script("localStorage.setItem('language', 'ko')")
    opened(page, world_site, "map.html?v=countries&by=streams")
    page.set_viewport_size({"width": width, "height": 768})
    assert page.inner_text("#most") == KO["Most visited"]
    page.locator("#speed").evaluate("(e) => { e.value = 0; e.dispatchEvent(new Event('input')); }")
    page.locator("#play-years").click()
    page.wait_for_function("cards.length === 1")
    assert KO["new, country {n}"].replace("{n}", "1") in page.evaluate("cards[0]")
    card, button, speed = (page.locator(s).bounding_box() for s in ("#arrival", "#most", "#speed"))
    assert card["x"] >= 0 and card["x"] + card["width"] <= button["x"] and speed["x"] + speed["width"] <= width and page.evaluate("document.documentElement.scrollWidth") <= width
    assert_clean(page)
