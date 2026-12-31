"""The game "Which country is this?" (T-108, T-149, T-160, D-197, D-204), played in a browser on two archives of its own:
one without a picture of the earth, which has the flat map, and one with it, which has the globe. Which ten come has its
tests in test_guess_days.py, how far a tap is from a country in tests/js/wordlib.test.js."""

import contextlib
import datetime
import json
import re
from pathlib import Path

import pytest

from tests.helpers import give_pictures, raster_pmtiles, seed_archive
from tests.test_browser import _served, altered, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_every_page import told
from vodlore import export, frames, indexer, places, satellite, tiles

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
WHERE = {"NO": 3, "CH": 3, "DE": 3, "JP": 2, "KR": 1}
AT = {"NO": (9.0, 61.0), "CH": (8.2, 46.8), "DE": (10.5, 51.0), "JP": (138.5, 36.3), "KR": (127.8, 36.5)}      # inside, longitude and latitude
NAMES = {"NO": "Norway", "CH": "Switzerland", "DE": "Germany", "JP": "Japan", "KR": "South Korea"}


@pytest.fixture(scope="module")
def guess_site(tmp_path_factory):
    with _game(tmp_path_factory) as s:
        yield s


@pytest.fixture(scope="module")
def globe_site(tmp_path_factory):
    """The same with a picture of the earth, green all over, and with three pictures of the place for each stream."""
    with _game(tmp_path_factory, globe=True) as s:
        yield s


