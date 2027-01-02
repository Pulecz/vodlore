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
    assert [re.sub(r"\s+", " ", s) for s in sums] == ["4.5 % really seen", "2 streams", "11 hours", "2 towns", "17 places", "2nd country"], "Sweden was the year before"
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
    assert castle.locator("li a").first.get_attribute("href").endswith("&t=1900")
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
    assert "still to go" in page.locator(".country-ahead").inner_text() and page.locator(".minimap .here").count() == 1
    page.get_by_text("Not said yet, as far as the captions know.").wait_for()
    assert page.locator(".country-cols h2").all_inner_texts() == ["One day in Greenland"] and "See a bear" in page.locator(".wishes").inner_text()
    go(page, lands, "country.html?c=BR")
    assert page.locator(".country-cols").count() == 0
    assert_clean(page)


def called(pg, site, name, code="BR", **more):
    """The country `code` under another name, one that the seed's streams say."""
    def change(route):
        data = json.loads((site["root"] / "site/data/places.json").read_text(encoding="utf-8"))
        data["countries"] = [[code, name, *c[2:]] if c[0] == "BR" else c for c in data["countries"]]
        route.fulfill(json=data | more)
    pg.unroute("**/data/places.json")
    pg.route("**/data/places.json", change)
    pg.route(f"**/data/country/{code}.json", lambda r: r.fulfill(path=site["root"] / "site/data/country/BR.json"))


@pytest.mark.parametrize("name", ["Hello", "Hello world", "Hello - world (Test)"])
def test_a_country_ahead_says_how_often_it_was_said(page, lands, name):  # noqa: F811
    """D-209. QQ: a code that no browser has a name for, so its search is the name of the site alone."""
    called(page, lands, name, "QQ", goal=9)
    go(page, lands, "country.html?c=QQ")
    box = page.get_by_role("region", name="How often it was said")
    box.locator("h2").wait_for()
    assert page.locator(".country-ahead .hint").inner_text() == "Not yet. 7 countries to go until 9."
    told = f"{box.locator('h2').inner_text().removeprefix('Said ')} {box.locator('.side-head .side-meta').inner_text().removesuffix(', and never there')}"
    rows = box.locator("li")
    assert 0 < rows.count() <= 3 and len(set(rows.locator(".at").evaluate_all("(all) => all.map((a) => a.pathname)"))) == rows.count(), "each of another stream"
    assert rows.first.locator("mark").first.inner_text().lower().startswith("hello") and "whatever it meant" in box.inner_text()
    days = rows.locator(".when").all_inner_texts()
    assert days == sorted(days, reverse=True)
    box.get_by_role("link", name="Read all").click()
    page.wait_for_url("**/words.html?q=*")
    page.wait_for_function("/^[0-9]/.test(document.getElementById('summary').textContent)")
    assert page.inner_text("#summary") == told, "the page it leads to counts the same"
    assert_clean(page)


def test_a_common_word_of_a_country_reads_no_more_than_the_newest_years(page, lands):  # noqa: F811
    """Above 2,000 times a word has a file for each year (D-117): three lines are there after the first."""
    called(page, lands, "Zzyzx", "QQ")
    page.route("**/data/meta.json", lambda r: r.fulfill(json=json.loads((lands["root"] / "site/data/meta.json").read_text(encoding="utf-8")) | {"index": None}))
    page.route("**/data/words/index-*.json", lambda r: r.fulfill(json={"zzyzx": [2400, "zzyzx-1"]}) if r.request.url.endswith("/index-zz.json") else r.fulfill(status=404))
    streams = sorted(((v["date"], int(k)) for k, v in json.loads((lands["root"] / "site/data/videos.json").read_text(encoding="utf-8")).items() if v.get("date")), reverse=True)
    years, asked = sorted({d[:4] for d, _ in streams}, reverse=True), []
    page.route("**/data/words/zzyzx-1/v.json", lambda r: r.fulfill(json=[[vid, 1200] for _, vid in streams]))

    def year(route):
        asked.append(route.request.url.rsplit("/", 1)[1])
        route.fulfill(json=[[vid, 50, "to zzyzx we go"] for d, vid in streams if d[:4] == asked[-1][:4]])
    page.route("**/data/words/zzyzx-1/*-0.json", year)
    go(page, lands, "country.html?c=QQ")
    box = page.get_by_role("region", name="How often it was said")
    box.locator("li").first.wait_for()
    assert box.locator("h2").inner_text() == f"Said {1200 * len(streams):,} times"
    need, some = 0, 0
    while some < 3 and need < len(years):
        some += sum(d[:4] == years[need] for d, _ in streams)
        need += 1
    assert asked == [f"{y}-0.json" for y in years[:need]] and box.locator("li").count() == min(3, len(streams))


def test_the_nearest_countries_with_a_stream(page, lands):  # noqa: F811
    go(page, lands, "country.html?c=GL")
    box = page.locator("section", has=page.get_by_role("heading", name="The nearest countries with a stream"))
    near = json.loads((lands["root"] / "site/data/country/GL.json").read_text(encoding="utf-8"))["near"]
    assert near and box.locator("li").count() == len(near)
    first = box.locator("li").first
    assert first.locator("a").get_attribute("href") == f"country.html?c={near[0][0]}" and first.inner_text().endswith(f"{near[0][1]:,} km away")
    page.route("**/data/country/GL.json", lambda r: r.fulfill(json=json.loads((lands["root"] / "site/data/country/GL.json").read_text(encoding="utf-8")) | {"near": [[near[0][0], 0]]}))
    go(page, lands, "country.html?c=GL")
    page.get_by_text("next door").wait_for()
    first.click()                                         # the whole box is the link
    page.wait_for_url(f"**/country.html?c={near[0][0]}")
    assert box.count() == 0, "somebody was there"
    page.set_viewport_size({"width": 390, "height": 800})
    go(page, lands, "country.html?c=GL")
    tops = [page.locator(w).bounding_box()["y"] for w in (".country-ahead", ".country-map", ".country-said", ".country-near")]
    assert tops == sorted(tops) and page.evaluate("document.documentElement.scrollWidth") == 390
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
    page.get_by_placeholder("a country").fill("norw")
    assert page.locator(".lands a").all_inner_texts()[0].split("\n")[0] == "Norway"
    page.get_by_placeholder("a country").press("Enter")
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

