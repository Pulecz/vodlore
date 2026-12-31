"""The journey of one trip on the map (D-252), and the settings of the map in one box (D-251)."""

import json
from pathlib import Path

import pytest

from tests.test_browser import SMALL, altered, assert_clean, browser, goto, map_ready, page, trip_site, world_site, world_trip_site  # noqa: F401  (fixtures)
from tests.test_journey import CARDS, opened, painted

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
MAP = "document.getElementById('map').map"
ROAD = """(id) => { const s = document.getElementById('map').map.getSource(id); return s ? s.serialize().data.geometry.coordinates : null; }"""


def on_trip(page, site, address="map.html?c=trip1", speed=None):  # noqa: F811
    page.set_viewport_size(SMALL)
    page.add_init_script(CARDS)
    painted(page)
    altered(page, site, "videos", lambda videos: {k: v | {"pic": 1} for k, v in videos.items()})
    if speed is not None:
        page.add_init_script(f"localStorage.setItem('journey-speed', localStorage.getItem('journey-speed') || '{speed}')")
    goto(page, site, address)
    map_ready(page)


def trip_of(site):
    return json.loads((site["root"] / "site/data/trips.json").read_text(encoding="utf-8"))["trips"]["1"]


def standing(page, day):  # noqa: F811
    """The day has its whole road, and the picture stands at its end."""
    end = trip_end(page, day)
    page.wait_for_function(f"""([day, end]) => {{ const name = document.querySelector('.visit[data-age="0"] .visit-text b'), road = ({ROAD})('riding'), last = road && road.length && road.at(-1).at(-1);
      return name && name.textContent === `Day ${{day}}` && last && Math.hypot(last[0] - end[0], last[1] - end[1]) < 1e-4; }}""", arg=[day, end])


def trip_end(page, day):  # noqa: F811
    return page.evaluate("(day) => fetch('data/trips.json').then((r) => r.json()).then((t) => t.trips[1].days[day].at(-1).at(-1).slice(0, 2))", str(day))


def test_the_days_ride_one_after_the_other(page, trip_site):  # noqa: F811
    trip = trip_of(trip_site)
    on_trip(page, trip_site, speed=100)
    page.evaluate("""() => { window.lit = []; new MutationObserver(() => { const now = document.querySelector('.day.now .badge'), n = now && now.textContent; if (n && n !== lit.at(-1)) lit.push(n); })
      .observe(document.getElementById('days'), { subtree: true, attributes: true, childList: true }); }""")
    page.get_by_role("button", name="Play this trip").click()
    page.locator(".visit").first.wait_for(state="attached")
    page.get_by_role("button", name="Play again").wait_for()                  # it ends by itself
    cards = page.evaluate("cards")
    assert [c.split(" | ")[0] for c in cards] == ["Day 1", "Day 2", f"{trip['km']:.0f} km"] and "in 2 days" in cards[-1], "the end says what the page of the trip says"
    assert page.evaluate("lit") == ["Day 1", "Day 2"] and page.locator(".day.now").count() == 0, "the list goes with it"
    assert page.locator(".visit").count() == 0 and page.evaluate(f"['ridden', 'riding'].map((id) => Boolean({MAP}.getLayer(id)))") == [False, False]
    assert page.get_by_role("button", name="one place back").is_hidden()
    assert_clean(page)


def test_one_day_back_takes_its_road_back(page, trip_site):  # noqa: F811
    on_trip(page, trip_site)
    page.locator("#speed").fill("100")
    page.get_by_role("button", name="Play this trip").click()
    page.wait_for_function("document.querySelector('.visit')")
    page.get_by_role("button", name="Pause").click()
    held = page.evaluate(ROAD, "riding")
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.evaluate(ROAD, "riding") == held, "it stands where it was"
    page.get_by_role("button", name="one place forward").click()
    standing(page, 2)
    assert len(page.evaluate(ROAD, "ridden")) == len(trip_of(trip_site)["days"]["1"]) and page.get_by_role("button", name="Go on").is_visible(), "it waits there"
    page.keyboard.press("ArrowLeft")
    assert page.evaluate(ROAD, "ridden") == [] and page.inner_text(".day.now .badge") == "Day 1", "at once"
    standing(page, 1)
    page.keyboard.press("ArrowLeft")
    standing(page, 1)                                                          # not before the first
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("Space")
    page.get_by_role("button", name="Play again").wait_for()
    assert_clean(page)


