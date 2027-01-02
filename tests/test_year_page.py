"""The page of a year and its show in a browser (T-094, D-144). The numbers are test_year.py's."""

import datetime
import json
import re
from pathlib import Path

import pytest

from tests.helpers import give_pictures, seed_archive, tick_all, write_srt
from tests.test_browser import choose, _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_geo import write
from vodlore import counters, export, indexer, moments, places, recap

pytestmark = pytest.mark.browser
DIARY = """[[challenge]]
trip = "loop"
title = "Sleep in a lighthouse"
status = "done"
video = "march000001"
t = "0:20:00"
[[challenge]]
trip = "loop"
title = "No plastic bottle"
status = "failed"
[[words]]
year = 2025
words = ["ferry"]
"""


@pytest.fixture(scope="module")
def year_site(tmp_path_factory):
    """2025 on 28 December: three days in a row in March on a trip, two streams in May, one in
    December. Countries in the order Japan, Germany, Japan again, South Korea (seen in 2023)."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    conn.execute("INSERT INTO collections (id, slug, title, kind) VALUES (1, 'loop', 'Island loop', 'trip')")
    for yid, date, hours, title in (("march000001", "2025-03-04", 5, "Lighthouse"), ("march000002", "2025-03-05", 20, "Night ferry"),
                                    ("march000003", "2025-03-06", 6, "Back home"), ("may00000001", "2025-05-01", 9, "Cake [Part 1]"),
                                    ("may00000002", "2025-05-01", 12, "Cake [Part 2]"), ("december001", "2025-12-24", 3, "Candles")):
        write_srt(root / f"data/subs/{yid}.en.srt", [(1, "ferry"), (5, "candle light")])
        vid = conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_path, subs_status) VALUES (?,?,?,?,?,'fetched')",
                           (yid, title, hours * 3600, date, f"data/subs/{yid}.en.srt")).lastrowid
        if yid.startswith("march"):
            conn.execute("INSERT INTO video_collections (video_id, collection_id, day) VALUES (?,1,?)", (vid, int(date[-1]) - 3))
    give_pictures(root, "march000001", "march000002", "march000003", "may00000002")
    conn.commit()
    write(root / recap.FILE, DIARY)
    write(root / counters.FILE, '[[counter]]\nid = "cats"\nname = "Cats petted"\nshow = true\n'
          + "".join(f'[[count]]\ncounter = "cats"\nvideo = "{y}"\nt = "0:01:{s}"\n' for y, s in (("may00000001", 10), ("may00000001", 40), ("C" * 11, 20))))
    recap.apply(conn, root)
    counters.apply(conn, root)
    for code, yids in (("KR", ["C" * 11, "december001"]), ("JP", ["march000001", "may00000002"]), ("DE", ["march000003"])):
        places.add(conn, root, code, yids)
    tick_all(conn, root)
    moments.add(conn, root, [("https://youtu.be/march000003?t=9", "Last wave"), ("https://youtu.be/march000001?t=99", "First wave"),
                             ("https://youtu.be/december001?t=3", "The tree falls")])
    cfg.site = {"title": "The Slow Road"}
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root, today=datetime.date(2026, 2, 1))
    with _served(root, conn, cfg) as s:
        yield s


def opened(page, site, path, today="2025-12-28"):  # noqa: F811
    page.clock.set_fixed_time(f"{today}T12:00:00Z")
    goto(page, site, path)
    page.locator("#show-it").wait_for()


def sums(page):  # noqa: F811
    return page.inner_text("#year-sums")


LIT = "() => [...document.querySelectorAll('.world path')].filter((p) => p.dataset.name && p.getAttribute('class') !== 'dim').map((p) => `${p.dataset.name} ${p.getAttribute('class')}`).sort()"


def test_the_page_tells_the_year(page, year_site):  # noqa: F811
    opened(page, year_site, "year.html?y=2025")
    assert page.inner_text("#year-title") == "2025" and page.inner_text("#year-when") == "so far, until 24 December"
    assert page.title() == "2025 \u2014 The Slow Road"
    assert sums(page) == "5 days live, 55 hours, 3 countries, 2 of them new, 5 streams, 18 words"
    box = page.get_by_role("region", name="Every day of the year")
    assert "3 days in a row: 4-6 Mar. The longest stream: 21 hours, on 1 May." in box.inner_text()
    assert box.get_by_role("region", name="Hours live per month").is_visible()
    days = page.locator(".day-grid")
    assert days.locator("div").count() == 12 and days.locator("[data-level]").count() == 5
    assert days.locator("i").count() == 365 - 5 - 7, "days off are pale; the last week of December has not come"
    assert days.get_by_label("4 March: 5.0 h live").get_attribute("href") == "index.html?y=2025-03-04"
    assert days.get_by_role("link", name="Mar", exact=True).get_attribute("href") == "index.html?y=2025-03"
    months = page.locator(".month")
    assert [m.split("\n")[0] for m in months.all_inner_texts()] == ["March", "May", "December"]
    march = months.first.inner_text().split("\n")
    assert march[1:3] == ["31 h on 3 days", "Japan, Germany"] and march[-1] == "Its streams", march
    assert months.first.locator(".chapter").all_inner_texts() == ["First wave", "Last wave"], "as they happened"
    ids = {v["yt"]: i for i, v in json.loads((year_site["root"] / "site/data/videos.json").read_text(encoding="utf-8")).items()}
    assert months.first.locator("img").get_attribute("src") == f"data/pictures/{ids['march000002']}.jpg", "the longest that is not at the top already"
    assert months.nth(1).locator(".chapter").all_inner_texts() == ["The longest: Cake"], "no moment: its longest stream, once and not for each part"
    assert months.nth(1).get_by_role("button").count() == 0 and months.nth(2).locator("img").count() == 0
    top = page.locator("#year-best")
    assert top.locator("h2").inner_text() == "The best of 2025" and top.locator(".best-one").count() == 2, "the tree has no picture"
    assert [t.split("\n") for t in top.locator(".best-one").all_inner_texts()] == [["Last wave", "6 Mar, Germany"], ["First wave", "4 Mar, Japan"]], "the newest first"
    where = page.get_by_role("region", name="Where it went")
    jp, de, kr = (f"{chr(0x1F1E6 + ord(a) - 65)}{chr(0x1F1E6 + ord(b) - 65)}" for a, b in ("JP", "DE", "KR"))
    assert where.locator(".pill").all_inner_texts() == [f"{jp}Japan", f"{de}Germany", f"{kr}South Korea"], "in the order of the visits"
    assert where.locator(".pill:has(.key-new)").all_inner_texts() == [f"{jp}Japan", f"{de}Germany"], "South Korea was seen in 2023"
    assert page.evaluate("document.fonts.load('16px Flags', '\\u{1F1EF}\\u{1F1F5}').then((f) => [f.length, f[0].status])") == [1, "loaded"]
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    where.get_by_role("button", name="Copy the list").click()
    where.get_by_role("button", name="Copied").wait_for()
    assert page.evaluate("navigator.clipboard.readText()") == f"Japan {jp}\nGermany {de}\nSouth Korea {kr}"
    assert where.locator(".pill").nth(1).get_attribute("href") == "index.html?y=2025&p=DE"
    where.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.world path')")
    assert page.evaluate(LIT) == ["Germany new", "Japan new", "South Korea been"]
    longest = page.get_by_role("region", name="Longest streams")
    assert longest.locator("li").first.inner_text().split("\n")[-1] == "21:00:00" and "2 parts" in longest.locator("li").first.inner_text()
    assert page.get_by_role("region", name="Trips").locator("li").count() == 1
    challenges = page.get_by_role("region", name="Challenges").locator(".challenge")
    assert challenges.count() == 2 and "Island loop, 4 March" in challenges.first.inner_text()
    words = page.get_by_role("region", name="The words of this year").locator("a")
    assert words.all_inner_texts() == ["ferry 6"] and words.first.get_attribute("href") == "words.html?q=ferry&y=2025"
    assert page.get_by_role("region", name="Cats petted").locator(".pill").all_inner_texts() == ["1 May, 0:01:10", "1 May, 0:01:40"], "of this year alone"
    assert page.locator("#show").count() == 0
    assert_clean(page)


def test_a_year_that_is_over_and_one_without_much(page, year_site):  # noqa: F811
    opened(page, year_site, "year.html?y=2025", today="2026-01-02")
    assert page.inner_text("#year-when") == "4 Mar - 24 Dec 2025", "over: no more \"so far\""
    page.get_by_role("navigation", name="the years").get_by_role("link", name="2023").click()
    page.wait_for_function("document.getElementById('year-title').textContent === '2023'")
    assert "y=2023" in page.url and page.locator(".month").count() == 1
    assert "1 day live" in sums(page) and page.locator("#year-best > *").count() == 0 and page.get_by_role("region", name="Trips").count() == 0 and page.get_by_role("region", name="Challenges").count() == 0
    page.get_by_role("link", name="the year after").click()                    # nobody knows a country, nothing was chosen
    assert page.locator(".world-box").count() == 0 and page.locator(".month").count() == 1 and page.locator(".month-land").count() == 0
    page.locator("#show-it").click()
    page.keyboard.press("End")
    page.get_by_text("That was 2024.", exact=True).wait_for()
    page.keyboard.press("Escape")
    goto(page, year_site, "year.html?y=1999")
    page.locator(".year-card").first.wait_for()
    assert page.locator("#year-one").is_hidden(), "all of them, for a year that is not there"
    assert_clean(page)


def test_every_year_on_one_page(page, year_site):  # noqa: F811
    """D-208: the years as pictures, the newest first; a press opens one, "Show it" plays it from here."""
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    goto(page, year_site, "year.html")
    cards = page.locator(".year-card")
    cards.nth(2).wait_for()
    assert page.title() == "Years \u2014 The Slow Road" and page.locator("select").count() == 0
    said = [c.split("\n") for c in cards.all_inner_texts()]
    assert page.inner_text("#years-title") == "3 years" and [s[0] for s in said] == ["2025", "2024", "2023"]
    assert said[0][1:] == ["5 days live, 3 countries, so far", "Show it"] and said[1][1] == "2 days live" and ", from " in said[2][1]
    assert cards.first.locator("img").count() == 1 and cards.nth(1).locator("img").count() == 0
    page.locator(".strip > div").first.wait_for()
    page.get_by_role("button", name="Show it: 2024").click()
    page.locator("#show").wait_for()
    page.keyboard.press("End")
    page.get_by_text("That was 2024.", exact=True).wait_for()
    page.keyboard.press("Escape")
    page.wait_for_function("!document.getElementById('show')")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Show it: 2024" and page.url.endswith("year.html")

    box = cards.first.bounding_box()
    page.mouse.click(box["x"] + 40, box["y"] + 20)                        # the whole picture is the link
    page.wait_for_function("document.getElementById('year-title').textContent === '2025'")
    assert page.url.endswith("year.html?y=2025") and page.locator("#years-all").is_hidden()
    row = page.get_by_role("navigation", name="the years")
    assert row.locator(".year-tile").all_inner_texts() == ["2023", "2024", "2025"] and row.locator("[aria-current]").inner_text() == "2025"
    assert row.get_by_role("link", name="the year after").count() == 0
    row.get_by_role("link", name="the year before").click()
    page.wait_for_function("document.getElementById('year-title').textContent === '2024'")
    page.go_back()
    page.wait_for_function("document.getElementById('year-title').textContent === '2025'")
    page.get_by_role("link", name="All years", exact=True).click()
    cards.first.wait_for()
    assert page.locator("#year-one").is_hidden() and page.locator("#year-note").inner_text().startswith("Counted when")
    assert_clean(page)


def test_a_show_without_a_year_is_the_newest(page, year_site):  # noqa: F811
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    goto(page, year_site, "year.html?show=1")
    page.locator("#show").wait_for()
    assert page.locator("#year-title").text_content() == "2025"


@pytest.mark.parametrize("width", [390, 1000, 3100])
def test_the_page_with_all_years_fits(page, year_site, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    goto(page, year_site, "year.html")
    page.locator(".number-boxes > section").first.wait_for()
    box = page.locator("#years-all").bounding_box()
    assert page.evaluate("document.documentElement.scrollWidth") == width and box["width"] <= 1600 and abs(box["x"] * 2 + box["width"] - width) <= 1


def on_land(pg, name):
    """A point inside a country of the map."""
    return pg.evaluate("""(name) => { const p = [...document.querySelectorAll('.world path')].find((x) => x.dataset.name === name), m = p.getScreenCTM(), b = p.getBBox();
        for (let i = 1; i < 40; i++) for (let j = 1; j < 40; j++) {
          const at = new DOMPoint(b.x + b.width * i / 40, b.y + b.height * j / 40);
          if (p.isPointInFill(at)) { const s = at.matrixTransform(m); if (document.elementFromPoint(s.x, s.y) === p) return [s.x, s.y]; }
        } }""", name)


def test_the_map_of_a_year_can_be_zoomed_and_says_what_is_there(page, year_site):  # noqa: F811
    goto(page, year_site, "year.html?y=2025")
    page.wait_for_function("document.querySelector('.world path')")
    page.locator(".world-box").scroll_into_view_if_needed()
    tip, name = page.locator(".world-box .map-tip"), page.locator(".world path[data-name]").first.get_attribute("data-name")
    page.mouse.move(*on_land(page, name))
    said = tip.inner_text().split("\n")
    assert said[0] == name and re.fullmatch(r"\d+ streams?", said[1]) and re.fullmatch(r"\d+ hours", said[2])
    whole = page.locator(".world").get_attribute("viewBox").split()
    page.get_by_role("button", name="Zoom in").click()
    near = page.locator(".world").get_attribute("viewBox").split()
    assert float(near[2]) < float(whole[2]) / 1.6
    page.get_by_role("button", name="Show the whole map").click()
    assert [float(n) for n in page.locator(".world").get_attribute("viewBox").split()] == [float(n) for n in whole]
    x, y = on_land(page, name)
    page.mouse.click(x, y)
    page.wait_for_url("**/country.html?c=*")
    assert page.locator(".country-top h2").inner_text() == name


def test_a_finger_on_the_map_of_a_year(browser, year_site):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    pg.goto(year_site["url"] + "/year.html?y=2025")
    pg.locator(".world-box").scroll_into_view_if_needed()
    pg.wait_for_function("document.querySelector('.world path')")
    name = pg.locator(".world path[data-name]").first.get_attribute("data-name")
    pg.touchscreen.tap(*on_land(pg, name))
    tip = pg.locator(".world-box .map-tip")
    tip.wait_for()
    assert "year.html" in pg.url and name in tip.inner_text()
    assert [b.is_visible() for b in pg.locator(".world-box .zoom-bar button").all()] == [True, False, False], "they would hide a part of the map"
    tip.get_by_role("link").tap()
    pg.wait_for_url("**/country.html?c=*")
    ctx.close()


def test_the_countries_light_up_in_their_order(page, year_site):  # noqa: F811
    opened(page, year_site, "year.html?y=2025")
    where = page.get_by_role("region", name="Where it went")
    where.scroll_into_view_if_needed()
    page.wait_for_function("document.querySelector('.world path')")
    page.evaluate("""(lit) => { window.seen = []; const told = document.querySelector('.world-now');
      new MutationObserver(() => window.seen.push([told.textContent, eval(lit)()])).observe(told, { childList: true }); }""", LIT)
    where.get_by_role("button", name="Play the year").click()
    where.get_by_role("button", name="Stop").wait_for()
    page.wait_for_function("window.seen.length === 4")
    assert page.evaluate("window.seen") == [
        ["Japan, 4 Mar", ["Japan new"]], ["Germany, 6 Mar", ["Germany new", "Japan new"]],
        ["South Korea, 24 Dec", ["Germany new", "Japan new", "South Korea been"]], ["", ["Germany new", "Japan new", "South Korea been"]]]
    where.get_by_role("button", name="Play the year").wait_for()


def test_a_country_with_far_islands_is_drawn_whole(page, year_site):  # noqa: F811
    """The file has a shape of its own for them, with the code of the country (2026-12-28: a
    continent was gone from the map, and two of its islands stood there alone)."""
    world = json.loads((year_site["root"] / "site/data/countries.geojson").read_text(encoding="utf-8"))
    island = {"type": "Feature", "properties": {"c": "DE", "n": "Far islands"}, "geometry": {"type": "MultiPolygon", "coordinates": [[[[100, -10], [100.3, -10], [100.3, -10.3], [100, -10]]]]}}
    size = "() => { const b = [...document.querySelectorAll(\".world path\")].find((p) => p.dataset.name === \"Germany\").getBBox(); return [b.width, b.height]; }"
    found = []
    page.route("**/countries.geojson", lambda r: r.fulfill(json=world))
    for more in ([], [island]):
        world["features"] += more
        opened(page, year_site, "year.html?y=2025")
        page.get_by_role("region", name="Where it went").scroll_into_view_if_needed()
        page.wait_for_function("document.querySelector(\".world path\")")
        found.append(page.evaluate(size))
        assert page.locator(".world circle").count() == 0, "no ring: it is large enough to see"
    assert found[1][0] > found[0][0] and found[1][1] > found[0][1], "its land and the islands"


def card(page):  # noqa: F811
    return page.locator(".scene").inner_text().split("\n")[0], page.inner_text("#show-bar > span")


def test_the_show_from_the_first_card_to_the_last_by_key(page, year_site):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")
    opened(page, year_site, "year.html?y=2025")
    page.locator("#show-it").click()
    page.wait_for_function("document.fullscreenElement === document.documentElement")
    assert page.evaluate("[...document.querySelectorAll('body > :not(#show)')].every((e) => e.inert)"), "nothing behind it takes the keyboard"
    seen = [card(page)[0]]
    for key in ["ArrowRight", " ", "PageDown"] * 7:
        if page.locator("#show").get_by_role("button", name="the next card").is_disabled():
            break
        page.keyboard.press(key)
        seen.append(card(page)[0])
    assert seen == ["The Slow Road", "Live for", "5 days live", "3 countries, 2 for the first time", "2 countries for the first time", "2025", "2025", "2025",
                    "The longest stream", "Words said", "The words of this year", "Trips", "Challenges", "Cats petted", "The Slow Road"]
    assert "That was 2025 so far." in page.inner_text(".scene") and card(page)[1] == "15 of 15"
    page.keyboard.press("ArrowRight")
    assert card(page)[1] == "15 of 15", "the last card stays"
    page.keyboard.press("Home")
    assert card(page)[1] == "1 of 15"
    for _ in range(3):
        page.keyboard.press("ArrowDown")
    page.wait_for_function("document.querySelector('#show .world path')")
    assert len(page.evaluate(LIT.replace(".world path", "#show .world path"))) == 3, "without motion the whole year is there at once"
    page.keyboard.press("PageUp")
    assert card(page)[0] == "5 days live"
    page.evaluate("document.exitFullscreen()")                      # what Esc does in full screen: the page hears no key
    page.locator("#show").wait_for(state="detached")
    assert page.evaluate("[...document.body.children].every((e) => !e.inert) && document.activeElement.id") == "show-it"
    assert_clean(page)


def test_a_moment_plays_on_the_card_of_its_month_and_esc_closes_the_player_first(page, year_site):  # noqa: F811
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<p>player</p>", content_type="text/html"))
    opened(page, year_site, "year.html?y=2025&show=1")
    assert page.evaluate("document.fullscreenElement") is None, "for a streaming program: no press, no full screen"
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    assert page.locator(".scene h2").inner_text() == "March" and page.locator(".scene .wall .pic").count() == 1
    assert page.locator(".scene .chosen li").all_inner_texts() == ["First wave\n4 Mar", "Last wave\n6 Mar"]
    assert not [u for u in page.log["requests"] if "youtube" in u], "nothing is asked of YouTube before the press"
    page.locator("#show").get_by_role("button", name="Play here: First wave").click()
    big = page.locator(".player.big")
    big.wait_for()
    assert "/embed/march000001?autoplay=1&start=99" in big.locator("iframe").get_attribute("src")
    box = big.bounding_box()
    at = page.evaluate("([x, y]) => document.elementFromPoint(x, y).closest('.player') !== null", [box["x"] + box["width"] / 2, box["y"] + 60])
    assert at, "the player lies over the show"
    page.keyboard.press("Escape")
    big.wait_for(state="detached")
    assert page.locator(".scene h2").inner_text() == "March"
    page.locator("#show").get_by_role("button", name="Play here: Last wave").click()
    big.wait_for()
    page.locator("#show").get_by_role("button", name="the next card").click()
    assert page.locator(".player").count() == 0 and page.locator(".scene h2").inner_text() == "May", "it does not play on behind the next card"
    page.keyboard.press("Escape")
    page.locator("#show").wait_for(state="detached")


@pytest.mark.parametrize("width, height", [(1920, 1080), (1280, 720), (390, 844), (844, 390)])
def test_a_month_of_many_moments_fits_its_card(page, year_site, width, height):  # noqa: F811
    """Eight moments with long names: six and "2 more", and nothing is cut off at the edge."""
    videos = json.loads((year_site["root"] / "site/data/videos.json").read_text())
    march = [int(v) for v, d in videos.items() if d["yt"].startswith("march")]
    many = [{"v": march[n % 3], "t": 60 * n, "title": f"{n} The ferry that did not come back for us and the long night at the pier"} for n in range(8)]
    page.route("**/data/moments.json", lambda r: r.fulfill(json=many))
    page.set_viewport_size({"width": width, "height": height})
    opened(page, year_site, "year.html?y=2025&show=1")
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    page.wait_for_function("document.querySelectorAll('.scene .chosen li').length === 6 && !document.querySelector('.scene').getAnimations().length")
    assert "and 2 more" in page.inner_text(".scene")
    out = page.evaluate("""() => {
      const card = document.getElementById('show-card').getBoundingClientRect();
      return [...document.querySelectorAll('.scene p, .scene h2, .scene li, .scene .pic')].filter((e) => {
        const b = e.getBoundingClientRect();
        return b.top < card.top || b.bottom > card.bottom + 1 || b.left < 0 || b.right > innerWidth; }).map((e) => e.className || e.textContent); }""")
    assert out == []


def test_the_mouse_and_the_bar_that_hides(page, year_site):  # noqa: F811
    opened(page, year_site, "year.html?y=2025&show=1")
    size = page.viewport_size
    page.mouse.click(size["width"] * .7, 300)
    page.mouse.click(size["width"] * .7, 300)
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '3 of 15'")
    day = page.locator("#show .day-grid [data-level]").first.bounding_box()
    page.mouse.click(day["x"] + 3, day["y"] + 3)                     # a square of the show opens nothing
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '2 of 15'")
    page.mouse.click(size["width"] * .1, 300)
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '1 of 15'")
    page.locator("#show.quiet").wait_for()                           # no hand on the mouse: only the card is left
    page.wait_for_function("getComputedStyle(document.getElementById('show-bar')).opacity === '0'")
    page.mouse.move(400, 400)
    page.locator("#show:not(.quiet)").wait_for()
    page.locator("#show").get_by_role("button", name="End the show").click()
    page.locator("#show").wait_for(state="detached")


def test_fingers_swipe_and_tap(browser, year_site):  # noqa: F811
    """Real touches: Chromium sends no click for a tap soon after a swipe, and must not count one twice."""
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    pg.set_default_timeout(5000)
    pg.goto(year_site["url"] + "/year.html?y=2025&show=1")
    pg.locator("#show").wait_for()
    cdp = ctx.new_cdp_session(pg)

    def finger(x0, x1):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x0, "y": 300}]})
        for i in range(1, 5):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x0 + (x1 - x0) * i / 4, "y": 300}]}) if x0 != x1 else None
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    def at(n):
        pg.wait_for_function("(n) => document.querySelector('#show-bar > span').textContent.startsWith(`${n} of`)", arg=n)
    finger(300, 100)
    at(2)
    finger(300, 300)                                                 # right after a swipe
    at(3)
    finger(300, 300)
    at(4)
    finger(100, 300)
    at(3)
    finger(40, 40)
    at(2)
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390
    ctx.close()


def test_the_first_page_offers_the_year(page, browser, year_site):  # noqa: F811
    """One press from the first page, whatever the filters say, with the number of the page itself."""
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    goto(page, year_site, "index.html")
    line = page.locator(".door", has_text="Show it")
    line.wait_for()
    told = lambda: line.inner_text().split("\n")  # noqa: E731
    assert told() == ["2025", "5 days live, 3 countries. Show it"]
    line.get_by_role("link", name="2025").click()
    page.wait_for_url("**/year.html?y=2025")
    page.locator("#show-it").wait_for()
    assert sums(page).startswith("5 days live")
    page.clock.set_fixed_time("2026-02-01T12:00:00Z")
    goto(page, year_site, "index.html")
    line.wait_for()
    assert told()[0] == "2025", "in January the year before"
    line.get_by_role("link", name="Show it").click()
    page.locator("#show").wait_for()
    assert_clean(page)
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page()
    pg.clock.set_fixed_time("2025-12-28T12:00:00Z")
    pg.goto(year_site["url"] + "/index.html")
    pg.locator("#videos > li").first.wait_for()
    ko = json.loads(Path("site/lang/ko.json").read_text())
    told = pg.locator(".door").first.inner_text()
    assert "2025" in told and ko["Show it"] in told
    box = pg.locator(".door").first.bounding_box()
    assert box["y"] + box["height"] < 844 and pg.evaluate("document.documentElement.scrollWidth") <= 390
    ctx.close()


def test_it_is_reached_from_the_first_page_and_from_stats(page, year_site):  # noqa: F811
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.locator("#to-year").is_hidden()
    choose(page, "Year", "2025")
    page.locator("#to-year", has_text="2025 on one page").click()
    page.wait_for_url("**/year.html?y=2025")
    assert page.locator("#nav-stats").is_hidden(), "the years have its numbers"
    goto(page, year_site, "stats.html")
    page.wait_for_url("**/year.html")
    page.locator(".year-card").first.wait_for()


def test_a_full_year_asks_for_at_most_sixty_pictures(page, tmp_path):  # noqa: F811
    """The server gives an address so many files at once and no more: a stream a day would be 365."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    first = datetime.date(2025, 1, 1)
    days = [first + datetime.timedelta(days=n) for n in range(365)]
    conn.executemany("INSERT INTO videos (youtube_id, title, duration, stream_date) VALUES (?,?,?,?)",
                     [(f"day{n:08d}", f"Day {n}", 3600 + 60 * n, d.isoformat()) for n, d in enumerate(days)])
    give_pictures(root, *(f"day{n:08d}" for n in range(365)))
    conn.commit()
    moments.add(conn, root, [("https://youtu.be/day00000078?t=60", "The bridge")])         # 20 March; the nine longest are later
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert len(json.loads((root / "site/data/videos.json").read_text())) == 368
    with _served(root, conn, cfg) as site:
        opened(page, site, "year.html?y=2025", today="2026-02-02")
        asked = lambda: {u for u in page.log["requests"] if "/pictures/" in u}  # noqa: E731
        for m in page.locator(".month").all():
            m.scroll_into_view_if_needed()
        page.wait_for_load_state("networkidle")
        assert page.locator("#year-page img").count() == 14 and 0 < len(asked()) <= 13, "twelve months, one moment, and that one small in the row of the years"
        page.log["requests"].clear()
        page.locator("#show-it").click()
        page.wait_for_load_state("networkidle")
        assert page.locator("#show .behind .pic").count() == 49 and len(asked()) <= 49
        while page.locator("#show h2").all_inner_texts() != ["March"]:
            page.keyboard.press("ArrowRight")
        seen = page.locator("#show .wall img").evaluate_all("(all) => all.map((i) => Number(i.src.match(/([0-9]+)[.]jpg/)[1]))")
        (bridge,) = conn.execute("SELECT id FROM videos WHERE youtube_id='day00000078'").fetchone()
        assert len(seen) == 9 and seen[0] == bridge and seen == sorted(seen), "nine pictures, the one of the moment among them, by day"


