"""The first page for somebody who has never seen the site (T-106, D-153): what it is, one field for
titles and for what was said, the newest stream, four doors, three moments (D-206). The list below it is
test_browser.py's."""

import json
import re

import pytest

from tests.test_browser import choose, chosen, altered, assert_clean, browser, goto, moment_site, page, searched, talk_site, trip_site  # noqa: F401  (fixtures)
from tests.test_every_page import bare_site, mute_site  # noqa: F401
from tests.test_year_page import year_site  # noqa: F401

pytestmark = pytest.mark.browser


def typed(page, text):  # noqa: F811
    """What stands above the list once the index has answered."""
    page.fill("#f-title", text)
    page.wait_for_function("(t) => document.getElementById('how-often').hidden || !document.getElementById('how-often').textContent.includes(t)", arg=f"Look for {text} ")
    return page.locator("#how-often").inner_text().split("\n")


def test_streams_and_parts_are_two_numbers(page, year_site):  # noqa: F811
    """D-276: a stream in two parts stands twice in the list, and one without a video is no video."""
    def lost(videos):
        next(iter(videos.values())).pop("yt")
        return videos
    altered(page, year_site, "videos", lost)
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.inner_text("#how-much").startswith("8 streams since 2023, in 9 parts. ") and page.inner_text("#f-count") == "9 parts, 1 of them without a video"
    goto(page, year_site, "index.html?y=2025")
    assert page.inner_text("#f-count") == "6 of 9 parts"
    assert_clean(page)


@pytest.mark.parametrize("width", [1366, 390])
def test_the_name_is_the_largest_line_and_says_where_it_is(page, year_site, width):  # noqa: F811
    """D-277: who reads the page aloud says the name; without one the sentence is the largest."""
    size = "(s) => parseFloat(getComputedStyle(document.querySelector(s)).fontSize)"
    page.set_viewport_size({"width": width, "height": 800})
    page.unroute_all()
    altered(page, year_site, "meta", lambda m: m | {"site": m["site"] | {"title": "Mara <b>"}})
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.inner_text("#called").split("\n")[:1] == ["Mara <b>"] and page.inner_text("#called span") == year_site["url"].removeprefix("http://")
    assert page.evaluate(size, "#called strong") > 1.4 * page.evaluate(size, "#what") and page.locator("#what").is_visible()
    box = page.locator("#f-title").bounding_box()
    assert box["y"] + box["height"] < 420 and page.evaluate("document.documentElement.scrollWidth") == width
    page.fill("#f-title", "cake")
    page.wait_for_function("document.querySelector('#called').getClientRects().length === 0")
    page.unroute_all()
    altered(page, year_site, "meta", lambda m: m | {"site": {k: v for k, v in m["site"].items() if k != "title"}})
    goto(page, year_site, "index.html")
    page.locator("#what").wait_for()
    assert page.locator("#called").is_hidden() and page.evaluate(size, "#what") > 20
    assert_clean(page)


def test_it_says_what_it_is(page, year_site):  # noqa: F811
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    goto(page, year_site, "index.html")
    assert page.inner_text("#what") == "Every stream, and what was said in them", "the name of the page is not the streamer's"
    assert page.inner_text("#how-much") == "8 streams since 2023, in 9 videos. Type a word and see every place where it was said."
    tries = page.locator("#try a")
    assert tries.count() >= 2 and page.locator("#how-often").is_hidden()
    word = tries.first.inner_text()
    tries.first.click()
    page.wait_for_url(f"**/words.html?q={word}")
    searched(page)
    assert page.locator("#results > li").count() > 0, "what the page offers is found"
    assert_clean(page)


@pytest.mark.parametrize("lang, says", [("en", "Every stream of Mara <b>, and what was said in them"), ("ko", "Mara <b>\uc758 \ubaa8\ub4e0 \ubc29\uc1a1, \uadf8\ub9ac\uace0 \uadf8 \uc548\uc5d0\uc11c \ub098\uc628 \ub9d0")])
def test_the_first_sentence_names_the_streamer(page, year_site, lang, says):  # noqa: F811
    """A title is the name of the page (D-202)."""
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    for more, links in (({}, 0), ({"streamer_page": "https://example.org/mara"}, 1)):
        page.unroute_all()
        altered(page, year_site, "meta", lambda m, more=more: m | {"site": m["site"] | {"streamer": "Mara <b>"} | more})
        goto(page, year_site, "index.html")
        assert page.inner_text("#what") == says and page.locator("#what a").count() == links
    a = page.locator("#what a")
    assert (a.inner_text(), a.get_attribute("href"), a.get_attribute("target"), a.get_attribute("rel")) == ("Mara <b>", "https://example.org/mara", "_blank", "noopener noreferrer")


