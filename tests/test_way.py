"""T-126: the way to the goal. The line on the first page, the small world behind it, "Where next?" on the
globe, the countries nobody will go to, and which page opens first."""

import json
import re
import threading

import pytest

from tests.helpers import A, B, C, seed_archive, tick_all
from tests.test_browser import _served, assert_clean, browser, goto, map_ready, on_screen, page  # noqa: F401  (fixtures)
from tests.test_goal import desk  # noqa: F401  (fixture)
from tests.test_stays import arch as ten_days  # noqa: F401  (fixture)
from vodlore import admin, country, export, indexer, goal, places, wishes, world
from vodlore.door import Refused

NEVER = '\n[[never]]\ncountry = "KP"\n'


def wish(code, *seconds, video=B):
    return "".join(f'[[wish]]\ncountry = "{code}"\nwhat = "See {code} at {t}"\nvideo = "{video}"\nt = "0:00:{t:02d}"\n' for t in seconds)


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.site = {"title": "The Slow Road", "place_delay_days": 0}
    conn.execute("UPDATE videos SET duration=7200")
    conn.commit()
    places.add(conn, root, "KR", [C])                     # 2023
    places.add(conn, root, "JP", [B, A])                  # 2024
    (root / goal.FILE).write_text("[[goal]]\ncountries = 10\n" + NEVER, encoding="utf-8")
    (root / wishes.FILE).write_text(wish("BT", 1) + wish("GE", 2, 3) + wish("KP", 1, 2, 3) + wish("JP", 3), encoding="utf-8")
    yield root, cfg, conn
    conn.close()