# --- the page as it was drawn (D-152) -----------------------------------------------------

def test_the_best_come_first_and_play(page, year_site):  # noqa: F811
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<p>player</p>", content_type="text/html"))
    ids = large(page, year_site)
    changed(page, year_site, "moments.json", lambda m: next(x for x in m if x["title"] == "First wave").update(start=1))
    opened(page, year_site, "year.html?y=2025")
    first = page.locator(".best-one").first
    assert first.inner_text().split("\n") == ["First wave", "4 Mar, Japan"], "for somebody new, before the newest"
    first.locator("img").evaluate("(i) => i.decode().catch(() => 0)")
    assert first.locator("img").evaluate("(i) => i.currentSrc").endswith(f"/data/pictures/large/{ids['march000001']}.jpg"), "drawn wider than 320 pixels"
    page.locator("#year-best").get_by_role("button", name="First wave 4 Mar, Japan").click()
    page.locator(".player iframe").wait_for()
    assert "/embed/march000001?autoplay=1&start=99" in page.locator(".player iframe").get_attribute("src")


HOLES = """() => { const box = (e) => e.getBoundingClientRect(), at = [...document.querySelectorAll('.best-one')].map(box), all = box(document.querySelector('.best'));
  const area = at.reduce((n, b) => n + b.width * b.height, 0), rows = new Set(at.map((b) => Math.round(b.top))).size;
  return [area / (all.width * all.height) > .93, Math.max(...at.map((b) => b.right)) <= all.right + 1, Math.max(...at.map((b) => b.bottom)) <= all.bottom + 1, rows]; }"""


