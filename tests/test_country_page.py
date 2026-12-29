"""The page of a country and its map in a real browser (T-125, D-173)."""

import json
import re

import pytest

from tests.test_browser import _served, assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_country import FALLS, seeded
from vodlore import export, wishes

pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def lands(tmp_path_factory):
    root, cfg, conn = seeded(tmp_path_factory.mktemp("lands") / "arch")
    (root / wishes.FILE).write_text(f"[[wish]]\ncountry = \"GL\"\nwhat = \"See a bear\"\nvideo = \"{'A' * 11}\"\nt = \"0:00:20\"\n", encoding="utf-8")
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def go(pg, site, path):
    pg.goto(f"{site['url']}/{path}")
    pg.locator("#country-page > *").first.wait_for()


def in_view(pg, selector):
    pg.wait_for_function("""(s) => { const r = document.querySelector(s)?.getBoundingClientRect();
        return r && r.top >= 0 && r.top < innerHeight; }""", arg=selector)


def box_of(pg, selector):
    return pg.locator(selector).first.evaluate("(e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")


def view(pg):
    return [float(n) for n in pg.locator(".minimap").get_attribute("viewBox").split()]


def test_the_page_tells_what_was_seen(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=NO")
    assert page.title().startswith("Norway") and page.locator("nav [aria-current]").inner_text() == "Map"
    sums = page.locator(".country-sums > div").all_inner_texts()
    assert [re.sub(r"\s+", " ", s) for s in sums] == ["2 streams", "11 hours", "2 towns", "17 places", "2nd country"], "Sweden was the year before"
    assert "first on 1 March 2024, last on 5 March 2024" in page.locator(".country-top").inner_text()
    assert page.locator(".town h3").all_inner_texts() == ["Oslo", "Bergen"]
    oslo, bergen = page.locator("#town-0"), page.locator("#town-1")
    assert oslo.locator(".place-card strong").all_inner_texts() == ["Ekeberg Sculpture Park", "Old Fish Market"]
    assert oslo.locator("img").evaluate_all("(all) => all.map((i) => i.getAttribute('src'))") == ["data/pictures/at/1_200.jpg", "data/pictures/1.jpg"], "without a frame it is that of the stream"
    assert bergen.locator(".place-card").count() == 4
    bergen.get_by_role("button", name="Show 11 more").click()
    assert bergen.locator(".place-card").count() == 15
    castle = bergen.locator(".place-card", has_text="Stone Castle Museum")
    castle.locator("summary").click()
    assert castle.locator("li a").first.get_attribute("href").endswith("?t=1900")
    assert_clean(page)
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<title>player</title>", content_type="text/html"))
    oslo.get_by_role("button", name="Ekeberg Sculpture Park").click()
    page.locator(".player").wait_for()
    assert "start=200" in page.locator(".player iframe").get_attribute("src")


def test_a_kind_can_be_chosen_and_stays_in_the_address(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=NO")
    pills = page.locator(".pills")
    assert pills.locator("button").all_inner_texts() == ["All 17", "Nature 15", "Sights 1", "Markets and food 1"]
    pills.get_by_role("button", name="Sights").click()
    assert page.locator(".place-card strong").all_inner_texts() == ["Stone Castle Museum"] and page.locator(".town h3").all_inner_texts() == ["Bergen"]
    assert page.url.endswith("?c=NO&k=sights")
    page.reload()
    page.locator(".place-card").first.wait_for()
    assert page.locator(".place-card").count() == 1 and pills.locator("[aria-pressed=true]").inner_text() == "Sights 1"
    pills.get_by_role("button", name="Sights").click()
    assert page.locator("section.town").count() == 2 and page.url.endswith("?c=NO")
    assert_clean(page)


def test_a_mark_on_the_map_leads_to_a_card_that_was_hidden(page, lands):  # noqa: F811
    data = json.loads((lands["root"] / "site/data/country/NO.json").read_text())
    last = next(p for p in data["places"] if p["name"] == f"{FALLS[-1]} Waterfall")
    last["at"] = [61.0, 6.0]
    page.route("**/data/country/NO.json*", lambda r: r.fulfill(json=data))
    go(page, lands, "country.html?c=NO&k=food")
    n = data["places"].index(last)
    assert page.locator(f"#place-{n}").count() == 0
    page.locator(".minimap .spot").click()
    in_view(page, f"#place-{n}")
    assert page.url.endswith(f"#place-{n}") and page.locator(".pills [aria-pressed=true]").inner_text().startswith("All")
    page.goto("about:blank")
    go(page, lands, f"country.html?c=NO#place-{n}")
    in_view(page, f"#place-{n}")
    page.locator(".minimap .town").first.click()
    in_view(page, "#town-0")
    assert_clean(page)


def test_the_tooltip_says_what_is_under_the_pointer(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=NO")
    tip = page.locator(".map-tip")
    assert tip.is_hidden()
    page.locator(".minimap .town circle").nth(1).hover()
    assert tip.inner_text().split("\n") == ["Bergen", "2 streams", "11 hours", "1 March 2024 \u2013 5 March 2024"]
    page.mouse.move(5, 5)
    assert tip.is_hidden()
    page.locator(".minimap .town").first.focus()
    page.keyboard.press("Tab")
    assert tip.is_visible() and "Bergen" in tip.inner_text()
    page.keyboard.press("Escape")
    assert tip.is_hidden()
    assert_clean(page)


def test_a_finger_opens_the_tooltip_and_its_link(browser, lands):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    go(pg, lands, "country.html?c=NO")
    pg.locator(".minimap .town").first.tap()
    tip = pg.locator(".map-tip")
    tip.wait_for()
    assert "Oslo" in tip.inner_text() and "#" not in pg.url, "a finger looks first"
    tip.get_by_role("link", name="Show it below").tap()
    in_view(pg, "#town-0")
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390
    letters = pg.locator(".minimap .town text").first.evaluate("(e) => e.getBoundingClientRect().height")
    assert letters > 10, "a number on a mark can be read on a phone, too"
    ctx.close()


def test_the_map_can_be_zoomed_and_dragged(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=NO")
    whole, mark = view(page), page.locator(".minimap .town circle").first.bounding_box()
    out, reset = page.get_by_role("button", name="Zoom out"), page.get_by_role("button", name="Show the whole map")
    assert out.is_disabled() and reset.is_disabled()
    for _ in range(2):
        page.get_by_role("button", name="Zoom in").click()
    near = view(page)
    assert near[2] == pytest.approx(whole[2] / 1.7 ** 2, rel=.01) and page.locator(".minimap .town circle").first.bounding_box()["width"] == pytest.approx(mark["width"], abs=.5)
    x, y = box_of(page, ".minimap")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 60, y - 30, steps=4)
    page.mouse.up()
    assert view(page)[0] > near[0] and view(page)[1] > near[1] and "#" not in page.url, "the end of a drag opens nothing"
    page.mouse.wheel(0, 200)
    page.wait_for_function("scrollY > 0")
    assert view(page)[2] == near[2], "the wheel stays with the page"
    reset.click()
    assert view(page) == whole
    page.locator(".minimap .town").first.click()
    in_view(page, "#town-0")
    assert_clean(page)


def test_two_fingers_zoom(browser, lands):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True)
    pg = ctx.new_page()
    go(pg, lands, "country.html?c=NO")
    whole = view(pg)
    x, y = box_of(pg, ".minimap")
    cdp = ctx.new_cdp_session(pg)

    def touch(kind, far):
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if kind == "touchEnd" else [{"x": x - far, "y": y, "id": 1}, {"x": x + far, "y": y, "id": 2}]})
    touch("touchStart", 20)
    for far in (30, 45, 60):
        touch("touchMove", far)
    touch("touchEnd", 0)
    pg.wait_for_function("(w) => Number(document.querySelector('.minimap').getAttribute('viewBox').split(' ')[2]) < w / 2", arg=whole[2])
    ctx.close()


