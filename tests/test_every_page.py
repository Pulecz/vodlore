"""T-084: what nobody looks at until it breaks. Every page with a file that does not come, with
nothing in it, by keyboard only, and read by an accessibility checker (axe-core, D-128)."""

import json
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from tests.test_browser import _served, assert_clean, browser, page, told_site, trip_site, wizard  # noqa: F401  (fixtures)
from vodlore import archive, db, export, indexer

pytestmark = pytest.mark.browser
AXE = Path(__file__).parent / "vendor/axe.min.js"
PLAIN = ["index.html", "words.html", "map.html", "stats.html", "trip.html", "moments.html", "year.html", "guess.html", "country.html", "team.html", "help.html", "ideas.html", "news.html", "stream.html"]
PAGES = ["index.html", "words.html", "words.html?q=ferry", "words.html?q=ferry+world", "map.html", "map.html?c=loop", "map.html?v=countries",
         "year.html", "trip.html", "trip.html?c=loop", "moments.html", "year.html?y=2025", "guess.html", "country.html", "country.html?c=KR", "country.html?c=GL", "team.html", "help.html", "ideas.html", "news.html", "stream.html", "stream.html?v=1", "stream.html?v=2&t=3"]
SHOWN = [*PAGES, "year.html?y=2025&show=1"]        # a show has no page around it to go through by keyboard
SETTLED = "document.documentElement.dataset.ready !== undefined && (!document.getElementById('help') || document.querySelector('#help .manual-part'))"        # the manual is drawn after its list was read
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


