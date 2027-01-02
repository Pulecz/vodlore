"""travel.py and rides.py (D-287): flights between the towns and rides at them, out of what the site shows; a person corrects them on the desk."""

import pytest

from tests.helpers import was_in
from tests.test_browser import assert_clean, browser, goto, map_ready, page  # noqa: F401  (fixtures)
from tests.test_marker import seen_site, spot  # noqa: F401  (fixture)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: Japan on 11 to 14, Taiwan on 15 to 17, then days at home)
from tests.test_where import days, desk, head, heard, open_desk, readable, yid  # noqa: F401  (fixtures)
from vodlore import travel
from vodlore.door import Refused

BERGEN, OSLO, HAMAR, ROME, TURIN = ("NO", "Bergen", 60.39, 5.32), ("NO", "Oslo", 59.91, 10.75), ("NO", "Hamar", 60.79, 11.07), ("IT", "Rome", 41.9, 12.5), ("IT", "Turin", 45.07, 7.69)
TOKYO = [35.69, 139.69]
NOTHING = {"came": {}, "not": set()}


def found(stays, chapters=None, said=NOTHING, titles=None):
    """`stays`: [(town, day), ...], one stream each, numbered from 1."""
    towns = [[*town, [n for n, (t, _) in enumerate(stays, 1) if t == town]] for town in dict.fromkeys(t for t, _ in stays)]
    videos = {n: (yid(n), f"2026-05-{day:02}", (titles or {}).get(n, f"Stream {n}")) for n, (_, day) in enumerate(stays, 1)}
    return travel.gather(towns, chapters or {}, videos, said)


def planes(out):
    return [(out["spots"][a][0], out["spots"][b][0], v, t, *text) for a, b, v, t, _, *text in out["plane"]]


def test_so_far_in_a_day_is_a_flight_and_a_chapter_says_it_too():
    out, ask, flights = found([(OSLO, 1), (ROME, 2)])
    assert planes(out) == [("Oslo", "Rome", 2, 0)] and flights == [(2, "Rome")] and not ask
    out, ask, _ = found([(BERGEN, 1), (OSLO, 2)], {2: [(0, "Start"), (60, "Flying to Oslo"), (600, "Oslo")]})
    assert planes(out) == [("Bergen", "Oslo", 2, 60, "Flying to Oslo")] and not ask


def test_days_between_two_streams_say_nothing():
    assert found([(OSLO, 1), (ROME, 9)])[0]["plane"] == []


def test_a_way_that_nobody_knows_is_asked_and_the_answer_counts():
    stays = [(ROME, 1), (TURIN, 2), (BERGEN, 3)]
    out, ask, _ = found(stays[:2] + [(("IT", "Bari", 41.12, 16.87), 3)])
    assert [(a["a"], a["b"], a["video"], a["before"]) for a in ask] == [("Turin", "Bari", 3, 2)], "Rome and Turin are too near to ask"
    bari = stays[:2] + [(("IT", "Bari", 41.12, 16.87), 3)]
    out, ask, flights = found(bari, said={"came": {(yid(3), "Bari"): "plane"}, "not": set()})
    assert planes(out) == [("Turin", "Bari", 3, 0)] and flights == [(3, "Bari")] and not ask
    out, ask, _ = found(bari, said={"came": {(yid(3), "Bari"): "train"}, "not": set()})
    assert not ask and not out["plane"] and [(out["spots"][s][0], v, t, text, out["spots"][a][0]) for s, v, t, text, a, _ in out["train"]] == [("Bari", 3, 0, "", "Turin")]
    out, ask, _ = found(bari, said={"came": {(yid(3), "Bari"): "unknown"}, "not": set()})
    assert not ask and not any(out[k] for k in travel.KINDS)


@pytest.mark.parametrize("title, kind", [("Train to the coast", "train"), ("Waiting for the train", None), ("Hype train!", None), ("Ferry to the island", "boat"), ("Bus stop", None), ("Night bus", "bus"),
                                         ("Uber back", "car"), ("Scooter ride", "scooter"), ("Motorbike day 2", "scooter"), ("Biking along the river", "bike"), ("How to bike", None), ("Jungle Cruise", None)])