@contextlib.contextmanager
def _game(tmp_path_factory, globe=False):
    """Twelve streams that can be asked, and four that cannot: in two countries, too young for its
    place to be told, without a picture, only passed through. Every title names its country."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    asked = [(f"{code.lower()}{n:09}", [code], "2025-03-04") for code, count in WHERE.items() for n in range(count)]
    others = [("twolands001", ["NO", "CH"], "2025-03-05"), ("tooyoung001", ["JP"], "2026-01-30"), ("nopicture01", ["DE"], "2025-03-06")]
    for yid, codes, date in asked + others:
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_status) VALUES (?,?,3600,?,'none')",
                     (yid, f"Secret of {NAMES[codes[0]]} {yid}", date))
    conn.execute("INSERT INTO collections (slug, title, kind) VALUES ('fjords', 'The fjords', 'trip')")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) SELECT v.id, c.id FROM videos v, collections c WHERE v.youtube_id GLOB 'no0*' AND c.slug='fjords'")
    conn.execute("INSERT INTO towns (video_id, country, name, lat, lon) SELECT id, 'NO', 'Bergen', 60.39, 5.32 FROM videos WHERE youtube_id GLOB 'no0*'")
    conn.commit()
    for yid, codes, _ in asked + others:
        for code in codes:
            places.add(conn, root, code, [yid])
    give_pictures(root, *[y for y, *_ in asked + others if y != "nopicture01"])
    if globe:
        (root / tiles.TILES).mkdir(parents=True)
        (root / tiles.TILES / satellite.NAME).write_bytes(raster_pmtiles((20, 140, 60)))
        conn.executemany("INSERT INTO chapters (video_id, seq, t, title) SELECT id, ?, ?, ? FROM videos WHERE youtube_id=?",
                         [(i, t, f"Exploring the {name}", y) for y, *_ in asked for i, (t, name) in enumerate(zip(SECONDS, ("Old Pier Market", "Stone Castle", "Kelp Beach"), strict=True))])
        conn.commit()
        (root / frames.DIR).mkdir(parents=True, exist_ok=True)
        for y, *_ in asked:
            for t in SECONDS:
                (root / frames.DIR / f"{y}_{t}.jpg").write_bytes((root / "data/pictures" / f"{y}.jpg").read_bytes())
    cfg.site = {"title": "The Slow Road"}
    indexer.index(conn, cfg, root, now=1_769_947_200)         # 1 February 2026
    export.export(conn, cfg, root, today=datetime.date(2026, 2, 1))
    with _served(root, conn, cfg) as s:
        s["asked"] = {y: codes[0] for y, codes, _ in asked}
        yield s


FAR = (-60.0, -10.0)          # in Brazil
START = (12, 30)              # the middle of the globe when a question comes
SECONDS = (300, 1800, 3300)   # of the pictures of the place, one in each third
STILL = "(q) => { const m = document.querySelector(q)?.map; return Boolean(m && m.loaded() && !m.isMoving()); }"


def opened(page, site, day="2026-02-01", path="guess.html", hour=12):  # noqa: F811
    page.clock.set_fixed_time(f"{day}T{hour:02}:00:00Z")
    goto(page, site, path)
    page.locator("#guess-map .world").wait_for()


def globe(page, site, day="2026-02-01", path="guess.html", hour=12):  # noqa: F811
    page.emulate_media(reduced_motion="reduce")                 # the camera jumps, so a tap finds its place at once
    page.clock.set_fixed_time(f"{day}T{hour:02}:00:00Z")
    goto(page, site, path)
    page.wait_for_function(STILL, arg="#guess-map")


def on_globe(page, lon, lat):  # noqa: F811
    """Where that place is on the screen."""
    return page.evaluate("""(p) => { const e = document.getElementById('guess-map'), at = e.map.project(p), box = e.getBoundingClientRect();
      return [at.x + box.x, at.y + box.y]; }""", [lon, lat])


def turned_to(page, lon, lat):  # noqa: F811
    page.evaluate("(p) => document.getElementById('guess-map').map.jumpTo({ center: p })", [lon, lat])


def tap_globe(page, lon, lat):  # noqa: F811
    turned_to(page, lon, lat)
    page.mouse.click(*on_globe(page, lon, lat))


def answer_globe(page, lon, lat):  # noqa: F811
    tap_globe(page, lon, lat)
    page.locator("#guess-sure").click()
    page.locator("#guess-told").wait_for()


def play_globe(page, site, right=10):  # noqa: F811
    seen = []
    for n in range(10):
        yid, code = question(page, site)
        seen.append(yid)
        answer_globe(page, *(AT[code] if n < right else FAR))
        page.locator("#guess-told button.do-it").click()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    return seen


def question(page, site):  # noqa: F811
    """(youtube id, code of its country) of the picture that is shown."""
    vid = page.locator("#guess-picture img").first.get_attribute("data-v")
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


def played(page, km=2000):  # noqa: F811
    """All ten of the day are answered, as the page itself writes it down: ten rounds on the globe take 15 s without a graphics card."""
    page.evaluate("""async (km) => { const g = await (await fetch('data/guess.json')).json(), today = guessToday(g, Date.now());
      keep('guess', { d: today.day, a: Object.fromEntries(today.ten.map(({ id }) => [id, [-60, -10, km, guessPoints(km)]])) }); }""", km)


def marks(page, where="#guess-marks"):  # noqa: F811
    return page.evaluate("(q) => [...document.querySelectorAll(`${q} i`)].map((i) => i.className)", where)


def test_a_round(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    assert page.inner_text("#guess-head .quiet") == "1 February, 1 of 10" and "The nearer, the more points." in page.inner_text("#guess-how")
    assert marks(page) == ["here"] + [""] * 9 and page.inner_text("#guess-sum") == "0 points"
    seen = play(page, guess_site, right=7)
    assert len(set(seen)) == 10 and set(seen) <= set(guess_site["asked"]), "each once, and none that cannot be asked"
    assert marks(page) == ["good"] * 7 + ["bad"] * 3 and page.locator("#guess-marks").get_attribute("aria-label") == "7 in the right country, 0 near it, 3 far away, 0 to go"
    assert page.inner_text("#guess-day") == "Which country is this? 1 February, the same ten for everybody"
    score = page.inner_text("#guess-score")
    assert 700 <= int(score) < 720 and page.inner_text("#guess-of") == "of 1,000 points"
    line = page.inner_text("#guess-line").split("\n")
    assert line[0] == "The Slow Road, which country is this? 1 February" and line[1] == " ".join(["100\U0001F3AF"] * 5)
    rest = [int(x.rstrip("\U0001F3AF\U0001F9CA")) for x in line[2].split()]
    assert rest[:2] == [100, 100] and all(x < 25 for x in rest[2:]) and line[2].count("\U0001F9CA") == 3 and sum(rest) + 500 == int(score), "the sum of what is there"
    assert line[3] == f"{score} of 1,000 points" and line[4].endswith("/guess.html") and len(line) == 5
    ten = page.locator("#guess-ten li")
    assert ten.count() == 10 and ten.nth(3).locator("b").inner_text() == "4" and ten.nth(3).locator("strong").inner_text() == NAMES[guess_site["asked"][seen[3]]]
    for i, yid in enumerate(seen):                                      # what it was: country, points, title, day; town and trip where they are known
        said, code, north = ten.nth(i).inner_text(), guess_site["asked"][yid], guess_site["asked"][yid] == "NO"
        assert NAMES[code] in said and f"Secret of {NAMES[code]} {yid}" in said and ("4 March 2025 - Bergen - The fjords" if north else "4 March 2025") in said, said
        assert ("Bergen" in said, "The fjords" in said, " km away" in said, "100 \U0001F3AF" in said) == (north, north, i > 6, i < 7)
        assert all(yid in a.get_attribute("href") for a in ten.nth(i).locator("a:not([href^='trip'])").all())
    assert page.locator("#guess-stage").is_hidden() and page.locator("#guess-world").is_hidden() and page.get_by_text("Another ten").count() == 0
    assert page.inner_text("#guess-next strong") == "The next game in 12:00:00"
    page.reload()
    page.locator("#guess-ten li").first.wait_for()
    assert page.inner_text("#guess-score") == score, "the day is played"
    opened(page, guess_site, day="2026-02-02", hour=0)
    assert marks(page) == ["here"] + [""] * 9 and page.inner_text("#guess-when").startswith("2 February")
    assert not [u for u in page.log["requests"] if "/vendor/" in u], "the map library is 1 MB, and nothing here needs it"
    assert_clean(page)


def test_the_same_ten_for_everybody(browser, guess_site):  # noqa: F811
    """At the same moment, wherever one is: in Honolulu it is still January."""
    def ten(zone, day, hour):
        ctx = browser.new_context(timezone_id=zone)
        pg = ctx.new_page()
        opened(pg, guess_site, day, hour=hour)
        got = pg.inner_text("#guess-when"), play(pg, guess_site)
        hours[zone] = pg.inner_text("#guess-next span")
        ctx.close()
        return got
    hours = {}
    first = ten("Pacific/Honolulu", "2026-02-01", 1)
    assert ten("Asia/Seoul", "2026-02-01", 23) == first and first[0].startswith("1 February")
    assert ten("Asia/Seoul", "2026-02-02", 0)[1] != first[1]
    ten("UTC", "2026-02-02", 0)
    said = {z: re.sub(r"\s", " ", h) for z, h in hours.items()}               # the browser puts a narrow space before AM
    assert said["Asia/Seoul"].startswith("It comes at 9:00 AM your time, 00:00 UTC, for everybody at the same moment.")
    assert said["Pacific/Honolulu"].startswith("It comes at 2:00 PM your time, 00:00 UTC,") and said["UTC"].startswith("It comes at 00:00 UTC,"), "D-239"


def test_the_nearer_the_more_points(page, guess_site):  # noqa: F811
    opened(page, guess_site)
    yid, code = question(page, guess_site)
    assert page.locator("#guess-sure").is_hidden(), "no pin, no answer"
    tap(page, *FAR)
    lon, lat = AT[code]
    tap(page, lon, lat - 25 if code in ("NO", "CH", "DE") else lat - 20)
    page.locator("#guess-sure").click()
    told = page.inner_text("#guess-told")
    points = int(page.inner_text("#guess-told .got b"))
    assert 20 < points < 95 and page.inner_text("#guess-told h3") == f"It is {NAMES[code]}" and re.search(r"Your pin is in (the sea|[A-Z][\w. ]+), [\d,]+ km from the (border|country)\.", told), told
    assert page.inner_text("#guess-sum") == f"{points} points" and page.inner_text("#guess-said").startswith(f"It is {NAMES[code]}. {points} points. Your pin")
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
        title = page.locator("#guess-told a.guess-title")
        assert title.inner_text().startswith(f"Secret of {NAMES[code]}") and yid in title.get_attribute("href")
        assert page.inner_text("#guess-told .guess-stream .quiet") == ("4 March 2025 - Bergen - The fjords" if code == "NO" else "4 March 2025")
        assert page.inner_text("#guess-told h3") == f"Right, {NAMES[code]}" and page.inner_text("#guess-told .got").split() == ["100", "points"]
        assert re.search(r"right country, [\d,]+ km from Bergen\." if code == "NO" else r"right country\.", page.inner_text("#guess-told"))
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
    assert re.fullmatch(r"The next game in 0:01:[0-3]\d", page.inner_text("#guess-next strong"))
    page.clock.fast_forward("02:00")
    page.get_by_role("link", name="The next ten are here.").click()
    page.locator("#guess-map .world").wait_for()
    assert page.inner_text("#guess-when").startswith("2 February") and marks(page)[0] == "here"


@pytest.mark.parametrize("width", [1600, 1100, 760, 600, 390, 320])
@pytest.mark.parametrize("round_", [False, True], ids=["flat", "globe"])
def test_what_is_pressed_is_on_the_screen(browser, guess_site, globe_site, width, round_):  # noqa: F811
    ctx = browser.new_context(viewport={"width": width, "height": 844}, locale="ko-KR", is_mobile=width < 500)
    pg = ctx.new_page()
    pg.log = {"requests": [], "failed": [], "console": [], "errors": []}
    (globe if round_ else opened)(pg, globe_site if round_ else guess_site)
    answered = answer_globe if round_ else answer

    def inside(what):
        box = pg.locator(what).bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= 844, (what, box)
    inside("#guess-map")
    inside("#guess-ask")
    inside("#guess-picture")
    (tap_globe if round_ else tap)(pg, *FAR)
    inside("#guess-sure")
    assert pg.inner_text("#guess-head h2") == KO["Which country is this?"]
    answered(pg, *FAR)
    inside("#guess-told .do-it")
    inside("#guess-picture")
    assert pg.evaluate("scrollY") == 0, "nothing jumps"
    assert pg.evaluate("document.documentElement.scrollWidth") == width
    played(pg)
    pg.locator("#guess-told .do-it").click()
    pg.reload()
    pg.locator("#guess-ten li").first.wait_for()
    if width <= 720:
        assert pg.locator("#guess-ten li:visible").count() == 5
        pg.locator("#guess-more").click()
    pg.locator("#guess-ten li").nth(9).wait_for()
    assert pg.locator("#guess-more").is_hidden()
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
    card = page.locator("a.all-of-it[href='guess.html']")
    card.wait_for()
    assert page.locator(".door", has=card).locator("img").evaluate("(e) => e.decode().then(() => [e.getAttribute('src'), e.naturalWidth])") == ["globe.jpg", 640]
    card.click()
    page.locator("#guess-map .world").wait_for()
    assert page.locator("nav [aria-current]").inner_text() == "Map"


def test_without_a_game(page, guess_site):  # noqa: F811
    """Switched off, or with too few streams: no card, and the page says so."""
    def none():
        goto(page, guess_site, "index.html")
        page.locator("#videos > li").first.wait_for()
        page.wait_for_load_state("networkidle")
        assert page.locator(".door", has_text="Which country is this?").count() == 0
        goto(page, guess_site, "guess.html")
        page.get_by_text("There is no game here").wait_for()
        assert page.locator("#guess-stage").is_hidden() and page.locator("#guess-end").is_hidden()
        page.keyboard.press("Enter")
    altered(page, guess_site, "meta", lambda m: m | {"features": {"guess": False}})
    none()
    page.unroute("**/data/meta.json")
    altered(page, guess_site, "meta", lambda m: {k: v for k, v in m.items() if k != "guess"})
    none()
    assert_clean(page)


# --- the globe (D-204) ----------------------------------------------------------------------------

def test_a_round_on_the_globe(page, globe_site):  # noqa: F811
    """The same taps give the same points as on the flat map, and the result is on a flat map with ten numbers."""
    globe(page, globe_site)
    assert "Tap the globe where this was" in page.inner_text("#guess-how") and page.locator("#guess-sure").is_hidden()
    assert "NASA Blue Marble" in page.inner_text("#guess-credit") and page.locator("#guess-map .world").count() == 0
    seen = play_globe(page, globe_site, right=7)
    assert len(set(seen)) == 10 and marks(page) == ["good"] * 7 + ["bad"] * 3
    line = page.inner_text("#guess-line").split("\n")
    assert line[1] == " ".join(["100\U0001F3AF"] * 5) and 700 <= int(page.inner_text("#guess-score")) < 720
    numbers = page.locator("#guess-world .number")
    assert numbers.evaluate_all("(all) => all.map((b) => b.textContent)") == [str(n + 1) for n in range(10)]
    boxes = numbers.evaluate_all("(all) => all.map((b) => { const r = b.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, r.width]; })")
    near = min(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 for i, a in enumerate(boxes) for b in boxes[:i])
    assert near > boxes[0][2] - 1, "no number lies over another one"
    whole = page.evaluate("document.querySelector('#guess-world .maplibregl-map').map.getZoom()")
    page.locator("#guess-ten li").nth(8).get_by_role("button").click()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    assert page.locator("#guess-ten li.on b, #guess-ten li.on button").first.inner_text() == "9" and numbers.nth(8).get_attribute("aria-pressed") == "true"
    page.get_by_role("button", name="Show the whole map").click()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    assert page.locator("#guess-ten li.on").count() == 0 and page.evaluate("document.querySelector('#guess-world .maplibregl-map').map.getZoom()") == whole
    page.reload()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    assert page.locator("#guess-map canvas").count() == 0, "a day that is played needs no globe"
    assert_clean(page)


@pytest.mark.parametrize("asked", ["NO", "CH", "JP"])
def test_the_answer_on_the_globe(page, globe_site, asked):  # noqa: F811
    """The country is filled, a dashed way leads there, and all of it lies beside the panel. Without a known town there is no dot."""
    altered(page, globe_site, "guess", lambda g: g | {"days": [sorted(d, key=lambda q: q[1] != asked) for d in g["days"]]})
    globe(page, globe_site)
    lon, lat = AT[asked]
    pin, town = [lon - 40, lat], [5.32, 60.39]
    # what is drawn at a place; the library cannot say it for the whole globe
    drawn = """([p, layer]) => { const m = document.getElementById('guess-map').map; const { x, y } = m.project(p);
      return m.queryRenderedFeatures([[x - 8, y - 8], [x + 8, y + 8]], { layers: [layer] }).length; }"""
    tap_globe(page, *pin)
    page.locator("#guess-sure").click()
    page.wait_for_function(drawn, arg=[[lon, lat], "right"])
    page.wait_for_function(STILL, arg="#guess-map")
    assert page.evaluate(drawn, [pin, "pins"]) == 1 and page.evaluate(drawn, [town, "places"]) == (asked == "NO")
    end = town if asked == "NO" else page.evaluate("(p) => landShapes().then((l) => landGap(p[0], l.get(p[1]).rings).at)", [pin, asked])
    assert page.evaluate(drawn, [page.evaluate("([a, b]) => greatCircle(a, b, 48)[24]", [pin, end]), "ways"]) > 0
    panel = page.locator("#guess-panel").bounding_box()
    for at in (pin, [lon, lat]):
        x, y = on_globe(page, *at)
        assert panel["x"] + panel["width"] < x < page.viewport_size["width"] and 47 < y < page.viewport_size["height"], "in sight, and not under the panel"
    page.mouse.click(x, y)
    assert page.evaluate(drawn, [pin, "pins"]) == 1 and page.locator("#guess-sure").is_hidden(), "it is answered"
    page.locator("#guess-told button.do-it").click()
    page.wait_for_function(f"(a) => !({drawn})(a)", arg=[pin, "pins"])                       # the next one begins with nothing on it
    assert page.evaluate(drawn, [[lon, lat], "right"]) == 0
    assert_clean(page)


def test_beside_the_globe_is_no_answer(page, globe_site):  # noqa: F811
    globe(page, globe_site)
    box = page.locator("#guess-map").bounding_box()
    page.mouse.click(box["x"] + box["width"] - 12, box["y"] + box["height"] - 60)
    assert page.locator("#guess-sure").is_hidden()
    x, y = on_globe(page, 12, 30)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 200, y, steps=4)
    page.mouse.up()
    assert page.locator("#guess-sure").is_hidden(), "a drag turns it"
    assert page.evaluate("document.getElementById('guess-map').map.getCenter().lng") > 30


def test_the_globe_by_keyboard(page, globe_site):  # noqa: F811
    globe(page, globe_site)
    middle = "() => { const c = document.getElementById('guess-map').map.getCenter(); return [c.lng, c.lat]; }"
    page.locator("#guess-map").focus()
    first = page.evaluate(middle)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowUp")
    lon, lat = page.evaluate(middle)
    assert lon > first[0] + 3 and lat > first[1] + 3 and page.locator("#guess-sure").is_hidden()
    page.keyboard.press("Shift+ArrowRight")
    assert lon < page.evaluate(middle)[0] < lon + 3, "Shift turns it a little"
    page.keyboard.press("Enter")
    assert page.locator("#guess-sure").is_visible() and page.locator("#guess-told").is_hidden(), "the first Enter sets the pin"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert page.locator("#guess-told").is_hidden(), "the globe was turned: the pin moves to the new middle"
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for()
    kept = page.evaluate("JSON.parse(localStorage[Object.keys(localStorage).find((k) => k.includes('guess'))]).a")
    assert len(kept) == 1
    page.keyboard.press("Enter")
    page.locator("#guess-told").wait_for(state="hidden")
    assert page.evaluate("document.activeElement.id") == "guess-map"


def test_pictures_of_the_place(page, globe_site):  # noqa: F811
    """Three of them, the first one large; a press changes two. The answer plays from the first one's second."""
    globe(page, globe_site)
    shown = "() => [...document.querySelectorAll('#guess-picture img')].map((i) => i.getAttribute('src').split('_')[1])"
    assert page.evaluate(shown) == [f"{t}.jpg" for t in SECONDS]
    large, small = page.locator("#guess-picture > *").first.bounding_box(), page.locator("#guess-picture > *").nth(1).bounding_box()
    assert large["width"] > small["width"] * 1.9
    page.locator("#guess-picture button").nth(2).click()
    assert page.evaluate(shown) == [f"{SECONDS[n]}.jpg" for n in (2, 1, 0)]
    asked = {u.split("/")[-1] for u in page.log["requests"] if "/pictures/at/" in u}
    page.wait_for_load_state("networkidle")
    asked = {u.split("/")[-1] for u in page.log["requests"] if "/pictures/at/" in u}
    assert len(asked) == 6, "those of the next question are there in advance"
    yid, _ = question(page, globe_site)
    answer_globe(page, *FAR)
    assert page.locator("#guess-told a.guess-title").get_attribute("href").endswith(f"{yid}&t={SECONDS[0]}")
    assert page.locator("#guess-told a.guess-title").get_attribute("target") == "_blank", "the game stays where it is"
    assert page.locator("#guess-picture > *:visible").count() == 1
    assert_clean(page)