@pytest.mark.parametrize("width, height", [(1920, 1080), (1280, 720), (900, 800), (390, 844)])
@pytest.mark.parametrize("number", [1, 2, 3, 4, 5, 9])
def test_no_number_of_moments_leaves_a_hole(page, year_site, width, height, number):  # noqa: F811
    def more(videos):                                # a stream a day in May, each with a picture
        for n in range(number):
            videos[str(900 + n)] = {"yt": f"more{n:07d}", "title": f"Day {n}", "date": f"2025-05-{n + 10}", "dur": 90000 + n, "pic": 1}
    changed(page, year_site, "videos.json", more)
    changed(page, year_site, "moments.json", lambda m: m.__setitem__(slice(None), [
        {"v": 900 + n, "t": 9, "title": "The ferry that did not come back for us and the long night at the pier" if n % 2 else "Fog"} for n in range(number)]
        + [{"v": 900, "t": 99, "title": "The same stream once more"}]))
    page.set_viewport_size({"width": width, "height": height})
    opened(page, year_site, "year.html?y=2025")
    tiles = page.locator(".best-one")
    assert tiles.count() == min(5, number)
    if number == 9:
        assert "18 May" in tiles.first.inner_text(), "the newest"
        top = page.locator(".best-one img").evaluate_all("(all) => all.map((i) => i.getAttribute('src'))")
        assert page.get_by_role("region", name="May", exact=True).locator("img").get_attribute("src") == "data/pictures/903.jpg" and "data/pictures/903.jpg" not in top, "the longest that is not at the top"
    full, right, low, _rows = page.evaluate(HOLES)
    assert full and right and low
    cut = page.evaluate("() => [...document.querySelectorAll('.best-one')].filter((e) => e.querySelector('.on-pic').getBoundingClientRect().top < e.getBoundingClientRect().top - 1).length")
    assert cut == 0 and page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width, language", [(1920, "en-US"), (1280, "ko-KR"), (900, "en-US"), (700, "ko-KR"), (390, "ko-KR")])
