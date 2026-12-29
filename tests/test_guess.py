"""The game "Which country is this?" (T-108, T-149, D-197), played in a browser on an archive of its own.
Which ten come has its tests in test_guess_days.py, how far a tap is from a country in tests/js/wordlib.test.js."""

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
AT = {"NO": (9.0, 61.0), "CH": (8.2, 46.8), "DE": (10.5, 51.0), "JP": (138.5, 36.3), "KR": (127.8, 36.5)}      # inside, longitude and latitude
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


FAR = (-60.0, -10.0)          # in Brazil


def opened(page, site, day="2026-02-01", path="guess.html", hour=12):  # noqa: F811
    page.clock.set_fixed_time(f"{day}T{hour:02}:00:00Z")
    goto(page, site, path)
    page.locator("#guess-map .world").wait_for()


def question(page, site):  # noqa: F811
    """(youtube id, code of its country) of the picture that is shown."""
    vid = page.locator("#guess-picture img").get_attribute("data-v")
    yid = page.evaluate("(id) => fetch('data/videos.json').then((r) => r.json()).then((v) => v[id].yt)", vid)
    return yid, site["asked"][yid]


def tap(page, lon, lat):  # noqa: F811
    x, y = page.evaluate("""(p) => { const [x, y] = onFlat(p), s = document.querySelector('#guess-map svg');
      const at = new DOMPoint(x, y).matrixTransform(s.getScreenCTM()); return [at.x, at.y]; }""", [lon, lat])
    page.mouse.click(x, y)


def answer(page, lon, lat):  # noqa: F811
    tap(page, lon, lat)
    page.locator("#guess-sure").click()
    page.locator("#guess-told").wait_for()


def play(page, site, right=10):  # noqa: F811
    """Answers all ten, the first `right` of them in the country. Returns the streams that were asked."""
    seen = []
    for n in range(10):
        yid, code = question(page, site)
        seen.append(yid)
        answer(page, *(AT[code] if n < right else FAR))
        page.locator("#guess-told button.do-it").click()
    page.locator("#guess-end").wait_for()
    return seen


def marks(page, where="#guess-marks"):  # noqa: F811
    return page.evaluate("(q) => [...document.querySelectorAll(`${q} i`)].map((i) => i.className)", where)