def test_a_press_shows_a_picture_across_the_whole_window(page, globe_site):  # noqa: F811
    globe(page, globe_site)
    large, whole = page.locator("#guess-picture > button").first, page.locator(".guess-whole")
    large.click()
    box, wide = whole.locator("img").bounding_box(), page.viewport_size
    assert box["width"] == min(wide["width"], wide["height"] * 16 / 9) and whole.locator("img").get_attribute("src").endswith(f"_{SECONDS[0]}.jpg")
    shown = lambda: (whole.locator("img").get_attribute("src").split("_")[1], whole.get_by_role("status").inner_text())  # noqa: E731
    page.keyboard.press("ArrowRight")
    assert shown() == (f"{SECONDS[1]}.jpg", "picture 2 of 3")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    assert shown() == (f"{SECONDS[2]}.jpg", "picture 3 of 3"), "round to the last"
    whole.get_by_role("button", name="The next picture").click()
    assert shown() == (f"{SECONDS[0]}.jpg", "picture 1 of 3")
    page.keyboard.press("Escape")
    whole.wait_for(state="detached")
    assert page.evaluate("document.activeElement === document.querySelector('#guess-picture > button')"), "the keyboard is where it was"
    page.locator("#guess-picture > button").nth(1).click()
    assert whole.count() == 0, "a small one takes the large place first"
    large.click()
    assert shown() == (f"{SECONDS[1]}.jpg", "picture 2 of 3")
    whole.locator("img").click()
    whole.wait_for(state="detached")
    assert page.locator("#guess-sure").is_hidden() and page.locator("#guess-told").is_hidden(), "no pin was set by it"
    assert_clean(page)