def test_every_month_is_as_tall_as_the_next(browser, year_site, width, language):  # noqa: F811
    """Months with no, one, two and seven moments, one country and nine: two lines each, and the days in one line."""
    ctx = browser.new_context(viewport={"width": width, "height": 900}, locale=language)
    pg = ctx.new_page()
    pg.clock.set_fixed_time("2025-12-28T12:00:00Z")

    def full(videos):
        for m in range(1, 13):
            for n in range(3):
                videos[str(900 + m * 10 + n)] = {"yt": f"m{m:02d}n{n:07d}", "title": f"The very long name of a stream on the road number {n}", "date": f"2025-{m:02d}-{20 + n}", "dur": 3600 + n, "pic": 1}
    changed(pg, year_site, "videos.json", full)
    changed(pg, year_site, "moments.json", lambda m: m.__setitem__(slice(None), [
        {"v": 920 + 10 * (k % 11), "t": 9 + n, "title": "The ferry that did not come back for us and the long night"} for k, many in enumerate((1, 2, 7)) for n in range(many)]))

    def year(y):
        y["2025"]["months"] = [[90, 9]] * 12
        y["2025"]["countries"] = [[f"X{n}", f"Large country number {n}", 1, "2025-03-04", [1, 5] if n else list(range(1, 13)), 900] for n in range(9)]
    changed(pg, year_site, "years.json", year)
    pg.goto(year_site["url"] + "/year.html?y=2025")
    pg.locator(".month").nth(11).wait_for()
    tall = pg.evaluate("[...document.querySelectorAll('.month')].map((e) => Math.round(e.getBoundingClientRect().height))")
    assert len(tall) == 12 and len(set(tall)) == 1, tall
    assert pg.evaluate("[...document.querySelectorAll('.month')].every((m) => m.querySelectorAll('li').length === 2)")
    assert pg.evaluate("Math.max(...[...document.querySelectorAll('.month li .at')].map((e) => e.getClientRects().length && e.getBoundingClientRect().height))") < 26
    land = pg.locator(".month-land").nth(4 if width > 640 else 7)     # May; the year runs, so a phone begins with December
    assert land.evaluate("(e) => [getComputedStyle(e).textOverflow, getComputedStyle(e).display, e.scrollWidth > e.clientWidth && e.title.split(', ').length === 9]") == ["ellipsis", "block", True]
    names = pg.locator(".month h3").all_inner_texts()
    assert (names[0] in ("January", "1\uc6d4")) == (width > 640)
    grown = pg.locator(".month").filter(has=pg.locator(".more button"))
    assert grown.count() == 1
    grown.locator(".more button").click()
    pg.wait_for_function("document.querySelector('.month.grown').querySelectorAll('li').length === 7")
    assert pg.evaluate("document.querySelector('.month.grown .chapter').scrollWidth <= document.querySelector('.month.grown .chapter').clientWidth"), "open, it shows everything"
    ctx.close()


