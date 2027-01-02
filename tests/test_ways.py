"""ways.py: a day that nobody recorded is its stops and how it went on from each (D-278, DESIGN 36).

The trip is made up: Mara's two days between towns that exist, and the places of a fan's map."""

import json

import pytest

from tests.helpers import A, C, seed_archive
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_desk import open_map, said, spot
from tests.test_fanmap import kml, pin, put
from vodlore import admin, edits, geo, takeout, towns, trips, ways
from vodlore.door import Refused

TOWNS = {"Bonn": (50.74, 7.1), "Mainz": (50.0, 8.27), "Aachen": (50.78, 6.08), "Lisbon": (38.72, -9.14)}


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.site = {"place_delay_days": 0, "hide_nights": True}
    yield root, cfg, conn
    conn.close()


def was_in(arch, **days):
    """The towns of the two streams, in the file that the desk writes: was_in(arch, A=["Bonn"], C=["Mainz"])."""
    root, _, conn = arch
    path = root / towns.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    ids = {"A": A, "C": C}
    path.write_text("\n".join(line for who, names in days.items() for n in names for line in towns.block(n, "PT" if n == "Lisbon" else "DE", TOWNS[n], [(ids[who], "")], "by hand")), encoding="utf-8")
    assert towns.apply(conn, root)


def chapters(conn, *rows):
    conn.execute("DELETE FROM chapters")
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(v, n, t, title) for n, (v, t, title) in enumerate(rows)])
    conn.commit()


def went(conn, **how):
    return [(s["day"], s["name"], s["came"]["by"] if "came" in s else None) for s in ways.read(conn, 1, **how)[0]]


def built(conn, hide=True):
    return trips.build(conn, geo.build(conn, None, hide))["trips"].get("1", {})


# --- how it went on -------------------------------------------------------------------------------

@pytest.mark.parametrize("a, b, chapter, far, by, why", [
    ("Bonn Airport", "Parking lot of Mainz Airport", "", 120, "plane", "names"),
    ("Bonn Railway Station", "Mainz Central Station", "Boarding the plane", 120, "train", "names"),
    ("Bonn Airport", "Bus stop at the Airport", "", 1, None, None),
    ("Bonn Police Station", "Mainz Railway Station", "", 120, None, None),
    ("the lake", "the castle", "Renting a scooter", 12, "scooter", "chapter"),
    ("the lake", "the castle", "Wandering up the hill", 2, "foot", "chapter"),
    ("the lake", "the castle", "Wandering up the hill", 40, None, None),
    ("the lake", "the castle", "A wander by the river", 2, "foot", "chapter"),
    ("the lake", "the castle", "Here comes March", 2, None, None),
    ("the lake", "the castle", "Calling a taxi", 30, "car", "chapter"),
    ("the lake", "the castle", "Calling a taxi", 300, None, None),
    ("the lake", "the castle", "Climbing on a party bus", 30, None, None),
    ("the lake", "the castle", "Flying to Mainz", 400, "plane", "chapter"),
    ("the lake", "the castle", "Flying a drone over the lake", 400, None, None),
    ("the lake", "the castle", "Sunset flight around the castle", 400, None, None),
    ("the lake", "the castle", "Flying over to Mainz", 400, "plane", "chapter"),
    ("the lake", "the castle", "", 1600, "plane", "far"),
    ("the lake", "the castle", "", 900, None, None)])
def test_what_says_how_it_went_on(a, b, chapter, far, by, why):
    a, b = ({"name": n, "from": "pin"} for n in (a, b))
    kind, said_by = ways._kind(a, b, [(1, 60.0, chapter)], far)
    assert (kind, said_by and said_by["by"]) == (by, why)