def test_an_open_day_is_where_it_begins_and_the_other_view_ends_it(page, world_trip_site):  # noqa: F811
    on_trip(page, world_trip_site, "map.html?c=trip1&d=2", speed=0)
    page.get_by_role("button", name="Play this trip").click()
    page.wait_for_function("cards.length === 1")
    assert page.evaluate("cards[0]").startswith("Day 2")
    page.get_by_role("button", name="Countries", exact=True).click()
    page.get_by_role("button", name="Play the journey").wait_for()
    assert page.locator(".visit").count() == 0 and page.locator("#arrival").is_hidden()
    page.wait_for_function(f"!{MAP}.getLayer('riding')")
    assert_clean(page)


def test_another_background_keeps_the_road(page, world_trip_site):  # noqa: F811
    on_trip(page, world_trip_site, speed=0)
    page.get_by_role("button", name="Play this trip").click()
    page.wait_for_function("cards.length === 1")
    page.get_by_role("button", name="Pause").click()
    page.get_by_role("button", name="one place forward").click()
    standing(page, 2)
    page.locator("#gear").click()
    page.get_by_role("button", name="Satellite" if page.locator('#background [data-to="map"][aria-pressed="true"]').count() else "Drawn").click()
    page.wait_for_function(f"{MAP}.isStyleLoaded() && {MAP}.getLayer('riding') && {MAP}.getLayer('ridden')")
    assert_clean(page)


def test_with_less_motion_no_picture_rides(page, trip_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    on_trip(page, trip_site, speed=100)
    page.get_by_role("button", name="Play this trip").click()
    page.get_by_role("button", name="Play again").wait_for()
    assert [c.split(" | ")[0] for c in page.evaluate("cards")][:2] == ["Day 1", "Day 2"] and page.locator(".visit").count() == 0
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 1366])
def test_it_fits_in_korean(page, trip_site, width):  # noqa: F811
    page.add_init_script("localStorage.setItem('language', 'ko')")
    on_trip(page, trip_site, speed=0)
    page.set_viewport_size({"width": width, "height": 768})
    page.locator("#play-years").click()
    page.wait_for_function("cards.length === 1")
    assert page.locator("#play-years").get_attribute("title") == KO["Pause"]
    bar, card = (page.locator(s).bounding_box() for s in ("#years", "#arrival"))
    assert bar["x"] >= 0 and bar["x"] + bar["width"] <= width and card["x"] >= 0 and card["x"] + card["width"] <= width and page.evaluate("document.documentElement.scrollWidth") <= width
    assert_clean(page)


# --- the settings ---------------------------------------------------------------------------------

def shown(page):  # noqa: F811
    return page.locator("#settings-box .setting:visible > span:first-child").all_inner_texts()


def test_the_settings_are_in_one_box(page, world_trip_site):  # noqa: F811
    opened(page, world_trip_site)
    gear, box = page.get_by_role("button", name="Settings of the map"), page.locator("#settings-box")
    assert box.is_hidden() and gear.get_attribute("aria-expanded") == "false"
    gear.click()
    assert shown(page) == ["Background", "Colours", "The globe turns"] and gear.get_attribute("aria-expanded") == "true"
    page.keyboard.press("Escape")
    assert box.is_hidden() and page.evaluate("document.activeElement.id") == "gear"
    gear.click()
    page.mouse.click(640, 90)
    assert box.is_hidden(), "a press beside it closes it"
    page.get_by_role("button", name="Trips", exact=True).click()
    gear.click()
    assert shown(page) == ["Background", "The globe turns"], "what a trip has none of is not offered"
    assert_clean(page)


def test_a_year_of_countries_only(page, world_site):  # noqa: F811
    def towns(places):
        japan = next(c for c in places["countries"] if c[0] == "JP")
        return places | {"towns": [["JP", "Tokyo", 35.7, 139.7, japan[4][:1]]]}
    altered(page, world_site, "places", towns)
    opened(page, world_site, "map.html?v=countries&y=2024", speed=100)
    for press, card in ((None, "Japan | Tokyo | 1 Mar | 1/1 countries"), ("Countries only", "Japan | 1 Mar | 1/1 countries"), ("Town by town", "Japan | Tokyo | 1 Mar | 1/1 countries")):
        if press:
            page.locator("#gear").click()
            page.get_by_role("button", name=press).click()
            page.reload()                                                      # the browser keeps it
            map_ready(page)
        page.locator("#play-years").click()
        page.locator("#arrival button").wait_for()
        assert page.evaluate("cards[0]").replace(" new", "") == card, press
    assert_clean(page)
