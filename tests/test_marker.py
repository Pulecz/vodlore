"""Every town is a dot on the map of the countries (D-284), and "Really seen" paints only what lies around the streamer
(D-286). The trip: Bonn and Aachen by bike on day 1, then by plane to Lisbon."""

import json
import math

import pytest

from tests.helpers import A, C, seed_archive, tick_all
from tests.test_browser import _served, assert_clean, browser, goto, map_ready, page  # noqa: F401
from tests.test_ways import at, by_hand, chapters, was_in
from vodlore import country, export, geo, indexer, marker, places

BONN, AACHEN, LISBON = (7.1, 50.73), (6.08, 50.78), (-9.13, 38.72)
TOWNS = [["DE", "Bonn", 50.73, 7.1, [1]], ["DE", "Aachen", 50.78, 6.08, [1, 2]], ["PT", "Lisbon", 38.72, -9.13, [3]], ["NO", "Nowhere", 60.0, 10.0, []]]
TRIPS = {"trips": {"t": {"places": [["Bonn", *BONN], ["Aachen", *AACHEN], ["Lisbon", *LISBON]], "videos": {"1": {"day": 1}, "3": {"day": 2}},
                         "ways": {"1": [[0], [1, "bike"]], "2": [[1], [2, "plane"]]}}}}


def test_a_way_over_land_is_painted_and_a_flight_is_not():
    rows = marker.ways(TRIPS, {1: "2024-03-01", 3: "2024-03-02"})
    assert [r for r in rows if r[1]] == [("2024-03-01", "bike", BONN, AACHEN), ("2024-03-02", "plane", AACHEN, LISBON)]
    assert [(day, at) for day, kind, at, _ in rows if not kind] == [("2024-03-01", BONN), ("2024-03-01", AACHEN), ("2024-03-02", LISBON)], "every stop once, on its first day"
    found = marker.build({"towns": TOWNS}, rows)
    assert found["km"] == [1, 60] and sorted(found["seen"]) == ["DE", "PT"], "a town without a stream paints nothing"
    assert list(found["marks"]) == ["DE"] and {day for *_, day in found["marks"]["DE"]} == {"2024-03-01"}
    assert all(6 <= lon <= 7.2 and 50.7 <= lat <= 50.8 for lon, lat, _ in found["marks"]["DE"])
    bare = marker.build({"towns": TOWNS}, [])
    assert found["seen"]["DE"][0] == bare["seen"]["DE"][0] and found["seen"]["DE"][1] > bare["seen"]["DE"][1], "only the wide marker paints the way"


def test_of_a_long_way_only_its_two_ends_are_painted():
    """A straight line of 800 km is not where the train went (journal 0210)."""
    munich = (11.58, 48.14)
    found = marker.build({"towns": TOWNS[:1]}, [("2024-03-01", "train", BONN, munich), ("2024-03-01", "", munich, munich)])
    assert found["marks"]["DE"] == [[*munich, "2024-03-01"]]


def test_the_share_is_the_land_around_the_towns():
    found = marker.build({"towns": TOWNS[:1]}, [])
    km2 = marker._Land("DE").km2
    assert 340_000 < km2 < 375_000
    for share, km in zip(found["seen"]["DE"], (1, 60)):
        assert share * km2 / 100 == pytest.approx(math.pi * km ** 2, rel=0.08 if km == 1 else 0.02), km
    assert found["all"][1][1] == round(km2)


def test_land_is_counted_once_and_the_sea_not_at_all():
    one = marker.build({"towns": TOWNS[2:3]}, [])["seen"]["PT"][1]
    assert marker.build({"towns": [*TOWNS[2:3], ["PT", "Lisbon", 38.721, -9.131, [3]]]}, [])["seen"]["PT"][1] == pytest.approx(one, rel=0.01)
    assert one * marker._Land("PT").km2 / 100 < 0.8 * math.pi * 3600, "Lisbon lies at the sea"


def test_a_town_that_the_outline_puts_into_the_river_is_painted_too():
    share = marker.build({"towns": TOWNS[2:3]}, [])["seen"]["PT"][0]
    assert share * marker._Land("PT").km2 / 100 == pytest.approx(math.pi, rel=0.1)


def test_a_tiny_country_is_seen_whole():
    assert marker.build({"towns": [["VA", "Vatican City", 41.9024, 12.4533, [1]]]}, [])["seen"]["VA"] == [100, 100]


# --- the islands beside the map -------------------------------------------------------------

def test_what_lies_far_off_stands_beside_the_map_under_the_name_of_its_largest_town():
    far = country._drawn("PT", (LISBON,))["far"]
    assert [p["name"] for p in far] == ["Funchal", "Ponta Delgada"] and all(p["shape"] for p in far)
    assert "Cayenne" in [p["name"] for p in country._drawn("FR", ((2.35, 48.86),))["far"]]
    assert "far" not in country._drawn("CZ", ()) and "far" not in country._drawn("US", ()), "the States have a map of their own"