@pytest.mark.parametrize("chapter, far, by", [
    ("Silver Fjord boat tour", 400, None), ("Slow boat ride", 400, None), ("Slow boat ride", 40, "boat"), ("Ferry to the island in the lake", 300, None), ("Night ferry", 400, "boat"),
    ("Touring the German Railway Museum", 200, None), ("Train your parrot", 200, None), ("Catching a train", 200, "train"),
    ("Catching a train to Mainz", 200, "train"), ("Train back to Mainz", 200, "train"), ("Catching a train to Bonn", 200, None), ("Train back to Ulm", 200, None), ("Train to Ulm", 200, "train"),
    ("Bus trip back to the city", 100, "bus"), ("Riding scooter across Bonn", 50, None), ("Motorbike trip begins", 200, "scooter"), ("Giving the scooter back", 200, None),
    ("Where to rent a bike", 90, None), ("Where to rent a bike", 40, "bike"), ("Marching back to bike", 90, "bike"), ("Marching back to bike", 140, None),
    ("Biking in Bonn", 60, None), ("Now we drive go karts", 60, None), ("Cattle drive", 60, None), ("Driving speed boat", 60, None), ("Driving along the coast", 60, "car")])
def test_a_chapter_about_something_else_says_nothing_of_the_way(chapter, far, by):
    """A boat tour in a fjord had become a voyage of 1,100 km (journal 0210)."""
    a, b = ({"name": n, "from": "town"} for n in ("Bonn", "Mainz"))
    assert ways._kind(a, b, [(1, 60.0, chapter)], far)[0] == by


def test_between_near_towns_a_chapter_means_something_else():
    a, b = ({"name": n, "from": "town"} for n in ("Bonn", "a part of Bonn"))
    assert ways._kind(a, b, [(1, 60.0, "On the train")], 8) == (None, None)
    assert ways._kind(a, b, [(1, 60.0, "On the train")], 18)[0] == "train"


@pytest.mark.parametrize("titles, second", [
    ([(60, "Flying to Lisbon"), (900, "Lisbon at last")], 900), ([(60, "Flying to Lisbon")], 60), ([(10, "Arrived to Lisbon"), (900, "Tram in Lisbon")], 10),
    ([(10, "A ticket back to Lisbon"), (900, "Fast travel back to Lisbon")], 900), ([(10, "To the lake")], None)])
def test_when_a_stream_is_in_a_town(arch, titles, second):
    was_in(arch, A=["Lisbon"])
    chapters(arch[2], *((1, t, title) for t, title in titles))
    assert [s["t"] for s in ways.read(arch[2], 1)[0]] == [second]


# --- towns, where nobody made a map ---------------------------------------------------------------

def test_a_trip_of_towns_gets_its_dots_and_no_line(arch):
    root, _, conn = arch
    was_in(arch, A=["Bonn", "Aachen"], C=["Mainz", "Lisbon"])
    chapters(conn, (1, 1200, "Walking in Bonn"), (3, 60, "Flying to Lisbon"), (3, 900, "Lisbon at last"))
    assert went(conn) == [(1, "Aachen", None), (1, "Bonn", None), (2, "Mainz", None), (2, "Lisbon", "plane")]
    t = built(conn)
    assert [p[0] for p in t["places"]] == ["Aachen", "Bonn", "Mainz", "Lisbon"] and [p[3] for p in t["places"]] == [[1], [1], [2], [2]]
    assert t["ways"] == {1: [[0, ""], [1, ""]], 2: [[1, ""], [2, ""], [3, "plane"]]}
    assert t["guess"] == [1, 2] and "km" not in t and "drawn" not in t
    assert t["videos"]["1"]["a"] == [[0, 0.0], [1199, 0.0], [1200, t["days"]["1"][0][-1][2]], [3600, t["days"]["1"][0][-1][2]]], "in Aachen until Bonn, nowhere between"
    g = geo.build(conn)[1]
    assert g["routes"]["features"] == [] and {m["name"]: m["m"] for m in g["markers"]} == {"Aachen": [[1, 0]], "Bonn": [[1, 1200]], "Mainz": [[3, 0]], "Lisbon": [[3, 900]]}
    assert all(m["town"] for m in g["markers"])