def test_without_a_country_the_squares_stay_small(page, year_site):  # noqa: F811
    changed(page, year_site, "years.json", lambda y: y["2025"].update(countries=[]))
    page.set_viewport_size({"width": 1440, "height": 900})
    opened(page, year_site, "year.html?y=2025")
    assert page.locator(".day-grid i").first.bounding_box()["width"] < 24
    hours, days = page.locator(".year-hours").bounding_box(), page.locator(".day-grid").bounding_box()
    assert hours["x"] > days["x"] + days["width"] and hours["y"] < days["y"] + 10, "beside them"


# --- the show with large pictures (D-150, D-151) ----------------------------------------

CUT = """() => { const bar = document.getElementById('show-bar').getBoundingClientRect().top;
  return [...document.querySelectorAll('.scene p, .scene h2, .scene b, .scene li, .tile, .tile span, .sums div, .end-row button, .way-card text')].filter((e) => {
    const b = e.getBoundingClientRect();
    return b.top < -1 || b.bottom > bar + 1 || b.left < -1 || b.right > innerWidth + 1; }).map((e) => e.textContent); }"""
BROKEN = """() => [...document.querySelectorAll('.scene h2, .tile-name')].flatMap((e) => [...e.textContent.matchAll(/\\S+/g)].filter((m) => {
    const r = document.createRange();
    r.setStart(e.firstChild, m.index);
    r.setEnd(e.firstChild, m.index + m[0].length);
    return new Set([...r.getClientRects()].map((b) => Math.round(b.top))).size > 1; }).map((m) => m[0]))"""