def test_what_a_chapter_says_about_a_ride(title, kind):
    out, *_ = found([(OSLO, 1)], {1: [(0, "Hello"), (90, title)]})
    assert {k: [(v, t) for _, v, t, _ in out[k]] for k in travel.KINDS[1:] if out[k]} == ({kind: [(1, 90)]} if kind else {})


def test_a_ride_lies_at_the_town_where_the_streamer_was_then():
    towns = [[*OSLO, [1]], [*HAMAR, [1]]]
    out, *_ = travel.gather(towns, {1: [(0, "Oslo"), (500, "Hamar"), (900, "Bus ride")]}, {1: (yid(1), "2026-05-01", "Two towns")}, NOTHING)
    assert [out["spots"][s][0] for s, *_ in out["bus"]] == ["Hamar"]


def test_a_line_that_is_no_ride_gives_way_to_the_next_one():
    chapters = {1: [(10, "Bus one"), (90, "Bus two")]}
    out, *_ = found([(OSLO, 1)], chapters, {"came": {}, "not": {(yid(1), 10, "bus")}})
    assert [r[2:] for r in out["bus"]] == [[90, "Bus two"]]


@pytest.mark.parametrize("text", ["[[came]]\nvideo = \"x\"\nto = \"Oslo\"\nby = \"plane\"\n", f"[[came]]\nvideo = \"{yid(1)}\"\nto = \"Oslo\"\nby = \"rocket\"\n",
                                  f"[[not]]\nvideo = \"{yid(1)}\"\nt = -4\nby = \"bus\"\n", f"[[not]]\nvideo = \"{yid(1)}\"\nt = 4\nby = \"unknown\"\n", "[[came]]\nsaid = 1\n"])
def test_a_mistake_in_the_file_is_said(text):
    with pytest.raises(travel.Broken):
        travel.parse(text)


# --- on the desk (rides.py) ------------------------------------------------------------------------

def rode(desk, arch):  # noqa: F811
    """Two towns of Japan with 880 km between them, then Taiwan; the second day there has a bus."""
    conn = arch[2]
    for some, code, name, at in ((days(11, 13), "JP", "Fukuoka", [33.6, 130.42]), (days(13, 15), "JP", "Tokyo", TOKYO), (days(15, 18), "TW", "Taipei", [25.05, 121.53])):
        was_in(desk, {"videos": some, "codes": [[code, False]], "towns": [{"code": code, "name": name, "at": at, "videos": some}], "who": "Ana"})
    chapter(conn, 16, 60, "Bus to the harbour")
    conn.commit()
    return conn


def test_the_page_of_a_stream_lists_its_rides_and_a_wrong_one_goes_with_an_undo(desk, arch):  # noqa: F811
    rode(desk, arch)
    bus, = desk.streams_page.stream(yid(16))["rides"]
    assert (bus["by"], bus["t"], bus["text"]) == ("bus", 60, "Bus to the harbour")
    saved = desk.rides.noride({"video": yid(16), "t": 60, "by": "bus"})["saved"]
    assert desk.rides.of(yid(16)) == [] and "by = \"bus\"" in (desk.root / travel.FILE).read_text()
    with pytest.raises(Refused):
        desk.rides.noride({"video": yid(16), "t": 60, "by": "bus"})
    desk.undo({"ids": [saved]})
    assert [r["by"] for r in desk.rides.of(yid(16))] == ["bus"]


def test_a_long_way_is_a_question_of_check_and_goes_with_the_answer(desk, arch):  # noqa: F811
    rode(desk, arch)
    key = yid(13)
    assert ["way", key] in [list(i) for i in desk.questions.list()["items"]]
    q = desk.questions.question("way", key)
    assert (q["a"], q["b"], [s["video"] for s in q["streams"]]) == ("Fukuoka", "Tokyo", [yid(12), key]) and q["km"] > 800
    saved = desk.rides.came({"video": key, "to": "Tokyo", "by": "plane"})["saved"]
    assert ["way", key] not in [list(i) for i in desk.questions.list()["items"]]
    flight, = desk.rides.of(key)
    assert (flight["by"], flight["a"], flight["b"], flight["to"], flight["video"]) == ("plane", "Fukuoka", "Tokyo", "Tokyo", key)
    assert desk.rides.came({"video": key, "to": "Tokyo", "by": "plane"}) == {"saved": None, "note": None}
    desk.rides.came({"video": key, "to": "Tokyo", "by": "boat"})
    assert (desk.root / travel.FILE).read_text().count("[[came]]") == 1, "a second answer takes the place of the first"
    assert saved


