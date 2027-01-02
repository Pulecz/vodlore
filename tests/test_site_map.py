"""The bottom of every page and the page "How this site works" (D-212, T-172): only what the archive has, and
every address there opens something."""

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.test_browser import altered, assert_clean, browser, goto, moment_site, page, trip_site  # noqa: F401  (fixtures)
from tests.test_every_page import bare_site, mute_site  # noqa: F401
from tests.test_year_page import year_site  # noqa: F401

pytestmark = pytest.mark.browser
NOTHING = ("No trips yet.", "No moments chosen yet.", "There is no game here", "No trip has a route yet.", "No stream here has a day yet.",
           "No country is noted", "No words yet", "0 times", "was not said", "No stream fits")


def addresses(page, where):  # noqa: F811
    return page.locator(where).evaluate_all("(all) => all.map((a) => a.getAttribute('href'))")


def opened(page, site):  # noqa: F811
    goto(page, site, "help.html")
    page.locator(".manual-part").last.wait_for()


@pytest.mark.parametrize("kind", ["year_site", "trip_site", "moment_site"])
def test_every_example_and_every_page_of_the_map_opens_something(page, request, kind):  # noqa: F811
    site = request.getfixturevalue(kind)
    opened(page, site)
    assert_clean(page)
    all_of = sorted({*addresses(page, ".to-press a"), *addresses(page, ".site-map a")})
    assert len(all_of) >= 8 and all(a.split("?")[0].split("#")[0].endswith(".html") or a == "feed.xml" for a in all_of), all_of
    for at in all_of:
        if at == "feed.xml":
            assert (site["root"] / "site/feed.xml").exists()
            continue
        page.goto("about:blank")
        goto(page, site, at)
        page.wait_for_function("() => document.documentElement.dataset.ready !== undefined")
        page.wait_for_load_state("networkidle")
        said = page.evaluate("document.body.innerText")
        assert not [x for x in NOTHING if x in said], (at, said[:400])
        if "#" in at and at != "index.html#home":
            page.wait_for_function("(id) => { const r = document.getElementById(id).getBoundingClientRect(); return r.height > 0 && r.top >= 0 && r.top < innerHeight; }", arg=at.split("#")[1])
        assert_clean(page)


def test_a_word_on_the_map_is_one_of_a_trip_with_a_route(page, trip_site):  # noqa: F811
    trips = json.loads((trip_site["root"] / "site/data/trips.json").read_text(encoding="utf-8"))["trips"]
    own = json.loads((trip_site["root"] / "site/data/collections.json").read_text(encoding="utf-8"))
    on, off = (next(c for c, t in trips.items() if ("days" in t) == way) for way in (True, False))
    altered(page, trip_site, "meta", lambda m: m | {"recap": 2})
    page.route("**/data/recap.json", lambda r: r.fulfill(json={on: {"said": [["rare", 2, 90.0], ["hello world", 7, 3.0]]}, off: {"said": [["louder", 99, 9.0]]}}))
    opened(page, trip_site)
    link = page.locator("#how-wordmap .to-press a")
    asked = parse_qs(urlsplit(link.get_attribute("href")).query)
    assert asked == {"c": [own[on]["slug"]], "q": ["hello world"]} and link.inner_text() == "hello world"


@pytest.mark.parametrize("kind", ["bare_site", "mute_site"])
def test_an_archive_with_little_promises_little(page, request, kind):  # noqa: F811
    opened(page, request.getfixturevalue(kind))
    links = {*addresses(page, "#help a"), *addresses(page, ".site-map a")}
    links = {x for x in links if not x.startswith("#")}                 # the contents of the page itself
    assert links == {"index.html", "words.html", "help.html", *(["year.html", "year.html#years-numbers"] if any("year" in x for x in links) else ["stats.html"])}
    titles = page.locator(".manual-part h4").all_inner_texts()
    assert titles[0] == "Find a stream" and titles[-1] == "Language and light"
    assert not {"The map of the countries", "Trips, day by day", "Chosen moments", "Which country is this?", "Find what was said", "Who else is in a stream", "Feedback"} & set(titles)
    assert page.locator("#readers button").all_inner_texts() == ["For viewers", "For the streamer", "For whoever cuts videos", "For whoever runs the site"], "nobody sends anything here"
    assert_clean(page)