def test_what_is_not_on_the_site_is_not_a_stop_there(arch):
    root, _, conn = arch
    was_in(arch, A=["Bonn"], C=["Mainz"])
    full = geo.build(conn)[1]["rev"]
    conn.execute("INSERT INTO blocked_words (word) VALUES ('bonn')")
    assert takeout.shut_towns(conn)("Bonn", *TOWNS["Bonn"])
    g = geo.build(conn)[1]
    assert [m["name"] for m in g["markers"]] == ["Mainz"] and "Bonn" not in json.dumps(built(conn)) and g["rev"] != full
    conn.execute("UPDATE videos SET off_site=1")
    assert 1 not in geo.build(conn)


def test_a_chapter_that_is_not_on_the_site_says_nothing(arch):
    _, _, conn = arch
    was_in(arch, A=["Bonn"], C=["Mainz"])
    chapters(conn, (1, 1200, "On the train"))
    assert built(conn)["ways"][2][-1][1] == "train"
    conn.execute("UPDATE videos SET cuts='[[1100, 1300]]' WHERE id=1")
    assert built(conn)["ways"][2][-1][1] == ""


def test_a_trip_with_a_recorded_route_asks_no_towns(arch):
    root, _, conn = arch
    was_in(arch, A=["Bonn"], C=["Mainz"])
    put(root, json.dumps({"type": "Feature", "properties": {"name": "Day 1"}, "geometry": {"type": "LineString", "coordinates": [[7.0, 50.7], [7.2, 50.8]]}}), "route.geojson")
    geo.import_all(conn, root)
    assert ways.read(conn, 1) == ([], {}) and "places" not in built(conn)


# --- what a person said and drew ------------------------------------------------------------------

def by_hand(root, *entries):
    put(root, edits.KINDS["line"]._text(list(entries)), geo.HAND_LINES)


def at(name):
    return [TOWNS[name][1], TOWNS[name][0]]


def test_a_kind_and_a_line_of_the_desk_count_until_their_stop_is_gone(arch):
    root, _, conn = arch
    was_in(arch, A=["Bonn", "Aachen"], C=["Mainz"])
    piece = {"day": 2, "from": at("Bonn"), "to": at("Mainz"), "by": "bike", "line": [at("Bonn"), [7.6, 50.35], at("Mainz")]}
    chapters(conn, (1, 1200, "Walking in Bonn"))
    by_hand(root, piece)
    geo.import_all(conn, root)
    stops, lost = ways.read(conn, 1)
    assert lost == {} and stops[-1]["came"]["by"] == "bike" and stops[-1]["came"]["km"] > ways.km(at("Bonn"), at("Mainz"))
    t = built(conn)
    assert t["drawn"] == {"2": [0]} and t["km"] == round(stops[-1]["came"]["km"]) and len(t["days"]["2"][0]) == 3
    assert [f["properties"] for f in geo.build(conn)[1]["routes"]["features"]] == [{"day": 2}]
    was_in(arch, A=["Aachen"], C=["Mainz"])
    stops, lost = ways.read(conn, 1)
    assert [p["by"] for p in lost[2]] == ["bike"] and stops[-1]["came"]["by"] is None and "km" not in built(conn)


def test_the_stops_of_a_day_in_the_order_of_a_person(arch):
    root, _, conn = arch
    was_in(arch, A=["Bonn", "Aachen"], C=["Mainz"])
    by_hand(root, {"day": 1, "stops": [{"name": "Bonn", "at": at("Bonn"), "v": A, "t": None, "from": "town"}, {"name": "the lake", "at": [7.0, 50.5], "v": A, "t": 90, "from": "hand"}]})
    geo.import_all(conn, root)
    assert [n for _, n, _ in went(conn)] == ["Bonn", "the lake", "Mainz"]


def test_what_led_over_a_hidden_stop_becomes_one_way(arch):
    root, _, conn = arch
    put(root, kml([pin("the lake", 50.0, 7.0, A, "10:00"), pin("the inn", 50.05, 7.1, A, "20:00"), pin("the castle", 50.1, 7.2, A, "40:00")]))
    chapters(conn, (1, 700, "Renting a scooter"), (1, 1500, "On the train"))
    geo.import_all(conn, root)
    assert went(conn) == [(1, "the lake", None), (1, "the inn", "scooter"), (1, "the castle", "train")]
    (_, _, _), (_, name, by) = went(conn, seen=lambda s: s["name"] != "the inn")
    assert (name, by) == ("the castle", "train")