@pytest.mark.parametrize("width,height,large", [(1100, 800, 436), (1280, 720, 520), (1366, 650, 505), (1536, 730, 610), (1920, 950, 795), (2560, 1300, 795)])
def test_on_a_computer_the_pictures_are_as_large_as_the_screen_lets_them(browser, globe_site, width, height, large):  # noqa: F811
    """With three pictures, two and one, and after the answer: nothing of the panel lies below its edge."""
    ctx = browser.new_context(viewport={"width": width, "height": height})
    tab = ctx.new_page()
    globe(tab, globe_site)
    hidden = "() => { const p = document.getElementById('guess-panel'); return p.scrollHeight - p.clientHeight; }"
    first = tab.locator("#guess-picture > *").first
    box = first.bounding_box()
    assert box["width"] >= large and abs(box["width"] / box["height"] - 16 / 9) < .02 and tab.evaluate(hidden) <= 0
    assert tab.locator("#guess-map").bounding_box()["width"] - box["width"] > 540, "the globe keeps its room"
    for left in (2, 1):
        tab.evaluate("document.querySelector('#guess-picture > :last-child').remove()")
        assert tab.locator("#guess-picture > *").count() == left and tab.evaluate(hidden) <= 0
        assert first.bounding_box()["width"] >= large
    answer_globe(tab, *FAR)
    tab.locator("#guess-told a.guess-title").evaluate("(a) => { a.textContent = 'A long name of a stream '.repeat(4); }")
    assert tab.evaluate(hidden) <= 0
    ctx.close()


