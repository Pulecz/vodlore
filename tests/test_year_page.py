"""The page of a year and its show in a browser (T-094, D-144). The numbers are test_year.py's."""

import datetime
import json
from pathlib import Path

import pytest

from tests.helpers import give_pictures, seed_archive, write_srt
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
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


def tiles(page):  # noqa: F811
    return {t.split("\n")[0]: t.split("\n")[1:] for t in page.locator(".stat-tile").all_inner_texts()}


LIT = "() => [...document.querySelectorAll('.world path')].filter((p) => p.firstChild && p.getAttribute('class') !== 'dim').map((p) => `${p.textContent} ${p.getAttribute('class')}`).sort()"


def test_the_page_tells_the_year(page, year_site):  # noqa: F811
    opened(page, year_site, "year.html?y=2025")
    assert page.inner_text("#year-title") == "2025" and page.inner_text("#year-when") == "so far, until 24 December"
    assert page.title() == "2025 \u2014 The Slow Road"
    assert tiles(page) == {
        "Days live": ["5", "3 of them in a row, 4-6 Mar"], "Live": ["55 h", "2 days without a pause"],
        "Countries": ["3", "2 of them for the first time"], "Streams": ["5", "in 6 videos"], "Words said": ["18", "3 different ones"]}
    days = page.locator(".day-grid")
    assert days.locator("div").count() == 12 and days.locator("[data-level]").count() == 5
    assert days.locator("i").count() == 365 - 5 - 7, "days off are pale; the last week of December has not come"
    assert days.get_by_label("4 March: 5.0 h live").get_attribute("href") == "index.html?y=2025-03-04"
    assert days.get_by_role("link", name="Mar", exact=True).get_attribute("href") == "index.html?y=2025-03"
    months = page.locator(".month")
    assert [m.split("\n")[0] for m in months.all_inner_texts()] == ["March", "May", "December"]
    march = months.first.inner_text().split("\n")
    assert march[1:4] == ["31 h on 3 days", "Its streams", "Japan, Germany"], march
    assert months.first.locator(".chapter").all_inner_texts() == ["First wave", "Last wave"], "as they happened"
    assert months.first.locator(".pic").count() == 2, "one picture for each week, of its longest stream: a week ends on 4 March"
    where = page.get_by_role("region", name="Where it went")
    assert where.locator(".pill").all_inner_texts() == ["Japan", "Germany", "South Korea"], "in the order of the visits"
    assert where.locator(".pill:has(.key-new)").all_inner_texts() == ["Japan", "Germany"], "South Korea was seen in 2023"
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
    page.locator("#f-year").select_option("2023")
    page.wait_for_function("document.getElementById('year-title').textContent === '2023'")
    assert "y=2023" in page.url and page.locator(".month").count() == 1
    assert "Live" in tiles(page) and page.get_by_role("region", name="Trips").count() == 0 and page.get_by_role("region", name="Challenges").count() == 0
    page.locator("#f-year").select_option("2024")                    # nobody knows a country, nothing was chosen
    assert page.locator(".world-box").count() == 0 and page.locator(".month").count() == 1
    page.locator("#show-it").click()
    page.keyboard.press("End")
    page.get_by_text("That was 2024.", exact=True).wait_for()
    page.keyboard.press("Escape")
    goto(page, year_site, "year.html?y=1999")
    page.locator("#show-it").wait_for()
    assert page.inner_text("#year-title") == "2025", "the newest, for a year that is not there"
    assert_clean(page)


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
    size = "() => { const b = [...document.querySelectorAll(\".world path\")].find((p) => p.textContent === \"Germany\").getBBox(); return [b.width, b.height]; }"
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
    assert seen == ["The Slow Road", "Live for", "5 days live", "3 countries, 2 for the first time", "2025", "2025", "2025",
                    "The longest stream", "Words said", "The words of this year", "Trips", "Challenges", "Cats petted", "The Slow Road"]
    assert "That was 2025 so far." in page.inner_text(".scene") and card(page)[1] == "14 of 14"
    page.keyboard.press("ArrowRight")
    assert card(page)[1] == "14 of 14", "the last card stays"
    page.keyboard.press("Home")
    assert card(page)[1] == "1 of 14"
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
    for _ in range(4):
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
    for _ in range(4):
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
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '3 of 14'")
    day = page.locator("#show .day-grid [data-level]").first.bounding_box()
    page.mouse.click(day["x"] + 3, day["y"] + 3)                     # a square of the show opens nothing
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '2 of 14'")
    page.mouse.click(size["width"] * .1, 300)
    page.wait_for_function("document.querySelector('#show-bar > span').textContent === '1 of 14'")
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
    line = page.locator("#this-year")
    line.wait_for()
    assert line.inner_text() == "2025 on one page 5 days live so far"
    line.get_by_role("link").click()
    page.wait_for_url("**/year.html?y=2025")
    page.locator("#show-it").wait_for()
    assert tiles(page)["Days live"][0] == "5"
    page.clock.set_fixed_time("2026-02-01T12:00:00Z")
    goto(page, year_site, "index.html")
    line.wait_for()
    assert line.inner_text() == "2025 on one page 5 days live"
    assert_clean(page)
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR")
    pg = ctx.new_page()
    pg.clock.set_fixed_time("2025-12-28T12:00:00Z")
    pg.goto(year_site["url"] + "/index.html")
    pg.locator("#videos > li").first.wait_for()
    ko = json.loads(Path("site/lang/ko.json").read_text())
    told = pg.inner_text("#this-year")
    assert "2025" in told and ko["{n} days live so far"].replace("{n}", "5") in told
    box = pg.locator("#videos > li").first.bounding_box()
    assert box["y"] + box["height"] < 844 and pg.evaluate("document.documentElement.scrollWidth") <= 390
    ctx.close()


def test_it_is_reached_from_the_first_page_and_from_stats(page, year_site):  # noqa: F811
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.locator("#to-year").is_hidden()
    page.locator("#f-year").select_option("2025")
    page.locator("#to-year", has_text="2025 on one page").click()
    page.wait_for_url("**/year.html?y=2025")
    page.get_by_role("link", name="Stats").click()
    page.get_by_role("link", name="2025 on one page").wait_for()
    page.locator("#month-year").select_option("2023")
    assert page.get_by_role("link", name="2023 on one page").get_attribute("href") == "year.html?y=2023"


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
        assert page.locator(".month-pics .pic").count() == 60 and 0 < len(asked()) <= 60
        page.log["requests"].clear()
        page.locator("#show-it").click()
        page.wait_for_load_state("networkidle")
        assert page.locator("#show .behind .pic").count() == 49 and len(asked()) <= 49
        while page.locator("#show h2").all_inner_texts() != ["March"]:
            page.keyboard.press("ArrowRight")
        seen = page.locator("#show .wall img").evaluate_all("(all) => all.map((i) => Number(i.src.match(/([0-9]+)[.]jpg/)[1]))")
        (bridge,) = conn.execute("SELECT id FROM videos WHERE youtube_id='day00000078'").fetchone()
        assert len(seen) == 9 and seen[0] == bridge and seen == sorted(seen), "nine pictures, the one of the moment among them, by day"