@pytest.mark.parametrize("props, line, why", [
    ({"day": 1, "from": [7, 50]}, None, "position"), ({"day": 1, "from": [7, 50], "to": [7, 95]}, None, "95"), ({"day": "1", "from": [7, 50], "to": [7, 51]}, None, "whole number"),
    ({"day": 1, "from": [7, 50], "to": [7, 51], "by": "rocket"}, None, "plane"), ({"day": 1, "from": [7, 50], "to": [7, 51]}, [[7, 50]], "two points"),
    ({"day": 1, "stops": [{"name": "x", "at": [7, 50], "v": "short", "t": None}]}, None, "a stop has"), ({"day": 1, "stops": [{}] * 201}, None, "at most")])
def test_a_broken_piece_is_refused_with_its_place(tmp_path, props, line, why):
    path = tmp_path / geo.HAND_LINES
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": props, "geometry": line and {"type": "LineString", "coordinates": line}}]}), encoding="utf-8")
    with pytest.raises(geo.GeoError, match=why):
        geo.read_file(path)


# --- the desk -------------------------------------------------------------------------------------

@pytest.fixture
def desk(arch):
    was_in(arch, A=["Bonn", "Aachen"], C=["Mainz"])
    chapters(arch[2], (1, 1200, "Walking in Bonn"))
    d = admin.Desk(arch[0])
    yield d
    d.close()


def the_day(said, n):
    return next(d for d in said["days"] if d["day"] == n)


def test_the_desk_says_how_and_draws_one_piece_and_takes_both_back(desk, arch):
    root, _, conn = arch
    was = files(root)
    d = the_day(desk.trip("trip1"), 2)
    assert [(s["name"], s["before"]) for s in d["stops"]] == [("Bonn", True), ("Mainz", False)] and d["legs"][0]["by"] is None
    ends = {"trip": "trip1", "day": 2, "from": d["stops"][0]["at"], "to": d["stops"][1]["at"]}
    one = desk.way({**ends, "by": "train"})
    changes = [one["saved"]]
    assert the_day(one, 2)["legs"][0]["by"] == "train" and the_day(one, 2)["went"] == [["Bonn", ""], ["Mainz", "train"]]
    two = desk.way({**ends, "line": [ends["from"], [7.6, 50.4], ends["to"]]})
    changes.append(two["saved"])
    leg = the_day(two, 2)["legs"][0]
    assert leg["by"] == "train" and len(leg["line"]) == 3 and built(conn)["km"] == round(leg["km"])
    three = desk.way({**ends, "line": None})
    changes.append(three["saved"])
    assert the_day(three, 2)["legs"][0] | {"km": 0} == {"km": 0, "by": "train", "why": {"by": "hand"}, "line": None, "said": True}
    four = desk.way({**ends, "forget": True})
    changes.append(four["saved"])
    assert not the_day(four, 2)["legs"][0]["said"]
    for bad in ({**ends, "by": "rocket"}, {**ends, "line": [[7, 50]]}, {**ends, "day": 7, "by": "car"}, {**ends, "from": [1, 1], "by": "car"}):
        with pytest.raises(Refused):
            desk.way(bad)
    for change in changes[::-1]:
        desk.undo({"ids": [change]})
    assert the_day(desk.trip("trip1"), 2)["legs"][0]["by"] is None and files(root) == was


def test_the_desk_sorts_adds_and_takes_out_stops(desk, arch):
    d = the_day(desk.trip("trip1"), 1)
    assert [s["name"] for s in d["stops"]] == ["Aachen", "Bonn"] and not d["own"]
    rows = [{k: s[k] for k in ("name", "at", "v", "t", "from")} for s in d["stops"]]
    turned = desk.stops({"trip": "trip1", "day": 1, "stops": [*rows[::-1], {"name": " the  lake ", "at": [7.0, 50.5], "v": A, "t": 90, "from": "hand"}]})
    assert [s["name"] for s in the_day(turned, 1)["stops"]] == ["Bonn", "Aachen", "the lake"] and the_day(turned, 1)["own"]
    for bad in ([], [{**rows[0], "v": C}], [{**rows[0], "name": ""}], [{**rows[0], "at": [200, 0]}], [rows[0]] * 201, "x"):
        with pytest.raises(Refused):
            desk.stops({"trip": "trip1", "day": 1, "stops": bad})
    assert [s["name"] for s in the_day(desk.stops({"trip": "trip1", "day": 1, "stops": None}), 1)["stops"]] == ["Aachen", "Bonn"]


