"""The one box for everything (D-272): names of every kind, what is picked, the address, the keys, a finger, and the way to Words."""

import pytest

from tests.test_browser import altered, assert_clean, browser, choose, chosen, goto, page, searched  # noqa: F401  (fixtures)
from tests.test_year_page import year_site  # noqa: F401  (fixture)

pytestmark = pytest.mark.browser
NAMES = "#fits .pills:not(.kinds) button"
MARCH, CAKE, HOME, TREE = "march000001", "may00000002", "march000003", "december001"      # Japan, Japan, Germany, South Korea


def named(page, site):  # noqa: F811
    """The archive of the year page with two guests and three towns; one of these is called like a guest, another has two places."""
    of = {}

    def ids(videos):
        of.update({v["yt"]: int(k) for k, v in videos.items() if v.get("yt")})
        return videos

    altered(page, site, "videos", ids)
    altered(page, site, "meta", lambda m: m | {"people": 2})
    altered(page, site, "places", lambda p: p | {"towns": [["JP", "Kobe", 34.7, 135.2, [of[MARCH]]], ["JP", "Kobe", 34.6, 135.1, [of[CAKE]]], ["DE", "Nilsen", 53.9, 9.1, [of[HOME]]]]})
    page.route("**/data/people.json", lambda r: r.fulfill(json=[
        {"name": "Mara", "link": "https://www.twitch.tv/mara", "on": [of[MARCH], of[CAKE], of[TREE]], "aka": ["toad queen"]}, {"name": "Nils", "link": "https://www.twitch.tv/nils", "on": [of[CAKE], of[HOME]]}]))