def test_an_answer_about_something_else_is_refused(desk, arch):  # noqa: F811
    rode(desk, arch)
    for asked in ({"video": yid(15), "to": "Oslo", "by": "plane"}, {"video": yid(15), "to": "Taipei", "by": "rocket"}, {"video": "x", "to": "Taipei", "by": "plane"}, {}):
        with pytest.raises(Refused):
            desk.rides.came(asked)
    assert not (desk.root / travel.FILE).exists()


def test_a_broken_file_stops_no_page_of_questions(desk, arch):  # noqa: F811
    rode(desk, arch)
    (desk.root / travel.FILE).parent.mkdir(parents=True, exist_ok=True)
    (desk.root / travel.FILE).write_text("[[came]]\nby = 3\n")
    assert all(kind != "way" for kind, _ in desk.questions.list()["items"])
    with pytest.raises(Refused, match="travel.toml can not be read"):
        desk.rides.of(yid(15))


# --- on the map ------------------------------------------------------------------------------------

BOWS = """() => { const at = document.getElementById("map").map.getSource("bows")?._data; return at ? (at.geojson || at).features.map((f) => [f.properties.n, f.geometry.coordinates.length]) : null; }"""


@pytest.mark.browser
def test_a_switch_draws_the_flights_and_a_press_on_one_names_its_stream(page, seen_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    goto(page, seen_site, "map.html?v=countries")
    map_ready(page)
    plane = page.get_by_role("button", name="By plane")
    assert plane.get_attribute("aria-pressed") == "false" and page.evaluate(BOWS) is None, "nothing is loaded before somebody asks"
    with page.expect_response("**/data/travel.json"):
        plane.click()
    page.wait_for_function(f"() => ({BOWS})()?.length === 1")
    assert page.evaluate(BOWS) == [[1, 65]] and "went=plane" in page.url and "1 flight, " in page.inner_text(".went p")
    assert page.evaluate("document.activeElement.dataset.kind") == "plane", "the keyboard stays where it was"
    middle = page.evaluate("""() => { const at = document.getElementById("map").map.getSource("bows")._data; return (at.geojson || at).features[0].geometry.coordinates[32]; }""")
    page.mouse.click(*spot(page, *middle))
    card = page.locator(".maplibregl-popup")
    card.wait_for()
    assert "Lisbon" in card.inner_text() and card.get_by_role("link", name="Flying to Lisbon").get_attribute("href").startswith("stream.html?v=") or "t=60" in card.inner_html()
    assert_clean(page)


@pytest.mark.browser
def test_the_address_keeps_the_layer_and_a_year_without_a_flight_has_none(page, seen_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    goto(page, seen_site, "map.html?v=countries&went=plane,rocket")
    map_ready(page)
    page.wait_for_function(f"() => ({BOWS})()?.length === 1")
    plane = page.get_by_role("button", name="By plane")
    assert plane.get_attribute("aria-pressed") == "true"
    page.evaluate("document.dispatchEvent(new Event(\"themechange\"))")
    page.wait_for_function(f"() => ({BOWS})()?.length === 1")
    plane.click()
    page.wait_for_function(f"() => ({BOWS})()?.length === 0")
    assert "went=" not in page.url
    assert_clean(page)


def test_from_country_to_country_a_shorter_way_is_a_flight_too():
    zagreb = ("HR", "Zagreb", 45.81, 15.98)
    paris, vienna = ("FR", "Paris", 48.86, 2.35), ("AT", "Vienna", 48.21, 16.37)
    out, ask, _ = found([(vienna, 1), (paris, 2)])
    assert planes(out) == [("Vienna", "Paris", 2, 0)] and not ask, "1,030 km and a border"
    out, ask, _ = found([(TURIN, 1), (zagreb, 2)])
    assert not out["plane"] and [a["km"] > 600 for a in ask] == [True], "650 km could have been a train"