def test_the_number_is_the_one_of_the_words_page(page, talk_site):  # noqa: F811
    """How often and in how many streams; Enter opens the places, with the filters that are on."""
    goto(page, talk_site, "index.html")
    line = typed(page, "Road")
    assert line[1:] == ["Show every place", "or press Enter"]
    page.keyboard.press("Enter")
    page.wait_for_url("**/words.html?q=Road")
    searched(page)
    n, videos = (int(x.replace(",", "")) for x in page.evaluate("document.getElementById('summary').textContent.match(/[\\d,]+/g)")[:2])
    assert line[0] == f"road was said {n} times in {videos} videos" and n > videos > 40
    page.clock.install()
    goto(page, talk_site, "index.html?y=2023")
    page.fill("#f-title", "end of the road")
    before = len(page.log["requests"])
    page.clock.run_for(2000)                              # longer than any pause in typing
    assert [u for u in page.log["requests"][before:] if not u.endswith("/icon.svg")] == [], "the text stands in the address, and for a new address the browser asks for its icon again"
    assert page.locator("#how-often").inner_text().split("\n")[0] == "Look for end of the road in everything that was said", "a sentence has no number here"
    page.get_by_role("link", name="Show every place").click()
    page.wait_for_url("**/words.html?q=end+of+the+road&y=2023")
    searched(page)
    assert page.locator("#results > li").count() > 0
    assert_clean(page)


