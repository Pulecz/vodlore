"""A fan's map on the desk (T-099): paste the link, look at the pins and the beds, take it. The map and the
streets are made up, and nothing is asked for outside: `fanmap.load` answers from here."""

import json

import pytest

from tests.helpers import A, B
from tests.test_admin import files
from tests.test_browser import browser, page  # noqa: F401  (fixtures)
from tests.test_desk import desk as open_desk, said  # noqa: F401  (fixture)
from tests.test_fanmap import LINK, MID, kml, pin
from vodlore import admin, fanmap, geo
from vodlore.door import Refused

FILE = f"map-{MID[:16]}.kml"
STRANGE = "zzzzzzzzzzz"
FAN = kml([pin("Old Mill", 48.01, 16.05, A, "0:05"), pin("Hotel Blue", 48.02, 16.10, A, "0:30"), pin("<b>Bridge</b>", 48.03, 16.12, B, "1:00")],
          [pin("Elsewhere", 48.2, 16.2, STRANGE, "1:00"), pin("No time", 48.2, 16.2)], head="").replace("<Document>", "<Document><name>Our Way East</name>", 1)


@pytest.fixture
def arch(tmp_path):
    from tests.helpers import seed_archive
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    conn.execute("UPDATE videos SET duration=20000")
    conn.commit()
    conn.close()
    return root


@pytest.fixture
def desk(arch, monkeypatch):
    sent = {"text": FAN, "asked": []}
    monkeypatch.setattr(fanmap, "load", lambda mid: (sent["asked"].append(mid), sent["text"].encode())[1])
    d = admin.Desk(arch)
    d.sent = sent
    yield d
    d.close()


def test_looking_writes_nothing_and_says_all(desk, arch):
    before = files(arch)
    m = desk.fanlist.look({"link": f" {LINK} "})
    assert desk.sent["asked"] == [MID] and files(arch) == before
    assert m["name"] == "Our Way East" and m["count"] == 4 and m["strange"] == 1 and m["more"] == 1 and not m["again"]
    assert [(s["video"], s["pins"]) for s in m["streams"]] == [(A, 2), (B, 1)] and [b["name"] for b in m["beds"]] == ["Hotel Blue"]
    assert [(t["slug"], t["streams"]) for t in m["trips"]] == [("trip1", 1)] and m["bbox"][0] < 16.05 < 16.2 < m["bbox"][2] and m["land"]


def test_a_new_trip_out_of_a_map_and_back(desk, arch):
    before, m = files(arch), desk.fanlist.look({"link": LINK})
    r = desk.fanlist.take({"id": m["id"], "title": "Our Way \u00c9ast!"})
    assert r["slug"] == "our-way-east" and r["note"] is None and r["left"] == 1, "the stream that is not here"
    assert (arch / geo.DIR / r["slug"] / FILE).read_text(encoding="utf-8") == FAN
    trip = desk.trip(r["slug"])
    assert trip["title"] == "Our Way \u00c9ast!" and {p["name"]: p["bed"] for p in trip["places"]} == {"Old Mill": None, "Hotel Blue": True, "<b>Bridge</b>": None, "No time": None}
    assert FAN[:40] not in (arch / "data/desk.json").read_text(encoding="utf-8"), "the log keeps no map"
    desk.fanlist.look({"link": LINK})
    assert desk.fanlist.take({"id": MID, "title": "Our way east"})["slug"] == "our-way-east-2", "no trip is written over"
    for change in desk.edits.today():
        desk.undo({"ids": [change["id"]]})
    assert files(arch) == before


def test_into_a_trip_and_a_newer_version_over_it(desk, arch):
    desk.fanlist.take({"id": desk.fanlist.look({"link": LINK})["id"], "trip": "trip1"})
    m = desk.fanlist.look({"link": LINK})
    assert m["again"] and m["trips"][0]["slug"] == "trip1"
    with pytest.raises(Refused, match="did not change"):
        desk.fanlist.take({"id": MID, "trip": "trip1"})
    desk.sent["text"] = FAN.replace("Old Mill", "New Mill")
    desk.fanlist.look({"link": LINK})
    r = desk.fanlist.take({"id": MID, "trip": "trip1"})
    assert "New Mill" in {p["name"] for p in desk.trip("trip1")["places"]}
    desk.undo({"ids": [r["saved"]]})
    assert (arch / geo.DIR / "trip1" / FILE).read_text(encoding="utf-8") == FAN