@pytest.fixture
def first(page, year_site):  # noqa: F811
    named(page, year_site)
    goto(page, year_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    return page


def shown(page):  # noqa: F811
    """The titles in the list; each video has its own."""
    return sorted(page.locator("#videos .name").all_inner_texts())


def typed(page, text):  # noqa: F811
    page.locator("#f-title").fill(text)
    return page.locator(NAMES).all_inner_texts()


@pytest.mark.parametrize("text, row, address, left", [
    ("mar", "Mara Streamer, 3", "?who=Mara", 3), ("toad", "Mara Streamer, 3", "?who=Mara", 3), ("jap", "Japan Country, 2", "?p=JP", 2), ("KOBE", "Kobe Japan, Town, 2", "?t=JP-Kobe", 2),
    ("2025", "2025 Year, 6", "?y=2025", 6), ("loop", "Island loop Trip, 3", "?c=loop", 3), ("korean", "Korean Language, 1", "?l=ko", 1), ("@ni", "Nils Streamer, 2", "?who=Nils", 2)])
def test_one_box_finds_every_kind(first, text, row, address, left):
    assert typed(first, text)[0] == row
    first.locator(NAMES).first.click()
    assert first.evaluate("location.search") == address and len(shown(first)) == left and first.input_value("#f-title") == ""
    there = chosen(first)
    first.reload()
    first.locator("#videos > li").first.wait_for()
    assert chosen(first) == there and len(shown(first)) == left, "the address says the same"
    assert_clean(first)


def test_what_is_picked_adds_up_and_comes_off_alone(first):
    choose(first, "Streamer", "Mara")
    choose(first, "Streamer", "Nils")
    assert chosen(first) == ["Mara", "Nils"] and len(shown(first)) == 1, "both are there"
    choose(first, "Country", "Japan")
    assert first.evaluate("location.search") == "?who=Mara&who=Nils&p=JP"
    first.get_by_role("button", name="Take away: Nils").click()
    assert chosen(first) == ["Mara", "Japan"] and len(shown(first)) == 2
    choose(first, "Country", "South Korea")
    assert chosen(first) == ["Mara", "South Korea"] and len(shown(first)) == 1, "a second country takes the place of the first"
    choose(first, "Year", "2025")
    first.locator(".hm-cell[data-week]").last.click()
    assert chosen(first)[:2] == ["Mara", "South Korea"] and chosen(first)[2].startswith("week from") and len(chosen(first)) == 3, "a week and a year are both a time"
    first.get_by_role("button", name="Clear filters").click()
    assert chosen(first) == [] and len(shown(first)) == 9
    assert_clean(first)


def test_a_name_says_how_many_streams_would_be_left(first):
    assert typed(first, "nils") == ["Nils Streamer, 2", "Nilsen Germany, Town, 1"], "a name of two kinds stands there twice"
    choose(first, "Town", "Kobe")
    assert typed(first, "nils") == ["Nils Streamer, 1", "Nilsen Germany, Town, 1"], "another town would take the place of this one"
    choose(first, "Streamer", "Mara")
    typed(first, "nilsen")
    assert first.locator(NAMES).is_disabled() and first.locator(NAMES).inner_text().endswith(", 0"), "it is known, and there is no such stream"
    typed(first, "")
    first.get_by_role("button", name="Town", exact=True).click()
    assert first.locator(NAMES).count() == 0, "nothing else is left to choose"


def test_the_text_stays_a_text(first):
    asked = len(first.log["requests"])
    for text in ("c", "ca", "cak", "cake", "cake j", "cake jap"):
        typed(first, text)
    assert first.locator(NAMES).all_inner_texts() == ["Japan Country, 2"]
    first.locator(NAMES).click()
    assert first.input_value("#f-title") == "cake" and chosen(first) == ["Japan"] and len(shown(first)) == 1
    assert [u for u in first.log["requests"][asked:] if u.split("?")[0].endswith(".json") and "/words/" not in u] == [], "the names are in the page already"
    typed(first, "@ma")
    assert len(shown(first)) == 2, "an @ asks for a name, not for a title"
    assert typed(first, "candle") == [] and first.locator("#fits").is_hidden()


def test_enter_takes_the_names_along_to_the_words(first):
    choose(first, "Streamer", "Mara")
    choose(first, "Country", "Japan")
    first.locator("#f-title").fill("ferry")
    first.locator("#how-often").wait_for()
    first.keyboard.press("Enter")
    first.wait_for_url("**/words.html?q=ferry&who=Mara&p=JP")
    searched(first)
    assert chosen(first) == ["Mara", "Japan"] and first.inner_text("#summary") == "2 times in 2 videos"
    first.get_by_role("button", name="Take away: Japan").click()
    first.wait_for_function("document.getElementById('summary').textContent === '3 times in 3 videos'")
    first.locator("#q").fill("")
    first.keyboard.press("Enter")
    first.get_by_text("Now a word: it is looked for in 3 streams.").wait_for()
    first.get_by_role("link", name="Show the streams").click()
    first.wait_for_url("**/index.html?who=Mara")
    first.wait_for_function("document.querySelectorAll('#videos > li').length === 3")
    assert_clean(first)


def test_the_keys_alone(first):
    first.evaluate("document.activeElement.blur()")
    for _ in range(40):
        first.keyboard.press("Tab")
        if first.evaluate("document.activeElement.id") == "f-title":
            break
    assert first.locator("#fits .kinds button").all_inner_texts() == ["Streamer", "Country", "Town", "Trip", "Year", "Language"]
    first.keyboard.type("mar")
    first.keyboard.press("ArrowDown")
    first.keyboard.press("Enter")
    assert chosen(first) == ["Mara"] and first.evaluate("document.activeElement.id") == "f-title", "the next one can be typed"
    first.keyboard.press("ArrowDown")
    first.keyboard.press("ArrowRight")
    first.keyboard.press("Enter")
    assert first.get_by_role("button", name="Country", exact=True).get_attribute("aria-pressed") == "true"
    assert first.locator(NAMES).all_inner_texts() == ["Japan 2", "South Korea 1"]
    first.keyboard.press("Escape")
    assert first.evaluate("document.activeElement.id") == "f-title"
    first.keyboard.press("Escape")
    assert first.locator("#fits").is_hidden() and first.locator("#f-show").get_attribute("aria-expanded") == "false"
    first.keyboard.press("Backspace")
    assert chosen(first) == [] and len(shown(first)) == 9


def test_old_addresses_open_the_same_streams(page, year_site):  # noqa: F811
    named(page, year_site)
    for address, names, n in (("who=Mara&y=2025-05", ["Mara", "May 2025"], 1), ("y=2025-03-05", ["5 March 2025"], 1), ("p=DE", ["Germany"], 1), ("c=loop&o=long", ["Island loop"], 3), ("who=Nobody", ["Nobody"], 0)):
        goto(page, year_site, f"index.html?{address}")
        page.wait_for_function("(n) => document.querySelectorAll('#videos > li').length === n && document.querySelector('.picked')", arg=n)
        assert chosen(page) == names, address
    page.locator(".picked").click()
    assert len(shown(page)) == 9, "a name that nobody has any more can be taken off"
    assert_clean(page)


def test_a_finger_opens_the_names_without_the_keyboard(browser, year_site):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 780}, has_touch=True, is_mobile=True)
    pg = ctx.new_page()
    named(pg, year_site)
    pg.goto(year_site["url"] + "/words.html?q=ferry")
    searched(pg)
    door = pg.get_by_role("button", name="Filters")
    door.tap()
    pg.get_by_role("button", name="Streamer", exact=True).tap()
    pg.locator(NAMES, has_text="Mara").tap()
    pg.wait_for_url("**/words.html?q=ferry&who=Mara")
    assert chosen(pg) == ["Mara"] and pg.input_value("#q") == "ferry", "also beside a word"
    assert pg.locator("#fits").is_hidden() and door.get_attribute("aria-expanded") == "false", "the answer is not covered"
    pg.wait_for_function("document.activeElement === document.body")      # no keyboard over it; a button that was hidden loses the focus one frame later
    assert pg.evaluate("document.documentElement.scrollWidth") == 390
    ctx.close()
