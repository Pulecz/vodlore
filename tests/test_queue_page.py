"""The queue of a page for its data files (T-111, D-158): six at a time, wait on a 429, stop on a closed site.
A route answers in the place of the full server; `Retry-After: 1` keeps the waits short."""

import json
import re
import time
from pathlib import Path

import pytest

from tests.helpers import raster_pmtiles
from tests.test_browser import (  # noqa: F401  (fixtures)
    TIMEOUT_MS,
    browser,
    goto,
    map_ready,
    on_screen,
    page,
    photo_site,
    pixel,
    setting,
    told_site,
)

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
LINE = "Many people are here right now. You are in the queue, this page goes on by itself."
CLOSED = "Closed for the moment. Please come back later."
DATA = re.compile(r"/(data|lang)/.*\.(json|geojson|pmtiles)$")


class Full:
    """Answers `code` while `refuses(url, times asked before)` says so. Keeps when each file was asked for."""

    def __init__(self, page, refuses, code=429, wait="1"):  # noqa: F811
        self.asked, self.refused = [], []
        self.refuses, self.code, self.wait = refuses, code, wait
        page.route(DATA, self)

    def __call__(self, route):
        url = route.request.url
        before = sum(u == url for _, u in self.asked)
        self.asked.append((time.monotonic(), url))
        if self.refuses(url, before):
            self.refused.append((time.monotonic(), url))
            return route.fulfill(status=self.code, headers={"Retry-After": self.wait} if self.wait else {})
        return route.continue_()

    def names(self):
        return [u.rsplit("/", 1)[1] for _, u in self.asked]


def test_at_most_six_files_are_under_way(page, told_site):  # noqa: F811
    held = []
    page.route(DATA, lambda r: held.append(r))
    page.goto(told_site["url"] + "/index.html")
    page.wait_for_function("queue.running > 0")
    page.evaluate("() => { for (let i = 0; i < 9; i++) loadData(`words/none${i}.json`, null).then(() => { window.got = (window.got || 0) + 1; }); }")
    page.wait_for_function("queue.running === 6 && queue.jobs.length > 0")
    left = page.evaluate("queue.jobs.length")
    page.evaluate("fetch('stats.html').then((r) => r.status)")                    # a round trip: whatever else was asked for is here by now
    assert len(held) == 6
    held[0].continue_()
    page.wait_for_function("(n) => queue.jobs.length < n", arg=left)
    page.wait_for_function("queue.running === 6")
    page.evaluate("fetch('stats.html').then((r) => r.status)")
    assert len(held) == 7, "one came, one more was asked for"
    for route in held[1:]:
        route.continue_()
    page.unroute(DATA)
    page.wait_for_function("window.got === 9 && !queue.jobs.length")


@pytest.mark.parametrize("path, there", [("index.html", "#videos > li"), ("year.html", ".records li"), ("words.html", "#before h2"),
                                         ("trip.html", ".trip-card")])
def test_the_page_waits_says_so_and_goes_on(page, told_site, path, there):  # noqa: F811
    full = Full(page, lambda url, before: before < 2)
    page.goto(f"{told_site['url']}/{path}")
    line = page.locator("#queue")
    line.wait_for()
    assert line.inner_text() == LINE and line.get_attribute("role") == "status"
    assert page.inner_text("#site-title") != "\u2026"
    page.locator(there).first.wait_for()
    page.wait_for_function("queue.refused === 0 && !queue.running && !queue.jobs.length")
    assert line.count() == 0 and page.get_by_role("alert").count() == 0
    assert len(full.refused) >= 6


def test_a_pause_is_for_the_whole_page_and_the_oldest_goes_first(page, told_site):  # noqa: F811
    full = Full(page, lambda url, before: url.endswith("/meta.json") and before == 0)
    page.goto(told_site["url"] + "/index.html")
    page.locator("#queue").wait_for()
    page.evaluate("() => { loadData('words/top.json', null); }")       # somebody presses something meanwhile
    page.locator("#videos > li").first.wait_for()
    refused = full.refused[0][0]
    later = [(t - refused, u.rsplit("/", 1)[1]) for t, u in full.asked if t > refused]
    pause = [t for t, _ in later if t > 0.3]                # those before it were under way with the refused one
    assert later and pause and min(pause) >= 0.75, later
    assert next(name for t, name in later if t > 0.3) == "meta.json", later