@pytest.mark.parametrize("link, text, why", [("", FAN, "Paste the link"), ("https://example.org/maps/d/viewer?mid=" + MID, FAN, "nly the link of a Google map"),
                                             (LINK, kml([pin("Old Mill", 48, 16)]), "has the link of a stream"), (LINK, "<kml", "not"), (LINK, kml([pin("Late", 48, 16, A, "999:59:59")]), "later than")])
def test_what_is_no_map_for_this_page(desk, arch, link, text, why):
    before, desk.sent["text"] = files(arch), text
    with pytest.raises(Refused, match=why):
        desk.fanlist.look({"link": link})
    with pytest.raises(Refused, match="Look at the map first"):
        desk.fanlist.take({"id": MID, "title": "x"})
    assert files(arch) == before


def test_whether_visitors_see_the_beds_follows_the_setting(desk, arch):
    assert desk.fanlist.look({"link": LINK})["hidden"] is True
    (arch / "vodlore.toml").write_text("[site]\nhide_nights = false\n", encoding="utf-8")
    assert desk.fanlist.look({"link": LINK})["hidden"] is False


def test_what_can_not_be_taken(desk, arch):
    before = files(arch)
    desk.fanlist.look({"link": LINK})
    for asked, why in (({"title": "  "}, "name of the trip"), ({"trip": "../x"}, "no trip"), ({"title": 5}, "name of the trip")):
        with pytest.raises(Refused, match=why):
            desk.fanlist.take({"id": MID} | asked)
    with pytest.raises(Refused, match="Look at the map first"):
        desk.fanlist.take({"id": "other", "title": "x"})
    assert files(arch) == before


@pytest.mark.browser
def test_a_fan_map_without_a_terminal(open_desk, page, monkeypatch):  # noqa: F811
    root = open_desk["root"]
    monkeypatch.setattr(fanmap, "load", lambda mid: FAN.encode())
    page.goto(open_desk["url"] + "#map/trip1")
    page.locator("#fan summary").first.click()
    page.fill("#fan-link", "https://example.org")
    page.click("#fan-look")
    said(page, "Only the link of a Google map")
    settings = (root / "vodlore.toml").read_text(encoding="utf-8")
    assert settings.count("\n[site]") == 1
    (root / "vodlore.toml").write_text(settings.replace("\n[site]", "\n[site]\nhide_nights = false\n#"), encoding="utf-8")
    page.fill("#fan-link", LINK)
    page.press("#fan-link", "Enter")
    page.locator("#fan-found p", has_text="visitors see them too").wait_for()
    (root / "vodlore.toml").write_text(settings, encoding="utf-8")
    page.press("#fan-link", "Enter")
    page.locator("#fan-found p", has_text="around each of them visitors see nothing").wait_for()
    assert page.locator("#fan-beds").inner_text() == "Hotel Blue" and page.locator(".fan-map .pin").count() == 4 and page.locator(".fan-map .bed").count() == 1
    assert page.locator("#fan-found > p").first.inner_text() == "Our Way East: 4 pins in 2 streams, and 1 stream that this archive does not have; 1 pin without a time."
    page.locator("#fan-found details summary").click()
    assert "<b>Bridge</b>" in page.locator("#fan-pins").inner_text()
    page.select_option("#fan-trip", "")
    assert page.input_value("#fan-title") == ""
    page.fill("#fan-title", "Our Way East")
    page.click("#fan-take")
    said(page, "The map is taken")
    page.wait_for_function("document.getElementById('trip').value === 'our-way-east'")
    page.locator("#beds li", has_text="Hotel Blue").wait_for()
    assert (root / geo.DIR / "our-way-east" / FILE).is_file()
    page.locator("#said").get_by_role("button", name="Undo").click()
    said(page, "Taken back.")
    assert page.input_value("#trip") == "trip1" and page.locator("#trip option").count() == 1, "the trip that is gone is not shown"
    assert not (root / geo.DIR / "our-way-east" / FILE).exists()
    assert json.loads((root / "data/desk.json").read_text(encoding="utf-8"))["changes"][-1]["undone"]