def test_an_island_with_a_stream_is_on_the_map_itself():
    assert "Ponta Delgada" not in [p["name"] for p in country._drawn("PT", (LISBON, (-25.67, 37.74))).get("far", [])]


# --- the pages ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def seen_site(tmp_path_factory):
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    conn.execute("UPDATE videos SET stream_date='2024-03-02' WHERE youtube_id=?", (C,))
    conn.commit()
    was_in((root, cfg, conn), A=["Aachen", "Bonn"], C=["Lisbon"])
    by_hand(root, {"day": 1, "from": at("Bonn"), "to": at("Aachen"), "by": "bike", "line": [at("Bonn"), [6.5, 50.9], at("Aachen")]})
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root)
    chapters(conn, (1, 1200, "Walking in Bonn"), (3, 60, "Flying to Lisbon"))
    for code, yid in (("DE", A), ("PT", C)):
        places.add(conn, root, code, [yid])
    tick_all(conn, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


DRAWN = """(id) => [...new Set(document.getElementById('map').map.querySourceFeatures(id).map((f) => f.properties.name || f.properties.c))].sort()"""
SIZE = """() => { const at = document.getElementById('map').map.getSource('marker')._data; return (at.geojson || at).features.map((f) => f.properties.c).sort(); }"""


def spot(page, lon, lat):  # noqa: F811
    page.evaluate("([lon, lat]) => document.getElementById('map').map.jumpTo({ center: [lon, lat], zoom: 5 })", [lon, lat])
    page.wait_for_function("() => { const m = document.getElementById('map').map; return m.loaded() && !m.isMoving(); }")
    box, at = page.locator("#map").bounding_box(), page.evaluate("([lon, lat]) => { const p = document.getElementById('map').map.project([lon, lat]); return [p.x, p.y]; }", [lon, lat])
    return box["x"] + at[0], box["y"] + at[1]


@pytest.mark.browser
def test_every_town_is_a_dot_with_its_streams(page, seen_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    goto(page, seen_site, "map.html?v=countries")
    map_ready(page)
    assert page.evaluate(DRAWN, "town") == ["Aachen", "Bonn", "Lisbon"] and page.locator("#town-key").is_visible()
    page.mouse.click(*spot(page, *LISBON))
    card = page.locator(".maplibregl-popup")
    card.wait_for()
    assert "Lisbon" in card.inner_text() and "Portugal, 1 stream" in card.inner_text() and card.locator(".town-streams li").count() == 1
    assert card.get_by_role("link", name="Show its streams").get_attribute("href") == "index.html?t=PT-Lisbon"
    assert card.get_by_role("link", name="All about Portugal").get_attribute("href") == "country.html?c=PT"
    assert_clean(page)


@pytest.mark.browser
def test_really_seen_paints_the_towns_and_the_ways_and_pedantic_nearly_nothing(page, seen_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    goto(page, seen_site, "map.html?v=countries")
    map_ready(page)
    count = page.inner_text("#days .big-count")
    with page.expect_response("**/data/marker.json"):
        page.evaluate("document.getElementById('really').click()")
    page.locator("#heat .switch").wait_for(state="attached")
    assert page.evaluate(SIZE) == ["DE", "PT"] and "by=marker" in page.url and page.inner_text("#days .big-count") == count
    wide = json.loads(page.evaluate("async () => JSON.stringify(await (await fetch('data/marker.json')).json())"))["seen"]["DE"]
    told = page.locator(".lands a", has_text="Germany")
    assert told.inner_text().split("\n")[1] == f"{wide[1]:.1f} %".replace(".0 %", " %") and wide[1] > 3.6
    page.get_by_role("button", name="Pedantic").click()
    assert told.inner_text().split("\n")[1] == "under 0.01 %" and "km=1" in page.url and page.evaluate(SIZE) == ["DE", "PT"]
    assert page.evaluate("document.activeElement.textContent") == "Pedantic", "the keyboard stays where it was"
    page.reload()
    map_ready(page)
    assert page.get_by_role("button", name="Pedantic").get_attribute("aria-pressed") == "true" and page.evaluate(SIZE) == ["DE", "PT"]
    page.evaluate("document.querySelector('#colours [data-to=visited]').click()")
    assert page.evaluate(SIZE) == [] and "by=" not in page.url and "stream" in told.inner_text()
    assert_clean(page)


@pytest.mark.browser
def test_the_page_of_a_country_says_how_much_was_seen_and_shows_its_far_islands(page, seen_site):  # noqa: F811
    goto(page, seen_site, "country.html?c=PT")
    share = page.locator(".country-sums a")
    share.wait_for()
    assert share.get_attribute("href") == "map.html?v=countries&by=marker" and "under 0.01 %" in share.get_attribute("title")
    assert page.locator(".far-row figcaption").all_inner_texts() == ["Funchal", "Ponta Delgada"] and "no stream from here yet" in page.inner_text(".far-lands")
    assert_clean(page)


def test_places_know_every_country_the_marker_paints():
    assert {c for c, *_ in places._shapes()} >= {"VA", "GI", "PT"}