def test_a_refused_file_goes_before_those_that_were_asked_for_later(page, told_site):  # noqa: F811
    page.goto(told_site["url"] + "/year.html")
    page.locator(".records li").first.wait_for()
    page.wait_for_function("!queue.running && !queue.jobs.length")
    asked, held = [], []

    def answer(route):
        name = route.request.url.rsplit("/", 1)[1]
        asked.append(name)
        if asked == ["q0.json"]:
            route.fulfill(status=429, headers={"Retry-After": "1"})
        elif len(asked) <= 6:
            held.append(route)                              # they take their time, so three more wait behind them
        else:
            route.fulfill(json=[])
    page.route("**/data/q*.json", answer)
    page.evaluate("() => { window.all = Promise.all([...Array(9).keys()].map((i) => loadData(`q${i}.json`))); }")
    page.wait_for_function("queue.until > 0 && queue.running === 5")
    for route in held:
        route.fulfill(json=[])
    page.evaluate("window.all.then((a) => a.length)")
    assert asked == [f"q{i}.json" for i in (0, 1, 2, 3, 4, 5, 0, 6, 7, 8)]


def test_who_has_waited_longer_asks_more_often(page, told_site):  # noqa: F811
    page.goto(told_site["url"] + "/year.html")
    ask = "([been, said, dice]) => queuePause(been, said, dice)"
    for (been, said, dice), seconds in {(0, 3, 0.5): 3, (5.9, 3, 0): 2.4, (5.9, 3, 1): 3.6, (6, 3, 0.5): 2, (14.9, 3, 0.5): 2, (15, 3, 0.5): 1,
                                        (400, 3, 1): 1.2, (0, 0, 0.5): 3, (0, 9999, 0.5): 60, (20, 0.5, 0.5): 0.5}.items():
        assert page.evaluate(ask, [been, said, dice]) == pytest.approx(seconds), (been, said, dice)
    assert page.evaluate("queuePause(0, Number('Wed, 21 Oct 2026 07:28:00 GMT'), 0.5)") == pytest.approx(3), "a date is no number"


@pytest.mark.parametrize("path", ["index.html", "map.html"])
def test_a_closed_site_says_so_and_asks_no_more(page, told_site, path):  # noqa: F811
    full = Full(page, lambda url, before: True, code=503, wait="600")
    page.goto(f"{told_site['url']}/{path}")
    line = page.locator("#queue")
    line.wait_for()
    assert line.inner_text() == CLOSED and page.inner_text("#site-title") != "\u2026"
    page.wait_for_function("queue.running === 0")
    asked = len(full.asked)
    assert asked <= 6
    said = page.evaluate("loadData('videos.json').catch((e) => e.message)")
    page.evaluate("fetch('stats.html').then((r) => r.status)")
    assert said == CLOSED and len(full.asked) == asked
    assert page.get_by_role("alert").count() == 0, "it is no failure"


def test_a_broken_server_is_still_a_failure(page, told_site):  # noqa: F811
    Full(page, lambda url, before: url.endswith("/stats.json"), code=503, wait="")
    page.goto(told_site["url"] + "/year.html")
    alert = page.get_by_role("alert")
    alert.wait_for()
    assert "stats.json: 503" in alert.inner_text() and page.locator("#queue").count() == 0


def test_the_language_file_waits_too_and_nobody_sees_an_empty_page(browser, told_site):  # noqa: F811
    ctx = browser.new_context(locale="ko-KR")
    pg = ctx.new_page()
    pg.set_default_timeout(TIMEOUT_MS)
    Full(pg, lambda url, before: url.endswith("/lang/ko.json") and before == 0 or url.endswith("/meta.json") and before == 0)
    pg.goto(told_site["url"] + "/index.html")
    line = pg.locator("#queue")
    line.wait_for()                                         # visible, though the words of the page are not here yet
    assert line.inner_text() == LINE
    pg.wait_for_function("(t) => { const q = document.getElementById('queue'); return q && q.textContent === t; }", arg=KO[LINE])
    pg.locator("#videos > li").first.wait_for()
    assert pg.locator("nav a").first.inner_text() == KO["Streams"] and line.count() == 0
    ctx.close()