@pytest.fixture
def open_desk(page, arch):  # noqa: F811
    import threading
    was_in(arch, A=["Bonn", "Aachen"], C=["Mainz"])
    chapters(arch[2], (1, 1200, "Walking in Bonn"))
    server = admin.Server(arch[0])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address)
    page.wait_for_function("() => document.getElementById('title').textContent !== '\u2026'")
    yield arch[0]
    server.shutdown()
    server.server_close()
    server.desk.close()


@pytest.mark.browser
def test_a_way_is_named_drawn_and_taken_back_on_the_page(page, open_desk):  # noqa: F811
    open_map(page)
    page.get_by_role("button", name="Open day 2", exact=True).click()
    how = page.get_by_role("group", name="How from Bonn to Mainz?")
    how.get_by_role("button", name="by train").click()
    said(page, "Saved.")
    row = page.locator(".way", has_text="by train")
    row.get_by_text("you said so").wait_for()
    row.get_by_role("button", name="Draw the way from Bonn to Mainz").click()
    page.locator("#measure", has_text="2 points").wait_for()
    page.wait_for_function("() => { const m = document.getElementById('sheet').map; return !m.isMoving() && m.loaded(); }")
    page.mouse.click(*spot(page, 7.5, 50.5))
    page.locator("#measure", has_text="3 points").wait_for()
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("Backspace")
    page.locator("#measure", has_text="2 points").wait_for()
    page.keyboard.press("Backspace")
    assert page.evaluate("draft.points.length") == 2, "the ends stay at their stops"
    page.mouse.click(*spot(page, 7.5, 50.5))
    page.keyboard.press("Enter")
    said(page, "Saved, ")
    page.locator(".way", has_text="drawn").get_by_role("button", name="Change the line from Bonn to Mainz").wait_for()
    entry = json.loads((open_desk / geo.DIR / "trip1" / geo.HAND_LINES).read_text(encoding="utf-8"))["features"][0]
    assert entry["properties"]["by"] == "train" and entry["geometry"]["coordinates"][1] == pytest.approx([7.5, 50.5], abs=0.02)
    assert_clean(page)
    page.locator("#said").get_by_role("button", name="Undo").click()
    said(page, "Taken back.")
    page.locator(".way", has_text="by train").get_by_role("button", name="Draw the way from Bonn to Mainz").wait_for()


@pytest.mark.browser
def test_a_stop_is_added_and_moved_on_the_page(page, open_desk):  # noqa: F811
    open_map(page)
    page.get_by_role("button", name="Open day 1", exact=True).click()
    page.get_by_role("button", name="Add a stop").click()
    page.fill("#name", "the lake")
    page.fill("#spot", "50.5, 7.0")
    page.press("#spot", "Tab")
    page.fill("#when", "soon")
    page.get_by_role("button", name="Add it").click()
    said(page, "like 1:23:45")
    page.fill("#when", "10:00")
    page.get_by_role("button", name="Add it").click()
    said(page, "The stop is there.")
    assert [x.split("\n")[0] for x in page.locator(".stop .text").all_inner_texts()][0].startswith("Aachen")
    page.get_by_role("button", name="the lake earlier").click()
    said(page, "Saved.")
    page.wait_for_function("() => document.querySelector('.stop .text').textContent.startsWith('the lake')")
    page.get_by_role("button", name="Take the lake out").click()
    page.wait_for_function("() => document.querySelectorAll('.stop').length === 2")
    page.get_by_role("button", name="The stops of day 1 as they were").click()
    said(page, "As the program has them.")
    assert_clean(page)