def test_a_country_that_nobody_saw(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=gl")
    assert "still to go" in page.locator(".country-top").inner_text() and page.locator(".minimap .here").count() == 1
    assert page.locator(".country-cols h2").all_inner_texts() == ["One day in Greenland"] and "See a bear" in page.locator(".wishes").inner_text()
    go(page, lands, "country.html?c=BR")
    assert page.locator(".country-cols").count() == 0
    assert_clean(page)


def test_all_countries_and_the_ways_to_one(page, lands):  # noqa: F811
    go(page, lands, "country.html")
    first, second = page.locator("#country-page section").first, page.locator("#country-page section").nth(1)
    assert first.locator("li a").all_inner_texts() == ["Norway", "Sweden"] and second.locator("li").count() > 230
    field = page.get_by_role("searchbox")
    field.fill("GREENL")
    assert first.is_hidden() and second.locator("li:visible").all_inner_texts() == ["Greenland"]
    assert page.get_by_role("status").first.inner_text() == "1 country"
    field.press("Enter")
    page.wait_for_url("**/country.html?c=GL")
    page.locator(".way-here a").click()
    page.wait_for_url("**/country.html")
    page.goto(lands["url"] + "/map.html?v=countries")
    page.locator(".first-visits a", has_text="Norway").click()
    page.wait_for_url("**/country.html?c=NO")
    assert_clean(page)


def test_names_on_the_map_do_not_lie_on_each_other(page, lands):  # noqa: F811
    data = json.loads((lands["root"] / "site/data/country/NO.json").read_text())
    data["towns"] += [{"name": f"Near Oslo {n}", "at": [59.91 + n / 50, 10.75], "v": [1], "t": []} for n in range(1, 4)]
    page.route("**/data/country/NO.json*", lambda r: r.fulfill(json=data))
    go(page, lands, "country.html?c=NO")
    names = page.locator(".minimap .name")
    shown = lambda: names.evaluate_all("(all) => all.filter((e) => e.style.visibility !== 'hidden').map((e) => e.textContent)")  # noqa: E731
    page.wait_for_function("document.querySelector('.minimap .name[style*=hidden]')")
    few = shown()
    assert "Bergen" in few and 1 < len(few) < 5, "beside its mark, on the side that is free"
    boxes = names.evaluate_all("(all) => all.filter((e) => e.style.visibility !== 'hidden').map((e) => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })")
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(boxes) for b in boxes[:i])