def test_a_map_gets_its_tiles_after_a_wait(page, photo_site):  # noqa: F811
    full = Full(page, lambda url, before: url.endswith(".pmtiles") and before < 2)
    goto(page, photo_site, "map.html?c=trip1")
    page.locator("#days h2").wait_for()
    setting(page, "Satellite")
    page.locator("#queue").wait_for()
    page.wait_for_function("queue.refused === 0 && !queue.until && !queue.running")
    map_ready(page)
    assert pixel(page, *on_screen(page, 16.05, 48.12)) == (20, 140, 60)
    assert page.locator("#queue").count() == 0 and len(full.refused) == 2


def test_a_tile_that_nobody_waits_for_leaves_the_queue(page, told_site):  # noqa: F811
    Full(page, lambda url, before: url.endswith("/a.json") and before == 0)
    page.goto(told_site["url"] + "/year.html")
    page.locator(".records li").first.wait_for()
    page.wait_for_function("!queue.running && !queue.jobs.length")
    said = page.evaluate("""async () => {
      const gone = new AbortController();
      const lost = askData("data/a.json", { signal: gone.signal }).catch((e) => e.name);
      while (!queue.until) await new Promise(requestAnimationFrame);
      const shown = !!document.getElementById("queue");
      gone.abort();
      return [shown, await lost, queue.jobs.length, queue.refused, !!document.getElementById("queue")];
    }""")
    assert said == [True, "AbortError", 0, 0, False]


def test_a_server_without_ranges_is_named_and_not_read_whole(page, photo_site):  # noqa: F811
    page.route("**/*.pmtiles", lambda r: r.fulfill(status=200, body=b"x" * 40_000, content_type="application/octet-stream"))
    goto(page, photo_site, "map.html?c=trip1")
    page.locator("#days h2").wait_for()
    setting(page, "Satellite")
    page.wait_for_function("queue.running === 0")
    said = page.evaluate("new QueuedTiles(DATA + 'tiles/x.pmtiles').getBytes(0, 16384).catch((e) => e.message)")
    assert said == "the web server sends whole files only, no ranges"


@pytest.mark.parametrize("way", ["the whole file", "broken off"])
def test_a_map_that_was_replaced_under_an_open_page_is_drawn_again(page, photo_site, way):  # noqa: F811
    """What a server does then: a browser that keeps pieces gets all of the new file, or its answer breaks off."""
    old, new, asked = raster_pmtiles((20, 140, 60)), raster_pmtiles((200, 30, 30)), []

    def piece(route, file, mark):
        first, last = map(int, route.request.headers["range"].removeprefix("bytes=").split("-"))
        route.fulfill(status=206, body=file[first:last + 1], headers={"Etag": mark})

    def replaced(route):
        asked.append(1)
        if len(asked) > 1:
            piece(route, new, '"new"')
        elif way == "broken off":
            route.abort()
        else:
            route.fulfill(status=200, body=new, headers={"Etag": '"new"'})
    page.route("**/*.pmtiles", lambda route: piece(route, old, '"old"'))
    goto(page, photo_site, "map.html?c=trip1")
    page.locator("#days h2").wait_for()
    setting(page, "Satellite")
    page.wait_for_function("document.getElementById('map').map.getLayer('photo')")
    map_ready(page)
    assert pixel(page, *on_screen(page, 16.05, 48.12)) == (20, 140, 60)
    page.route("**/*.pmtiles", replaced)
    page.evaluate("""() => {
      const ask = window.fetch;
      window.kept = [];
      window.fetch = (url, how) => { if (String(url).endsWith(".pmtiles")) kept.push(how.cache); return ask(url, how); };
      document.getElementById("map").map.refreshTiles("photo");
    }""")
    page.wait_for_function("(n) => kept.length >= n && !queue.running", arg=3)
    map_ready(page)
    assert pixel(page, *on_screen(page, 16.05, 48.12)) == (200, 30, 30)
    assert page.evaluate("kept[0]") == "default" and page.evaluate("[...new Set(kept.slice(1))]") == ["reload"], "nothing kept of the old file is used again"


def test_a_tile_file_that_changed_under_the_page_is_read_anew(page, photo_site):  # noqa: F811
    tags = iter(['"one"', '"two"', '"two"'])

    def answer(route):
        route.fulfill(status=206, body=b"abc", headers={"Etag": next(tags), "Content-Length": "3"})
    page.route("**/x.pmtiles", answer)
    goto(page, photo_site, "map.html?c=trip1")
    said = page.evaluate("""async () => {
      tileFile("y.pmtiles");                             // the first file brings the class
      const file = new QueuedTiles(DATA + "tiles/x.pmtiles"), out = [];
      out.push((await file.getBytes(0, 3)).etag);
      out.push(await file.getBytes(0, 3, undefined, '"one"').catch((e) => e instanceof pmtiles.EtagMismatch && file.mustReload));
      out.push((await file.getBytes(0, 3, undefined, undefined)).etag);
      return out;
    }""")
    assert said == ['"one"', True, '"two"']