def test_a_browser_that_cannot_draw_the_globe_has_the_flat_map(page, globe_site):  # noqa: F811
    page.add_init_script("HTMLCanvasElement.prototype.getContext = () => null;")
    opened(page, globe_site)
    assert "Tap on the map" in page.inner_text("#guess-how") and set(page.evaluate("document.body.className").split()) == {"flat", "guessing"}
    _, code = question(page, globe_site)
    answer(page, *AT[code])
    assert page.inner_text("#guess-told .got b") == "100"
    assert not [u for u in page.log["requests"] if "/vendor/" in u or ".pmtiles" in u]
    assert_clean(page)


def test_no_number_of_the_result_lies_on_another(page, globe_site):  # noqa: F811
    """Three streams of one country: their numbers move apart, across a corner as well."""
    globe(page, globe_site)
    played(page)
    page.reload()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    over = page.evaluate("""() => { const all = [...document.querySelectorAll('#guess-world .number')].map((b) => b.getBoundingClientRect());
      return all.flatMap((a, i) => all.slice(0, i).map((b) => [Math.min(a.right, b.right) - Math.max(a.left, b.left), Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)]))
        .filter(([x, y]) => x > 0.5 && y > 0.5); }""")
    assert page.locator("#guess-world .number").count() == 10 and over == []