def test_what_has_no_number(page, talk_site):  # noqa: F811
    goto(page, talk_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert typed(page, "zebra") == ["zebra was not said"]
    assert page.inner_text("#f-count") == "No title and no chapter has it." and page.locator("#none").is_hidden(), "said once"
    assert typed(page, "the") == ["that word is too common for the index"]
    page.fill("#f-title", "road|hell")
    assert "Look for road|hell in" in page.inner_text("#how-often")
    page.fill("#f-title", "!!")
    assert page.locator("#how-often").is_hidden(), "no word in it"
    page.fill("#f-title", "")
    assert page.locator("#how-often").is_hidden() and page.locator("#what").is_visible()
    assert_clean(page)


def test_a_name_that_every_object_of_the_browser_has(page, year_site):  # noqa: F811
    goto(page, year_site, "index.html")
    assert typed(page, "candle")[0].startswith("candle was said"), "its file is there"
    assert typed(page, "constructor") == ["constructor was not said"]


def test_a_slow_index_never_answers_for_the_word_before(page, talk_site):  # noqa: F811
    """The file of "road" comes after the one of "hell"; and one that does not come at all leaves the way to the Words page."""
    held, late = [], True
    page.route("**/data/words/index-r*.json", lambda route: held.append(route) if late else route.continue_())
    goto(page, talk_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    with page.expect_request("**/data/words/index-r*.json"):
        page.fill("#f-title", "road")
    assert typed(page, "hell")[0].startswith("hell was said")
    late = False
    with page.expect_response("**/data/words/index-r.json"):
        held.pop(0).continue_()
    page.wait_for_load_state("networkidle")
    assert page.inner_text("#how-often").startswith("hell was said")
    page.unroute("**/data/words/index-r*.json")
    there = json.loads((talk_site["root"] / "site/data/meta.json").read_text())["index"]["words/"]
    other = next(c for c in there if c not in "rh")                  # a letter that nobody asked for yet
    page.route(f"**/data/words/index-{other}*.json", lambda route: route.abort())
    with page.expect_event("requestfailed"):
        page.fill("#f-title", f"{other}qq")
    page.wait_for_load_state("networkidle")
    assert page.inner_text("#how-often").startswith(f"Look for {other}qq in") and page.get_by_role("link", name="Show every place").is_visible()
    assert not [e for e in page.log["errors"] if "no connection" in e], "it is dealt with"


def test_while_somebody_types_only_the_answer_stands_there(page, year_site):  # noqa: F811
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    greeting = ["#what", "#how-much", "#try", "#doors", "#newcomer"]
    assert all(page.locator(x).is_visible() for x in greeting)
    page.evaluate("scrollTo(0, 300)")
    page.fill("#f-title", "cake")
    assert not any(page.locator(x).is_visible() for x in [*greeting, "#heatmap", "#trips"])
    assert page.inner_text("#f-count") == "2 videos have it in the title or a chapter"
    assert page.evaluate("scrollY") == 0 and page.evaluate("document.activeElement.id") == "f-title"
    page.fill("#f-title", "")
    greeting.remove("#try")                                # it gives way to the kinds of names, so that nothing jumps
    assert all(page.locator(x).is_visible() for x in [*greeting, "#fits", "#heatmap", "#trips"]) and page.locator("#try").is_hidden()
    page.locator("#trips .trip").first.click()
    assert not any(page.locator(x).is_visible() for x in greeting) and page.locator("#heatmap").is_visible()
    assert page.inner_text("#f-count") == "3 of 9 videos"
    goto(page, year_site, "index.html?y=2025")
    page.locator("#videos > li").first.wait_for()
    assert not page.locator("#what").is_visible() and page.locator("#f-title").is_visible(), "a link to a year shows the year"
    assert_clean(page)


def test_a_filter_brings_the_list_up(page, talk_site):  # noqa: F811
    goto(page, talk_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    page.evaluate("scrollTo(0, 250)")
    choose(page, "Year", "2023")
    assert page.locator("#videos > li").count() == 15 and page.evaluate("document.body.scrollHeight > innerHeight + 400")
    assert page.evaluate("scrollY") == 0
    page.evaluate("scrollTo(0, 250)")
    page.locator(".hm-year").last.evaluate("(b) => b.click()")
    assert chosen(page) != ["2023"] and page.evaluate("scrollY") > 0, "once, and not for each filter"


def test_three_moments_for_somebody_new(page, moment_site, year_site):  # noqa: F811
    """The chosen ones first, then others by chance (D-238); a stream only once; never one that has gone from YouTube."""
    goto(page, moment_site, "index.html")
    box = page.locator("#newcomer")
    box.wait_for()
    assert box.locator("h2").inner_text() == "New here? Start with one of these"
    assert box.locator(".best-one strong").first.inner_text() == "Fish market"
    box.locator(".best-one").first.click()
    page.locator(".player").wait_for()
    page.keyboard.press("Escape")
    goto(page, year_site, "index.html")
    box.wait_for()
    assert box.locator("h2").inner_text() == "Moments worth a look"
    assert sorted(box.locator(".best-one strong").all_inner_texts()) == ["First wave", "Last wave", "The tree falls"]
    gone = page.evaluate("fetch('data/moments.json').then((r) => r.json()).then((l) => l.find((m) => m.title === 'Last wave').v)")
    altered(page, year_site, "videos", lambda v: v | {str(gone): v[str(gone)] | {"rm": 1}})
    goto(page, year_site, "index.html")
    box.wait_for()
    assert sorted(box.locator(".best-one strong").all_inner_texts()) == ["First wave", "The tree falls"]
    page.locator("#videos > li").first.wait_for()


def test_every_line_plays_and_the_newest_stream_is_the_first(page, year_site):  # noqa: F811
    """D-211, D-263: the list has every stream, each with the same sign on its picture. One that has gone from YouTube has none."""
    goto(page, year_site, "index.html")
    rows = page.locator("#videos > li")
    rows.first.wait_for()
    all_of = page.evaluate("fetch('data/videos.json').then((r) => r.json())")
    ids = sorted((i for i, v in all_of.items() if v.get("date")), key=lambda i: (all_of[i]["date"], -int(i)), reverse=True)
    assert page.inner_text("#f-count") == f"{len(all_of)} videos" and rows.count() == len(all_of)
    play = page.locator("#videos").get_by_role("button", name="Play here")
    gone = sum(1 for v in all_of.values() if v.get("rm") or not v.get("yt"))
    assert play.count() == len(all_of) - gone > 1 and rows.first.get_by_role("button", name="Play here").count() == 1
    sign, pic = play.first.bounding_box(), rows.first.locator(".pic").bounding_box()
    assert pic["x"] < sign["x"] and sign["x"] + sign["width"] < pic["x"] + pic["width"] and sign["y"] + sign["height"] < pic["y"] + pic["height"], "on the picture"
    page.route("**://*.youtube-nocookie.com/**", lambda r: r.fulfill(body="<p>player</p>", content_type="text/html"))
    assert_clean(page)
    play.nth(1).click()
    page.locator(".player iframe").wait_for()
    assert "index.html" in page.url or page.url.endswith("/"), "the sign plays here, the picture around it leads to the stream"
    page.keyboard.press("Escape")
    play.first.click()
    page.locator(".player iframe").wait_for()
    assert all_of[ids[0]]["yt"] in page.locator(".player iframe").get_attribute("src")
    page.keyboard.press("Escape")
    choose(page, "Year", all_of[ids[0]]["date"][:4])
    assert rows.count() < len(all_of) and play.count() >= rows.count() - gone, "also in what somebody asked for"
    altered(page, year_site, "videos", lambda v: v | {ids[0]: v[ids[0]] | {"rm": 1}})
    goto(page, year_site, "index.html")
    rows.first.wait_for()
    assert play.count() == len(all_of) - gone - 1 and rows.first.get_by_role("button", name="Play here").count() == 0
    altered(page, year_site, "meta", lambda m: m | {"features": m["features"] | {"play_here": False}})
    goto(page, year_site, "index.html")
    rows.first.wait_for()
    assert play.count() == 0


def test_the_list_begins_beside_the_doors_under_the_search(page, year_site):  # noqa: F811
    page.set_viewport_size({"width": 1366, "height": 768})
    goto(page, year_site, "index.html")
    page.locator(".door").first.wait_for()
    doors, facets, first = (page.locator(x).first.bounding_box() for x in ("#doors", "#facets", "#videos > li"))
    assert abs(doors["y"] - facets["y"]) < 2 and doors["x"] > first["x"] + first["width"] and first["y"] + first["height"] < 600
    two = [d.bounding_box() for d in page.locator(".door").all()][:2]
    assert two[0]["y"] == two[1]["y"] and two[0]["width"] == two[1]["width"]


def test_the_doors(page, year_site, trip_site):  # noqa: F811
    """The year, the newest trip and the game, each with a picture of its own; the year's show is a press away."""
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    altered(page, year_site, "meta", lambda m: m | {"guess": 10, "satellite_tiles": "satellite.pmtiles", "doors": [{"title": "Shop <b>", "href": "https://shop.example/", "picture": "globe.jpg", "text": "far away"}]})
    goto(page, year_site, "index.html")
    doors = page.locator(".door")
    doors.first.wait_for()
    trips = page.evaluate("fetch('data/trips.json').then((r) => r.ok ? r.json() : null)")
    names = [d.locator("> a").inner_text() for d in doors.all()]
    assert names[0] == "2025" and names[-2:] == ["Which country is this?", "Shop <b>"] and len(names) == (4 if trips and trips["trips"] else 3)
    assert [doors.first.locator("a").nth(n).get_attribute("href") for n in (0, 1)] == ["year.html?y=2025", "year.html?y=2025&show=1"]
    assert re.fullmatch(r"\d+ days live, \d+ countr(y|ies)\. Show it", doors.first.locator(".side-meta").inner_text())
    assert doors.nth(len(names) - 2).locator(".side-meta").inner_text().split("\n") == ["ten pictures a day, tap the globe", "New ones in 12:00:00"]
    away = doors.last.locator("a")
    assert (away.get_attribute("target"), away.get_attribute("rel")) == ("_blank", "noopener noreferrer")
    shots = [x.get_attribute("src") for x in page.locator("#videos > li:first-child .pic img, .door:not(:last-child) img").all()]
    assert len(set(shots)) == len(shots) >= 2, "no picture twice"
    doors.first.click(position={"x": 100, "y": 60})
    page.wait_for_url("**/year.html?y=2025")                 # the picture itself leads there
    page.unroute_all()
    goto(page, trip_site, "index.html")
    trip = page.locator(".door", has_text="the newest trip")
    trip.wait_for()
    assert trip.locator("> a").inner_text() == "Trip Two" and trip.locator("svg").count() == 0
    altered(page, trip_site, "trips", lambda t: t | {"trips": {k: v for k, v in t["trips"].items() if "days" in v}})
    goto(page, trip_site, "index.html")
    trip.wait_for()
    assert trip.locator("> a").inner_text() == "Trip One" and trip.locator("> a").get_attribute("href").endswith("?c=trip1")
    assert trip.locator("svg .way path").count(), "no picture yet: its way"
    assert_clean(page)


def test_the_year_shows_its_best_moment(page, year_site):  # noqa: F811
    page.clock.set_fixed_time("2025-12-28T12:00:00Z")
    goto(page, year_site, "index.html")
    shot = page.locator(".door", has_text="Show it").locator("img")
    shot.wait_for()
    moments = page.evaluate("fetch('data/moments.json').then((r) => r.json())")
    videos = page.evaluate("fetch('data/videos.json').then((r) => r.json())")
    top = "the newest has none"
    best = [m for m in sorted(moments, key=lambda m: videos[str(m["v"])]["date"], reverse=True) if videos[str(m["v"])].get("pic") and videos[str(m["v"])]["date"].startswith("2025")]
    assert shot.get_attribute("src") == next(src for m in best if (src := f"data/pictures/{m['v']}.jpg") != top), "the newest moment that is not on top already"
    altered(page, year_site, "meta", lambda m: {k: v for k, v in m.items() if k != "moments"})
    goto(page, year_site, "index.html")
    shot.wait_for()
    longest = sorted((i for i, v in videos.items() if v.get("pic") and (v.get("date") or "").startswith("2025")), key=lambda i: (videos[i]["pic"], videos[i]["dur"]), reverse=True)
    assert shot.get_attribute("src") == next(src for i in longest if (src := f"data/pictures/{i}.jpg") != top), "no moment: the longest stream that has one"


@pytest.mark.parametrize("kind", ["bare_site", "mute_site"])
def test_an_archive_without_words_promises_none(page, request, kind):  # noqa: F811
    goto(page, request.getfixturevalue(kind), "index.html")
    page.locator("#what").wait_for()
    assert "said" not in page.inner_text("#hello") and page.locator("#look").is_hidden()
    assert page.locator("#try").is_hidden() and page.locator("#newcomer").is_hidden() and page.locator("#the-way").is_hidden() and page.locator("#doors").is_hidden()
    assert page.get_attribute("#f-title", "placeholder") == "a title or a chapter"
    page.fill("#f-title", "bear")
    assert page.locator("#how-often").is_hidden()
    page.evaluate("navigation.addEventListener('navigate', (e) => { window.went = e.destination.url; })")
    page.keyboard.press("Enter")
    assert page.evaluate("window.went") is None
    assert_clean(page)


def test_on_a_phone(browser, year_site):  # noqa: F811
    """The newest stream is on the first screen, the moments stand below the list, and what is
    found stands right under the field, however little it is."""
    ctx = browser.new_context(viewport={"width": 390, "height": 664}, has_touch=True)       # a phone with the bars of its browser
    pg = ctx.new_page()
    pg.goto(year_site["url"] + "/index.html")
    rows = pg.locator("#videos > li")
    rows.first.wait_for()

    def at(where):
        return pg.locator(where).first.bounding_box()
    first = at("#videos > li")
    assert at("#doors")["y"] < 300 and at("#doors")["y"] + at("#doors")["height"] < first["y"] and first["y"] + first["height"] < 664, "the newest stream on the first screen"
    doors = [d.bounding_box() for d in pg.locator(".door").all()]
    assert len(doors) >= 2 and doors[0]["y"] == doors[1]["y"] and doors[0]["width"] == doors[1]["width"], "two in a line"
    assert at("#newcomer")["y"] > at("#videos")["y"] and pg.locator("#try").is_hidden() and pg.locator("#how-much").is_hidden()
    pg.get_by_role("link", name="Start here").click()
    pg.wait_for_function("document.getElementById('newcomer').getBoundingClientRect().top < 300")
    pg.evaluate("scrollTo(0, 0)")
    pg.fill("#f-title", "zebra")
    pg.get_by_text("was not said").wait_for()
    assert at("#find")["y"] < 110 and at("#f-count")["y"] < at("#how-often")["y"] + 150
    assert pg.get_by_role("link", name="Start here").is_hidden()
    assert pg.evaluate("document.documentElement.scrollWidth") == 390
    ctx.close()