# --- a server that is away (D-262) -----------------------------------------------------------

AWAY = "Quick maintenance, brb in a few. No need to reload."


class Gone:
    """While `what` is set, its files get a 502, as nginx says it, or no answer at all (`cut`)."""

    def __init__(self, page, what, cut=False):  # noqa: F811
        self.what, self.cut, self.n = what, cut, 0
        page.route("**/*", self)

    def __call__(self, route):
        if not self.what or not re.search(self.what, route.request.url):
            return route.continue_()
        self.n += 1
        return route.abort("connectionrefused") if self.cut else route.fulfill(status=502, content_type="text/html", body="<h1>502 Bad Gateway</h1>")


@pytest.mark.parametrize("file, cut", [("/stream.js$", False), ("/say.js$", False), ("/app.css$", False), ("/data/videos.json$", False), ("/data/videos.json$", True)])
def test_a_page_that_came_without_a_file_goes_on_by_itself(page, told_site, file, cut):  # noqa: F811
    gone = Gone(page, file, cut)
    page.goto(told_site["url"] + "/stream.html?v=1", wait_until="commit")
    page.locator("#queue").wait_for()
    assert page.locator("#queue").inner_text() == AWAY and page.locator("#failure").count() == 0
    gone.what = None
    # one question: the page loads itself again, so between two of them it can be another page that has no header yet
    page.wait_for_function("() => { const h = document.querySelector('header'), t = document.querySelector('#stream-title'); "
                           "return h && t && t.textContent && !document.getElementById('queue') && getComputedStyle(h).display === 'flex'; }", timeout=TIMEOUT_MS)
    assert page.locator("#failure").count() == 0


def test_a_press_while_the_server_is_away_goes_on_by_itself(page, told_site):  # noqa: F811
    goto(page, told_site, "stream.html?v=1")
    page.set_viewport_size({"width": 390, "height": 700})
    page.evaluate("window.still = 'here'; scrollTo(0, document.body.scrollHeight)")
    gone = Gone(page, ".")
    page.evaluate("() => { loadLater('about.js').then(() => { window.came = true; }); }")
    page.locator("#queue").wait_for()
    top = page.locator("#queue").bounding_box()["y"]
    assert 0 <= top < 100, "somebody far down the page sees it, too"
    gone.what = None
    page.wait_for_function("window.came && !document.getElementById('queue')", timeout=TIMEOUT_MS)
    assert page.evaluate("window.still") == "here", "the page was not loaded again: a text that somebody writes stays"


def test_after_ten_minutes_it_says_so_and_a_button_asks_at_once(page, told_site):  # noqa: F811
    page.clock.install()
    gone = Gone(page, "/data/videos.json$")
    page.goto(told_site["url"] + "/stream.html?v=1", wait_until="commit")
    page.locator("#queue").wait_for()
    page.evaluate("queue.since -= 700")
    page.clock.run_for(60_000)
    page.locator("#queue", has_text="Still not back, sorry!").wait_for()
    n, gone.what = gone.n, None
    page.get_by_role("button", name="Try now").click()
    page.wait_for_function("!document.getElementById('queue')", timeout=TIMEOUT_MS)
    assert gone.n == n


def test_a_file_that_comes_and_still_does_not_run_is_no_reason_to_go_round_for_ever(page, told_site):  # noqa: F811
    loads = []
    page.on("framenavigated", lambda f: loads.append(f.url))
    page.route("**/stream.js", lambda r: r.abort() if r.request.resource_type == "script" else r.continue_())        # a blocker of the browser
    page.goto(told_site["url"] + "/stream.html?v=1", wait_until="commit")
    page.locator("#failure", has_text="stream.js: not there").wait_for()
    assert len(loads) == 2, "once more, and then it says so"


def test_what_is_sent_is_not_sent_twice(page, told_site):  # noqa: F811
    goto(page, told_site, "stream.html?v=1")
    gone = Gone(page, "/team/")
    assert page.evaluate("askData('team/send', { method: 'POST', body: '{}' }).then((r) => r.status)") == 502
    assert gone.n == 1 and page.locator("#queue").count() == 0