def test_a_screen_reader_can_play_the_globe(page, globe_site):  # noqa: F811
    found = {}
    globe(page, globe_site)
    told(page, found, "a question")
    answer_globe(page, *FAR)
    told(page, found, "an answer")
    played(page)
    page.reload()
    page.wait_for_function(STILL, arg="#guess-world .maplibregl-map")
    told(page, found, "the result")
    assert not found, json.dumps(found, indent=1)


# --- the second game: where exactly was it? (D-236) -------------------------------------------------

def with_exact(page, site):  # noqa: F811
    """The game of the site and a second one with the same streams, each in a town in the middle of its country. {id: place}"""
    placed = {}

    def change(g):
        g["exact"] = [[[q[0], q[1], *(q[2:3] or [[]]), list(AT[q[1]]), f"Middle of {NAMES[q[1]]}"] for q in ten] for ten in g["days"]]
        placed.update({str(q[0]): q[3] for ten in g["exact"] for q in ten})
        return g
    altered(page, site, "guess", change)
    return placed


def test_first_the_country_then_the_exact_place(page, globe_site):  # noqa: F811
    """Nothing but the result of the first one leads to the second (D-237), and both are there after a reload."""
    placed = with_exact(page, globe_site)
    globe(page, globe_site, path="guess.html?exact")
    assert page.inner_text("#guess-title") == "Which country is this?" and page.title().startswith("Which country is this?")
    assert page.inner_text("#guess-how").startswith("First the country, then the exact place. Tap the globe")
    assert page.locator('main a[href*="exact"]').count() == 0
    played(page, km=0)
    page.evaluate("() => { const k = kept('guess', null); delete k.a[Object.keys(k.a)[0]]; keep('guess', k); }")
    page.reload()
    page.wait_for_function(STILL, arg="#guess-map")
    assert page.inner_text("#guess-title") == "Which country is this?" and marks(page).count("good") == 9, "one is left"
    assert page.locator('main a[href*="exact"]').count() == 0
    played(page, km=0)
    page.goto(page.url.split("?")[0])
    page.reload()
    page.get_by_role("link", name="Now the exact place").click()
    page.wait_for_function(STILL, arg="#guess-map")
    assert page.inner_text("#guess-title") == "Where exactly was this?" and page.title().startswith("Where exactly was this?")
    assert "up to 25 km from the place it is 100 points" in page.inner_text("#guess-how")
    for n in range(10):
        lon, lat = placed[page.locator("#guess-picture img").first.get_attribute("data-v")]
        answer_globe(page, lon, lat + (0 if n < 8 else 1.2 if n == 8 else 40 if lat < 45 else -40))
        said = page.inner_text("#guess-told")
        far = re.search(r"([\d,]+) km away", said)           # a pixel of the whole globe is up to 20 km
        assert "Right there" in said if n < 8 else abs(int(far[1].replace(",", "")) - (133 if n == 8 else 4448)) < 40, said
        assert "It was Middle of " in said
        page.locator("#guess-told button.do-it").click()
    page.locator("#guess-end").wait_for()
    line = page.inner_text("#guess-line").split("\n")
    assert "where exactly was this? 1 February" in line[0] and line[2].startswith("100\U0001F3AF 100\U0001F3AF 100\U0001F3AF 8") and line[-1].endswith("guess.html?exact")
    score = page.inner_text("#guess-score")
    assert 880 <= int(score) <= 890 and marks(page) == ["good"] * 8 + ["near", "bad"]
    page.reload()
    page.locator("#guess-second").get_by_text("1,000 of 1,000 points").wait_for()
    assert page.inner_text("#guess-score") == score and page.locator("#guess-ten li strong").first.inner_text().startswith("Middle of ")
    page.get_by_role("link", name="Which country is this?").first.click()
    page.locator("#guess-second").get_by_text(f"{score} of 1,000 points").wait_for()
    assert page.inner_text("#guess-score") == "1,000"
    assert_clean(page)