def changed(page, site, name, change):  # noqa: F811
    """data/<name> with `change(data)` applied, as an export of another archive would write it."""
    data = json.loads((site["root"] / f"site/data/{name}").read_text(encoding="utf-8"))
    change(data)
    page.route(f"**/data/{name}", lambda r: r.fulfill(json=data))


def large(page, site, *yids):  # noqa: F811
    """The site has large pictures of these streams, or of each that has a small one. {youtube id: number}"""
    ids = {}

    def two(videos):
        for i, v in videos.items():
            ids[v["yt"]] = i
            if v.get("pic") and (not yids or v["yt"] in yids):
                v["pic"] = 2
    changed(page, site, "videos.json", two)
    page.route("**/pictures/large/*.jpg", lambda r: r.fulfill(body="<svg xmlns='http://www.w3.org/2000/svg' width='1280' height='720'><rect width='1280' height='720' fill='teal'/></svg>", content_type="image/svg+xml"))
    return ids


def to_card(page, heading):  # noqa: F811
    page.keyboard.press("Home")
    for _ in range(40):
        if heading in page.locator("#show h2").all_inner_texts():
            break
        page.keyboard.press("ArrowRight")
    assert heading in page.locator("#show h2").all_inner_texts()
    page.wait_for_function("[...document.querySelectorAll('.scene img')].every((i) => i.complete) && !document.querySelector('.scene').getAnimations().length")