def test_a_round(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    assert page.inner_text("#guess-when") == "1 February, the same ten for everybody"
    assert marks(page) == ["here"] + [""] * 9 and page.inner_text("#guess-sum") == "0 points"
    seen = play(page, guess_site, right=7)
    assert len(set(seen)) == 10 and set(seen) <= set(guess_site["asked"]), "each once, and none that cannot be asked"
    assert marks(page, "#guess-all") == ["good"] * 7 + ["bad"] * 3
    assert page.locator("#guess-all").get_attribute("aria-label") == "7 in the right country, 0 near it, 3 far away, 0 to go"
    score = page.inner_text("#guess-score")
    assert 700 <= int(score) < 720 and page.inner_text("#guess-of") == "of 1,000 points"
    line = page.inner_text("#guess-line").split("\n")
    assert line[0] == "The Slow Road, which country is this? 1 February" and line[1] == "\U0001F7E9" * 7 + "\u2B1B" * 3
    assert line[2] == f"{score} of 1,000 points" and line[3].endswith("/guess.html") and len(line) == 4
    ten = page.locator("#guess-ten li")
    assert ten.count() == 10 and ten.nth(3).locator("b").inner_text() == "4" and ten.nth(3).locator("strong").inner_text() == NAMES[guess_site["asked"][seen[3]]]
    assert seen[3] in ten.nth(3).locator("a").get_attribute("href") and ten.nth(3).locator(".side-meta").inner_text() == "100 points"
    assert " km away, " in ten.nth(9).locator(".side-meta").inner_text()
    assert page.locator("#guess-box").is_hidden() and page.locator("#guess-head").is_hidden() and page.get_by_text("Another ten").count() == 0
    assert page.inner_text("#guess-next") == "The next ten come in 12 hours, for everybody at the same moment."
    page.reload()
    page.locator("#guess-ten li").first.wait_for()
    assert page.inner_text("#guess-score") == score, "the day is played"
    opened(page, guess_site, day="2026-02-02", hour=0)
    assert marks(page) == ["here"] + [""] * 9 and page.inner_text("#guess-when").startswith("2 February")
    assert_clean(page)


def test_the_same_ten_for_everybody(browser, guess_site):  # noqa: F811
    """At the same moment, wherever one is: in Honolulu it is still January."""
    def ten(zone, day, hour):
        ctx = browser.new_context(timezone_id=zone)
        pg = ctx.new_page()
        opened(pg, guess_site, day, hour=hour)
        got = pg.inner_text("#guess-when"), play(pg, guess_site)
        ctx.close()
        return got
    first = ten("Pacific/Honolulu", "2026-02-01", 1)
    assert ten("Asia/Seoul", "2026-02-01", 23) == first and first[0].startswith("1 February")
    assert ten("Asia/Seoul", "2026-02-02", 0)[1] != first[1]


def test_the_nearer_the_more_points(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    yid, code = question(page, guess_site)
    assert page.locator("#guess-sure").is_disabled(), "no pin, no answer"
    tap(page, *FAR)
    lon, lat = AT[code]
    tap(page, lon, lat - 25 if code in ("NO", "CH", "DE") else lat - 20)
    page.locator("#guess-sure").click()
    told = page.locator("#guess-told .guess-line").inner_text()
    points = int(told.split(".")[1].split()[0])
    assert 20 < points < 95 and told.startswith(f"It is {NAMES[code]}.") and " km away" in told
    assert page.inner_text("#guess-sum") == f"{points} points" and page.inner_text("#guess-said").startswith(f"It is {NAMES[code]}. {points} points")
    assert page.locator("#guess-map .there").first.is_visible()
    way = page.locator("#guess-map .way").evaluate("(w) => [getComputedStyle(w).display, w.getTotalLength()]")
    assert way[0] == "inline" and way[1] > 20, "is_visible() says no to a line that goes straight down: its box has no width"
    before = page.locator("#guess-map .pin").get_attribute("style")
    page.locator("#guess-map").click(position={"x": 60, "y": 60})
    assert page.locator("#guess-map .pin").get_attribute("style") == before, "it is answered"
    assert_clean(page)


def test_the_title_comes_after_the_answer(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    for _ in range(3):
        yid, code = question(page, guess_site)
        assert "Secret" not in page.content() and yid not in page.content(), "it would give the answer away"
        assert not any(name in page.content() for name in NAMES.values()), "and so would a name on the map"
        answer(page, *AT[code])
        title = page.locator("#guess-told a")
        assert title.inner_text().startswith(f"Secret of {NAMES[code]}") and yid in title.get_attribute("href")
        assert page.inner_text("#guess-told .side-meta") == "4 March 2025"
        assert page.locator("#guess-told .guess-line").inner_text().replace("\n", " ").startswith(f"Right, {NAMES[code]}. 100 points")
        page.locator("#guess-told button.do-it").click()


def test_by_keyboard(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    page.locator("#guess-map").focus()
    page.keyboard.press("Enter")
    assert page.locator("#guess-told").is_hidden(), "nothing is chosen yet"
    page.keyboard.press("ArrowUp")
    first = page.locator("#guess-map .pin").get_attribute("style")
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowRight")
    assert page.locator("#guess-map .pin").get_attribute("style") != first and page.evaluate("scrollY") == 0
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for()
    assert page.inner_text("#guess-said").startswith(("Right, ", "It is "))
    once = marks(page)
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for(state="hidden")
    page.keyboard.press("Enter")
    assert page.locator("#guess-told").is_hidden() and marks(page)[0] == once[0], "Enter twice is no answer"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for()


def test_zoomed_in_a_small_country_can_be_hit(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    tap(page, *AT["CH"])
    for _ in range(4):
        page.get_by_role("button", name="Zoom in").click()
    x = page.evaluate("document.querySelector('#guess-map svg').viewBox.baseVal.width")
    assert x < 140
    tap(page, *AT["CH"])
    at = page.evaluate("(p) => onFlat(p)", list(AT["CH"]))
    pin = page.evaluate("getComputedStyle(document.querySelector('#guess-map .pin')).transform").removeprefix("matrix(").rstrip(")").split(",")
    assert float(pin[4]) == pytest.approx(at[0], abs=0.3) and float(pin[5]) == pytest.approx(at[1], abs=0.3), "the zoom went to the pin, and it stands where the finger was"


def test_the_picture_does_not_wait_for_the_map(page, guess_site):  # noqa: F811
    asked, held = [], []
    page.on("request", lambda r: asked.append(r.url) if "/pictures/" in r.url else None)
    page.route("**/countries.geojson", lambda r: held.append(r))
    page.clock.set_fixed_time("2026-02-01T12:00:00Z")
    goto(page, guess_site, "guess.html")
    page.locator("#guess-picture img").wait_for()
    assert held and page.locator("#guess-map .world").count() == 0
    held[0].continue_()
    page.locator("#guess-map .world").wait_for()
    page.wait_for_load_state("networkidle")
    assert len(set(asked)) == 2, "the next one is there in advance"
    answer(page, *FAR)
    page.locator("#guess-told button.do-it").click()
    assert list(dict.fromkeys(asked))[1].endswith(page.locator("#guess-picture img").get_attribute("src"))


def test_a_stream_that_left_changes_one_question(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    seen = play(page, guess_site)
    ids = page.evaluate("Object.keys(JSON.parse(localStorage[Object.keys(localStorage).find((k) => k.includes('guess'))]).a)")
    other = page.evaluate("(ids) => fetch('data/videos.json').then((r) => r.json()).then((v) => Object.keys(v).find((id) => v[id].pic && !ids.includes(id)))", ids)
    code = page.evaluate("(id) => fetch('data/videos.json').then((r) => r.json()).then((v) => v[id].yt)", other)
    altered(page, guess_site, "guess", lambda g: g | {"days": [[[int(other), "NO"] if n == 4 else q for n, q in enumerate(g["days"][0])], *g["days"][1:]]})
    opened(page, guess_site)
    assert marks(page) == ["good"] * 4 + ["here"] + ["good"] * 5 and question(page, guess_site)[0] == code if code in guess_site["asked"] else True
    answer(page, *AT["NO"])
    page.locator("#guess-told button.do-it").click()
    assert page.inner_text("#guess-score") == "1,000" and len(seen) == 10
    page.evaluate("for (const k of Object.keys(localStorage)) if (k.includes('guess')) localStorage[k] = '{\"d\":\"2026-02-01\",\"n\":1,\"a\":[\"NO\",7]}'")
    opened(page, guess_site)
    assert marks(page)[0] == "here", "what an older page wrote down is no answer"
    assert_clean(page)


def test_copy_the_result(browser, guess_site):  # noqa: F811
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    opened(pg, guess_site)
    play(pg, guess_site)
    line = pg.inner_text("#guess-line")
    pg.locator("#guess-copy").click()
    pg.wait_for_function("document.getElementById('guess-copy').textContent === 'Copied'")
    assert pg.evaluate("navigator.clipboard.readText()") == line and "1,000 of 1,000 points" in line
    assert not any(name in line for name in NAMES.values()), "it gives no answer away"
    ctx.close()


def test_the_next_ten_are_there_while_the_page_is_open(page, guess_site):  # noqa: F811
    page.clock.install(time="2026-02-01T23:58:30Z")
    goto(page, guess_site, "guess.html")
    page.locator("#guess-map .world").wait_for()
    play(page, guess_site)
    assert page.inner_text("#guess-next") == "The next ten come in 2 minutes, for everybody at the same moment."
    page.clock.fast_forward("02:00")
    page.get_by_role("link", name="The next ten are here.").click()
    page.locator("#guess-map .world").wait_for()
    assert page.inner_text("#guess-when").startswith("2 February") and marks(page)[0] == "here"


@pytest.mark.parametrize("width", [1600, 1100, 760, 600, 480, 390, 320])
def test_what_is_pressed_is_on_the_screen(browser, guess_site, width):  # noqa: F811
    ctx = browser.new_context(viewport={"width": width, "height": 844}, locale="ko-KR", is_mobile=width < 500)
    pg = ctx.new_page()
    opened(pg, guess_site)

    def inside(what):
        box = pg.locator(what).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= 844, (what, box)
    inside("#guess-map")
    inside("#guess-sure")
    assert pg.inner_text("#guess-head h2") == KO["Which country is this?"]
    answer(pg, *FAR)
    inside("#guess-told .do-it")
    inside("#guess-picture")
    assert pg.evaluate("scrollY") == 0, "nothing jumps"
    assert pg.evaluate("document.documentElement.scrollWidth") == width
    pg.locator("#guess-told .do-it").click()
    play_rest = pg.locator("#guess-told button.do-it")
    for _ in range(9):
        answer(pg, *FAR)
        play_rest.click()
    pg.locator("#guess-ten li").nth(9).wait_for()
    assert pg.evaluate("document.documentElement.scrollWidth") == width
    ctx.close()


def test_a_screen_reader_can_play_it(page, guess_site):  # noqa: F811
    found = {}
    opened(page, guess_site)
    told(page, found, "a question")
    answer(page, *FAR)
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
    page.locator("#guess-map .world").wait_for()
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
        page.keyboard.press("Enter")
    altered(page, guess_site, "meta", lambda m: m | {"features": {"guess": False}})
    none()
    page.unroute("**/data/meta.json")
    altered(page, guess_site, "meta", lambda m: {k: v for k, v in m.items() if k != "guess"})
    none()
    assert_clean(page)