def test_the_exact_place_on_the_flat_map_and_in_korean(page, guess_site):  # noqa: F811
    placed = with_exact(page, guess_site)
    page.add_init_script("localStorage.setItem('language', 'ko')")
    opened(page, guess_site)
    played(page)
    opened(page, guess_site, path="guess.html?exact")
    assert page.inner_text("#guess-title") == KO["Where exactly was this?"]
    lon, lat = placed[page.locator("#guess-picture img").first.get_attribute("data-v")]
    answer(page, lon, lat - 8)
    far = re.search(KO["{n} km away"].replace("{n}", r"(\d+)"), page.inner_text("#guess-told"))
    assert abs(int(far[1]) - 890) < 80, "a pixel of the flat map is 50 km"
    ring = page.evaluate("(p) => { const [x, y] = onFlat(p), c = document.querySelector('#guess-map circle.there'); return Math.hypot(x - c.getAttribute('cx'), y - c.getAttribute('cy')); }", [lon, lat])
    assert ring < 0.1 and page.locator("#guess-map .way").is_visible()
    assert_clean(page)


def test_an_archive_without_exact_places_has_the_first_game_only(page, guess_site):  # noqa: F811
    opened(page, guess_site, path="guess.html?exact")
    assert page.inner_text("#guess-title") == "Which country is this?" and "exact" not in page.inner_text("#guess-how")
    played(page)
    page.reload()
    page.locator("#guess-end").wait_for()
    assert page.locator("#guess-second").is_hidden()
    assert_clean(page)


# --- on a phone (D-237) -----------------------------------------------------------------------------

BOX = "(q) => { const r = document.querySelector(q).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }"
IN_THE_MIDDLE = """(q) => { const e = document.querySelector(q), r = e.getBoundingClientRect(), at = document.elementFromPoint((r.left + r.right) / 2, (r.top + r.bottom) / 2);
  return e.contains(at) ? "" : at.id || at.className || at.tagName; }"""


def phone(browser, site, width, height, text=100, lang="en", path="guess.html"):  # noqa: F811
    """The globe on a phone whose owner has set the size of the text to `text` percent."""
    ctx = browser.new_context(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True, locale="ko-KR" if lang == "ko" else "en-US")
    pg = ctx.new_page()
    pg.log = {"requests": [], "failed": [], "console": [], "errors": []}
    css = Path("site/app.css").read_text(encoding="utf-8") + f"html {{ text-size-adjust: {text}%; -webkit-text-size-adjust: {text}%; }}"
    pg.route("**/app.css", lambda r: r.fulfill(body=css, content_type="text/css"))
    if "exact" in path:
        with_exact(pg, site)
        globe(pg, site)
        played(pg)
    globe(pg, site, path=path)
    return pg


def tapped(page, lon, lat):  # noqa: F811
    turned_to(page, lon, lat)
    page.touchscreen.tap(*on_globe(page, lon, lat))
    page.locator("#guess-sure").wait_for()