@pytest.fixture(scope="module")
def bare_site(tmp_path_factory):
    """An archive on its first day: no stream at all."""
    root = archive.init_archive(tmp_path_factory.mktemp("arch") / "arch", fts=False)
    conn, cfg = db.connect(root / "archive.db"), archive.Config()
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def mute_site(tmp_path_factory):
    """Streams, none of them with a word, a day or a name."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    for table in ("tokens", "postings"):
        conn.execute(f"DELETE FROM {table}")
    conn.execute("UPDATE words SET total=0")
    conn.execute("UPDATE videos SET title=NULL, stream_date=NULL, duration=NULL, subs_path=NULL, subs_status='none'")
    conn.commit()
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def quiet(pg):
    pg.wait_for_function(f"() => {SETTLED}")          # as a function: a string is refused where a page forbids eval
    pg.wait_for_load_state("networkidle")


@pytest.mark.parametrize("path", SHOWN)
def test_a_file_that_does_not_come_is_named(page, told_site, path):  # noqa: F811
    page.goto(f"{told_site['url']}/{path}")
    quiet(page)
    files = sorted({u.split("/data/")[1] for u in page.log["requests"] if "/data/" in u and u.endswith("json")})
    assert len(files) >= 3
    refused = {}
    page.route("**/data/**", lambda route: (refused[route.request.url.split("/data/")[1]](route)
                                            if route.request.url.split("/data/")[1] in refused else route.continue_()))
    for n, name in enumerate(files):
        refused = {name: [lambda r: r.abort(), lambda r: r.fulfill(status=503), lambda r: r.fulfill(body="[1, 2")][n % 3]}
        page.goto(f"{told_site['url']}/{path}")
        page.wait_for_function("(name) => document.body.innerText.includes(name)", arg=name if n % 3 else "Quick maintenance, brb")      # no answer at all: it waits (D-262)
        assert page.locator("header nav a").first.is_visible() and page.inner_text("#site-title") != "\u2026", name


def test_the_alert_says_what_and_tries_again(page, told_site):  # noqa: F811
    page.route("**/data/stats.json", lambda r: r.fulfill(status=404))
    page.goto(told_site["url"] + "/year.html")
    alert = page.get_by_role("alert")
    alert.wait_for()
    assert alert.inner_text() == "A part of this page did not load: stats.json: not there. Try again"
    page.unroute("**/data/stats.json")
    alert.get_by_role("button", name="Try again").click()
    page.locator(".records li").first.wait_for()
    assert alert.count() == 0
    page.route("**/wordlib.js", lambda r: r.fulfill(status=404))
    page.goto(told_site["url"] + "/year.html")
    alert.wait_for()
    assert "wordlib.js: not there" in alert.inner_text() and alert.count() == 1, "the first one is the cause"


def test_somebody_elses_script_is_not_our_failure(page, told_site):  # noqa: F811
    page.goto(told_site["url"] + "/year.html")
    page.locator(".records li").first.wait_for()
    page.evaluate("window.dispatchEvent(new ErrorEvent('error', { message: 'x', error: new Error('x'), filename: 'chrome-extension://a/b.js' }))")
    page.evaluate("window.dispatchEvent(new ErrorEvent('error', { message: 'ResizeObserver loop' }))")
    assert page.get_by_role("alert").count() == 0


@pytest.mark.parametrize("path", PLAIN)
@pytest.mark.parametrize("kind", ["bare_site", "mute_site"])
def test_a_page_with_nothing_on_it_says_so(page, request, kind, path):  # noqa: F811
    site = request.getfixturevalue(kind)
    page.goto(f"{site['url']}/{path}")
    quiet(page)
    said = page.evaluate("[...document.querySelectorAll('main, #asked')].map((m) => m.innerText).join(' ')")
    for word in ("NaN", "null", "undefined", "Infinity"):
        assert word not in said, said
    wanted = {"index.html": "No streams here yet." if kind == "bare_site" else "3 videos", "words.html": "No words yet",
              "map.html": "No trip has a route yet.", "stats.html": "streams",
              "trip.html": "No trips yet.", "moments.html": "No moments chosen yet.", "year.html": "No stream here has a day yet.",
              "guess.html": "There is no game here", "country.html": "No country is noted in this archive yet.", "team.html": "This site takes nothing that somebody sends.", "help.html": "Everything here leads back to the video", "ideas.html": "This site has no list of ideas.", "news.html": "Nothing is written here yet.", "stream.html": "Choose a stream from the list."}[path]
    assert wanted in said, said
    assert_clean(page)


def test_a_filter_that_finds_nothing_says_so(page, told_site):  # noqa: F811
    page.goto(told_site["url"] + "/index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.locator("#none").is_hidden()
    page.fill("#f-title", "no such stream")
    page.get_by_text("No title and no chapter has it.").wait_for()
    page.get_by_role("button", name="Clear filters").click()
    page.locator("#videos > li").first.wait_for()
    page.goto(told_site["url"] + "/index.html?y=2023&c=loop")        # the box offers no such pair
    page.get_by_text("No stream fits these filters.").wait_for()
    page.get_by_role("button", name="Clear filters").click()
    page.locator("#videos > li").first.wait_for()
    assert page.locator("#none").is_hidden()


HERE = """() => {
  const e = document.activeElement;
  if (!e || e === document.body) return null;
  e.dataset.seen = 1;
  const r = e.getBoundingClientRect();      // the ring may stand around the whole field, button included
  return { what: e.outerHTML.slice(0, 120), size: Math.min(r.width, r.height), top: r.top, bottom: r.bottom,
    ring: [e, e.closest('form')].some((x) => x && getComputedStyle(x).outlineStyle !== 'none' && parseFloat(getComputedStyle(x).outlineWidth) >= 1), tall: innerHeight };
}"""
MISSED = """() => [...document.querySelectorAll('a[href], button, input, select, summary, [tabindex="0"]')]
  .filter((e) => e.tabIndex >= 0 && !e.disabled && !e.dataset.seen && e.checkVisibility({ visibilityProperty: true }))
  .map((e) => e.outerHTML.slice(0, 120))"""


def test_the_manual_is_not_drawn_again_under_the_focus(page, told_site):  # noqa: F811
    """An address with another end, like that of "Skip to the content", drew it anew, and the keyboard began from the top."""
    page.goto(told_site["url"] + "/help.html")
    quiet(page)
    page.evaluate("document.querySelector('.manual-part').dataset.same = 1; addEventListener('hashchange', () => { window.went = location.hash; })")
    page.locator(".to-content").press("Enter")
    page.wait_for_function("window.went === '#help'")
    assert page.locator(".manual-part[data-same]").count() == 1
    page.locator("#readers button").nth(1).click()
    assert page.locator(".manual-part[data-same]").count() == 0 and page.locator("#readers button").nth(1).get_attribute("aria-pressed") == "true"


@pytest.mark.parametrize("path", PAGES)
def test_every_page_works_by_keyboard(page, told_site, path):  # noqa: F811
    page.goto(f"{told_site['url']}/{path}")
    quiet(page)
    page.evaluate("document.activeElement.blur(); getSelection().removeAllRanges()")
    page.evaluate("document.querySelector('.to-content').focus()")
    first = page.evaluate(HERE)
    assert "Skip to the content" in first["what"] and first["size"] > 10, first
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    assert page.evaluate("Boolean(document.activeElement.closest('#home, #words, #map-page, #stats, #trip-page, #moments, #year-page, #guess-page, #country-page, #help, #ideas-page, #stream, footer')"
                         " || document.activeElement === document.body)"), page.evaluate(HERE)
    page.evaluate("document.querySelector('.to-content').focus()")
    for _ in range(400):
        page.keyboard.press("Tab")
        at = page.evaluate(HERE)
        if at is None or "Skip to the content" in at["what"]:
            break
        assert at["ring"] and (at["size"] >= 8 or "hm-cell" in at["what"] and at["bottom"] - at["top"] == 24), at    # a week is narrow and tall
        assert at["bottom"] > 0 and at["top"] < at["tall"], at
    else:
        raise AssertionError(f"the keyboard is caught at {at}")
    assert page.evaluate(MISSED) == []


def told(page, found, where):  # noqa: F811
    """What the checker has against the page as it stands, in both themes."""
    if not page.evaluate("Boolean(window.axe)"):
        page.evaluate(AXE.read_text(encoding="utf-8"))           # not as a tag: the wizard allows no script but its own
    for theme in ("dark", "light"):
        page.evaluate("(t) => { localStorage.setItem('theme', t); if (window.applyTheme) applyTheme(); else document.documentElement.dataset.theme = t; }", theme)
        for v in page.evaluate("async (tags) => (await axe.run(document, { runOnly: tags })).violations", RULES):
            found.setdefault(v["id"], (v["help"], where, theme, [n["html"][:160] + " | " + n["failureSummary"][-200:] for n in v["nodes"][:4]]))


@pytest.mark.parametrize("path", SHOWN)
def test_a_screen_reader_can_use_it(page, told_site, path):  # noqa: F811
    found = {}
    for width in (1440, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(f"{told_site['url']}/{path}")
        quiet(page)
        told(page, found, width)
    assert not found, json.dumps(found, indent=1)


def test_a_screen_reader_can_use_what_opens(page, told_site, trip_site):  # noqa: F811
    found = {}
    page.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<title>player</title>", content_type="text/html"))
    page.goto(told_site["url"] + "/index.html")
    page.locator(".n-chapters").first.click()
    page.locator(".chapters button").first.click()
    page.locator(".player iframe").wait_for()
    told(page, found, "the player")
    page.goto(told_site["url"] + "/moments.html")
    page.get_by_role("button", name="Random moment").click()
    page.get_by_role("button", name="Another one").wait_for()
    told(page, found, "a random moment")
    page.goto(trip_site["url"] + "/map.html?c=trip1")
    page.locator("#days .moments .link").first.click()
    page.locator(".place").wait_for()
    told(page, found, "a place on the map")
    for answer, line in (lambda r: r.fulfill(status=503), "alert"), (lambda r: r.abort(), "status"):
        page.route("**/data/titles.json", answer)
        page.goto(told_site["url"] + "/index.html")
        page.locator(f"#failure, #queue[role={line}]").wait_for()
        told(page, found, line)
    assert not found, json.dumps(found, indent=1)


def test_a_screen_reader_can_set_it_up(page, wizard):  # noqa: F811
    found, seen = {}, []
    told(page, found, "the start")
    page.get_by_role("button", name="Start setup").click()
    for _ in range(6):
        page.wait_for_function("(old) => document.querySelector('h1').textContent !== old", arg=seen[-1] if seen else "Set up your archive")
        seen.append(page.inner_text("h1"))
        told(page, found, seen[-1])
        page.get_by_role("button", name="Skip this step").click()
    page.wait_for_function("(old) => document.querySelector('h1').textContent !== old", arg=seen[-1])
    told(page, found, "the end")
    assert len(set(seen)) == 6 and not found, json.dumps(found, indent=1)