@pytest.mark.parametrize("width, height", [(1920, 1080), (1280, 720), (390, 844), (844, 390)])
def test_a_month_is_one_picture_over_the_whole_screen(page, year_site, width, height):  # noqa: F811
    ids = large(page, year_site)

    def moved(m):                                    # the longest stream of March has a moment, and May has eight
        next(x for x in m if x["title"] == "Last wave")["v"] = int(ids["march000002"])
        m.extend({"v": int(ids["may00000002"]), "t": 60 * n, "title": f"{n} The ferry that did not come back for us and the long night at the pier"} for n in range(8))
    changed(page, year_site, "moments.json", moved)
    page.set_viewport_size({"width": width, "height": height})
    opened(page, year_site, "year.html?y=2025&show=1")
    to_card(page, "March")
    back = page.locator(".back").bounding_box()
    assert back["x"] == 0 and back["y"] == 0 and back["width"] == width and (back["height"] == height or height > width)
    img = page.locator(".back img")
    assert img.get_attribute("src") == f"data/pictures/large/{ids['march000003']}.jpg", "the longest of the month that is on none of its moments"
    assert img.evaluate("(i) => i.naturalWidth") == 1280
    few = page.locator(".chosen.few li")
    assert [t.split("\n") for t in few.all_inner_texts()] == [["First wave", "4 Mar"], ["Last wave", "5 Mar"]]
    assert few.locator(".pic img").count() == 2 and page.evaluate(CUT) == [] and page.evaluate(BROKEN) == []
    for b in few.get_by_role("button").all():
        box = b.bounding_box()
        assert box["width"] >= 44 and box["height"] >= 40, "a finger hits it"
    to_card(page, "May")                                             # too many for a picture each
    assert page.locator(".chosen.many li").count() == 6 and "and 2 more" in page.inner_text(".scene") and page.evaluate(CUT) == []
    to_card(page, "December")                                        # the stream has no picture at all
    assert page.locator(".back").count() == 0 and page.locator(".scene img").count() == 0
    assert_clean(page)


def test_the_large_picture_of_the_next_card_is_asked_for_in_advance_and_no_other(page, year_site):  # noqa: F811
    ids = large(page, year_site)
    changed(page, year_site, "moments.json", lambda m: m.clear())    # the page itself shows none large then
    asked = lambda: [u.rsplit("/", 1)[1] for u in page.log["requests"] if "/large/" in u]  # noqa: E731
    opened(page, year_site, "year.html?y=2025&show=1")
    page.wait_for_load_state("networkidle")
    page.log["requests"].clear()                                     # what the page behind it asked for
    for _ in range(2):
        page.keyboard.press("ArrowRight")
    page.wait_for_load_state("networkidle")
    assert asked() == [], "the next one is the map"
    with page.expect_request(f"**/large/{ids['march000001']}.jpg"), page.expect_request(f"**/large/{ids['march000003']}.jpg"):
        page.keyboard.press("ArrowRight")                            # the map: next are the new countries
    assert sorted(asked()) == sorted(f"{ids[y]}.jpg" for y in ("march000001", "march000003")), "one of each new country"
    with page.expect_request(f"**/large/{ids['march000002']}.jpg"):
        page.keyboard.press("ArrowRight")
    assert page.locator(".back").count() == 0, "March is not there yet"


