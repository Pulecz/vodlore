"""The game "Which country is this?" (T-108, D-155), played in a browser on an archive of its own.
Which ten come is a matter of wordlib.js alone and has its tests in tests/js/wordlib.test.js."""

import datetime
import json
from pathlib import Path

import pytest

from tests.helpers import give_pictures, seed_archive
from tests.test_browser import _served, altered, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_every_page import told
from vodlore import export, indexer, places

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
WHERE = {"NO": 3, "CH": 3, "DE": 3, "JP": 2, "KR": 1}
NAMES = {"NO": "Norway", "CH": "Switzerland", "DE": "Germany", "JP": "Japan", "KR": "South Korea"}


@pytest.fixture(scope="module")
def guess_site(tmp_path_factory):
    """Twelve streams that can be asked, and four that cannot: in two countries, too young for its
    place to be told, without a picture, only passed through. Every title names its country."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    asked = [(f"{code.lower()}{n:09}", [code], "2025-03-04") for code, count in WHERE.items() for n in range(count)]
    others = [("twolands001", ["NO", "CH"], "2025-03-05"), ("tooyoung001", ["JP"], "2026-01-30"), ("nopicture01", ["DE"], "2025-03-06")]
    for yid, codes, date in asked + others:
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,3600,?,'none')",
                     (yid, f"Secret of {NAMES[codes[0]]} {yid}", date))
    conn.commit()
    for yid, codes, _ in asked + others:
        for code in codes:
            places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, *_ in asked + others if y != "nopicture01"])
    cfg.site = {"title": "The Slow Road"}
    indexer.index(conn, cfg, root, now=1_769_947_200)         # 1 February 2026
    export.export(conn, cfg, root, today=datetime.date(2026, 2, 1))
    with _served(root, conn, cfg) as s:
        s["asked"] = {y: codes[0] for y, codes, _ in asked}
        yield s


def opened(page, site, day="2026-02-01", path="guess.html"):  # noqa: F811
    page.clock.set_fixed_time(f"{day}T12:00:00Z")
    goto(page, site, path)
    page.locator("#guess-answers button").first.wait_for()


def question(page, site):  # noqa: F811
    """(youtube id, the right country) of the picture that is shown."""
    vid = page.locator("#guess-picture img").get_attribute("src").rsplit("/", 1)[1].split(".")[0]
    yid = page.evaluate("(id) => fetch('data/videos.json').then((r) => r.json()).then((v) => v[id].yt)", vid)
    return yid, NAMES[site["asked"][yid]]


def play(page, site, right=10):  # noqa: F811
    """Answers all ten, the first `right` of them right. Returns the streams that were asked."""
    seen = []
    for n in range(10):
        yid, country = question(page, site)
        seen.append(yid)
        answers = page.locator("#guess-answers button")
        names = [answers.nth(i).inner_text() for i in range(4)]
        answers.nth(names.index(country) if n < right else next(i for i, x in enumerate(names) if x != country)).click()
        page.locator("#guess-told button.do-it").click()
    page.locator("#guess-score").wait_for()
    return seen


def marks(page, where="#guess-marks"):  # noqa: F811
    return page.evaluate("(q) => [...document.querySelectorAll(`${q} i`)].map((i) => i.className)", where)


def test_a_round(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    assert page.inner_text("#guess-when") == "1 February, the same ten for everybody"
    assert marks(page) == ["here"] + [""] * 9
    seen = play(page, guess_site, right=7)
    assert len(set(seen)) == 10 and set(seen) <= set(guess_site["asked"]), "each once, and none that cannot be asked"
    assert page.inner_text("#guess-score") == "7 of 10"
    assert marks(page, "#guess-all") == ["good"] * 7 + ["bad"] * 3
    assert page.locator("#guess-all").get_attribute("aria-label") == "7 right, 3 wrong, 0 to go"
    assert page.inner_text("#guess-line") == "The Slow Road, which country is this? 1 February: 7 of 10"
    assert page.locator("#guess-box").is_hidden() and page.locator("#guess-head").is_hidden()
    page.reload()
    page.locator("#guess-score").wait_for()
    assert page.inner_text("#guess-score") == "7 of 10", "the day is played"
    page.get_by_role("button", name="Another ten").click()
    assert page.inner_text("#guess-when") == "1 February, ten number 2"
    assert play(page, guess_site, right=10) != seen
    assert page.inner_text("#guess-line") == "The Slow Road, which country is this? 1 February, ten number 2: 10 of 10"
    opened(page, guess_site, day="2026-02-02")
    assert marks(page) == ["here"] + [""] * 9, "tomorrow there are ten new ones"
    assert page.inner_text("#guess-when") == "2 February, the same ten for everybody"
    assert_clean(page)


def test_the_same_ten_for_everybody(browser, guess_site):  # noqa: F811
    def ten(day):
        ctx = browser.new_context()
        pg = ctx.new_page()
        opened(pg, guess_site, day)
        got = play(pg, guess_site)
        ctx.close()
        return got
    first = ten("2026-02-01")
    assert ten("2026-02-01") == first and ten("2026-02-02") != first


def test_the_title_comes_after_the_answer(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    for _ in range(3):
        yid, country = question(page, guess_site)
        assert "Secret" not in page.content() and yid not in page.content(), "it would give the answer away"
        page.locator("#guess-answers button").first.click()
        title = page.locator("#guess-told a")
        assert title.inner_text().startswith(f"Secret of {country}") and yid in title.get_attribute("href")
        assert page.inner_text("#guess-told .side-meta") == f"4 March 2025, {country}"
        assert page.locator("#guess-answers .good").inner_text().split("\n") == [country, "right"]
        assert all(b.is_disabled() for b in page.locator("#guess-answers button").all())
        page.locator("#guess-told button.do-it").click()


def test_by_keyboard(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    page.keyboard.press("5")
    page.keyboard.press("Control+2")
    assert page.locator("#guess-told").is_hidden()
    page.keyboard.press("2")
    page.locator("#guess-told").wait_for()
    first = marks(page)
    page.keyboard.press("3")
    assert marks(page) == first, "one answer to a picture"
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for(state="hidden")
    page.keyboard.press("Enter")
    assert page.locator("#guess-told").is_hidden(), "Enter twice is no answer"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for()
    said = page.inner_text("#guess-said")
    assert said.startswith(("Right, ", "No, it is ")) and said.endswith(".")


def test_the_next_picture_is_there_in_advance(page, guess_site):  # noqa: F811
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/pictures/" in r.url else None)
    opened(page, guess_site)
    page.wait_for_load_state("networkidle")
    assert len(asked) == 2, asked
    page.locator("#guess-answers button").first.click()
    page.locator("#guess-told button.do-it").click()
    assert asked[1].endswith(page.locator("#guess-picture img").get_attribute("src"))


def test_new_streams_begin_the_ten_again(page, guess_site):  # noqa: F811
    """An export in the middle of the day changes the ten: old answers would count for other pictures."""
    opened(page, guess_site)
    page.locator("#guess-answers button").first.click()
    page.evaluate("""() => { for (const k of Object.keys(localStorage)) if (k.includes('guess')) {
      const at = JSON.parse(localStorage[k]); localStorage[k] = JSON.stringify({ ...at, q: '1 2 3' }); } }""")
    opened(page, guess_site)
    assert marks(page) == ["here"] + [""] * 9
    page.evaluate("for (const k of Object.keys(localStorage)) if (k.includes('guess')) localStorage[k] = '{\"d\":7,\"a\":{}}'")
    opened(page, guess_site)
    assert_clean(page)


def test_copy_the_result(browser, guess_site):  # noqa: F811
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    opened(pg, guess_site)
    play(pg, guess_site)
    pg.locator("#guess-copy").click()
    pg.wait_for_function("document.getElementById('guess-copy').textContent === 'Copied'")
    assert pg.evaluate("navigator.clipboard.readText()") == "The Slow Road, which country is this? 1 February: 10 of 10"
    ctx.close()


@pytest.mark.parametrize("width", [1440, 760, 390, 320])
def test_what_is_pressed_is_on_the_screen(browser, guess_site, width):  # noqa: F811
    ctx = browser.new_context(viewport={"width": width, "height": 844}, locale="ko-KR", is_mobile=width < 500)
    pg = ctx.new_page()
    opened(pg, guess_site)

    def inside(what):
        box = pg.locator(what).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= 844, (what, box)
    inside("#guess-answers")
    assert pg.inner_text("#guess-head h2") == KO["Which country is this?"]
    pg.locator("#guess-answers button").nth(3).click()
    inside("#guess-told .do-it")
    inside("#guess-picture")
    assert pg.evaluate("scrollY") == 0, "nothing jumps"
    assert pg.evaluate("document.documentElement.scrollWidth") == width
    ctx.close()


def test_a_screen_reader_can_play_it(page, guess_site):  # noqa: F811
    found = {}
    opened(page, guess_site)
    told(page, found, "a question")
    page.locator("#guess-answers button").first.click()
    told(page, found, "an answer")
    page.evaluate("localStorage.clear()")
    opened(page, guess_site)
    play(page, guess_site, right=4)
    told(page, found, "the result")
    assert not found, json.dumps(found, indent=1)


def test_the_way_to_it(page, guess_site):  # noqa: F811
    page.clock.set_fixed_time("2026-02-01T12:00:00Z")
    goto(page, guess_site, "index.html")
    card = page.get_by_role("link", name="Which country is this?")
    card.wait_for()
    first = card.locator("img").get_attribute("src")
    card.click()
    page.locator("#guess-answers button").first.wait_for()
    assert page.locator("#guess-picture img").get_attribute("src") == first, "the picture of the card is the first question"
    assert page.locator("nav [aria-current]").inner_text() == "Map"


def test_without_a_game(page, guess_site):  # noqa: F811
    """Switched off, or with too few streams: no card, and the page says so."""
    def none():
        goto(page, guess_site, "index.html")
        page.locator("#videos > li").first.wait_for()
        page.wait_for_load_state("networkidle")
        assert page.locator("#guess-card").is_hidden()
        goto(page, guess_site, "guess.html")
        page.get_by_text("There is no game here").wait_for()
        assert page.locator("#guess-box").is_hidden() and page.locator("#guess-head").is_hidden()
        page.keyboard.press("1")
    altered(page, guess_site, "meta", lambda m: m | {"features": {"guess": False}})
    none()
    page.unroute("**/data/meta.json")
    altered(page, guess_site, "places", lambda p: {"countries": [c for c in p["countries"] if c[0] in ("NO", "CH", "DE")]})
    none()
    assert_clean(page)