def test_the_groups_of_the_site_map(page, year_site):  # noqa: F811
    door = {"title": "Shop", "href": "https://shop.example/", "picture": "globe.jpg", "text": "far away"}
    altered(page, year_site, "meta", lambda m: m | {"guess": 10, "doors": [door], "feed": "feed.xml"})
    goto(page, year_site, "words.html")
    nav = page.get_by_role("navigation", name="all pages")
    nav.wait_for()
    groups = {g.locator("b").inner_text(): g.locator("a").all_inner_texts() for g in nav.locator("> div").all()}
    assert groups["Find"][:2] == ["Streams", "Words"] and groups["Numbers"] == ["Years", "Numbers of all years"]
    assert groups["To play"] == ["Which country is this?", "Shop"] and groups["This site"] == ["How this site works", "New streams as a feed"]
    shop = nav.get_by_role("link", name="Shop")
    assert (shop.get_attribute("target"), shop.get_attribute("rel")) == ("_blank", "noopener noreferrer")
    altered(page, year_site, "meta", lambda m: m | {"guess": 10, "features": m["features"] | {"guess": False}})
    goto(page, year_site, "words.html")
    nav.wait_for()
    assert "Which country is this?" not in nav.inner_text()
    goto(page, year_site, "map.html")
    page.locator("#days .land-head").wait_for()
    assert page.locator("footer").count() == 0 and nav.count() == 0, "the map fills its window (D-247)"
    assert_clean(page)


def test_the_streams_have_the_address_of_their_tab(page, year_site):  # noqa: F811
    """Where the globe opens first, index.html alone leads to it."""
    page.route("**/words.html", lambda r: r.fulfill(body=(year_site["root"] / "site/words.html").read_text(encoding="utf-8").replace('<a href="index.html"', '<a href="index.html#home"'), content_type="text/html"))
    goto(page, year_site, "words.html")
    page.locator(".site-map").wait_for()
    assert page.locator(".site-map").get_by_role("link", name="Streams").get_attribute("href") == "index.html#home"


def test_the_own_list_is_offered_when_there_is_one(page, moment_site):  # noqa: F811
    opened(page, moment_site)
    part = page.locator("#how-list")
    assert part.locator(".to-press a").all_inner_texts() == ["Open Moments"]
    goto(page, moment_site, "moments.html")
    page.get_by_role("button", name="Keep").first.click()
    opened(page, moment_site)
    assert part.locator(".to-press a").inner_text() == "My list"
    part.locator(".to-press a").click()
    page.locator("#my-list li").first.wait_for()
    altered(page, moment_site, "meta", lambda m: m | {"features": m["features"] | {"my_list": False}})
    opened(page, moment_site)
    assert part.count() == 0


@pytest.mark.parametrize("width, least", [(1600, 3), (1366, 2), (820, 1), (390, 1)])
def test_the_manual_has_no_hole(page, year_site, width, least):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    opened(page, year_site)
    lines = page.evaluate("""() => { const by = {}; for (const p of document.querySelectorAll('.manual-part')) { const r = p.getBoundingClientRect(); (by[Math.round(r.top + scrollY)] ??= []).push(r); }
      const whole = document.querySelector('.manual-parts').getBoundingClientRect();
      return Object.values(by).map((l) => [l.length, Math.round(l[0].left - whole.left), Math.round(whole.right - l.at(-1).right)]); }""")
    assert max(n for n, _, _ in lines) >= least and all(left == right == 0 for _, left, right in lines), lines
    assert page.evaluate("document.documentElement.scrollWidth") <= width