@pytest.mark.parametrize("path", ["guess.html", "guess.html?exact"], ids=["country", "exact"])
@pytest.mark.parametrize("width,height,text,lang", [(360, 640, 100, "en"), (360, 640, 130, "ko"), (412, 781, 100, "ko"), (412, 781, 130, "en"), (430, 780, 100, "en"), (430, 780, 130, "ko")])
def test_on_a_phone_the_globe_has_the_room(browser, globe_site, width, height, text, lang, path):  # noqa: F811
    """Whatever the size of its text: one line on top, 60 % of the height for the globe, and nothing lies on a button."""
    pg = phone(browser, globe_site, width, height, text, lang, path)
    size, title = pg.evaluate("parseFloat(getComputedStyle(document.querySelector('#guess-title')).fontSize)"), pg.evaluate(BOX, "#guess-title")
    assert size == pytest.approx(16 * text / 100), "the browser makes the text as large as the phone says"
    assert title[3] - title[1] < size * 2, "the title is one line"
    assert pg.locator("header nav").is_hidden() and pg.evaluate(BOX, "header")[3] < 54
    ask, view = pg.evaluate(BOX, "#guess-ask"), pg.evaluate(BOX, "#guess-view")
    assert ask[1] - view[3] > height * 0.6, (view, ask)
    how = pg.evaluate(BOX, "#guess-how")
    assert how[3] - how[1] < 14 * 1.5 * text / 100 + 4 and how[0] >= 0 and how[2] <= width, "the hint is one line"
    tapped(pg, *FAR)
    assert pg.evaluate(BOX, "#guess-ask")[1] == pytest.approx(ask[1], abs=2.5) and pg.evaluate(BOX, "#guess-view")[3] == view[3], "nothing moves at the first touch"
    assert pg.evaluate(IN_THE_MIDDLE, "#guess-sure") == ""
    pg.locator("#guess-sure").tap()
    pg.locator("#guess-told").wait_for()
    card = pg.evaluate(BOX, "#guess-told")
    assert card[3] - card[1] <= (130 if text == 100 else 170) and card[3] <= pg.evaluate(BOX, "#guess-credit")[1] + 1, card
    for what in (".do-it", ".play", "a.guess-title"):
        assert pg.evaluate(IN_THE_MIDDLE, f"#guess-told {what}") == "", what
    assert pg.evaluate("[document.documentElement.scrollWidth, scrollY, document.documentElement.scrollHeight]") == [width, 0, height]
    pg.context.close()


def test_on_a_phone_the_pictures_make_room(browser, globe_site):  # noqa: F811
    """Large until a finger is on the globe, which stays where it is; a press on a small one shows that one large."""
    pg = phone(browser, globe_site, 412, 781)
    first, third = "#guess-picture > :first-child", "#guess-picture > :nth-child(3)"

    def tall(what):
        _, top, _, bottom = pg.evaluate(BOX, what)
        return round(bottom - top)
    assert tall(first) == 192 and pg.locator("#guess-larger").is_hidden()
    pg.locator(first).tap()
    whole = pg.locator(".guess-whole .whole-pane")
    assert whole.locator("img").bounding_box()["width"] == 824 and whole.evaluate("(p) => p.scrollLeft") == 206, "twice the screen, its middle first"
    pg.get_by_role("button", name="Close").tap()
    whole.wait_for(state="detached")
    assert tall(first) == 192
    was = on_globe(pg, *START)
    pg.touchscreen.tap(206, 640)                          # low on the globe or beside it
    assert tall(first) == tall(third) == 56 and on_globe(pg, *START) == was
    assert pg.locator("#guess-how").is_hidden()
    box = pg.evaluate(BOX, third)
    pg.touchscreen.tap((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    pg.wait_for_function("() => { const r = document.querySelector('#guess-picture > :nth-child(3)').getBoundingClientRect(); return r.height > 190 && r.left >= 0 && r.right <= innerWidth; }")
    tapped(pg, *FAR)
    assert tall(first) == 56
    pg.locator("#guess-sure").tap()
    pg.locator("#guess-told").wait_for()
    assert tall(third) == 56, "they can be looked at again beside the answer"
    pg.locator("#guess-told .do-it").tap()
    assert tall(first) == 192, "the next question"
    assert pg.log["errors"] == []
    pg.context.close()


def test_two_fingers_zoom_the_globe_and_never_the_page(browser, globe_site):  # noqa: F811
    """But a page that is zoomed can be made small again, and the result can be zoomed."""
    pg = phone(browser, globe_site, 412, 781)
    cdp = pg.context.new_cdp_session(pg)

    def fingers():
        return pg.evaluate("getComputedStyle(document.body).touchAction")

    def zoomed(n):
        cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": n})
        pg.wait_for_function("(n) => Math.abs(visualViewport.scale - n) < 0.01 && document.body.classList.contains('page-zoomed') === n > 1", arg=n)
    assert fingers() == "pan-x pan-y"
    zoomed(1.7)
    assert fingers() == "auto"
    zoomed(1)
    assert fingers() == "pan-x pan-y"
    played(pg)
    pg.reload()
    pg.locator("#guess-end").wait_for()
    assert fingers() == "auto" and pg.locator("header nav").is_visible()
    pg.context.close()