def test_a_large_picture_that_does_not_come_leaves_the_small_one(page, year_site):  # noqa: F811
    ids = large(page, year_site)
    page.route("**/pictures/large/*.jpg", lambda r: r.fulfill(status=404))
    opened(page, year_site, "year.html?y=2025&show=1")
    to_card(page, "March")
    img = page.locator(".back img")
    page.wait_for_function("document.querySelector('.back img').getAttribute('src').startsWith('data/pictures/')")
    small = f"data/pictures/{ids['march000002']}.jpg"
    page.wait_for_function("(s) => document.querySelector('.back img').getAttribute('src') === s", arg=small)
    assert small in img.evaluate("(i) => getComputedStyle(i).backgroundImage")


@pytest.mark.parametrize("width, height", [(1280, 720), (390, 844)])
@pytest.mark.parametrize("number", [1, 2, 3, 5, 7, 14, 24, 30])
def test_the_new_countries_fill_their_card(page, year_site, width, height, number):  # noqa: F811
    names = ("Bosnia and Herzegovina,Turkmenistan,Central African Republic,Kyrgyzstan,Philippines,Uzbekistan,Kazakhstan,Montenegro,Albania,Kosovo,New Zealand,Poland,"
             "Slovakia,Hungary,Romania,Serbia,Maldives,United Kingdom,Mozambique,Trinidad and Tobago,Dominican Republic,Ethiopia,Liechtenstein,Vietnam,Peru,Chile,Mexico,Kenya,Malta,Oman").split(",")
    ids = large(page, year_site)
    changed(page, year_site, "years.json", lambda y: y["2025"].update(countries=[[f"X{n}", name, 1, "2025-03-04", [3], int(ids["march000001"])] for n, name in enumerate(names[:number])]))
    page.set_viewport_size({"width": width, "height": height})
    opened(page, year_site, "year.html?y=2025&show=1")
    to_card(page, "One country for the first time" if number == 1 else f"{number} countries for the first time")
    boxes = [t.bounding_box() for t in page.locator(".tile").all()]
    assert len(boxes) == min(24, number) and ("and 6 more" in page.inner_text(".scene")) == (number == 30)
    assert page.evaluate(CUT) == [] and page.evaluate(BROKEN) == []
    rows = {}
    for b in boxes:
        rows.setdefault(round(b["y"]), []).append(b)
    assert len({round(b["height"]) for b in boxes}) == 1 and boxes[0]["height"] > 60
    assert len({round(r[-1]["x"] + r[-1]["width"]) for r in rows.values()}) == 1, "the last row is as wide as the others"


@pytest.mark.parametrize("width, height", [(1600, 900), (1280, 720), (390, 844), (844, 390)])
def test_a_trip_with_a_route_is_its_map(page, year_site, width, height):  # noqa: F811
    ids = large(page, year_site)
    far = width in (1600, 390)                       # else the last five days are in one town
    line = {str(d): [[[10 + d / 2, 50 - d / 3, 0], [10.4 + d / 2, 49.8 - d / 3, 40]]] for d in (range(1, 9) if far else (1, 4, 7, 7.95, 7.96, 7.97, 7.98, 8))}
    line = {str(n): x for n, x in enumerate(line.values(), 1)}
    ring = [[0, 40], [30, 40], [30, 60], [0, 60], [0, 40]]
    changed(page, year_site, "collections.json", lambda c: next(iter(c.values())).update(bbox=[10.5, 47.1, 14.4, 49.7], title="Round the big island"))
    changed(page, year_site, "trips.json", lambda t: next(iter(t["trips"].values())).update(days=line, land=[ring], km=320, guess=[3], fan="Mossy"))
    page.set_viewport_size({"width": width, "height": height})
    opened(page, year_site, "year.html?y=2025&show=1")
    to_card(page, "Round the big island")
    assert "3 days, 3 videos, 320 km" in page.inner_text(".scene") and "Places marked by Mossy." in page.inner_text(".scene")
    assert page.locator(".way-card .shots li").all_inner_texts() == ["Day 1", "Day 2", "Day 3"]
    assert page.locator(".way-card .shots img").first.get_attribute("src") == f"data/pictures/large/{ids['march000001']}.jpg"
    named = page.locator(".way-card text").all_text_contents()
    assert named[0] == "Day 1" and (named[-1] == "Day 8") == far and 2 <= len(named) <= 5
    over = page.evaluate("""() => { const box = (e) => e.getBoundingClientRect(), hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      const names = [...document.querySelectorAll('.way-card text')].map(box), others = [...document.querySelectorAll('.way-card .words > *, .way-card .shots li')].map(box);
      const way = box(document.querySelector('.way-card .way'));
      return [names.some((a, i) => names.some((b, k) => k > i && hit(a, b))), names.some((a) => others.some((b) => hit(a, b))), others.some((b) => hit(way, b))]; }""")
    assert over == [False, False, False], "no name over a name, none over the words or pictures, and the route over neither"
    assert page.evaluate(CUT) == [] and page.evaluate(BROKEN) == []
    assert_clean(page)


def test_a_trip_without_a_route_and_the_end(page, year_site):  # noqa: F811
    ids = large(page, year_site, "march000001", "march000002")
    opened(page, year_site, "year.html?y=2025&show=1")
    to_card(page, "Island loop")
    assert page.locator(".back img").get_attribute("src") == f"data/pictures/large/{ids['march000001']}.jpg", "the other one is on the card of March"
    assert page.locator(".shots li").all_inner_texts() == ["Day 2", "Day 3"]
    page.keyboard.press("End")
    assert page.locator(".sums div").all_inner_texts() == ["55 h\nLive", "5\nDays live", "3\nCountries", "18\nWords said"] and page.evaluate(CUT) == []
    page.locator("#show").get_by_role("button", name="Again").click()
    assert card(page)[1].startswith("1 of ")
    assert_clean(page)