def told(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    return json.loads((root / "site/data/places.json").read_text(encoding="utf-8"))


# --- not going there --------------------------------------------------------------------------------

def test_a_country_nobody_goes_to_is_in_no_list(arch):
    root = arch[0]
    said = told(arch)
    codes = [r[0] for r in said["countries"]]
    assert "KP" not in codes and len(codes) == 236 and said["of"] == [237, 193], "what there is does not change"
    assert not (root / "site/data/country/KP.json").exists() and (root / "site/data/country/GE.json").exists()
    by = {f["properties"]["n"]: f["properties"]["c"] for f in json.loads((root / "site/data/countries.geojson").read_text())["features"]}
    assert by["North Korea"] == "" and by["South Korea"] == "KR"
    assert said["next"] == [{"c": "GE", "said": 2}, {"c": "BT", "said": 1}], "the most wanted first, without one that was visited"
    assert "KP" not in (root / "site/data/places.json").read_text(), "and the site says nothing about it"
    (root / goal.FILE).write_text("[[goal]]\ncountries = 10\n", encoding="utf-8")
    assert export.diary_pending(arch[2], root / "site", None, arch[1])
    assert told(arch)["next"][0] == {"c": "KP", "said": 3} and (root / "site/data/country/KP.json").exists()


def test_a_country_with_a_stream_stays(arch):
    root, _, conn = arch
    (root / goal.FILE).write_text('[[never]]\ncountry = "KR"\n[[never]]\ncountry = "TW"\n', encoding="utf-8")
    codes = {r[0] for r in told(arch)["countries"]}
    assert "KR" in codes and "TW" not in codes


def test_the_desk_writes_the_list_and_takes_it_back(desk):  # noqa: F811
    first = desk.where.never({"code": "KP"})
    assert first["count"]["never"] == [{"code": "KP", "name": "North Korea", "been": False}] and first["saved"]
    assert desk.where.never({"code": "KP"})["saved"] is None, "it is there already"
    assert goal.read(desk.root)[2] == ["KP"]
    (desk.root / wishes.FILE).write_text(wish("KP", 1, video="day00000018") + wish("GE", 1, video="day00000018"), encoding="utf-8")
    assert [r["code"] for r in desk.wishlist.list()["countries"]] == ["GE"]
    away = desk.where.never({"code": "KP", "away": True})
    assert away["count"]["never"] == [] and [r["code"] for r in desk.wishlist.list()["countries"]] == ["GE", "KP"]
    desk.undo({"ids": [away["saved"]]})
    assert goal.read(desk.root)[2] == ["KP"]
    for code in ("", "XX", None):
        with pytest.raises(Refused) as e:
            desk.where.never({"code": code})
        assert e.value.field == "never-country"
    (desk.root / goal.FILE).write_text("[[never]]\ncountry = 'nowhere'\n", encoding="utf-8")
    assert len(desk.wishlist.list()["countries"]) == 2 and "can not be read" in desk.where.list()["count"]["broken"]


def test_a_country_that_is_only_named_is_not_asked_about(desk, ten_days):  # noqa: F811
    conn = ten_days[2]
    conn.execute("INSERT INTO chapters (video_id, seq, t, title) VALUES (16, 0, 0, 'Thinking of Peru')")
    conn.commit()
    assert [r["code"] for r in desk.where.list()["count"]["lost"]] == ["PE"]
    assert desk.where.never({"code": "PE"})["count"]["lost"] == []


# --- the small world ---------------------------------------------------------------------------------

def test_the_small_world_has_every_country_and_is_small():
    w = world.small()
    assert set(places.world()) - set(w["land"]) - set(w["dots"]) == {"AQ"}
    assert len(json.dumps(w)) < 50_000
    for code, path in w["land"].items():
        for part in re.findall(r"M([^z]+)z", path):
            x, y, *steps = map(int, re.findall(r"-?\d+", part))
            for dx, dy in zip(steps[::2], steps[1::2]):
                x, y = x + dx, y + dy
                assert -2 <= x <= w["w"] + 2 and -2 <= y <= w["h"] + 2, code
    assert set(w["dots"]) >= {"MT", "SG", "MV"} and not set(w["dots"]) & {"FR", "JP", "TW"}
    x, y = w["dots"]["SG"]
    assert 720 < x < 800 and 200 < y < 260, "right of the middle, near the equator"


# --- what opens first --------------------------------------------------------------------------------

def test_the_first_page_is_a_setting(arch):
    root, cfg, conn = arch
    told(arch)
    plain = {p.name: p.read_text(encoding="utf-8") for p in (root / "site").glob("*.html")}
    assert "data-first" not in "".join(plain.values())
    cfg.site["first_page"] = "globe"
    told(arch)
    now = {p.name: p.read_text(encoding="utf-8") for p in (root / "site").glob("*.html")}
    assert [n for n, t in now.items() if "data-first" in t] == ["index.html"]
    assert all('<a href="index.html#home"' in t for t in now.values())
    assert "first_page" not in (root / "site/data/meta.json").read_text()
    cfg.site["place_delay_days"] = 36500
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert "data-first" not in (root / "site/index.html").read_text(encoding="utf-8"), "every visit waits, and nothing says that there is one"
    cfg.site["place_delay_days"] = 0
    indexer.index(conn, cfg, root)
    conn.execute("DELETE FROM visits")
    export.export(conn, cfg, root)
    assert "data-first" not in (root / "site/index.html").read_text(encoding="utf-8"), "there is no country to show"
    cfg.site["first_page"] = "map"
    with pytest.raises(SystemExit, match="one of streams, globe"):
        export.export(conn, cfg, root)


def test_what_is_wanted_of_what_is_left(arch):
    root, _, conn = arch
    rows = places.build(conn)["countries"]
    assert [w["c"] for w in country.wanted(conn, root, rows)] == ["KP", "GE", "BT"]
    assert country.wanted(conn, root, [r for r in rows if r[0] == "JP"]) == []


# --- in a browser -------------------------------------------------------------------------------------

@pytest.mark.browser
@pytest.mark.parametrize("width", [1280, 390])
def test_the_line_on_the_first_page(page, arch, width):  # noqa: F811
    root, cfg, conn = arch
    page.set_viewport_size({"width": width, "height": 800})
    tick_all(conn, root, but=(A,))
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        goto(page, site, "index.html")
        box = page.locator("#the-way")
        box.wait_for()
        assert box.locator(".big-count").inner_text().split("\n") == ["2", "of 10 countries"]
        assert "The last new one" not in box.inner_text(), "the newest is not checked, and South Korea, which is, is not the last"
        assert "Most wanted: Georgia, said on stream 2 times" in box.locator(".way-told").inner_text()
        assert box.locator(".way-map path.been").count() == 2
        done = box.locator(".goal-bar").evaluate("(b) => [b.style.getPropertyValue('--done'), b.style.getPropertyValue('--of')]")
        assert done == ["0.2", "10"]
        assert box.bounding_box()["y"] < page.locator("#ask").bounding_box()["y"]
        assert page.evaluate("document.documentElement.scrollWidth") <= width
        page.locator("#f-title").fill("hello")
        assert box.is_hidden(), "who asks for something wants the answer"
        page.locator("#f-title").fill("")
        box.locator(".way-map").click()
        page.wait_for_url("**/map.html?v=countries")
        map_ready(page)
        tick_all(conn, root)
        (root / goal.FILE).write_text(f'[[goal]]\ncountries = 10\n[[own]]\ncountries = 5\nvideo = "{B}"\nt = "0:00:03"\n', encoding="utf-8")
        export.export(conn, cfg, root)
        goto(page, site, "index.html")
        page.locator("#the-way .big-count").wait_for()
        assert box.locator(".big-count b").inner_text() == "5", "the streamer's own number"
        assert "The last new one: Japan, 1 March 2024" in box.locator(".way-told").inner_text()
        box.get_by_role("link", name="Japan").click()
        page.wait_for_url("**/country.html?c=JP")
        page.locator(".country-top h2").wait_for()
        page.wait_for_load_state("networkidle")
        assert_clean(page)


@pytest.mark.browser
def test_the_globe_first_and_the_streams_where_they_were(page, arch):  # noqa: F811
    root, cfg, conn = arch
    cfg.site["first_page"] = "globe"
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        page.goto(site["url"] + "/")
        page.wait_for_url("**/map.html?v=countries")
        map_ready(page)
        page.get_by_role("link", name="Streams", exact=True).click()
        page.wait_for_url("**/index.html#home")
        page.locator("#videos li").first.wait_for()
        goto(page, site, "index.html?p=KR")
        page.locator("#videos > li").first.wait_for()
        assert "p=KR" in page.url and page.locator("#videos > li").count() == 1
        page.get_by_role("button", name="Clear filters").click()
        page.wait_for_function("!location.search")
        page.reload()
        page.locator("#videos li").first.wait_for()
        assert page.url.endswith("/index.html#home"), "a reload stays with the streams"
    assert_clean(page)


@pytest.mark.browser
def test_where_next_beside_the_globe(page, arch):  # noqa: F811
    root, cfg, conn = arch
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 1000, "height": 700})
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        goto(page, site, "map.html?v=countries")
        map_ready(page)
        box = page.locator(".where-next")
        assert box.locator(".side-head").inner_text().split("\n") == ["Where next?", "8 to go, the most wanted first"]
        assert [t.split("\n") for t in box.locator("li").all_inner_texts()] == [["Georgia", "said on stream 2 times"], ["Bhutan", "said on stream once"]]
        assert "2 of the 193 UN members" in page.inner_text("#days")
        page.locator(".togo summary").click()
        assert "Peru" in page.inner_text(".togo") and "North Korea" not in page.inner_text(".togo")
        page.evaluate("document.getElementById('map').map.jumpTo({ center: [127, 40], zoom: 4 })")
        map_ready(page)
        page.mouse.move(*on_screen(page, 126.8, 40.2))
        tip = page.locator(".map-tip")
        tip.wait_for()
        assert tip.inner_text() == "North Korea", "neither done nor left"
        page.mouse.click(*on_screen(page, 126.8, 40.2))
        page.locator(".place").wait_for()
        assert page.locator(".place a").count() == 0 and "map.html" in page.url
        page.locator("#year").fill("0")
        assert box.count() == 0, "what is left is a matter of today"
        goto(page, site, "country.html?c=KP")
        page.get_by_placeholder("the name of a country").fill("korea")
        assert page.locator(".country-list li:visible a").all_inner_texts() == ["South Korea"]
    assert_clean(page)


@pytest.mark.browser
def test_the_list_on_the_desk(page, arch):  # noqa: F811
    root = arch[0]
    (root / goal.FILE).unlink()
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#where")
    box = page.locator("#never")
    box.get_by_label("A country").fill("north korea")
    box.get_by_role("button", name="Not going there").click()
    box.locator("li", has_text="North Korea").wait_for()
    assert goal.read(root)[2] == ["KP"]
    box.get_by_label("A country").fill("Atlantis")
    box.get_by_role("button", name="Not going there").click()
    page.get_by_text("Write the name of a country from the list.").wait_for()
    box.get_by_role("button", name="Take off the list: North Korea").click()
    box.locator("li").wait_for(state="detached")
    assert goal.read(root)[2] == []
    for of in ("console", "failed"):                  # the refusal, a 422
        page.log[of] = [e for e in page.log[of] if "422" not in e]
    assert_clean(page)
    server.shutdown()
    server.server_close()
    server.desk.close()
