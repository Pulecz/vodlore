"""Real-browser site tests (playwright + chromium) against a served export.

The deno tests cover wordlib's pure helpers; nothing before this drove the
actual pages. These pin the site-side contracts from CLAUDE.md in a browser:
zero third-party requests (the GDPR no-banner posture), no vendor string in
anything served (white-label), on-page counts == DB counts (CLI==page), the
`?q= &y= &c= &l=` permalink API. Run: `make test-browser`; `make test` skips the
`browser` marker. The gate drives the system Chromium (D-053), starts only when
nobody measures on this machine (D-054), reaches no host but loopback (D-055), and
fails, never skips, when any of that is missing (D-056).
"""

import random, contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zlib
from urllib.parse import urlparse

import pytest

from tests.helpers import A, B, C, german_archive, give_pictures, make_clip, raster_pmtiles, script, seed_archive, tick_all, write_srt
from tests.test_geo import TRIP_GPX, write
from vodlore import clips, export, geo, indexer, moments, places, recap, report, satellite, setup, subs, tiles, tokens

pytestmark = pytest.mark.browser
VENDOR = ("vodlore", "wayword")
SYSTEM_CHROMIUM = "/usr/lib/chromium/chromium"  # Arch's binary, no launcher flags (D-053)
busy = script("busy")
MARKER_ENV = busy.MARKER_ENV
MARKER_WAIT = 600    # seconds for what another project measures
LOOPBACK_BYPASS = "localhost,127.0.0.0/8,[::1]"
TIMEOUT_MS = 10_000  # a broken page fails in 10 s, not in 30


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@contextlib.contextmanager
def _served(root, conn, cfg):
    """`vodlore serve` on an exported archive, in a subprocess, until the block ends. Another test can take the free port
    before the server has it: then the server ends, and the next one gets another port."""
    def start():
        port = _free_port()
        return f"http://127.0.0.1:{port}", subprocess.Popen([sys.executable, "-m", "vodlore.cli", "-C", str(root), "serve", "--port", str(port)],
                                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url, proc = start()
    try:
        until, ended = time.monotonic() + 60, 0
        while True:  # each try waits on the server's own answer
            try:
                urllib.request.urlopen(url + "/index.html", timeout=5)
                if proc.poll() is None:
                    break
            except OSError:
                pass
            if proc.poll() is not None:
                ended += 1
                if ended == 3:
                    raise RuntimeError(f"vodlore serve ended with {proc.returncode}, three times")
                url, proc = start()
            elif time.monotonic() > until:
                raise RuntimeError("vodlore serve gave no answer for a minute")
            time.sleep(0.1)
        yield {"url": url, "conn": conn, "cfg": cfg, "root": root}
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        conn.close()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """Exported 3-video archive served by `vodlore serve` in a subprocess."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def split_site(tmp_path_factory):
    """The seed plus a Korean video, exported with every index shard split (defect
    D14 was latent until a shard passed 1 MB)."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    write_srt(root / "data" / "subs" / "H0000000000.ko-orig.srt",
              [(1, "안녕 가다 x")])
    conn.execute("INSERT INTO videos (youtube_id, stream_date, subs_path, subs_status) "
                 "VALUES ('H0000000000','2024-05-01',"
                 "'data/subs/H0000000000.ko-orig.srt','fetched')")
    (root / "data/heard").mkdir()            # B has its words from `vodlore listen` (D-133)
    (root / f"data/subs/{B}.en.srt").rename(root / f"data/heard/{B}.en.srt")
    conn.execute("UPDATE videos SET subs_path=? WHERE youtube_id=?", (f"data/heard/{B}.en.srt", B))
    conn.commit()
    indexer.index(conn, cfg, root, now=1_700_000_000)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(export, "SHARD_SPLIT", 0)
        export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def talk_site(tmp_path_factory):
    """45 streams over three years in which the same few words come in every order."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    conn.execute("UPDATE videos SET stream_date='2021-01-01'")
    rnd = random.Random(45)
    parts = ["the end of the road", "it is what it is", "the end of", "road", "what the hell", "hell no", "it is", "of the road trip"]
    for i in range(45):
        yid, t, cues = f"T{i:010d}", 0, []
        for word in " ".join(rnd.choice(parts) for _ in range(14)).split():
            t += rnd.choice([1, 1, 1, 1, 7])
            cues.append((t, word))
        write_srt(root / "data" / "subs" / f"{yid}.en.srt", cues)
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_path, subs_status) VALUES (?,?,3600,?,?,'fetched')",
                     (yid, f"talk {i}", f"{2022 + i // 15}-03-{i % 15 + 1:02d}", f"data/subs/{yid}.en.srt"))
    give_pictures(root, *(f"T{i:010d}" for i in range(1, 45)))        # all but the oldest
    conn.commit()
    indexer.index(conn, cfg, root, now=1_700_000_000)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def hot_site(tmp_path_factory):
    """A word above the 2000-occurrence line over two years, a stream and a trip whose
    titles cannot break, and the owner's colours."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    for yid, day, n in (("Y0000000000", "2023-05-01", 2000), ("Z0000000000", "2024-05-01", 100)):
        write_srt(root / "data" / "subs" / f"{yid}.en.srt",
                  [(2 * i + 1, "zebra") for i in range(n)])
        conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_path, "
                     "subs_status) VALUES (?,?,7200,?,?,'fetched')",
                     (yid, LONG, day, f"data/subs/{yid}.en.srt"))
    write(root / geo.DIR / "trip1" / "route.gpx", TRIP_GPX.format(end="16.2"))
    conn.execute("UPDATE collections SET title=?", (LONG,))
    conn.execute("INSERT INTO video_collections (video_id, collection_id, day, part) "
                 "SELECT id, 1, 1, 0 FROM videos WHERE youtube_id='Y0000000000'")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) "  # no day known
                 "SELECT id, 1 FROM videos WHERE youtube_id='Z0000000000'")
    conn.commit()
    geo.import_all(conn, root)
    cfg.site = {"title": "T", "colors": {"accent": "#e0a030", "light": {"bg": "#fffaf0"}}}
    moments.add(conn, root, [("https://youtu.be/Y0000000000?t=5", LONG), (f"https://youtu.be/{A}?t=5", "x")],
                tags=[LONG])
    recap.add_challenge(conn, root, "trip1", LONG, note=LONG, link="https://youtu.be/Y0000000000?t=5", have=1, of=2, unit=LONG)
    indexer.index(conn, cfg, root, now=1_700_000_000)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def trip_site(tmp_path_factory):
    """The seed's trip with a route: day 1 runs along 48.0 N from 16.0 to 16.2 E, day 2
    north from its end. `Intro` is at second 5 of video A, `Camp` at 0:10:00; `Nowhere`
    has no video. A second trip has no route. Nothing has map tiles."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    cfg.site["hide_nights"] = False                       # every metre of the line is compared here
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", TRIP_GPX.format(end="16.2"))
    write(tdir / "anchors.csv", f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n")
    conn.execute("INSERT INTO collections (id, slug, title, kind) VALUES (2,'trip2','Trip Two','trip')")
    conn.execute("INSERT INTO video_collections (video_id, collection_id) VALUES (2, 2)")
    conn.commit()
    geo.import_all(conn, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def _check_bench_marker():
    """No browser starts while a bench run or plan holds the machine (D-054).
    The marker exits 0 when free, 4 when others only run checks, 3 for a timed run,
    5 for a bench plan. Those two are waited for, up to MARKER_WAIT seconds: a run of
    many tests goes on after a measurement that began in its middle (D-226). Every other
    exit, a missing script and the end of the wait fail the gate and name the exit code; it
    never skips (D-056)."""
    path = busy.marker()
    if path is None:
        return                       # no bench_kit beside this repo: nothing is timed on this machine
    if not os.path.isfile(path):
        pytest.fail(f"bench marker not found at {path}; set {MARKER_ENV} to the marker script")
    if not (real := busy.mine(path)):
        pytest.fail(f"bench marker {path} belongs to somebody else, or others can write it: it is not run")
    end = time.monotonic() + MARKER_WAIT
    while (r := subprocess.run([sys.executable, "-I", str(real)], capture_output=True, text=True, timeout=60)).returncode in (3, 5) and time.monotonic() < end:
        time.sleep(1)                # the kit has no event for it: it is asked again
    if r.returncode not in (0, 4):
        pytest.fail(f"bench marker refused: exit {r.returncode} ({MARKER_ENV}={path}): "
                    f"{(r.stdout + r.stderr).strip()}")


@pytest.fixture(scope="module")
def browser():
    """The system Chromium (D-053) behind a dead proxy (D-055): a socket bound on
    loopback that never listens, so every request to a host outside the bypass
    list fails with net::ERR_PROXY_CONNECTION_FAILED. A missing browser or a
    launch error fails the gate (D-056)."""
    _check_bench_marker()
    if not os.access(SYSTEM_CHROMIUM, os.X_OK):
        pytest.fail(f"system Chromium not found at {SYSTEM_CHROMIUM} (Arch package chromium)")
    from playwright.sync_api import sync_playwright
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))  # never listen(): connections to it are refused
    proxy = {"server": f"http://127.0.0.1:{dead.getsockname()[1]}", "bypass": LOOPBACK_BYPASS}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=SYSTEM_CHROMIUM, chromium_sandbox=True, proxy=proxy, args=["--enable-gpu"])
            yield b
            b.close()
    finally:
        dead.close()


@pytest.fixture
def page(browser):
    """A page that records every request, failure, console error and page error."""
    pg = browser.new_page()
    pg.add_init_script(LEAP_DAY)
    pg.add_init_script(LEFT_OUT)
    pg.set_default_timeout(TIMEOUT_MS)
    log = {"requests": [], "failed": [], "console": [], "errors": []}
    pg.on("request", lambda r: log["requests"].append(r.url))
    pg.on("requestfailed", lambda r: log["failed"].append(r.url))
    pg.on("response", lambda r: r.status >= 400 and log["failed"].append(f"{r.status} {r.url}"))
    pg.on("console", lambda m: m.type == "error" and
          log["console"].append(f"{m.location.get('url', '')} {m.text}"))
    pg.on("pageerror", lambda e: log["errors"].append(str(e)))
    pg.log = log
    yield pg
    pg.close()
    assert not [m for m in log["console"] if "a part left out" in m]


# `append(null)` writes the word "null" and says nothing. It stood on a page twice (journal 0065
# and 0115) while every test asked only for what should be there. So the page itself tells, at any
# moment of any test: a piece of text that names nothing.
LEFT_OUT = r"""new MutationObserver((all) => {
  const NAMES = ["aria-label", "title", "alt", "placeholder"];
  const look = (n) => {
    const said = n.nodeType === 3 ? [n.parentElement?.closest("script, style, textarea") ? "" : n.data] : n.nodeType === 1 ? NAMES.map((a) => n.getAttribute(a) || "") : [];
    for (const s of said) if (/\b(null|undefined|NaN)|\[object /.test(s)) console.error(`a part left out is written as a word: ${s.slice(0, 200)}`);
  };
  for (const m of all) for (const n of m.type === "childList" ? m.addedNodes : [m.target]) {
    look(n);
    if (m.type === "childList") for (let w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT); w.nextNode();) look(w.currentNode);
  }
}).observe(document, { childList: true, subtree: true, characterData: true, attributeFilter: ["aria-label", "title", "alt", "placeholder"] });"""


# The home page names the streams of today's day in other years. No test stream was ever on the
# 29th of February, so what a test sees does not hang on the day it runs.
LEAP_DAY = """if (/(\\/|index\\.html)$/.test(location.pathname)) {
  const Real = Date;
  Date = class extends Real { constructor(...a) { if (a.length) super(...a); else super(2028, 1, 29, 12); } };
}"""


def goto(page, site, path):
    page.goto(site["url"] + "/" + path)
    # stats.html leads on to the years: for a moment there is a page without a title
    page.wait_for_function("document.documentElement.dataset.ready !== undefined")
    page.wait_for_function("document.getElementById('f-count')?.textContent !== ''")     # the first page counts its list last
    return page


def choose(page, kind, name):
    """As a reader does it (D-272): the name behind what stands in the one box, then a press on it in the row below."""
    box = page.locator("#f-title, #q").first
    box.fill(f"{box.input_value()} {name}".strip())
    page.locator("#fits .pills:not(.kinds) button", has_text=name).filter(has_text=f"{kind}, ").first.click()


def chosen(page):
    """The names that stand in the box."""
    return page.locator(".picked").evaluate_all("(all) => all.map((b) => b.textContent.slice(0, -1).trim())")


def searched(page):
    """Wait for the answer: an empty line is a search that has not begun."""
    page.wait_for_function("""() => {
      const s = document.getElementById('summary').textContent;
      return s && !s.includes('searching'); }""")


def altered(page, site, name, change):
    """The page gets data/NAME.json as `change` returns it: what this archive does not have."""
    data = change(json.loads((site["root"] / f"site/data/{name}.json").read_text(encoding="utf-8")))
    page.route(f"**/data/{name}.json", lambda route: route.fulfill(json=data))


def assert_clean(page):
    """No JS errors, no failed requests (a page asks for no file that is not there), and every
    request stays on the local host: the automated GDPR gate."""
    # a blob: is memory of the page itself (the map library's worker), not a request
    hosts = {urlparse(u.removeprefix("blob:")).hostname for u in page.log["requests"]}
    assert hosts and hosts <= {"127.0.0.1", "localhost"}, f"third-party request(s): {hosts}"
    assert page.log["errors"] == [], page.log["errors"]
    twice = page.evaluate("[...document.querySelectorAll('[id]')].map((e) => e.id).filter((id, i, all) => all.indexOf(id) !== i)")
    assert twice == [], f"two elements with one id: {twice}"
    bad = [e for e in page.log["console"] + page.log["failed"]]
    assert bad == [], bad


# --- the gate itself ---------------------------------------------------------

def test_browser_reaches_loopback_only(browser):
    """The dead proxy holds (D-055): a never-routed TEST-NET-1 address fails at
    the proxy, so nothing a page asks for can leave the machine."""
    from playwright.sync_api import Error
    pg = browser.new_page()
    try:
        with pytest.raises(Error, match="ERR_PROXY_CONNECTION_FAILED"):
            pg.goto("http://192.0.2.1/x.png", timeout=15_000)
    finally:
        pg.close()


# --- home -------------------------------------------------------------------

def test_home_lists_videos_and_filters(page, site):
    goto(page, site, "index.html")
    assert page.locator("#videos > li").count() == 3
    assert page.inner_text("#f-count") == "3 videos"
    assert page.locator("#videos .n-chapters").all_inner_texts() == ["1 chapter"]
    assert page.locator(".pic").count() == 0 and page.get_by_text("1:00:00").count() == 3, "an archive without pictures"
    assert page.locator("#f-clear").is_hidden()
    choose(page, "Year", "2023")
    assert page.locator("#videos > li").count() == 1
    assert page.inner_text("#f-count") == "1 of 3 videos"
    assert "y=2023" in page.url                          # facet -> permalink
    page.get_by_role("button", name="Take away: 2023").click()
    page.fill("#f-title", "T-A")                         # fold(): case-insensitive
    assert page.locator("#videos > li").count() == 1
    page.fill("#f-title", "INTRO")                       # chapter titles count too
    assert page.locator("#videos > li").count() == 1
    page.click("#f-clear")
    assert page.locator("#videos > li").count() == 3 and page.input_value("#f-title") == ""
    assert_clean(page)


def test_home_language_filter_round_trips(page, site):
    goto(page, site, "index.html")
    choose(page, "Language", "Korean")
    assert page.locator("#videos > li").count() == 1 and "l=ko" in page.url
    page.reload()
    page.wait_for_selector("#videos > li")
    assert page.locator("#videos > li").count() == 1
    assert chosen(page) == ["Korean"]
    page.click("#f-clear")
    assert page.locator("#videos > li").count() == 3 and "l=" not in page.url
    assert_clean(page)


def test_home_calendar_weeks_filter_and_collection_param(page, site):
    """One square a week, 53 a year, each as wide as the others and 24 px to press (defect D5): the
    seed's three days fall in three weeks. A square filters, a second click undoes it, arrows move between."""
    goto(page, site, "index.html")
    cells = page.locator(".hm-cell[data-level]")
    assert cells.count() == 3 and page.locator(".hm-cell").count() == 2 * 53
    sizes = page.locator(".hm-cell").evaluate_all("(els) => els.map((e) => [e.getBoundingClientRect().width.toFixed(1), e.getBoundingClientRect().height])")
    assert {h for _, h in sizes} == {24} and max(float(w) for w, _ in sizes) - min(float(w) for w, _ in sizes) < 0.2 and float(sizes[0][0]) > 5
    first = page.locator('.hm-cell[data-week="2024-8"]')  # Feb 26 to Mar 3: video A
    first.click()
    assert page.locator("#videos > li .when").all_inner_texts() == ["2024-03-01"]
    assert page.inner_text("#f-count") == "1 of 3 videos" and chosen(page) == ["week from 26 February 2024"]
    assert first.get_attribute("aria-pressed") == "true"
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    assert page.locator("#videos > li .when").all_inner_texts() == ["2024-03-05"]
    page.keyboard.press("ArrowUp")                       # the only lit week of 2023
    page.keyboard.press("Enter")
    assert page.locator("#videos > li .when").all_inner_texts() == ["2023-06-01"]
    page.keyboard.press("Enter")                         # again: the week filter is off
    assert page.inner_text("#f-count") == "3 videos" and chosen(page) == []
    choose(page, "Year", "2024")
    assert page.locator("#videos > li").count() == 2
    goto(page, site, "index.html?c=trip1")
    assert page.locator("#videos > li").count() == 2       # A + C
    assert chosen(page) == ["Trip One"]
    assert_clean(page)


def test_home_trips_panel_filters_the_list(page, trip_site):
    """The panel draws the trips with a route, names all, and a press on a button or on a
    drawn route filters the list; a second press undoes it."""
    goto(page, trip_site, "index.html")
    page.wait_for_selector("#trips .trip")
    assert page.locator("#trips .trip-name").all_inner_texts() == ["Trip Two", "Trip One"]  # newest first
    assert page.locator("#trips .minimap .way").count() == 1
    assert "1 on the map" in page.inner_text("#trips") and "not drawn" in page.inner_text("#trips")
    assert page.locator("#videos .on-trip").all_inner_texts() == ["Trip Two", "Trip One, day 1", "Trip One, day 2"]
    two, one = page.locator("#trips .trip").nth(0), page.locator("#trips .trip").nth(1)
    two.click()
    assert page.locator("#videos > li .when").all_inner_texts() == ["2024-03-05"]
    one.click()
    assert "c=trip1" in page.url and chosen(page) == ["Trip One"]
    assert one.get_attribute("aria-pressed") == "true" and two.get_attribute("aria-pressed") == "false"
    assert page.locator("#videos > li .when").all_inner_texts() == ["2024-03-01", "2023-06-01"]
    row = page.locator("#videos > li", has_text="2024-03-01")
    assert row.locator(".on-trip").get_attribute("href") == "trip.html?c=trip1&d=2024-03-01"
    line = page.locator("#trips .minimap .hit")            # the drawn route is a button too
    box = line.bounding_box()
    line.click(position={"x": box["width"] - 5, "y": box["height"] / 2})  # 5 px beside day 2
    assert page.locator("#videos > li").count() == 3 and "c=" not in page.url
    choose(page, "Trip", "Trip Two")                       # the box and the panel agree
    assert two.get_attribute("aria-pressed") == "true"
    assert_clean(page)


def test_home_shows_a_picture_of_each_stream_when_it_comes_near(page, talk_site):
    """T-063: beside its title, with its length; a stream without one keeps the place empty. The
    browser gets the pictures that are near the screen, not all of them."""
    goto(page, talk_site, "index.html")
    rows = page.locator("#videos > li")
    assert rows.count() == 48 and rows.locator(".pic").count() == 48 and rows.locator(".pic img").count() == 44
    first = rows.first.locator(".pic")
    assert first.inner_text() == "1:00:00" and first.get_attribute("href") == "stream.html?v=T0000000044", "the newest one"
    page.wait_for_function("document.querySelector('.pic img').complete")
    asked = {u for u in page.log["requests"] if "/data/pictures/" in u}
    assert asked and len(asked) < 35
    rows.last.scroll_into_view_if_needed()
    page.wait_for_function("[...document.querySelectorAll('.pic img')].at(-1).complete")
    assert {u for u in page.log["requests"] if "/data/pictures/" in u} > asked
    assert_clean(page)


def test_home_on_a_phone_begins_with_the_streams(page, talk_site, told_site):
    """The search box and the streams first, then the trips, then a calendar that fits; what is
    pressed down there scrolls back up to the list that it changed."""
    page.set_viewport_size({"width": 390, "height": 800})
    goto(page, talk_site, "index.html")
    rows = page.locator("#videos > li")
    assert rows.count() == 6 and page.locator("#to-trips").is_hidden()
    box = rows.first.bounding_box()
    assert box["y"] + box["height"] < 700 and page.locator("#found").is_hidden(), "the newest one is on the first screen"
    assert page.get_attribute("#f-title", "placeholder") == "a streamer, a country, a title, or any word said"
    page.get_by_role("button", name="Show 30 more of 42").click()
    assert rows.count() == 36
    assert page.locator("#fits").is_hidden()
    page.get_by_role("button", name="Filters").click()
    page.get_by_role("button", name="Year", exact=True).click()
    page.locator("#fits").get_by_role("button", name="2023").click()
    assert rows.count() == 15 and page.inner_text("#f-count") == "15 of 48 videos"
    page.reload()
    rows.first.wait_for()
    assert page.locator(".picked").is_visible(), "a filter that is on can be seen"

    goto(page, told_site, "index.html")
    page.locator("#trips .trip").first.wait_for()

    def top(where):
        return page.locator(where).bounding_box()["y"]
    assert top("#f-title") < top("#doors") < top("#jump") < top("#videos") < top("#newcomer") < top("#trips") < top("#heatmap")
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    assert page.evaluate("(() => { const h = document.getElementById('heatmap'); return h.scrollWidth - h.clientWidth; })()") == 0
    page.locator("#trips .trip").first.click()
    page.wait_for_function("document.getElementById('facets').getBoundingClientRect().top < 200")
    assert rows.count() == 3 and top("#facets") > page.locator("header").bounding_box()["height"]
    page.locator(".hm-cell[data-week]").last.click()
    page.wait_for_function("document.getElementById('facets').getBoundingClientRect().top < 200")
    assert_clean(page)


def test_on_this_day_and_the_feed(page, talk_site):
    """T-078: one stream of each other year, at most four; a filter takes the line away."""
    def dated(videos):
        days = ["2028-02-29", "2024-02-29", "2024-02-29", "2020-02-29", "2016-02-29", "2012-02-29", "2008-02-29"]
        for (vid, v), day in zip(sorted(videos.items(), key=lambda kv: int(kv[0])), days):
            v |= {"date": day, "title": f"Stream {vid} of {day[:4]}"}
        return videos
    altered(page, talk_site, "videos", dated)
    altered(page, talk_site, "meta", lambda m: m | {"feed": "feed.xml"})
    goto(page, talk_site, "index.html")
    box = page.locator("#this-day")
    page.locator("#videos > li").first.wait_for()
    assert box.locator(".when").all_inner_texts() == ["2024", "2020", "2016", "2012"], "not this year, not more than four"
    names = box.locator("a").all_inner_texts()
    assert len(names) == 4 and names[0].endswith("of 2024")
    assert box.locator("a").first.get_attribute("href").startswith("stream.html?v=")
    choose(page, "Year", "2020")
    assert box.is_hidden() and page.locator("#feed").is_visible()
    page.locator("#f-clear").click()
    assert box.is_visible()
    page.set_viewport_size({"width": 390, "height": 800})
    assert box.bounding_box()["y"] > page.locator("#videos > li").first.bounding_box()["y"], "the streams come first on a phone"
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    altered(page, talk_site, "meta", lambda m: m | {"features": {"on_this_day": False}})
    goto(page, talk_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    assert box.is_hidden() and page.locator("#feed").is_hidden()
    assert_clean(page)


def test_a_row_says_the_day_and_the_part_once(page, told_site):
    """T-081: the title without what stands beside it; the search still knows the whole of it."""
    goto(page, told_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    rows = {(r.locator(".name").inner_text(), r.locator(".nth").inner_text() if r.locator(".nth").count() else "")
            for r in page.locator("#videos > li").all()}
    assert {("Loop", "part 1"), ("Loop", "part 2"), ("Back home", "")} <= rows
    assert not [name for name, _ in rows if "Part" in name]
    for typed, n in (("[part 2]", 1), ("loop", 2), ("2025-04-20", 1), ("2025 04 20 back", 0)):
        page.fill("#f-title", typed)
        page.wait_for_function("(n) => document.querySelectorAll('#videos > li').length === n", arg=n)
    goto(page, told_site, "words.html?q=world")
    searched(page)
    meta = page.locator("#results .meta").all_inner_texts()
    assert "Looppart 1" in "".join(m.replace("\n", "") for m in meta) and "[Part" not in "".join(meta)
    assert_clean(page)


def test_a_tablet_shows_the_streams_first(page, told_site):
    """T-083: one column has the order of the phone, and the map does not fill the screen."""
    page.set_viewport_size({"width": 900, "height": 800})
    altered(page, told_site, "videos", lambda v: v | {str(900 + n): {**v["1"], "title": f"Walk {n}"} for n in range(9)})
    goto(page, told_site, "index.html")
    page.locator("#videos > li").first.wait_for()
    top = lambda sel: page.locator(sel).first.bounding_box()["y"]  # noqa: E731
    first = page.locator("#videos > li").first.bounding_box()
    assert top("#doors") < first["y"] and first["y"] + first["height"] < 800, "the doors, and the list begins on the first screen"
    assert top("#videos") < top("#trips") < top("#heatmap")
    assert page.locator("#videos > li").count() == 6, "or the trips are far away"
    map_, trip = page.locator("#trips .minimap").bounding_box(), page.locator("#trips .trip").first.bounding_box()
    assert trip["x"] > map_["x"] + map_["width"] and abs(trip["y"] - map_["y"]) < 4 and map_["height"] < 300
    assert page.evaluate("document.documentElement.scrollWidth") <= 900
    page.set_viewport_size({"width": 1200, "height": 800})
    page.wait_for_function("Math.abs(document.querySelector('.beside-list > :not([hidden])').getBoundingClientRect().top - document.getElementById('facets').getBoundingClientRect().top) < 2")
    assert_clean(page)


def test_stats_name_streams_and_count_only_heard_hours(page, told_site):
    """T-082: the parts of a stream are one row, a year is measured by its hours with captions."""
    altered(page, told_site, "stats", lambda s: s | {"years": [["2023", 80, 3, 0, 0], ["2024", 100, 4, 50000, 25], ["2025", 40, 9, 100000, 40]]})
    altered(page, told_site, "videos", lambda v: {k: {**x, "dur": 6000 if x["title"] == "Back home" else x["dur"]} for k, x in v.items()})
    goto(page, told_site, "year.html")
    longest = page.get_by_role("region", name="Longest streams").locator("li")
    assert longest.first.inner_text().split("\n") == ["Loop", "18 April 2025, 2 parts", "3:00:00"]
    week = page.get_by_role("region", name="Busiest weeks").locator("li a").first
    assert week.inner_text() == "Loop", "its parts together are longer than the 100 minutes of another stream"
    said = page.get_by_role("region", name="Words per hour").locator(".plot > *")
    assert said.all_inner_texts() == ["2,000", "2,500"], "each bar has its number, and a year without captions is no bar"
    assert said.nth(0).get_attribute("title") == "2024: 2,000 words per hour, captions for 25 of 100 h"
    assert "only the hours that have captions, none for 2023" in page.get_by_role("region", name="Words per hour").inner_text()
    page.unroute_all()                         # eleven years side by side: nothing lies over its neighbour
    altered(page, told_site, "stats", lambda s: s | {"years": [[str(y), 2972 + y - 2017, 300, 0 if y in (2017, 2027) else 3858 * 900, 0 if y in (2017, 2027) else 900] for y in range(2017, 2028)]})
    for width in (1366, 1074, 390):
        page.set_viewport_size({"width": width, "height": 800})
        goto(page, told_site, "year.html")
        live, heard = (page.get_by_role("region", name=x) for x in ("Hours live per year", "Words per hour"))
        heard.wait_for()
        assert live.locator(".plot > *").all_inner_texts() == ["3.0K"] * 11 and heard.locator(".plot > *").all_inner_texts() == ["3,858"] * 9
        assert live.locator(".plot-names > *").all_inner_texts() == [f"\u2019{y}" for y in range(17, 28)]
        for box in (live, heard):
            over = box.evaluate("""(box) => [".plot > * > :first-child", ".plot-names > *"].flatMap((of) => [...box.querySelectorAll(of)].map((e) => {
              const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); }).filter((r, i, all) => i && r.left < all[i - 1].right + 1)).length""")
            assert over == 0, f"{width}: numbers or years touch each other"
    assert_clean(page)


def test_words_page_before_a_search_offers_what_finds_something(page, told_site, talk_site):
    """T-063: three examples from the archive itself and the words of each trip; each leads to
    the number of places that stands beside it."""
    goto(page, told_site, "words.html")
    page.locator("#ways .ask-it").first.wait_for()
    assert page.locator("#route, #play-row, #facets, #per-year").evaluate_all("(all) => all.every((e) => !e.checkVisibility())")
    assert page.inner_text("#every-word") == "Every word said" and re.fullmatch(r"\d+ words, \d+ different ones", page.inner_text("#how-many"))
    kinds = "[...document.querySelectorAll('.way-to-ask')].map((a) => a.firstChild.textContent)"
    word, row, either = "one word", "words in a row, exactly like this", "one or the other: a line between them"
    assert page.evaluate(kinds) == [word, either], "no sentence comes twice here"
    trips = page.get_by_role("region", name="The words of each trip")
    assert trips.locator("h3").all_inner_texts() == ["Island loop"], "a trip without words of its own is not there"
    asked, times = page.locator(".ask-it").first.inner_text(), page.locator(".way-to-ask").first.locator("> .side-meta").last.inner_text()
    page.locator(".ask-it").first.click()
    searched(page)
    assert page.inner_text("#summary") == times and page.input_value("#q") == asked
    assert page.locator("#before, #every-word, #how-many").evaluate_all("(all) => all.every((e) => !e.checkVisibility())")
    for site, n in ((told_site, 1), (talk_site, 1), (talk_site, 2)):
        goto(page, site, "words.html")
        page.locator(".ask-it").nth(n).click()
        searched(page)
        assert re.match(r"[1-9]\d* times? in ", page.inner_text("#summary")), page.url
    goto(page, talk_site, "words.html")
    page.locator(".ask-it").first.wait_for()
    assert page.evaluate(kinds) == [word, row, either]
    first = page.locator(".way-to-ask").first
    asked = first.locator(".ask-it").inner_text()
    assert first.locator("mark").first.inner_text().lower() == asked.lower(), "the line where it was said"
    assert page.locator(".offer h2").all_inner_texts() == ["Said most"], "an archive without trips"
    goto(page, told_site, "words.html")
    trips.get_by_role("link", name="world 3").click()
    searched(page)
    assert page.inner_text("#summary") == "3 times in 3 videos" and page.url.endswith("?q=world&c=loop")
    page.fill("#q", "")
    page.keyboard.press("Enter")
    page.locator("#before").wait_for()
    assert page.locator(".ask-it").count() == 2, "and it comes back once, not twice"
    assert_clean(page)
    page.route("**://*.youtube-nocookie.com/**", lambda r: r.fulfill(content_type="text/html", body="<p>player</p>"))
    goto(page, talk_site, "words.html")
    page.locator("button.play-pic").first.click()
    assert re.search(r"embed/[\w-]{11}\?autoplay=1&start=\d+$", page.locator(".player iframe").get_attribute("src")), "its picture plays it"


def test_home_edges_the_weeks_of_a_trip(page, site):
    """Video A and C are the trip's, the second week of 2024 is not; no route, so no map."""
    goto(page, site, "index.html")
    page.wait_for_selector("#trips .trip")
    weeks = page.locator(".hm-cell.trip-week[data-week]")
    assert weeks.evaluate_all("els => els.map((e) => e.dataset.week)") == ["2023-21", "2024-8"]
    assert weeks.first.get_attribute("title").endswith("Trip One")
    edge = "e => getComputedStyle(e, '::before').boxShadow"
    assert weeks.first.evaluate(edge) != "none" == page.locator('.hm-cell[data-week="2024-9"]').evaluate(edge)
    assert page.locator("#trip-hint").is_visible()
    assert page.locator("#trips .minimap").count() == 0
    assert_clean(page)


# --- words ------------------------------------------------------------------

def test_words_counts_match_cli(page, site):
    """CLI==page in a real browser: what the page shows for a word must be
    what `vodlore search` answers from the DB."""
    for word in ("bear", "hello", "world"):
        goto(page, site, f"words.html?q={word}")
        searched(page)
        n = page.locator("#results li").count()
        assert n == report.search(site["conn"], site["cfg"], word), word
        assert page.inner_text("#summary").startswith(f"{n} time")
        assert set(page.locator("#results mark").all_inner_texts()) == {word}
        assert all("<mark>" in li for li in page.locator("#results li").evaluate_all("els => els.map((e) => e.innerHTML)"))
    assert_clean(page)


def test_words_says_in_how_many_titles_and_chapters_a_word_stands(page, site):
    """The link leads to the first page, and as many streams stand there; "intro" is no spoken word."""
    line = page.locator("#in-titles a")
    for asked, n in (("intro", 1), ("Intro", 1), ("t-", None)):
        page.goto(site["url"] + f"/words.html?q={asked}")
        searched(page)
        line.wait_for()
        said = int(line.inner_text().split(": ")[1].split()[0])
        assert said == n or n is None and said > 1
        line.click()
        page.wait_for_function("(n) => document.querySelectorAll('#videos li.stream').length === n", arg=said)
        assert f"q={asked}" in page.url
    for asked in ("zzz", "intro|hello", "hello"):
        page.goto(site["url"] + f"/words.html?q={asked}")
        searched(page)
        assert page.locator("#in-titles").is_hidden(), asked


def test_words_phrase_facets_and_permalink(page, site):
    goto(page, site, "words.html")
    page.fill("#q", '"hello world"')                     # quotes are optional
    page.press("#q", "Enter")
    page.wait_for_selector("#results li")
    assert page.locator("#results li").count() == 1
    assert page.inner_text("#results mark") == "hello world"
    page.fill("#q", "hello world")
    page.press("#q", "Enter")
    page.wait_for_selector("#results li")
    assert "q=hello+world" in page.url
    choose(page, "Year", "2023")
    page.fill("#q", "bear")
    page.press("#q", "Enter")
    page.wait_for_function("document.getElementById('summary').textContent.startsWith('1 time')")
    assert page.locator("#results .when").all_inner_texts() == ["2023-06-01"]
    assert "q=bear" in page.url and "y=2023" in page.url
    choose(page, "Trip", "Trip One")                     # a name searches by itself
    page.wait_for_function("document.getElementById('summary').textContent.startsWith('1 time')")
    assert "c=trip1" in page.url
    assert_clean(page)


def test_words_language_facet_matches_cli_and_round_trips(page, site):
    """`bear` is said in an English (B) and a Korean-tagged (C) video: the l= filter
    shows what `vodlore search --lang` answers, and the select survives a reload."""
    for lang in ("ko", "en"):
        goto(page, site, f"words.html?q=bear&l={lang}")
        searched(page)
        n = page.locator("#results li").count()
        assert n == report.search(site["conn"], site["cfg"], "bear", lang=lang) == 1, lang
        assert chosen(page) == ["Korean" if lang == "ko" else "English"]
        assert page.inner_text("#summary").endswith(
            f"{'Korean' if lang == 'ko' else 'English'} tracks only")
    page.locator("#q").click()
    page.get_by_role("button", name="Language", exact=True).click()
    assert page.locator("#fits .pills:not(.kinds) button").all_inner_texts() == ["Korean 1"], "the other one"
    page.get_by_role("button", name="Take away: English").click()
    page.wait_for_function("document.getElementById('results').children.length === 2")
    assert "l=" not in page.url and "q=bear" in page.url
    # newest first; the bars count the same two moments, one a year
    assert page.locator("#results .when").all_inner_texts() == ["2024-03-05", "2023-06-01"]
    assert year_bars(page) == [["1", "2023"], ["1", "2024"]]
    assert_clean(page)


def year_bars(page):
    """[[how often, year], ...] as the bars above the results say it."""
    return page.evaluate("""() => { const of = (s) => [...document.querySelectorAll(s)].map((e) => e.innerText.trim());
      const n = of("#bars .plot > *"), y = of("#bars .plot-names > *"); return n.map((x, i) => [x, y[i]]); }""")


def _in_all(page, n):
    """Waits until the line above the results says `n` times and nothing is left to look in."""
    try:
        page.wait_for_function("t => document.getElementById('summary').textContent.startsWith(t) && "
                               "!document.getElementById('more').textContent.includes('Look in')", arg=f"{n:,} time", timeout=3000)
    except Exception:
        raise AssertionError(f"{n} on the command line, the page says: {page.inner_text('#summary')} [{page.inner_text('#more')}]") from None


def test_a_sentence_is_found_wherever_it_was_said(page, talk_site):
    """The page counts what the command line counts, and opens no stream to do it."""
    opened = []
    page.on("request", lambda r: "/data/tokens/" in r.url and opened.append(r.url))
    streams = [[w for _, w in tokens.decode(b)] for (b,) in talk_site["conn"].execute("SELECT blob FROM tokens")]

    def cut(sentence):
        """Streams that begin or end inside the sentence: the words around a moment can not tell there."""
        each = [a.split() for a in sentence.split("|")]
        return sum(any(w[-k:] == a[:k] or w[:k] == a[-k:] for a in each for k in range(1, len(a))) for w in streams)

    any_stream = ("the end of the road", "of the road|road trip")      # five words; two that share a word
    for sentence in ("the end of the road", "end of the", "what the hell", "hell no", "road trip", "what the hell|end of the road",
                     "the hell|what the hell", "of the road|road trip", "road road road"):
        opened.clear()
        goto(page, talk_site, f"words.html?q={sentence}")
        n = report.search(talk_site["conn"], talk_site["cfg"], sentence)
        _in_all(page, n)
        assert page.locator("#results li").count() == min(n, 200), sentence
        assert sum(int(k) for k, _ in year_bars(page)) == n, sentence
        marks = page.locator("#results li").evaluate_all("els => els.filter((e) => e.querySelector('mark')).length")
        assert marks == min(n, 200), f"{sentence}: every row shows it"
        assert sentence in any_stream or len(opened) <= cut(sentence), f"{sentence}: opened only where a stream begins or ends in it"
    goto(page, talk_site, "words.html?q=road trip&y=2023")
    _in_all(page, report.search(talk_site["conn"], talk_site["cfg"], "road trip", year="2023"))
    assert set(page.locator("#results .when").all_inner_texts()) <= {f"2023-03-{d:02d}" for d in range(1, 16)}
    assert_clean(page)


def test_a_sentence_of_very_common_words_is_looked_for_in_portions(page, talk_site):
    n = report.search(talk_site["conn"], talk_site["cfg"], "it is what it is")
    goto(page, talk_site, "words.html?q=it is what it is")
    page.get_by_text("looked in the newest 20 videos").wait_for()
    assert page.locator("#per-year").is_hidden(), "no year is known whole"
    first = page.locator("#results li").count()
    assert 0 < first < n
    page.get_by_role("button", name="Look in 20 more videos").click()
    page.get_by_text("looked in the newest 40 videos").wait_for()
    page.get_by_role("button", name="Look in 8 more videos").click()
    _in_all(page, n)
    assert page.locator("#results li").count() == n and page.locator("#per-year").is_visible()
    assert_clean(page)


def test_a_very_frequent_sentence_asks_before_the_older_years(page, talk_site):
    page.route("**/words.js", lambda r: r.fulfill(
        content_type="text/javascript", body=(talk_site["root"] / "site/words.js").read_text(encoding="utf-8").replace("AT_ONCE = 150000", "AT_ONCE = 10", 1)))
    n = report.search(talk_site["conn"], talk_site["cfg"], "the road")
    goto(page, talk_site, "words.html?q=the road")
    page.get_by_role("button", name="Look in 2023 and older too").wait_for()
    assert page.inner_text("#summary").endswith("since 2024")
    assert year_bars(page)[:3] == [["0", "2021"], ["?", "2022"], ["?", "2023"]]
    page.get_by_role("button", name="Look in 2023 and older too").click()
    page.get_by_role("button", name="Look in 2022 too").click()
    _in_all(page, n)
    assert "?" not in page.inner_text("#bars")
    assert_clean(page)


def test_words_hot_word_loads_a_year_at_a_time(page, hot_site):
    """Above 2000 occurrences a word has year pages: the count covers every year at
    once, the list starts in the newest and `Show more` goes on into the older one."""
    goto(page, hot_site, "words.html?q=zebra")
    page.wait_for_selector("#results li")
    total = report.search(hot_site["conn"], hot_site["cfg"], "zebra")
    assert total == 2100
    assert page.inner_text("#summary") == "2,100 times in 2 videos"
    assert year_bars(page) == [["2,000", "2023"], ["100", "2024"]]
    assert page.locator("#results li").count() == 200
    when = page.locator("#results .when").all_inner_texts()
    assert when == ["2024-05-01"] * 100 + ["2023-05-01"] * 100
    at = page.locator("#results .at").all_inner_texts()  # the latest moment first
    assert (at[0], at[99], at[100]) == ("0:03:19", "0:00:01", "1:06:39")
    assert page.inner_text("#more") == "Show 200 more of 1,900"
    page.click("#more button")
    page.wait_for_function("document.getElementById('results').children.length === 400")
    assert page.locator("#results .when").all_inner_texts()[100:] == ["2023-05-01"] * 300
    assert page.evaluate("""() => {  // a click while the first one loads is not a second load
      const box = document.createElement('div');
      let loads = 0;
      showMore(box, 5, 5, () => { loads++; });
      box.firstChild.click();
      box.firstChild.click();
      return loads;
    }""") == 1
    assert page.evaluate("document.activeElement.textContent") == "Show 200 more of 1,700"
    choose(page, "Year", "2024")
    page.wait_for_function("document.getElementById('results').children.length === 100")
    assert page.inner_text("#summary") == "100 times in 1 video"
    assert page.inner_text("#more") == ""
    assert_clean(page)


def test_words_finds_hangul_and_one_char_words_in_split_shards(page, split_site):
    """Defect D14 (D-067): with every shard split, the page still reaches a Hangul
    word (its `w_<block>` shard) and a one-char word (`x_`), with CLI counts."""
    files = {p.name for p in (split_site["root"] / "site" / "data" / "words").glob("index-*")}
    assert "index-w_c5.json" in files and "index-x_.json" in files
    for word in ("안녕", "x", "bear"):
        goto(page, split_site, f"words.html?q={word}")
        searched(page)
        n = page.locator("#results li").count()
        assert n == report.search(split_site["conn"], split_site["cfg"], word) > 0, word
    assert_clean(page)


def test_the_filters_of_a_phone_open_with_a_press(page, trip_site):
    """And what stands beside the lines on a computer is below them, one press away."""
    page.set_viewport_size({"width": 390, "height": 800})
    page.add_init_script("""(() => { const late = setInterval(() => {          // a slow browser gives the field its cursor after the scripts have run
      const q = document.getElementById('q');
      if (!document.querySelector('#route .dot')) return;
      clearInterval(late); q.blur(); q.focus(); window.late = true; }, 5); })()""")
    goto(page, trip_site, "words.html?q=hello")
    page.wait_for_function("window.late")
    button = page.get_by_role("button", name="Filters")
    assert page.locator("#fits").is_hidden() and button.get_attribute("aria-expanded") == "false"
    button.click()
    assert button.get_attribute("aria-expanded") == "true"
    lines, year, route = (page.locator(w).bounding_box()["y"] for w in ("#results", "#per-year", "#route"))
    assert lines < year < route
    page.locator("#jump").get_by_role("link", name="On the route").click()
    page.wait_for_function("(() => { const r = document.getElementById('route').getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; })()")
    page.get_by_role("button", name="Year", exact=True).click()
    page.locator("#fits").get_by_role("button", name="2024").click()
    page.wait_for_url("**/words.html?q=hello&y=2024*")
    goto(page, trip_site, "words.html?q=nothing")
    searched(page)
    assert page.locator("#jump a:visible").count() == 0, "no button leads to a box that is not there"
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 900])
def test_what_was_said_is_on_the_first_screen_with_a_route_above(page, trip_site, width):
    page.set_viewport_size({"width": width, "height": 900})
    goto(page, trip_site, "words.html?q=hello")
    page.locator("#route .dot").first.wait_for()
    first = page.locator("#results li").first.bounding_box()
    assert first["y"] + first["height"] < 900


def test_words_on_the_route_places_the_moments(page, trip_site):
    """"hello" is said at 0:01 and 0:10 of video A, which starts at the start of day 1's line,
    is at Intro (a quarter along it) at 0:05 and at Camp at 10:00: dots at 5 and 25 percent.
    "bear" is said on day 2 and on the trip without a route: one dot. No map library is
    loaded."""
    goto(page, trip_site, "words.html?q=hello")
    dots = page.locator("#route .dot")
    dots.first.wait_for()
    assert dots.count() == 2 and "2 of 2 said" in page.inner_text("#route")
    x0, x1 = page.evaluate("""() => {
      const d = document.querySelector('#route .way path').getAttribute('d');
      const [a, b] = d.split('M')[1].split('L').map((p) => Number(p.split(' ')[0]));
      return [a, b]; }""")
    at = sorted((float(d.get_attribute("cx")) - x0) / (x1 - x0) for d in dots.all())
    assert at == pytest.approx([0.05, 0.25], abs=0.01)
    page.locator("#route .dot", has_text="Intro").click()
    line = page.locator("#route details[open]")
    assert line.locator("summary").inner_text() == "1 Intro day 1"
    link = line.locator(".moments .at")
    link.wait_for()                                      # filled by the toggle event
    assert link.all_inner_texts() == ["0:00:10"]
    assert "on" in page.locator("#route .dot", has_text="Intro").get_attribute("class")
    assert link.get_attribute("href").endswith(f"{A}&t=10")
    assert page.locator("#route .spot:has([open]) > a").get_attribute("href") == "map.html?c=trip1&d=1&q=hello"
    large = page.locator("#route .to-map")
    assert large.get_attribute("href") == "map.html?c=trip1&q=hello" and large.bounding_box()["y"] < page.locator("#route .spots").bounding_box()["y"]
    page.fill("#q", "bear")
    page.keyboard.press("Enter")
    page.locator("#route .dot title", has_text="day 2: 1 time").wait_for(state="attached")
    assert "1 of 2 said" in page.inner_text("#route") and dots.count() == 1
    assert page.locator(".route-unplaced").count() == 0
    page.fill("#q", "nosuchword")
    page.keyboard.press("Enter")
    page.wait_for_function("document.getElementById('summary').textContent.startsWith('not said')")
    assert page.locator("#route").is_hidden()
    assert not [u for u in page.log["requests"] if "/vendor/" in u or "routes.geojson" in u]
    assert_clean(page)


def test_words_on_the_route_asks_before_a_very_common_word(page, hot_site):
    """2100 moments of "zebra": none is fetched for the pane before the press. 100 of them
    are in a stream whose day is not known: counted, not drawn."""
    goto(page, hot_site, "words.html?q=zebra")
    b = page.locator("#route button", has_text="Place the 2,100 moments")
    b.wait_for()
    assert page.locator("#route .dot").count() == 0
    b.click()
    page.wait_for_selector("#route .dot")
    counts = page.locator("#route .dot title").all_text_contents()
    assert sum(int(c.split(": ")[1].split()[0].replace(",", "")) for c in counts) == 2000
    assert page.inner_text(".route-unplaced").startswith("100 more said on this trip")
    assert_clean(page)


@pytest.mark.parametrize("site_name, query, all_of_it, older", [("hot_site", "zebra", "2,100 times in 2 videos", "2,000 times in 1 video"),
                                                                  ("site", "bear", "2 times in 2 videos", "1 time in 1 video")])
def test_a_bar_chooses_its_year_and_the_others_stay(page, request, site_name, query, all_of_it, older):
    """T-141: a press on 2023 shows 2023, the bar is lit and keeps the keyboard, and the other year keeps its number;
    a second press shows all of them again. For a word of one file and for one with pages per year."""
    goto(page, request.getfixturevalue(site_name), f"words.html?q={query}")
    searched(page)
    before = year_bars(page)
    assert page.inner_text("#summary") == all_of_it and page.locator("#bars [aria-pressed=true]").count() == 0
    page.locator("#bars .plot button").first.click()
    page.wait_for_function("(t) => document.getElementById('summary').textContent === t", arg=older)
    assert chosen(page) == ["2023"] and "y=2023" in page.url
    assert year_bars(page) == before and page.locator("#bars .plot button").first.get_attribute("aria-pressed") == "true"
    assert set(page.locator("#results .when").all_inner_texts()) == {page.locator("#results .when").first.inner_text()}
    page.wait_for_function("document.activeElement.title.startsWith('2023')")
    page.keyboard.press("Enter")
    page.wait_for_function("(t) => document.getElementById('summary').textContent === t", arg=all_of_it)
    assert chosen(page) == [] and "y=" not in page.url
    assert_clean(page)


def test_a_sentence_in_one_year_does_not_guess_the_others(page, talk_site):
    goto(page, talk_site, "words.html?q=road trip&y=2023")
    _in_all(page, report.search(talk_site["conn"], talk_site["cfg"], "road trip", year="2023"))
    known = {y: n for n, y in year_bars(page)}
    assert known.pop("2023") != "?" and set(known.values()) == {"?"}


@pytest.fixture(scope="module")
def translated_site(tmp_path_factory):
    """C is spoken in Korean and has English lines made by a program; A was said in English."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch"))
    subs_dir = root / "data/subs"
    (subs_dir / f"{C}.ko.srt").write_text(subs.write_srt(
        [(3, 8, "\uacf0 \uc774\uc57c\uae30"), (20, 25, "\uc2dc\uc7a5 <b>")]), encoding="utf-8")
    (root / "data/translated").mkdir()
    (root / f"data/translated/{C}.en.srt").write_text(subs.write_srt(
        [(3, 8, "an old bear says hello"), (20, 25, "a market <img src=x> bear")]), encoding="utf-8")
    indexer.index(conn, cfg, root, now=1_700_000_000)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def test_words_shows_translations_apart_and_agrees_with_the_command(page, translated_site, capsys):
    for query in ("bear", "bear says|market", "hello"):
        report.search_translated(translated_site["conn"], translated_site["cfg"], query)
        said = capsys.readouterr()
        wanted = [ln.split("[en] ")[1] for ln in said.out.splitlines() if "[en] " in ln]
        goto(page, translated_site, "words.html?q=" + query)
        block = page.get_by_role("region", name="In translations")
        block.wait_for()
        rows = block.locator("li")
        assert sorted(rows.locator(".said").all_inner_texts()) == sorted(wanted), query
        assert f"{len(wanted)} line" in block.locator(".side-meta").inner_text() == (
            f"{len(wanted)} line{'s' * (len(wanted) > 1)} in 1 video, put into English by a program, not said")
    page.get_by_role("link", name="and 1 line in translations").wait_for()
    # "hello" was said twice in A; the translated one is not in that count
    page.wait_for_function("() => document.getElementById('summary').textContent === '2 times in 1 video'")
    original = rows.first.locator(".tr-line")
    assert original.inner_text() == "\uacf0 \uc774\uc57c\uae30" and original.get_attribute("lang") == "ko"
    # an ordinary hit in that stream says under it what it means
    goto(page, translated_site, "words.html?q=\uc2dc\uc7a5")
    line = page.locator("#results li .tr-line")
    line.wait_for()
    assert line.inner_text() == "Translated by a program: a market <img src=x> bear"
    assert page.get_by_role("region", name="In translations").count() == 0
    goto(page, translated_site, "words.html?q=bear&l=en")
    page.wait_for_function("() => document.getElementById('summary').textContent.includes('time')")
    assert page.get_by_role("region", name="In translations").count() == 0, "the filters hold here too"
    assert page.locator("#to-translated").is_hidden()
    assert_clean(page)


@pytest.fixture(scope="module")
def german_site(tmp_path_factory):
    root, cfg, conn = german_archive(tmp_path_factory.mktemp("arch"))
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def test_a_channel_without_trips_shows_nothing_about_them(page, german_site):
    """T-050: another streamer, another language, no travel. What is empty is not there."""
    def look(path):
        goto(page, german_site, path)
        page.wait_for_load_state("networkidle")
        shown = page.locator("body").inner_text().lower()
        assert not [w for w in ("trip", "route", "countr", "moment", "collection", "language", "on the map",
                                "undefined", "nan") if w in shown], (path, shown[:400])
        assert page.locator("header nav a:visible").all_inner_texts() == ["Streams", "Words", "Years"], path
        assert_clean(page)
    look("index.html")
    assert page.locator("#videos > li, .rows > li").count() == 13
    look("words.html")
    common = page.locator("#offers .pill")                  # as written, not as the search folds them
    assert {"Tomaten", "gro\u00dfe", "T\u00f6pfe", "sch\u00f6n", "Bl\u00e4tter"} <= {t.rsplit(" ", 1)[0] for t in common.all_inner_texts()}
    assert page.locator(".offer").count() == 1, "no box for the words of trips"
    common.filter(has_text="T\u00f6pfe").click()
    page.wait_for_function("document.getElementById('summary').textContent.includes('8 times')")
    look("words.html?q=" + "TOMATEN%20m%C3%B6gen")
    assert page.locator("#summary").inner_text() == "12 times in 12 videos"
    assert page.locator("#results mark").first.inner_text() == "Tomaten m\u00f6gen"
    look("words.html?q=gro%C3%9Fe")
    assert page.locator("#summary").inner_text() == "8 times in 8 videos"
    look("year.html")
    # typed by hand: the two pages nothing links to say that they are empty
    goto(page, german_site, "map.html")
    page.get_by_text("No trip has a route yet.").wait_for()
    goto(page, german_site, "moments.html")
    page.get_by_text("No moments chosen yet.").wait_for()
    goto(page, german_site, "trip.html")
    page.get_by_text("No trips yet.").wait_for()


def test_words_stopword_only_is_honest(page, site):
    goto(page, site, "words.html?q=the")
    page.wait_for_function("document.getElementById('summary').textContent.length > 0")
    assert "too-common" in page.inner_text("#summary")
    assert_clean(page)


# --- map --------------------------------------------------------------------

def pixel(page, x, y):
    """The colour on screen at one spot: a 1x1 screenshot has one unfiltered pixel."""
    png = page.screenshot(clip={"x": x, "y": y, "width": 1, "height": 1})
    raw, at = b"", 8                                         # after the PNG signature
    while at < len(png):
        size = int.from_bytes(png[at:at + 4], "big")
        if png[at + 4:at + 8] == b"IDAT":
            raw += png[at + 8:at + 8 + size]
        at += size + 12
    return tuple(zlib.decompress(raw)[1:4])


def map_ready(page):
    page.wait_for_function("""() => {
      const m = document.getElementById('map').map;
      return m && m.loaded() && !m.isMoving() && document.querySelector('#days > *');
    }""")


def on_screen(page, lon, lat):
    """Window coordinates of a place on the map."""
    return page.evaluate("""([lon, lat]) => {
      const el = document.getElementById('map'), box = el.getBoundingClientRect();
      const p = el.map.project([lon, lat]);
      return [box.left + p.x, box.top + p.y];
    }""", [lon, lat])


# Both ends of the line are cut by up to 5 km, differently in every archive (D-107), and the
# name of the day stands right of the first cut: at 16.08 it covered the line in 4 of 110 runs.
# From 16.09 to 16.13 nothing can cover it.
BARE_LINE = (16.11, 48.0)


def test_map_draws_the_route_and_opens_a_moment(page, trip_site):
    """The line is on screen where the route runs, in the trip colour of either theme; a
    click on a moment gives a link to its second, and what was said there."""
    goto(page, trip_site, "map.html?c=trip1")
    map_ready(page)
    line = on_screen(page, *BARE_LINE)
    assert pixel(page, *line) == (0xc9, 0x43, 0x1c)
    page.mouse.click(*on_screen(page, 16.05, 48.0))
    pop = page.locator(".place")
    pop.wait_for()
    assert pop.locator(".caption").text_content() == "Day 1 - moment"
    assert pop.locator(".place-name").inner_text() == "Intro"
    link = pop.locator("a")
    assert (link.inner_text(), link.get_attribute("href"), link.get_attribute("target")) == (
        "Open at 0:00:05", f"stream.html?v={A}&t=5", None)
    pop.get_by_role("button", name="Words said here").click()
    page.wait_for_function("document.querySelector('.place-said').textContent.length > 0")
    assert "hello world hello again" in pop.locator(".place-said").inner_text()
    page.mouse.click(*on_screen(page, 16.1, 48.1))            # a place without a video
    page.wait_for_function("document.querySelector('.place-name').textContent === 'Nowhere'")
    assert page.locator(".place a").count() == 0
    page.keyboard.press("Escape")
    page.click("#theme-toggle")                               # auto (light here) -> dark
    page.wait_for_function("document.documentElement.dataset.theme === 'dark'")
    map_ready(page)
    assert pixel(page, *line) == (0xff, 0x6b, 0x3d)
    assert_clean(page)


def said_on(page):
    page.wait_for_function("document.querySelector('.said-here > div b')")
    map_ready(page)
    return page.locator(".said-here")


def test_a_word_on_the_big_map(page, trip_site):
    """T-142: how often on each day beside the map, a dot where it was said, and the address keeps it through a
    press on a day, a reload and another trip. From far away it is a heat; without a word nothing of it is there."""
    goto(page, trip_site, "map.html?c=trip1&q=hello")
    box = said_on(page)
    assert box.locator("b").inner_text() == "2 times on this trip"
    assert [b.get_attribute("title") for b in box.locator(".plot button").all()] == ["Day 1: 2 times", "Day 2: 0 times"]
    assert page.locator("#said-key").inner_text().strip() == "said here: hello" and page.locator("#moment-key").is_hidden()
    assert box.get_by_role("link", name="Read them all").get_attribute("href") == "words.html?q=hello&c=trip1"
    lon = page.evaluate("document.getElementById('map').map.getSource('said')._data.geojson.features.map((f) => f.geometry.coordinates[0])")
    assert len(lon) == 2
    page.evaluate("(at) => document.getElementById('map').map.jumpTo({ center: at, zoom: 13 })", [max(lon), 48.0])
    map_ready(page)
    assert pixel(page, *on_screen(page, max(lon), 48.0)) != (0xc9, 0x43, 0x1c), "the dot lies over the line"
    page.mouse.click(*on_screen(page, max(lon), 48.0))
    card = page.locator(".maplibregl-popup .place")
    card.wait_for()
    assert card.locator(".place-name").inner_text() == "Intro" and card.locator("mark").all_inner_texts() == ["hello", "hello"][:card.locator("mark").count()]
    assert card.locator(".at").get_attribute("href").endswith(f"{A}&t=10")
    box.locator(".plot button").first.click()
    page.wait_for_function("location.search === '?c=trip1&d=1&q=hello'")
    assert box.locator(".plot button").first.get_attribute("aria-pressed") == "true"
    assert page.evaluate("document.activeElement.title") == "Day 1: 2 times"
    page.reload()
    assert said_on(page).locator("b").inner_text() == "2 times on this trip" and page.locator("#days .badge[aria-pressed=true]").inner_text() == "Day 1"
    page.click("#theme-toggle")
    map_ready(page)
    layer = lambda name: page.evaluate("(n) => document.getElementById('map').map.getLayoutProperty(n, 'visibility')", name)       # noqa: E731
    assert layer("moment") == "none", "in the other theme, too"
    page.fill(".said-here input", "nosuchword")
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('.said-here b')?.textContent === '0 times on this trip'")
    assert box.locator(".plot").count() == 0 and page.locator("#said-key").is_hidden() and layer("moment") == "visible"
    page.fill(".said-here input", "")
    page.keyboard.press("Enter")
    page.wait_for_function("location.search === '?c=trip1&d=1'")
    assert box.locator("b").count() == 0
    assert_clean(page)


def test_a_word_on_the_map_that_has_pages_per_year(page, hot_site):
    goto(page, hot_site, "map.html?c=trip1&q=zebra")
    box = said_on(page)
    assert box.locator("b").inner_text() == "2,100 times on this trip" and "100 more said on this trip" in box.inner_text()
    assert_clean(page)


def test_map_far_out_the_moments_do_not_hide_the_route(page, trip_site):
    """With a long trip in view the dots stood shoulder to shoulder over the line."""
    goto(page, trip_site, "map.html?c=trip1")
    map_ready(page)
    page.evaluate("""() => {
      const m = document.getElementById('map').map;
      for (const l of m.getStyle().layers.filter((l) => l.source === "labels")) {
        m.setLayoutProperty(l.id, "visibility", "none");      // "Day 1" stands on the same spot
      }
      m.jumpTo({ center: [16.05, 48.0], zoom: 8 });           // flat, so exact without a card
    }""")
    map_ready(page)
    x, y = on_screen(page, 16.05, 48.0)                       # the moment "Intro"
    assert pixel(page, x + 6, y) == (0xc9, 0x43, 0x1c)


def test_map_days_trips_and_permalink(page, trip_site):
    trips = json.loads((trip_site["root"] / "site/data/trips.json").read_text())
    trips["trips"]["2"] = trips["trips"]["1"] | {"bbox": [130.0, 35.0, 131.0, 36.0]}
    page.route("**/data/trips.json", lambda r: r.fulfill(json=trips))
    goto(page, trip_site, "map.html")
    map_ready(page)
    assert page.locator("#days .trip-name").all_inner_texts() == ["Trip One", "Trip Two"] and page.locator("#days h2").inner_text() == "2\ntrips"
    page.unroute("**/data/trips.json")
    goto(page, trip_site, "map.html")
    map_ready(page)
    assert page.locator("#days .trip-meta").all_inner_texts() == ["2 days - 2 videos - 37 km"]
    page.click("#days .trip")
    page.wait_for_selector("#days .day")
    assert page.url.endswith("?c=trip1")
    assert page.locator("#days .badge").all_inner_texts() == ["Day 1", "Day 2"]
    assert page.locator("#days .moments li").all_inner_texts() == [
        "0:00:05\nIntro", "0:10:00\nCamp", "0:00:00\nDay 2"]
    page.click("#days .badge >> nth=1")
    page.wait_for_function("location.search === '?c=trip1&d=2'")
    map_ready(page)
    day2 = page.evaluate("document.getElementById('map').map.getBounds().toArray().flat()")
    assert day2[0] < 16.2 < day2[2] and day2[1] < 48.0 and day2[3] > 48.2
    page.reload()                                             # the address brings it back
    map_ready(page)
    assert page.locator('#days .badge[aria-pressed="true"]').inner_text() == "Day 2"
    page.get_by_role("button", name="Camp", exact=True).click()          # a name in the list shows it
    page.locator(".place-name", has_text="Camp").wait_for()
    page.route("**/data/trips.json", lambda r: r.fulfill(json=trips))
    goto(page, trip_site, "map.html?c=trip1")
    page.get_by_role("button", name="All trips").click()
    page.wait_for_function("location.search === ''")
    assert page.locator("#days .trip").count() == 2
    assert_clean(page)


def test_map_day_list_says_where_a_new_part_begins(page, trip_site):
    """Each part counts from zero, so without a word 0:00:00 stood after 0:10:00."""
    trips = json.loads((trip_site["root"] / "site/data/trips.json").read_text())
    ids = {v["yt"]: vid for vid, v in json.loads((trip_site["root"] / "site/data/videos.json").read_text()).items()}
    trips["trips"]["1"]["videos"] = {ids[A]: {"day": 1, "part": 1}, ids[C]: {"day": 1, "part": 2}}
    trips["trips"]["1"]["cut"] = 1                         # its nights are hidden: a day says what is drawn
    page.route("**/data/trips.json", lambda r: r.fulfill(json=trips))
    goto(page, trip_site, "map.html?c=trip1")
    page.wait_for_selector("#days .moments li")
    assert page.locator('#days [data-day="1"] .moments li').all_inner_texts() == [
        "Part 1", "0:00:05\nIntro", "0:10:00\nCamp", "Part 2", "0:00:00\nDay 2"]
    assert " km drawn" in page.locator('#days [data-day="1"]').inner_text()
    assert_clean(page)


def test_map_on_a_phone_cuts_no_name_and_covers_no_credit(page, trip_site):
    trips = json.loads((trip_site["root"] / "site/data/trips.json").read_text())
    east = json.loads(json.dumps(trips["trips"]["1"]))
    east["bbox"] = [130.0, 35.0, 131.0, 36.0]
    trips["trips"]["2"] = east
    page.route("**/data/trips.json", lambda r: r.fulfill(json=trips))
    titles = json.loads((trip_site["root"] / "site/data/collections.json").read_text().replace("Trip Two", "Trip Two and back"))
    page.route("**/data/collections.json", lambda r: r.fulfill(json=titles))       # too long to stand beside its dot
    page.set_viewport_size({"width": 390, "height": 844})
    goto(page, trip_site, "map.html")
    map_ready(page)
    named = """(from) => [...new Set(document.getElementById('map').map.queryRenderedFeatures(
      [[from, 0], [from + 2000, 2000]], {layers: ['names']}).map((f) => f.properties.name))].sort()"""
    assert page.evaluate(named, 0) == ["Trip One", "Trip Two and back"]
    assert page.evaluate(named, 390) == [], "no name reaches over the edge"
    sheet, credit = page.locator("#map-sheet").bounding_box(), page.locator("#credit").bounding_box()
    assert credit["y"] + credit["height"] <= sheet["y"] and (sheet["x"], sheet["x"] + sheet["width"]) == (12, 378), "as far from the right edge as from the left"
    assert page.locator("#days").is_hidden() and page.locator("#legend").is_hidden() and page.inner_text("#pull-says") == "2 trips"
    assert_clean(page)


def test_the_sheet_of_a_phone_opens_from_below(page, world_trip_site):
    """The map has the whole screen; its lists come with a press or with a finger that goes up."""
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 390, "height": 844})
    goto(page, world_trip_site, "map.html")
    map_ready(page)
    pull, days = page.locator("#pull"), page.locator("#days")
    assert page.inner_text("#pull-says") == "3 countries, 234 to go" and days.is_hidden() and pull.get_attribute("aria-expanded") == "false"
    assert page.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]") == [390, 844], "nothing to scroll"
    globe = on_screen(page, *page.evaluate("document.getElementById('map').map.getCenter().toArray()"))
    assert abs(globe[1] - (138 + page.locator("#map-sheet").bounding_box()["y"]) / 2) < 3, "in the middle of what is free"
    pull.click()
    assert days.is_visible() and pull.get_attribute("aria-expanded") == "true" and "back to the map" in pull.inner_text()
    page.locator("#ahead").click()
    page.get_by_text("still to go").first.wait_for()
    box = pull.bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 70, steps=4)
    page.mouse.up()
    assert days.is_hidden(), "a finger that goes down closes it"
    box = pull.bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] + 20)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] - 40, steps=4)
    page.mouse.up()
    assert days.is_visible(), "and one that goes up opens it"
    page.select_option("#year-pick", "2023")
    assert page.inner_text("#pull-says") == "1 country"
    page.get_by_role("button", name="Trips").click()
    page.wait_for_function("document.getElementById('map').map.getLayer('route')")
    assert days.is_hidden() and page.inner_text("#pull-says") == "1 trip" and "v=trips" in page.url
    pull.click()
    page.locator("#days .trip").click()
    page.wait_for_function("document.getElementById('pull-says').textContent === 'Trip One'")
    assert days.is_hidden(), "whoever chose a trip wants to see it"
    pull.click()
    page.locator("#days .badge").nth(1).click()
    page.wait_for_function("document.getElementById('pull-says').textContent === 'Trip One, Day 2'")
    map_ready(page)
    line = json.loads((world_trip_site["root"] / "site/data/trips.json").read_text())["trips"]["1"]["days"]["2"][0]      # cut at both ends (D-107)
    ends, sheet = [on_screen(page, *p[:2]) for p in (line[0], line[-1])], page.locator("#map-sheet").bounding_box()
    assert all(138 < y < sheet["y"] and 0 < x < 390 for x, y in ends), "the day is drawn on what is free of the map"
    assert_clean(page)


def test_the_map_opens_with_the_countries_and_old_links_with_a_trip(page, world_trip_site):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 1280, "height": 760})
    for path, on in (("map.html", "Countries"), ("map.html?v=countries", "Countries"), ("map.html?v=countries&y=2023", "Countries"),
                     ("map.html?v=trips", "Trips"), ("map.html?c=trip1", "Trips"), ("map.html?c=trip1&d=2", "Trips")):
        goto(page, world_trip_site, path)
        map_ready(page)
        assert page.locator('#view [aria-pressed="true"]').inner_text() == on, path
        assert path == "map.html" or page.url.endswith(path), "the address stays"
    pane, map_ = page.locator("#pane").bounding_box(), page.locator("#map").bounding_box()
    assert (map_["x"], map_["width"]) == (0, 1280) and pane["x"] == 24, "the list lies on the map"
    line = json.loads((world_trip_site["root"] / "site/data/trips.json").read_text())["trips"]["1"]["days"]["2"][0]      # cut at both ends (D-107)
    assert all(on_screen(page, *p[:2])[0] > pane["x"] + pane["width"] for p in (line[0], line[-1])), "and the day is beside it"
    assert_clean(page)


@pytest.mark.parametrize("width", [390, 1024])
def test_the_whole_route_stands_clear_of_the_legend(page, trip_site, width):
    page.set_viewport_size({"width": width, "height": 844})
    goto(page, trip_site, "map.html?c=trip1")
    map_ready(page)
    page.wait_for_function("""() => {
      const el = document.getElementById('map');
      return Math.abs(el.map.getCanvas().clientHeight - el.clientHeight) <= 1; }""")
    lies = "map-sheet" if width == 390 else "legend"
    clear = f"document.getElementById('{lies}').getBoundingClientRect().top > %f"
    assert page.evaluate(clear % (on_screen(page, 16.0, 48.0)[1] + 10)), "the first day begins at the lower end"
    page.evaluate("document.querySelector('header').style.paddingBottom = '140px'")      # a line more in the header
    page.wait_for_function("() => document.getElementById('map').getBoundingClientRect().top > 170")
    page.wait_for_function("""(lies) => {
      const el = document.getElementById('map');
      return el.getBoundingClientRect().top + el.map.project([16, 48]).y + 10 < document.getElementById(lies).getBoundingClientRect().top; }""", arg=lies)
    page.locator("#zoom-in").dispatch_event("click")                # a phone does it with two fingers
    page.locator("#map").dispatch_event("wheel")
    zoom = "document.getElementById('map').map.getZoom()"
    page.wait_for_function("() => !document.getElementById('map').map.isMoving()")
    near = page.evaluate(zoom)
    page.evaluate("document.querySelector('header').style.paddingBottom = '10px'")
    page.wait_for_function("() => document.getElementById('map').getBoundingClientRect().top < 170")
    page.evaluate("new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.evaluate(zoom) == near, "whoever moved the map keeps what they see"


@pytest.fixture(scope="module")
def photo_site(tmp_path_factory):
    """The trip with a satellite picture: one tile, green all over."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    write(root / geo.DIR / "trip1" / "route.gpx", TRIP_GPX.format(end="16.2"))
    geo.import_all(conn, root)
    (root / tiles.TILES).mkdir(parents=True)
    (root / tiles.TILES / satellite.NAME).write_bytes(raster_pmtiles((20, 140, 60)))
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s



def setting(page, name, close=True):
    """Presses a button in the box of the map's settings (D-251); returns it."""
    if page.locator("#settings-box").is_hidden():
        page.locator("#gear").click()
    button = page.locator("#settings-box").get_by_role("button", name=name, exact=True)
    button.click()
    if close:
        page.locator("#gear").click()
    return button


def pressed(page, box):
    """What is chosen in a switch of that box, open or not."""
    return page.locator(f"#{box} [aria-pressed='true']").text_content()


def test_map_switches_to_the_satellite_picture(page, photo_site):
    """Map or Satellite: the picture is really drawn, its source is named, the choice is
    kept, and the route stays on top."""
    goto(page, photo_site, "map.html?c=trip1")
    map_ready(page)
    ground = on_screen(page, 16.05, 48.12)
    assert pixel(page, *ground) == (0xff, 0xff, 0xff)            # the drawn map, light
    setting(page, "Satellite")
    page.wait_for_function("document.getElementById('map').map.getLayer('photo')")
    map_ready(page)
    assert pixel(page, *ground) == (20, 140, 60)
    assert pixel(page, *on_screen(page, *BARE_LINE)) == (0xc9, 0x43, 0x1c)
    assert "NASA Blue Marble" in page.inner_text("#credit")
    page.reload()
    map_ready(page)
    assert pressed(page, "background") == "Satellite"
    assert pixel(page, *ground) == (20, 140, 60)
    setting(page, "Drawn")
    page.wait_for_function("!document.getElementById('map').map.getLayer('photo')")
    map_ready(page)
    assert pixel(page, *ground) == (0xff, 0xff, 0xff)
    assert_clean(page)


def test_the_globe_turns_until_it_is_touched(page, photo_site):
    goto(page, photo_site, "map.html")
    map_ready(page)
    lng = "document.getElementById('map').map.getCenter().lng"
    assert pressed(page, "turn") == "Off"
    before = page.evaluate(lng)
    setting(page, "On")
    assert pressed(page, "turn") == "On"
    page.wait_for_function(f"(from) => Math.abs({lng} - from) > 0.3", arg=before)
    box = page.locator("#map").bounding_box()
    page.mouse.move(box["x"] + 200, box["y"] + 200)
    page.mouse.down()
    assert pressed(page, "turn") == "Off"
    held = page.evaluate(lng)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.evaluate(lng) == held
    page.mouse.up()
    assert_clean(page)


def test_no_background_switch_without_a_picture(page, trip_site):
    goto(page, trip_site, "map.html")
    map_ready(page)
    page.locator("#gear").click()
    assert page.locator("#background").is_hidden() and page.locator("#turn").is_visible()


def visited(root, conn):
    """Three visits in three years, one layover: South Korea 2023, Japan 2024 (over Qatar),
    Germany 2025."""
    conn.execute("UPDATE videos SET date_override='2025-02-01' WHERE youtube_id=?", (B,))
    conn.commit()
    for code, yid, kind in (("JP", A, "stream"), ("QA", A, "transit"), ("DE", B, "stream"),
                            ("KR", C, "stream")):
        places.add(conn, root, code, [yid], kind=kind)
    tick_all(conn, root)


@pytest.fixture(scope="module")
def world_site(tmp_path_factory):
    """Three countries visited, no trip with a route and no map file at all."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch")
    visited(root, conn)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


@pytest.fixture(scope="module")
def world_trip_site(tmp_path_factory):
    """The same visits beside a trip with a route, and a satellite picture, green all over."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    write(root / geo.DIR / "trip1" / "route.gpx", TRIP_GPX.format(end="16.2"))
    geo.import_all(conn, root)
    (root / tiles.TILES).mkdir(parents=True)
    (root / tiles.TILES / satellite.NAME).write_bytes(raster_pmtiles((20, 140, 60)))
    visited(root, conn)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


# The whole globe is drawn without a graphics card here, 200 ms a frame in a full window.
SMALL = {"width": 1000, "height": 560}
LIT = """() => { const m = document.getElementById('map').map;
  return m.getSource('countries') ? m.querySourceFeatures('countries')
    .filter((f) => m.getFeatureState({ source: 'countries', id: f.id }).is === 'visited')
    .map((f) => f.properties.c).filter((c, i, all) => all.indexOf(c) === i).sort().join(' ') : null; }"""


def test_countries_light_up_in_the_order_of_their_dates(page, world_site):
    """T-039's proof: three visits, three countries, year by year; without a trip, without a
    map file and without a press the page is about countries."""
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size(SMALL)
    goto(page, world_site, "map.html")
    map_ready(page)
    assert page.locator("#nav-map").is_visible() and page.locator("#view").is_hidden()
    assert pressed(page, "turn") == "Off"                                    # reduced motion
    assert page.inner_text("#days .land-head").split("\n") == ["3", "countries", "234 to go"], "the one only passed through is neither"
    assert [t.split("\n") for t in page.locator(".lands a").all_inner_texts()] == [["Germany", "1 stream"], ["Japan", "1 stream"], ["South Korea", "1 stream"]]
    assert page.locator(".lands a").last.get_attribute("title") == "1 stream, first 1 June 2023"
    page.get_by_text("In numbers").click()
    assert "3 of the 193 UN members - passed through: 1" in page.inner_text("#days") and page.locator(".continent").count() == 7
    assert "No country is noted yet" not in page.inner_text("#days"), "the first video has one"
    assert page.locator("#year-pick option").all_inner_texts() == ["All years", "2025", "2024", "2023"]
    for year, said, lit in (("2024", ["1", "country in 2024", "The whole year"], "JP"), ("", ["3", "countries", "234 to go"], "DE JP KR"), ("2023", ["1", "country in 2023", "The whole year"], "KR")):
        page.select_option("#year-pick", year)
        assert page.inner_text("#days .land-head").split("\n") == said and page.evaluate(LIT) == lit and page.input_value("#year-pick") == year
    assert "y=2023" in page.url
    page.reload()
    map_ready(page)
    assert page.inner_text("#days .big-count b") == "1", "the year is in the link"
    assert_clean(page)


def test_a_site_that_takes_no_ideas_asks_for_none(page, world_site):
    goto(page, world_site, "index.html")
    page.locator("#the-way a, a#the-way").first.wait_for()
    assert page.locator("#give").is_hidden() and page.get_by_text("Send an idea").locator("visible=true").count() == 0
    goto(page, world_site, "country.html?idea")
    page.get_by_role("heading", name="Countries", exact=True).wait_for()
    assert page.get_by_role("link", name="Japan").get_attribute("href") == "country.html?c=JP"
    assert_clean(page)


def test_the_own_count_stands_above_what_was_found(page, tmp_path):
    """T-122: the streamer counts 5 where the archive knows 2, and the goal is 100."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    places.add(conn, root, "KR", [C])                     # 2023
    places.add(conn, root, "JP", [B])                     # 2024
    (root / "data/diary/goal.toml").write_text(f'[[goal]]\ncountries = 100\n[[own]]\ncountries = 5\nvideo = "{B}"\nt = "0:00:03"\n', encoding="utf-8")
    export.export(conn, cfg, root)
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size(SMALL)
    with _served(root, conn, cfg) as site:
        goto(page, site, "map.html")
        map_ready(page)
        assert page.inner_text("#days .land-head").split("\n") == ["5", "countries", "95 to go"]
        said = page.get_by_role("link", name="the streamer's own count, 5 March 2024")
        assert said.get_attribute("href") == f"stream.html?v={B}&t=3"
        page.get_by_text("In numbers").click()
        assert "5 of 100 countries, the goal" in page.inner_text("#days")
        text = page.inner_text("#days")
        assert "2 of them are found in the streams so far" in text and "2 of the 193 UN members" in text
        page.select_option("#year-pick", "2024")
        assert page.inner_text("#days .land-head").split("\n") == ["1", "country in 2024", "The whole year"] and not said.is_visible(), "it counts all years"
        page.evaluate("localStorage.setItem('language', 'ko')")
        goto(page, site, "map.html")
        page.get_by_text("\uc2a4\ud2b8\ub9ac\uba38\uac00 \uc9c1\uc811 \uc13c \uc218").wait_for()
        assert_clean(page)


def test_countries_say_from_which_year_they_are_known(page, tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    places.add(conn, root, "JP", [B])                     # 2024; C is a year older
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        goto(page, site, "map.html")
        page.get_by_text("In numbers").click()
        page.get_by_text("No country is noted yet for the 1 video before 2024.").wait_for()


def test_countries_beside_trips_and_a_press_opens_the_streams(page, world_trip_site):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size(SMALL)
    goto(page, world_trip_site, "map.html?v=trips")
    map_ready(page)
    assert page.locator('#background [aria-pressed="true"]').inner_text() == "Drawn"
    assert page.locator("#years").is_hidden() and page.locator("#days .trip").is_visible()
    page.get_by_role("button", name="Countries").click()
    page.wait_for_function("document.getElementById('map').map.getLayer('country')")
    map_ready(page)
    assert "v=countries" in page.url and page.locator("#days .trip").count() == 0
    assert pressed(page, "background") == "Satellite"
    page.evaluate("document.getElementById('map').map.jumpTo({ center: [114, 37], zoom: 3 })")
    map_ready(page)
    assert pixel(page, *on_screen(page, 128.0, 36.4)) == (20, 140, 60), "visited: the picture itself"
    red, green, _ = pixel(page, *on_screen(page, 104, 36))
    assert green < 90 and red < 20, "still to go: darkened"
    tip = page.locator(".map-tip")
    page.mouse.move(*on_screen(page, 104, 36))
    tip.wait_for()
    assert tip.inner_text().split("\n") == ["China", "still to go"]
    page.mouse.move(*on_screen(page, 128.0, 36.4))
    page.wait_for_function("document.querySelector('.map-tip b').textContent === 'South Korea'")
    assert tip.inner_text().split("\n")[1:3] == ["1 stream", "1 hour"] and page.locator(".place").count() == 0
    page.mouse.move(*on_screen(page, 145, 25))
    tip.wait_for(state="hidden")
    setting(page, "On")
    lng = "document.getElementById('map').map.getCenter().lng"
    page.wait_for_function(f"(from) => {lng} !== from", arg=page.evaluate(lng))
    page.mouse.move(*on_screen(page, 100, 36))
    tip.wait_for()
    held = page.evaluate(lng)
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert page.evaluate(lng) == held and tip.is_visible(), "it waits while somebody reads"
    page.mouse.move(2, 2)
    page.wait_for_function(f"(from) => {lng} !== from", arg=held)
    setting(page, "Off")
    page.mouse.click(*on_screen(page, 128.0, 36.4))
    page.wait_for_url("**/country.html?c=KR")
    page.get_by_role("link", name="Show all 1").click()
    page.wait_for_url("**/index.html?p=KR")
    page.wait_for_function("document.querySelectorAll('.rows > li').length === 1")
    assert chosen(page) == ["South Korea"]
    page.get_by_role("link", name="All about South Korea").click()
    page.wait_for_url("**/country.html?c=KR")
    page.go_back()
    page.locator(".picked").wait_for()
    page.get_by_role("button", name="Clear filters").click()
    page.wait_for_function("document.querySelectorAll('.rows > li').length === 3")
    assert "p=" not in page.url
    goto(page, world_trip_site, "map.html?v=countries")
    page.get_by_role("button", name="Trips").click()
    page.wait_for_function("document.getElementById('map').map.getLayer('route')")
    assert page.locator("#years").is_hidden() and page.locator("#days .trip").count() == 1
    assert_clean(page)


def test_the_countries_globe_turns_by_itself(page, world_site):
    page.set_viewport_size(SMALL)
    goto(page, world_site, "map.html")
    page.wait_for_function("document.getElementById('map').map?.getSource('countries')")
    lng = "document.getElementById('map').map.getCenter().lng"
    before = page.evaluate(lng)
    page.wait_for_function(f"(from) => Math.abs({lng} - from) > 0.3", arg=before)
    setting(page, "Off")
    assert pressed(page, "turn") == "Off"
    assert_clean(page)


def test_map_without_webgl_still_lists_the_days(browser, trip_site):
    ctx = browser.new_context()
    ctx.add_init_script("""const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
        return kind.startsWith('webgl') ? null : get.call(this, kind, ...rest); };""")
    pg = ctx.new_page()
    pg.set_default_timeout(TIMEOUT_MS)
    pg.goto(trip_site["url"] + "/map.html?c=trip1")
    pg.wait_for_selector("#days .day")
    assert "needs WebGL" in pg.inner_text("#map-note")
    assert pg.locator("#days .moments a").count() == 3 and pg.locator("#legend").is_hidden()
    ctx.close()


def test_the_map_tab_needs_a_route(page, site, trip_site):
    for path in ("index.html", "words.html"):
        goto(page, site, path)
        assert page.locator("#nav-map").is_hidden()
        goto(page, trip_site, path)
        page.locator("#nav-map").wait_for()
    goto(page, site, "map.html")                              # an old link says so
    page.wait_for_function("document.getElementById('map-note').textContent !== ''")
    assert page.inner_text("#map-note") == "No trip has a route yet."


def test_the_numbers_of_everything_lead_to_the_streams(page, world_site):
    """The seed's three videos of 100 s; the numbers themselves are tested in test_stats.py. An old link to the
    page Stats leads to them (D-208)."""
    page.goto(world_site["url"] + "/stats.html")
    page.wait_for_url("**/year.html")
    page.locator(".records li").first.wait_for()
    counted = json.loads((world_site["root"] / "site/data/stats.json").read_text())
    strip = [t.split("\n") for t in page.locator(".strip > div").all_inner_texts()]
    assert strip[0] == ["3 streams", "since 1 June 2023"] and strip[2] == ["3 countries", "on the map"]
    assert strip[3] == [f"{counted['words']} words said", f"{counted['different']} different ones"] and len(strip) == 4, "no trip, no kilometres"
    ahead = page.get_by_role("region", name="Still ahead").locator(".continent")
    assert ahead.count() == 12 and ahead.first.inner_text().split("\n") == ["10 countries", "3 of 10"]
    assert [a.is_visible() for a in ahead.all()] == [True] * 3 + [False] * 9, "the nearest; the rest on a press"
    page.get_by_text("9 more", exact=True).click()
    assert ahead.last.is_visible() and page.locator(".reached").count() == 0
    years = page.get_by_role("region", name="Hours live per year").locator(".plot a")
    assert [a.split(":")[0] for a in years.evaluate_all("(all) => all.map((a) => a.title)")] == ["2023", "2024", "2025"]
    assert years.first.get_attribute("href") == "year.html?y=2023"
    goto(page, world_site, "index.html?y=2023-06")
    page.wait_for_function("document.querySelectorAll('#videos > li').length === 1")
    assert chosen(page) == ["June 2023"]
    goto(page, world_site, "year.html")
    weeks = page.get_by_role("region", name="Busiest weeks").locator("li a")
    week = weeks.first.get_attribute("href").split("w=")[1]
    weeks.first.click()
    page.wait_for_function("document.querySelectorAll('#videos > li').length === 1")
    assert page.locator('.hm-cell[aria-pressed="true"]').get_attribute("data-week") == week
    assert_clean(page)


# --- moments ----------------------------------------------------------------

@pytest.fixture(scope="module")
def moment_site(tmp_path_factory):
    """Three chosen moments; A and C belong to a trip, A's is for somebody new."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=65", "Fish market")], tags=["food"], start=True)
    moments.add(conn, root, [(f"https://youtu.be/{B}?t=3", "The wrong bus"),
                             (f"https://youtu.be/{C}?t=7", "Breakfast")], tags=["fails", "food"])
    give_pictures(root, A, B)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


AS_WRITTEN = "Math.random = () => .999999;"        # chance leaves the order of the file


def test_moments_page_filters_by_tag_and_trip(page, moment_site):
    page.add_init_script(AS_WRITTEN)
    goto(page, moment_site, "index.html")
    page.get_by_role("link", name="All moments").click()
    page.locator("#cards .card").first.wait_for()
    cards = page.locator("#cards h3")
    assert page.locator("#start-cards h3").all_inner_texts() == ["Fish market"]
    assert cards.all_inner_texts() == ["The wrong bus", "Breakfast"], "what stands above is not repeated"
    assert page.inner_text("#all-title") == "More moments"
    assert page.locator("#start-cards .side-meta").inner_text() == "1 March 2024, Trip One, day 1"
    picture = page.locator("#start-cards .play-pic")
    assert picture.locator("img").get_attribute("src") == "data/pictures/1.jpg" and picture.inner_text() == "0:01:05", "where in the stream"
    assert picture.bounding_box()["width"] >= 290 and page.locator("#start-cards .card button").count() == 3, "the picture, and two small signs"
    assert page.locator("#cards .card").nth(0).locator(".play-pic img").count() == 1
    assert page.locator("#cards .card").nth(1).locator(".play-pic").count() == 1 and page.locator("#cards .card").nth(1).locator("img").count() == 0, "a stream without a picture"
    assert page.locator("#tags button").all_inner_texts() == ["all 3", "food 3", "fails 2"]
    page.get_by_role("button", name="fails 2").click()
    assert cards.all_inner_texts() == ["The wrong bus", "Breakfast"]
    assert page.locator("#start-here").is_hidden() and page.inner_text("#all-title") == "All moments"
    page.get_by_role("button", name="food 3").click()
    assert cards.all_inner_texts() == ["The wrong bus", "Fish market", "Breakfast"], "a tag shows all of its moments"
    page.get_by_role("button", name="fails 2").click()
    page.locator("#f-trip").select_option("trip1")
    assert cards.all_inner_texts() == ["Breakfast"] and page.url.endswith("?k=fails&c=trip1")
    page.reload()
    page.locator("#cards .card").first.wait_for()
    assert cards.all_inner_texts() == ["Breakfast"]
    assert page.locator('#tags [aria-pressed="true"]').inner_text() == "fails 2"
    page.get_by_role("button", name="all 3").click()
    page.locator("#f-trip").select_option("")
    assert cards.count() == 2 and page.locator("#start-here").is_visible() and page.url.endswith("moments.html")
    assert_clean(page)


def test_a_moment_plays_from_its_picture(page, moment_site):
    page.add_init_script(AS_WRITTEN)
    """D-209: the press asks YouTube for that second, on a phone as well, where the picture has the whole width."""
    page.route("**://*.youtube-nocookie.com/**", lambda r: r.fulfill(content_type="text/html", body="<title>player</title>"))
    page.set_viewport_size({"width": 390, "height": 800})
    goto(page, moment_site, "moments.html")
    page.locator("#cards .card").first.wait_for()
    picture, text, signs = (page.locator(f"#cards .card >> nth=0 >> {w}").bounding_box() for w in (".play-pic", ".card-text", ".card-signs"))
    assert picture["width"] > 350 and text["y"] >= picture["y"] + picture["height"] and signs["x"] >= text["x"] + text["width"] - 1
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    assert_clean(page)
    page.get_by_role("button", name="Play here: The wrong bus, 0:00:03").click()
    assert re.search(rf"embed/{B}\?autoplay=1&start=3$", page.locator(".player iframe").get_attribute("src"))
    assert page.locator(".player").get_by_role("link", name="Open on YouTube").get_attribute("href") == f"https://youtu.be/{B}?t=3"
    assert page.locator(".player").get_by_role("link", name="The whole stream").get_attribute("href") == f"stream.html?v={B}&t=3"
    assert page.locator(".player").get_by_role("button", name="Suggest this moment").count() == 0, "it is chosen already"
    page.keyboard.press("Escape")
    altered(page, moment_site, "meta", lambda m: m | {"features": {"play_here": False}})
    goto(page, moment_site, "moments.html")
    page.locator("#cards .card").first.wait_for()
    link = page.locator("#cards a.play-pic").first
    assert link.get_attribute("href") == f"stream.html?v={B}&t=3" and "plays here" not in page.inner_text("#how-it-plays")
    assert page.log["errors"] == []


def test_a_moment_names_its_country(page, world_site):
    page.add_init_script(AS_WRITTEN)
    """Where no trip says where it was: from the countries of its stream."""
    page.route("**/data/moments.json", lambda r: r.fulfill(json=[{"v": 1, "t": 5, "title": "By the river", "len": 20}, {"v": 2, "t": 5, "title": "Up the hill", "len": 20}]))
    altered(page, world_site, "meta", lambda m: m | {"moments": 2})
    lands = json.loads((world_site["root"] / "site/data/places.json").read_text())["countries"]
    goto(page, world_site, "moments.html")
    page.locator("#cards .card").nth(1).wait_for()
    for n, vid in enumerate((1, 2)):
        named = [c[1] for c in lands if vid in c[4]]
        assert named and page.locator("#cards .side-meta").nth(n).inner_text().split(", ")[1:] == named
    assert_clean(page)


# --- one trip ---------------------------------------------------------------

TOLD = """[[challenge]]
trip = "loop"
title = "Sleep under a lighthouse"
status = "done"
note = "The keeper said yes."
video = "loop0000001"
t = "0:20:00"
[[challenge]]
trip = "loop"
title = "500 km by bicycle"
have = 470
of = 500
unit = "km"
[[challenge]]
trip = "loop"
title = "No plastic bottle"
status = "failed"
""" + "".join(f'[[challenge]]\ntrip = "loop"\ntitle = "More {n}"\nstatus = "{s}"\n'
              for n, s in enumerate(["done", "done", "open"])) + """[[words]]
trip = "loop"
words = ["ferry", "world"]
"""


@pytest.fixture(scope="module")
def told_site(tmp_path_factory):
    """`Island loop`: a stream in two parts on day 1, nothing on day 2, one stream on day 3, a
    route, challenges, words, moments. The seed's `Trip One` spans nine months; `Cooking` is
    no trip."""
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    conn.executemany("INSERT INTO collections (id, slug, title, kind) VALUES (?,?,?,?)",
                     [(2, "loop", "Island loop", "trip"), (3, "cooking", "Cooking", "tag")])
    for n, (day, title, date, dur) in enumerate([(1, "Loop [Part 1]", "2025-04-18", 5400), (1, "Loop [Part 2]", "2025-04-18", 5400),
                                                 (3, "Back home", "2025-04-20", 1800)], 1):
        write_srt(root / f"data/subs/loop000000{n}.en.srt", [(5 * i + 1, "ferry") for i in range(4)] + [(30, "world")])
        vid = conn.execute("INSERT INTO videos (youtube_id, title, duration, stream_date, subs_path, subs_status) "
                           "VALUES (?,?,?,?,?,'fetched')",
                           (f"loop000000{n}", title, dur, date, f"data/subs/loop000000{n}.en.srt")).lastrowid
        conn.execute("INSERT INTO video_collections (video_id, collection_id, day) VALUES (?,2,?)", (vid, day))
    conn.execute("INSERT INTO video_collections (video_id, collection_id) VALUES (2, 3)")
    names = [*(f"Chapter {n}" for n in range(1, 10)), "The stalker is back"]
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) SELECT id, ?, ?, ? FROM videos WHERE youtube_id=?",
                     [(n, 60 * n, name, "loop0000001") for n, name in enumerate(names)] + [(0, 5, "A goat", "loop0000002")])
    give_pictures(root, "loop0000001", "loop0000002")
    conn.commit()
    write(root / geo.DIR / "loop" / "route.gpx", TRIP_GPX.format(end="16.2"))
    geo.import_all(conn, root)
    write(root / recap.FILE, TOLD)
    recap.apply(conn, root)
    places.add(conn, root, "JP", [B])
    places.add(conn, root, "KR", ["loop0000001"])
    tick_all(conn, root)
    moments.add(conn, root, [("https://youtu.be/loop0000003?t=9", "Last wave"), ("https://youtu.be/loop0000001?t=99", "First wave"),
                             (f"https://youtu.be/{B}?t=3", "Elsewhere")])
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def test_trip_page_tells_one_trip(page, told_site):
    goto(page, told_site, "year.html")
    page.locator("header nav").get_by_role("link", name="Trips").click()
    page.get_by_role("link", name="Island loop").click()
    page.locator("#trip-cards .card").first.wait_for()
    assert page.locator("#trip-title").inner_text() == "Island loop" and page.title().startswith("Island loop")
    assert page.locator("#trip-when").inner_text() == "18-20 Apr 2025, South Korea, number 2 in this archive"
    km = json.loads((told_site["root"] / "site/data/trips.json").read_text())["trips"]["2"]["km"]
    assert page.locator("#trip-sums").inner_text().split(".")[0] == f"4 hours live, 2 streams, {km} km, 15 words"
    assert page.get_by_role("link", name="Open the map").get_attribute("href") == "map.html?c=loop"
    assert page.get_by_role("region", name="Route").locator(".hint").first.inner_text() == "The map leaves out the nights."
    box = page.get_by_role("region", name="Challenges")
    assert box.locator(".side-head .side-meta").inner_text() == "3 of 6, one failed, 2 not finished"
    rows = page.locator(".challenge")
    assert rows.count() == 5 and rows.nth(0).locator(".side-meta").inner_text() == "Day 1. The keeper said yes."
    assert rows.nth(0).get_by_role("link", name="Open at 0:20:00").get_attribute("href") == "stream.html?v=loop0000001&t=1200"
    assert [r.split("\n")[1] for r in rows.all_inner_texts()[:3]] == ["done", "not finished", "failed"]
    assert "470 of 500 km" in rows.nth(1).inner_text()
    share = rows.nth(1).locator(".part-bar").evaluate("(e) => e.firstChild.offsetWidth / e.offsetWidth")
    assert 0.92 < share < 0.96
    box.get_by_role("button", name="Show 1 more").click()
    assert rows.count() == 6
    chips = page.get_by_role("region", name="The words of this trip").locator("a")
    assert chips.all_inner_texts() == ["ferry 12", "world 3"]
    assert chips.first.get_attribute("title") == "12 times, and in no other stream"
    assert page.locator("#trip-cards h3").all_inner_texts() == ["First wave", "Last wave"]
    assert page.locator("#to-moments").is_hidden()
    assert_clean(page)


@pytest.mark.browser
def test_a_challenge_of_no_trip_does_not_break_the_trips_page(page, told_site):
    """D-261: recap.json has an entry "0" then, and no collection has that number. The page said "did not load"."""
    with urllib.request.urlopen(told_site["url"] + "/data/recap.json") as r:
        said = json.load(r) | {"0": {"challenges": [{"title": "See a whale", "status": "open"}]}}
    page.route("**/data/recap.json", lambda route: route.fulfill(json=said))
    for path in ("trip.html", "trip.html?c=loop"):
        goto(page, told_site, path)
        page.get_by_text("Island loop").first.wait_for()
        assert "did not load" not in page.inner_text("body")
    assert_clean(page)


def test_trip_page_opens_on_the_first_day_and_steps_through_the_others(page, told_site):
    """T-059, D-208: a press on a picture shows what happened that day. Never the last day first, and never a
    chapter that does not come up by chance (D-114)."""
    goto(page, told_site, "trip.html?c=loop")
    day, days = page.locator(".box-day"), page.get_by_role("tablist", name="the days")
    day.locator(".day-part").first.wait_for()
    assert day.locator("h2").inner_text() == "Day 1" and "d=" not in page.url
    assert re.fullmatch(r"18 April 2025, South Korea, 3\.0 h live, \d+ km drawn", day.locator(".side-head .side-meta").inner_text())
    assert [t.split("\n") for t in days.locator("> *").all_inner_texts()] == [["3.0 h", "Day 1 18 Apr", "South Korea"], ["no stream", "19 Apr"], ["0.5 h", "Day 3 20 Apr"]], "nobody knows where the last one was"
    assert [i.get_attribute("src") for i in days.locator("img").all()] == ["data/pictures/4.jpg"], "of the longest part; the last day has none"
    assert [t.split(", ")[::2] for t in day.locator(".day-part > p").all_inner_texts()] == [["Part 1", "9 chapters"], ["Part 2", "1 chapter"]]
    one = day.locator(".day-part").first
    assert one.locator(".chapter").count() == 8
    one.get_by_role("button", name="Show 1 more").click()
    assert one.locator(".chapter").all_inner_texts() == [f"Chapter {n}" for n in range(1, 10)]
    assert one.locator("a.at").nth(1).get_attribute("href") == "stream.html?v=loop0000001&t=60"
    data = told_site["root"] / "site/data"
    assert "stalker" not in page.content() + (data / "chapters/2.json").read_text() and "stalker" in (data / "titles.json").read_text()
    bright = page.locator(".minimap .today")
    assert bright.get_attribute("d") and page.locator(".minimap .way.faint").count() == 1
    assert day.get_by_role("link", name="Day 1 on the map").get_attribute("href") == "map.html?c=loop&d=1"

    assert day.get_by_role("button", name="the day before").is_disabled()
    day.get_by_role("button", name="the day after").click()
    assert day.locator("h2").inner_text() == "Day 3" and page.url.endswith("trip.html?c=loop&d=2025-04-20")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "the day before", "the last day: the other button"
    assert days.locator('[aria-selected="true"]').get_attribute("data-day") == "2025-04-20"
    assert day.locator(".side-meta").all_inner_texts() == ["20 April 2025, 0.5 h live"]
    assert day.locator(".chapter").all_inner_texts() == ["Back home"], "its title, when nobody wrote chapters"
    assert not bright.get_attribute("d") and page.locator(".minimap .way.faint").count() == 0, "a day without a route"
    page.reload()
    page.wait_for_function("document.querySelector('.box-day h2')?.textContent === 'Day 3'")
    days.get_by_role("tab").first.click()
    assert day.locator("h2").inner_text() == "Day 1"
    page.keyboard.press("ArrowRight")
    assert day.locator("h2").inner_text() == "Day 3" and page.evaluate("document.activeElement.dataset.day") == "2025-04-20"
    page.keyboard.press("ArrowRight")
    assert day.locator("h2").inner_text() == "Day 3", "there is no other"
    goto(page, told_site, "trip.html?c=loop&d=1999-01-01")
    page.wait_for_function("document.querySelector('.box-day h2')?.textContent === 'Day 1'")
    assert_clean(page)


def test_a_day_pressed_before_its_chapters_are_here_stays_open(page, told_site):
    held = []
    page.route("**/data/chapters/2.json", lambda r: held.append(r))
    with page.expect_request("**/data/chapters/2.json"):
        goto(page, told_site, "trip.html?c=loop")
    page.locator(".day-tab").last.click()
    held.pop().continue_()
    page.wait_for_function("document.querySelector('.box-day h2')?.textContent === 'Day 3' && !document.querySelector('.box-day').hidden")
    assert page.url.endswith("&d=2025-04-20")


def test_the_cards_of_all_trips_are_equal_and_say_what_is_still_to_come(page, told_site):
    """The last of an odd number was as wide as the page, its picture blown up: a rule for the doors of the first page.
    And a trip whose newest days still wait (D-107) had fewer streams here than on the first page, without a word."""
    altered(page, told_site, "recap", lambda trips: trips | {"2": trips["2"] | {"later": 2}})
    for width in (1366, 800, 390):
        page.set_viewport_size({"width": width, "height": 800})
        goto(page, told_site, "trip.html")
        cards = page.locator(".trip-card")
        cards.first.wait_for()
        assert page.locator(".trip-grid").count() == 2 and cards.count() == 3, "two trips, and one series alone in its line"
        assert len({round(cards.nth(i).bounding_box()["width"]) for i in range(3)}) == 1, width
        assert cards.first.inner_text().endswith(" km. 2 newer videos will be counted here in some days.")
        assert "newer" not in cards.nth(1).inner_text()
    assert_clean(page)


def test_trip_page_of_one_day_has_no_row_and_no_steps(page, told_site):
    recaps = json.loads((told_site["root"] / "site/data/recap.json").read_text())
    recaps["2"]["days"] = recaps["2"]["days"][:1]
    page.route("**/data/recap.json", lambda r: r.fulfill(json=recaps))
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".box-day .day-part").first.wait_for()
    assert page.locator(".box-day h2").inner_text() == "Day 1"
    assert page.locator(".day-row").count() == 0 and page.locator(".steps").count() == 0
    assert_clean(page)


def test_trip_page_days_and_words_open_their_streams(page, told_site):
    goto(page, told_site, "trip.html?c=loop")
    page.get_by_role("link", name="Its streams in the list").click()
    page.wait_for_function("document.querySelectorAll('#videos > li').length === 2")
    assert chosen(page) == ["Island loop", "18 April 2025"]
    page.reload()
    page.wait_for_function("document.querySelectorAll('#videos > li').length === 2")
    page.locator("#videos .on-trip").first.click()         # and back to that day
    page.wait_for_url("**/trip.html?c=loop&d=2025-04-18")
    page.get_by_role("link", name="world 3").click()
    searched(page)
    assert page.locator("#summary").inner_text() == "3 times in 3 videos"


def test_every_trip_on_one_page_and_from_one_to_the_next(page, told_site):
    """D-208: no drop-down. The newest trip first, series that are no trips below; a long one is drawn by month;
    what a trip does not have is not there; the arrows of the page and of the browser go from one to the other."""
    goto(page, told_site, "trip.html")
    cards = page.locator(".trip-card")
    cards.first.wait_for()
    assert page.inner_text("#trips-title") == "2 trips" and page.locator("#trips-cards h3").inner_text() == "Series" and page.locator("select").count() == 0
    assert page.locator(".trip-card > a").all_inner_texts() == ["Island loop", "Trip One", "Cooking"]
    km = json.loads((told_site["root"] / "site/data/trips.json").read_text())["trips"]["2"]["km"]
    assert cards.first.inner_text().split("\n") == ["Island loop", "18-20 Apr 2025", "South Korea", f"2 days, 2 streams, {km} km"]
    assert page.locator(".way-chip").count() == 1 and page.inner_text("#trips-sum").endswith("One of them is on the map.")
    assert page.locator("#trips-hint a").get_attribute("href") == "map.html?v=trips"
    years = page.locator("#trips-years button")
    assert years.all_inner_texts() == ["All", "2025", "2024", "2023"]
    years.nth(2).click()
    assert "Island loop" not in page.locator(".trip-card > a").all_inner_texts() and page.url.endswith("trip.html?y=2024")
    assert page.evaluate("document.activeElement.textContent") == "2024"
    page.reload()
    page.locator('#trips-years [aria-pressed="true"]').get_by_text("2024").wait_for()
    years.first.click()
    assert cards.count() == 3 and page.url.endswith("trip.html")

    page.get_by_role("link", name="Trip One").click()
    months = page.get_by_role("region", name="Hours live per month")
    months.wait_for()
    assert page.url.endswith("trip.html?c=trip1") and months.locator(".plot > *").count() == 10
    assert page.evaluate("document.activeElement.id") == "trip-title", "a screen reader goes on at the new heading"
    assert months.locator(".plot a").last.get_attribute("href") == "index.html?c=trip1&y=2024-03"
    assert page.locator(".challenge, #trip-one .minimap, #trip-cards .card, .day-row").count() == 0
    assert page.inner_text("#trip-before") == "the first trip"
    page.get_by_role("link", name="the next trip Island loop").click()
    page.locator(".box-day .day-part").first.wait_for()
    assert page.url.endswith("trip.html?c=loop") and page.inner_text("#trip-after") == "the newest trip"
    page.locator(".day-tab").last.click()
    page.go_back()
    page.wait_for_function("document.getElementById('trip-title').textContent === 'Trip One'")
    page.go_forward()
    page.wait_for_function("document.querySelector('.box-day h2')?.textContent === 'Day 3'")
    page.get_by_role("link", name="All trips").click()
    page.locator(".trip-card").first.wait_for()
    assert page.locator("#trip-one").is_hidden() and page.url.endswith("trip.html") and page.title().startswith("Trips")
    page.get_by_role("link", name="Cooking").click()
    page.wait_for_function("document.getElementById('trip-title').textContent === 'Cooking'")
    assert page.locator("#trip-cards h3").all_inner_texts() == ["Elsewhere"] and page.locator(".neighbour").count() == 0, "the only series"
    page.reload()
    page.wait_for_function("document.getElementById('trip-title').textContent === 'Cooking'")
    goto(page, told_site, "trip.html?c=gone")
    page.locator(".trip-card").first.wait_for()
    assert_clean(page)


def test_trip_page_gives_no_number_of_failures_when_told_so(page, told_site):
    """`[features] count_failed = false` (D-109); the failed one stays in the list."""
    def answer(route):
        body = json.loads((told_site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
        route.fulfill(json={**body, "features": {"count_failed": False}})
    page.route("**/data/meta.json", answer)
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".challenge").first.wait_for()
    assert page.get_by_role("region", name="Challenges").locator(".side-head .side-meta").inner_text() == "3 done"
    assert page.locator(".is.failed").count() == 1


def test_a_long_trip_scrolls_to_its_day(page, told_site):
    """The row goes on to the right; the day that was asked for is in sight, and the page does not move sideways."""
    recaps = json.loads((told_site["root"] / "site/data/recap.json").read_text(encoding="utf-8"))
    recaps["2"]["days"] = [[f"2025-{4 + n // 30:02}-{n % 30 + 1:02}", 9, 1] for n in range(58) if n not in (20, 21, 22)]
    page.route("**/data/recap.json", lambda r: r.fulfill(json=recaps))
    row, on = page.locator(".day-row"), page.locator('.day-tab[aria-selected="true"]')
    for width in (1280, 390):
        page.set_viewport_size({"width": width, "height": 800})
        for date in ("2025-04-01", "2025-04-30", "2025-05-28"):
            goto(page, told_site, f"trip.html?c=loop&d={date}")
            on.wait_for()
            box, at = row.bounding_box(), on.bounding_box()
            assert on.get_attribute("data-day") == date and at["x"] >= box["x"] - 1 and at["x"] + at["width"] <= box["x"] + box["width"] + 1, (width, date)
        assert row.evaluate("(r) => r.scrollWidth > r.clientWidth + 100") and page.evaluate("document.documentElement.scrollWidth") == width
        assert row.locator(".day-off").all_inner_texts() == ["3 days without a stream\n21 Apr - 23 Apr"], "one box for all of them"


def test_trip_page_has_the_day_beside_its_route(page, told_site):
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".box-day .day-part").first.wait_for()
    route, days, day = (page.locator(w).bounding_box() for w in (".box-route", ".day-row", ".box-day"))
    assert route["x"] > day["x"] + day["width"] and route["y"] == day["y"] > days["y"] + days["height"]
    recaps = json.loads((told_site["root"] / "site/data/recap.json").read_text(encoding="utf-8"))
    for key in ("challenges", "said"):
        del recaps["2"][key]
    page.route("**/data/recap.json", lambda r: r.fulfill(json=recaps))
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".box-day .day-part").first.wait_for()
    assert page.locator("#trip-told > *").count() == 0


def test_trip_page_on_a_phone(page, told_site):
    """The days, what happened, the way, the moments; the tabs stay in one line, nothing leaves the screen."""
    page.set_viewport_size({"width": 390, "height": 800})
    goto(page, told_site, "trip.html?c=loop")
    page.locator("#trip-cards .card").first.wait_for()

    def top(where):
        return page.locator(where).bounding_box()["y"]
    page.locator(".box-day .day-part").first.wait_for()
    places = [".trip-head", ".day-row", ".box-day", ".box-route", "#trip-moments", '[aria-label="The words of this trip"]']
    assert sorted(places, key=top) == places
    tabs = page.locator("header nav a:visible")
    assert tabs.all_inner_texts()[:6] == ["Streams", "Words", "Map", "Years", "Trips", "Moments"]
    assert len({round(t.bounding_box()["y"]) for t in tabs.all()}) == 1
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    arrow = page.get_by_role("link", name="the trip before Trip One").bounding_box()
    assert arrow["width"] == arrow["height"] == 44
    goto(page, told_site, "trip.html")
    card = page.locator(".trip-card").first
    card.wait_for()
    picture, name = card.locator("img, .no-pic").bounding_box(), card.locator("a").bounding_box()
    assert name["x"] >= picture["x"] + picture["width"] and card.bounding_box()["height"] < 140, "the picture stands beside its words"


def test_trip_page_is_linked_and_named_after_what_there_is(page, told_site):
    goto(page, told_site, "year.html?y=2025")
    page.get_by_role("region", name="Trips").get_by_role("link", name="Island loop").click()
    page.wait_for_url("**/trip.html?c=loop")
    goto(page, told_site, "map.html?c=loop")
    page.get_by_role("link", name="This trip in numbers").click()
    page.wait_for_url("**/trip.html?c=loop")
    kinds = json.loads((told_site["root"] / "site/data/collections.json").read_text(encoding="utf-8"))
    page.route("**/data/collections.json", lambda r: r.fulfill(json={k: {**c, "kind": "tag"} for k, c in kinds.items()}))
    goto(page, told_site, "trip.html")
    page.locator("header nav").get_by_role("link", name="Series").wait_for()
    page.locator(".trip-card").first.wait_for()
    assert page.inner_text("#trips-title") == "3 series" and page.locator("#trips-cards h3").count() == 0
    page.get_by_role("link", name="Island loop").click()
    page.get_by_role("region", name="The words of this series").wait_for()
    assert page.inner_text("#trip-after") == "the newest series"


@pytest.fixture(scope="module")
def clip_site(tmp_path_factory):
    """Ten moments with an own clip each; one is cut, the others are copies of it."""
    tmp = tmp_path_factory.mktemp("arch")
    root, cfg, conn = seed_archive(tmp / "arch")
    cfg.clips_on_page = True
    conn.execute("UPDATE videos SET local_path=? WHERE youtube_id=?",
                 (str(make_clip(tmp / "vod.mp4", dur=14)), A))
    moments.add(conn, root, [(f"https://youtu.be/{A}?t={t}", f"Moment {t}") for t in range(1, 11)], clip=3)
    clips.make(conn, cfg, root, limit=1)
    give_pictures(root, A)
    for t in range(2, 11):
        for end in (".mp4", ".jpg"):
            shutil.copy(root / clips.DIR / f"{A}_1_3{end}", root / clips.DIR / f"{A}_{t}_3{end}")
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def test_another_order_at_each_visit(page, clip_site):
    """D-238: every moment is there once, and chance says which ones come first."""
    seen = set()
    for n in range(4):
        goto(page, clip_site, "moments.html")
        page.locator("#cards .card").first.wait_for()
        names = page.locator("#cards h3").all_inner_texts()
        assert len(names) == len(set(names)) == 10
        seen.add((tuple(sorted(names)), *names[:4]))
    assert len({s[0] for s in seen}) == 1 and len(seen) > 1, "the same ten; four equal beginnings are one in 10^11"


def test_only_the_clip_that_plays_holds_a_file(page, clip_site):
    page.add_init_script(AS_WRITTEN)
    page.add_init_script("""window.films = []; const make = document.createElement;   // also those off the page
      document.createElement = function (tag, ...rest) {
        const e = make.call(this, tag, ...rest); if (tag === 'video') window.films.push(e); return e; };""")
    goto(page, clip_site, "moments.html")
    pictures = page.locator("#cards .clip")
    pictures.first.wait_for()
    holding = "window.films.filter((v) => v.hasAttribute('src')).map((v) => v.getAttribute('src'))"
    playing = "() => { const v = document.querySelector('video[src]'); return v && v.currentTime > 0.1 && v.muted; }"
    assert pictures.count() == 10 and page.evaluate(holding) == []
    assert not [u for u in page.log["requests"] if u.endswith(".mp4")], "nothing is loaded ahead"
    pictures.nth(2).hover()
    page.wait_for_function(playing)
    assert page.evaluate(holding) == [f"data/clips/{A}_3_3.mp4"]
    assert "playing, no sound" in pictures.nth(2).inner_text()
    pictures.nth(5).hover()
    page.wait_for_function(f"() => {holding}.join() === 'data/clips/{A}_6_3.mp4'")
    page.mouse.move(2, 2)
    page.wait_for_function(f"() => {holding}.length === 0")
    pictures.nth(5).click()
    page.wait_for_function("() => { const v = document.querySelector('.player video'); return v && v.currentTime > 0.1 && !v.muted; }")
    assert page.evaluate(holding) == [f"data/clips/{A}_6_3.mp4"] and page.locator("iframe").count() == 0
    page.get_by_role("button", name="Make the player big").click()
    assert _whole_in_window(page) == 720 and page.evaluate(holding) == [f"data/clips/{A}_6_3.mp4"]
    page.keyboard.press("Escape")
    assert page.evaluate(holding) == []
    page.emulate_media(reduced_motion="reduce")
    pictures.nth(1).hover()
    page.evaluate("() => new Promise((done) => setTimeout(done, 450))")      # past the 300 ms rest
    assert page.evaluate(holding) == [], "asked for less motion: only a press plays"
    assert page.log["errors"] == [] and page.log["console"] == []


def test_a_search_asks_for_no_page_that_is_not_there(page, tmp_path):
    """Each request costs a visitor the way to the server and back."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    n = export.COLD_MAX + 1                                       # so many that each year has its files
    write_srt(root / f"data/subs/{A}.en.srt", [(i, "hello") for i in range(n)])
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        def asked():
            page.log["requests"].clear()
            goto(page, s, "words.html?q=hello&y=2024")
            searched(page)
            page.locator("#results li").first.wait_for()
            return [u.rsplit("/", 1)[1] for u in page.log["requests"] if "/words/hello_" in u and "/v.json" not in u]
        assert asked() == ["2024-0.json"]
        altered(page, s, "meta", lambda m: m | {"page_occ": n})
        assert asked() == ["2024-0.json", "2024-1.json"], "a full one may have another behind it"


def test_random_moment_shows_a_card_first_and_suggest_copies_a_line(browser, moment_site, page):
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    pg.set_default_timeout(TIMEOUT_MS)
    _youtube_stub(pg)
    pg.add_init_script("window.rolls = [0, 0]; Math.random = () => (window.rolls.length ? window.rolls.shift() : 0.99);")
    pg.goto(moment_site["url"] + "/year.html")
    pg.get_by_role("button", name="Random moment").click()
    box = pg.locator(".player")
    title = ":is(h3, .best-one strong)"                              # with a picture the title lies on it
    box.locator(title).wait_for()
    assert box.locator(title).inner_text() == "The wrong bus" and pg.locator("iframe").count() == 0
    pg.evaluate("window.rolls = [0.9, 0, 0]")                        # few are chosen: a chapter
    box.get_by_role("button", name="Another one").click()
    pg.locator(f".player {title}", has_text="intro").wait_for()
    pg.get_by_role("button", name="Suggest this moment").click()
    pg.locator(".suggest", has_text="Copied").wait_for()
    assert pg.evaluate("navigator.clipboard.readText()") == f"https://youtu.be/{A}?t=5 intro"
    box.locator(":is(.play, button.best-one)").click()
    pg.frame_locator(".player iframe").get_by_text("player").wait_for()
    assert pg.locator(".player").count() == 1
    pg.keyboard.press("Escape")
    assert pg.locator(".player").count() == 0
    assert pg.evaluate("document.activeElement.id") == "random-moment"
    ctx.close()
    # a page that may not use the clipboard shows the line, marked
    page.add_init_script("Object.defineProperty(navigator, 'clipboard', { value: undefined });")
    goto(page, moment_site, "words.html")
    page.get_by_role("button", name="Random moment").click()
    page.get_by_role("button", name="Suggest this moment").click()
    field = page.locator("input.suggest")
    assert field.input_value().startswith("https://youtu.be/")
    assert field.evaluate("(e) => e === document.activeElement && e.selectionEnd === e.value.length")
    assert_clean(page)


def test_no_moments_no_tab_and_switches_take_the_buttons_away(page, site):
    goto(page, site, "index.html")
    assert page.locator("#nav-moments").is_hidden() and page.locator("#newcomer").is_hidden()
    assert page.locator(".door", has_text="Show it").is_visible(), "the year is offered without chosen moments too"
    page.get_by_role("button", name="Random moment").wait_for()          # from the chapters
    goto(page, site, "moments.html")
    page.locator("#moments-note", has_text="No moments chosen yet.").wait_for()

    def answer(route):
        body = json.loads((site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
        route.fulfill(json=body | {"features": {"random": False, "suggest": False}})
    page.route("**/data/meta.json", answer)
    _youtube_stub(page)
    goto(page, site, "words.html?q=bear")
    searched(page)
    assert page.locator("#random-moment").count() == 0
    page.locator("#results .play").first.click()
    page.locator(".player-foot").wait_for()
    assert page.locator(".suggest").count() == 0


# --- the look ---------------------------------------------------------------

LONG = "W" * 140         # a title with nowhere to break, wider than the 1280 px window
WIDTHS = [(1280, 1), (1720, 1), (1920, 1), (2560, 1), (3440, 1), (3840, 1),
          (2560, 1.5), (1920, 2)]                       # the last two: 4K at 1.5 and 2


def test_every_control_fits_at_the_house_widths(browser, hot_site):
    """No control and no text leaves the window, with a title that cannot break; the
    calendar and the lists, which would hide it, are measured themselves."""
    for width, scale in WIDTHS:
        ctx = browser.new_context(viewport={"width": width, "height": 900},
                                  device_scale_factor=scale)
        pg = ctx.new_page()
        pg.set_default_timeout(TIMEOUT_MS)
        for path, box in (("index.html", ".rows"), ("words.html?q=zebra", ".rows"),
                          ("map.html?c=trip1", "#days"), ("year.html", ".records"), ("moments.html", "#cards"),
                          ("trip.html", ".trip-card"), ("trip.html?c=trip1", "#trip-page")):
            pg.goto(hot_site["url"] + "/" + path)
            pg.wait_for_selector(f"{box} > * >> nth=1")
            assert LONG in pg.inner_text(box)
            over = pg.evaluate(
                """() => {
                  const w = document.documentElement.clientWidth;
                  const out = [...document.querySelectorAll('a,button,input,select,summary')]
                    .filter((e) => e.checkVisibility() &&
                      (e.getBoundingClientRect().right > w || e.getBoundingClientRect().left < 0))
                    .map((e) => e.id || e.className || e.textContent);
                  if (document.documentElement.scrollWidth > w) out.push('page scrolls sideways');
                  for (const box of document.querySelectorAll('#heatmap, .rows, .records, #days, .page aside')) {
                    if (box.scrollWidth > box.clientWidth) out.push(`${box.id} is cut`);
                  }
                  return out;
                }""")
            assert over == [], f"{path} at {width}: {over}"
        ctx.close()


def test_both_themes_and_the_owners_colours(browser, hot_site):
    """The page follows the system, says so to the browser (`color-scheme`), and takes
    `[site.colors]`: `accent` in both themes, `bg` in the light one only."""
    look = {}
    for scheme in ("dark", "light"):
        ctx = browser.new_context(color_scheme=scheme)
        pg = ctx.new_page()
        pg.set_default_timeout(TIMEOUT_MS)
        pg.goto(hot_site["url"] + "/index.html")
        pg.wait_for_selector("#videos > li")
        look[scheme] = pg.evaluate(
            """() => {
              const css = getComputedStyle(document.documentElement);
              return [css.colorScheme, css.getPropertyValue('--accent').trim(),
                getComputedStyle(document.body).backgroundColor,
                getComputedStyle(document.getElementById('find')).backgroundColor];
            }""")
        ctx.close()
    assert look == {
        "dark": ["dark", "#e0a030", "rgb(20, 22, 26)", "rgb(13, 14, 17)"],
        "light": ["light", "#e0a030", "rgb(255, 250, 240)", "rgb(236, 238, 242)"]}


# --- play here ----------------------------------------------------------------

YOUTUBE = "https://www.youtube-nocookie.com/embed/"


def _youtube_stub(page):
    """Answer the player's address here; the referrer it was asked with comes back."""
    asked = []

    def answer(route):
        asked.append((route.request.url, route.request.header_value("referer")))
        route.fulfill(content_type="text/html", body="<p>player</p>")
    page.route("**://*.youtube-nocookie.com/**", answer)
    return asked


def test_chapters_that_match_show_with_their_time(page, trip_site):
    """The title filter lists the matching chapters under their stream, marked as written."""
    goto(page, trip_site, "index.html")
    assert page.locator("#videos .chapters").count() == 0
    page.fill("#f-title", "INT")
    row = page.locator("#videos > li")
    assert row.count() == 1 and page.inner_text("#f-count") == "1 video has it in the title or a chapter"
    hit = row.locator(".chapters > li")
    assert hit.locator("mark").inner_text() == "int"
    assert hit.locator("a.at").inner_text() == "0:00:05"
    assert hit.locator("a.at").get_attribute("href").endswith(f"={A}&t=5")
    page.fill("#f-title", "T-A")                          # its title only: no chapter listed
    assert row.count() == 1 and page.locator("#videos .chapters").count() == 0
    more = row.get_by_role("button", name="1 chapter")
    more.click()
    assert row.locator(".chapters .chapter").all_inner_texts() == ["intro"]
    more.click()
    assert row.locator(".chapters").count() == 0 and more.get_attribute("aria-expanded") == "false"
    assert_clean(page)


def test_play_here_asks_youtube_only_after_the_press(page, trip_site):
    """No request to YouTube before the press, one frame after it, none left when closed;
    a second press reuses the one player. The frame names the site, or YouTube refuses."""
    asked = _youtube_stub(page)
    goto(page, trip_site, "words.html?q=bear")
    searched(page)
    buttons = page.locator("#results .play")
    assert buttons.count() == 2 and page.locator("iframe").count() == 0 and asked == []
    assert_clean(page)     # every request stayed on this host
    buttons.first.click()
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    assert len(asked) == 1 and asked[0][0].startswith(YOUTUBE) and "start=" in asked[0][0]
    assert asked[0][1] == trip_site["url"] + "/"
    assert "sees your visit" in page.inner_text(".player")
    buttons.nth(1).click()
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    assert page.locator(".player").count() == 1 and len(asked) == 2
    page.keyboard.press("Escape")
    assert page.locator("iframe").count() == 0
    assert buttons.nth(1).evaluate("e => e === document.activeElement")
    assert page.log["errors"] == []


def test_play_here_on_the_map_and_the_streams_page(page, trip_site):
    asked = _youtube_stub(page)
    goto(page, trip_site, "index.html")
    page.fill("#f-title", "intro")
    page.click("#videos .chapters .play")
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    assert asked[-1][0] == f"{YOUTUBE}{A}?autoplay=1&start=5"
    goto(page, trip_site, "map.html?c=trip1")
    page.locator("#days .moments .play").first.click()
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    box, pane = page.locator(".player").bounding_box(), page.locator("#pane").bounding_box()
    assert pane["x"] + pane["width"] <= box["x"], "the player covers the list it was opened from"
    page.get_by_role("button", name="Make the player big").click()
    assert _whole_in_window(page) == 720
    page.get_by_role("button", name="Close the player").click()
    assert page.locator("iframe").count() == 0 and page.log["errors"] == []


def _whole_in_window(page):
    """The player's width in pixels, after checking that no part of it is cut off."""
    box, size = page.locator(".player").bounding_box(), page.viewport_size
    assert box["x"] >= 0 and box["y"] >= 0, box
    assert box["x"] + box["width"] <= size["width"] and box["y"] + box["height"] <= size["height"], box
    return round(box["width"])


def test_the_player_grows_for_one_moment_and_does_not_start_again(page, trip_site):
    """The same frame goes on playing, no row moves, and the next moment opens small."""
    asked = _youtube_stub(page)
    goto(page, trip_site, "words.html?q=bear")
    searched(page)
    buttons = page.locator("#results .play")
    buttons.first.click()
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    page.frames[1].evaluate("window.running = true")
    row = page.locator("#results li").first.bounding_box()
    assert _whole_in_window(page) == 360
    page.get_by_role("button", name="Make the player big").click()
    assert _whole_in_window(page) == 720 and page.locator("#results li").first.bounding_box() == row
    assert page.frames[1].evaluate("window.running") is True and len(asked) == 1
    page.set_viewport_size({"width": 1000, "height": 420})
    assert 360 < _whole_in_window(page) < 720
    page.get_by_role("button", name="Make the player small").click()
    assert _whole_in_window(page) == 360
    page.get_by_role("button", name="Make the player big").click()
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1280, "height": 800})
    buttons.nth(1).click()
    page.frame_locator(".player iframe").get_by_text("player").wait_for()
    assert _whole_in_window(page) == 360 and len(asked) == 2
    page.set_viewport_size({"width": 390, "height": 800})
    assert not page.locator(".player .size").is_visible() and _whole_in_window(page) >= 350
    assert page.log["errors"] == []


def test_play_here_can_be_switched_off(page, trip_site):
    """`[features] play_here = false`: no button; the links stay."""
    def answer(route):
        body = json.loads((trip_site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
        route.fulfill(json={**body, "features": {"play_here": False}})
    page.route("**/data/meta.json", answer)
    goto(page, trip_site, "words.html?q=bear")
    searched(page)
    assert page.locator("#results a.at").count() == 2 and page.locator(".play").count() == 0


# --- white-label ------------------------------------------------------------

def test_served_files_carry_no_vendor_string(page, site):
    """Nothing the browser loads names the tool: not the shell, not the data,
    not a localStorage key after using the theme toggle."""
    bodies = {}
    # bodies must be read before the next navigation drops them
    page.on("response", lambda r: r.status == 200 and bodies.setdefault(r.url, r.text()))
    goto(page, site, "index.html")
    page.click("#theme-toggle")
    goto(page, site, "words.html?q=bear")
    page.wait_for_selector("#results li")
    goto(page, site, "year.html")
    page.wait_for_selector(".records li")
    assert len(bodies) > 8, list(bodies)                 # shell + data actually captured
    for url, body in bodies.items():
        for v in VENDOR:
            assert v not in body.lower(), f"{v!r} in {url}"
    keys = page.evaluate("Object.keys(localStorage)")
    assert keys and not any(v in k.lower() for k in keys for v in VENDOR), keys
    assert_clean(page)


# --- the setup wizard (D-111) ------------------------------------------------

SETTINGS = """# my notes
[channel]
urls = [
  "https://www.youtube.com/@one/streams",   # the first
  "https://www.youtube.com/@two/streams",
]

[ytdlp]
cookies = "very-secret.txt"   # nobody sees this line

[translate]
url = "http://127.0.0.1:%d"
"""


@pytest.fixture
def wizard(tmp_path, page):
    """`vodlore setup` on an archive with three streams and a cookies line; every answer the
    page gets is kept, to look for that line in it."""
    root, _, conn = seed_archive(tmp_path / "arch", collection=True)
    conn.execute("UPDATE videos SET discovered_at=1, indexed_at=1, duration=3600*800")
    conn.commit()
    conn.close()
    text = SETTINGS % _free_port()            # no translation model answers there
    (root / "vodlore.toml").write_text(text, encoding="utf-8")
    server = setup.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    got = []
    page.on("response", lambda r: got.append(r))
    page.goto(server.address)
    page.wait_for_selector("h1")
    yield {"root": root, "text": text, "server": server, "got": got}
    server.shutdown()
    server.server_close()


def heading(page, text):
    page.wait_for_function("t => document.querySelector('h1')?.textContent === t", arg=text)


def test_setup_walks_the_six_steps(page, wizard):
    root = wizard["root"]
    heading(page, "Set up your archive")
    page.get_by_role("button", name="Start setup").click()

    heading(page, "Where are your streams?")
    links = page.get_by_label("Channel links")
    assert links.input_value().splitlines() == ["https://www.youtube.com/@one/streams", "https://www.youtube.com/@two/streams"]
    links.fill("https://www.youtube.com/@one/streams\nhttps://youtu.be/dQw4w9WgXcQ")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("is one video. The link of the channel is needed.").wait_for()
    assert links.get_attribute("aria-invalid") == "true" and links.input_value().endswith("dQw4w9WgXcQ")
    assert page.evaluate("document.activeElement.id") == "urls"
    links.fill("https://www.youtube.com/@one/streams\n@three")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("up to 3.").wait_for()                 # @two went: asked once more, nothing written yet
    assert (root / "vodlore.toml").read_text(encoding="utf-8") == wizard["text"]
    page.get_by_role("button", name="Take it away and save").click()

    heading(page, "What stays private?")
    page.get_by_label("days after the stream").fill("-3")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("A whole number of days").wait_for()
    page.get_by_label("days after the stream").fill("30")
    page.get_by_label("days after the stream").fill("0")
    page.get_by_text("say where you are today").wait_for()
    page.get_by_label("days after the stream").fill("30")
    assert not page.get_by_text("say where you are today").is_visible()
    assert not page.get_by_text("Every hotel is then on the map").is_visible()
    page.get_by_label("The map leaves out where you slept").uncheck()
    page.get_by_text("Every hotel is then on the map").wait_for()
    assert page.get_by_label("What a new stream says about hotels").is_checked()
    again = page.get_by_label("Hotel talk stays hidden in towns you come back to")
    assert again.is_checked(), "on from the start"
    again.uncheck()
    page.get_by_text("everybody can then look up where you slept").wait_for()
    again.check()
    page.get_by_label("it stays here").check()
    words = page.get_by_label("Words that never appear")
    words.fill("Jane Doe")
    words.press("Enter")
    words.fill("Elm Street, Oak")
    words.press("Enter")
    page.get_by_role("button", name="take Oak off the list").click()
    words.fill("Harbour")                                   # still in the box when it is saved
    page.get_by_role("button", name="Save and next").click()

    heading(page, "How does it look?")
    previews = page.locator(".preview")
    page.get_by_label("Name of the site").fill("My <b>Trail</b>")
    page.get_by_label("Their own page").fill("example.org/mara")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("An address begins with https://.").wait_for()
    page.get_by_label("Their own page").fill("https://example.org/mara")
    page.get_by_label("Name of the streamer").fill("Mara")
    assert [previews.nth(i).locator("strong").inner_text() for i in (0, 1)] == ["My <b>Trail</b>"] * 2
    tone = "e => getComputedStyle(e.querySelector('.linked')).color"
    page.get_by_role("button", name="amber").click()
    page.wait_for_function("() => getComputedStyle(document.querySelector('.preview .linked')).color === 'rgb(224, 160, 48)'")
    assert previews.nth(1).evaluate(tone) != "rgb(224, 160, 48)", "too pale on white, so the light page shows another tone"
    page.get_by_role("button", name="Save and next").click()

    heading(page, "What can visitors do?")
    page.get_by_text("What it never opens").click()
    never = page.get_by_label("Chapters with one of these words")
    never.fill("storm")
    never.press("Enter")
    page.get_by_label("Random moment").uncheck()
    assert not never.is_visible()
    page.get_by_label("Random moment").check()
    page.get_by_label("Play here").uncheck()
    page.get_by_role("button", name="Save and next").click()

    heading(page, "How is a trip told?")
    page.get_by_label("are not counted").check()
    page.get_by_role("button", name="Save and next").click()

    heading(page, "Translate streams?")
    page.get_by_text("No translation model was found").wait_for()
    page.get_by_label("Another language").fill("Klingonish")
    page.get_by_role("button", name="Save and finish").click()
    page.get_by_text("is not a language this page knows").wait_for()
    page.get_by_label("Another language").fill("korean")
    page.get_by_label("Another language").press("Enter")
    into = page.get_by_role("group", name="Which streams into Korean")
    into.get_by_text("2 streams to do: about 3 days").wait_for()
    assert into.get_by_label("only these trips").is_checked(), "days of work are never the choice made for you"
    page.get_by_role("button", name="Save and finish").click()
    page.get_by_text("Choose a trip, or every stream.").wait_for()
    into.get_by_label("every stream").check()
    page.get_by_role("button", name="Save and finish").click()
    page.get_by_text("2 stream(s): about 3 days of a graphics card").wait_for()
    into.get_by_label("Trip One").check()
    page.get_by_role("button", name="Save and finish").click()

    heading(page, "Your settings are saved")
    rows = [r.split("\n") for r in page.locator(".answers > div").all_inner_texts()]
    assert [r[1] for r in rows] == ["2 links", "30 days, nights on the map, deleted streams stay, 3 words never appear", "My <b>Trail</b>, amber",
                                    "Random moment, Keep, Suggest", "failed ones are not counted", "into Korean (1 trip)"]
    assert page.locator("pre").inner_text().split("\n") == [f"vodlore {c}" for c in ("update", "translate", "index", "export")]
    page.get_by_role("link", name="change Trips and challenges").click()
    heading(page, "How is a trip told?")
    page.get_by_role("button", name="Save and finish").click()       # one answer looked at, and back
    heading(page, "Your settings are saved")
    page.get_by_role("button", name="Close setup").click()
    heading(page, "Setup is closed")
    assert wizard["server"].closed.wait(5)

    new = (root / "vodlore.toml").read_text(encoding="utf-8")
    for line in ("# my notes\n", '  "https://www.youtube.com/@one/streams",   # the first\n',
                 'cookies = "very-secret.txt"   # nobody sees this line\n'):
        assert line in new
    assert setup.answers(root) == {
        "channel": {"urls": ["https://www.youtube.com/@one/streams", "https://www.youtube.com/@three/streams"], "title_date": True},
        "private": {"place_delay_days": 30, "hide_nights": False, "hold_minutes": True, "hold_returns": True, "hold_days": 14, "keep_removed": True,
                    "blocked_words": ["Jane Doe", "Elm Street", "Harbour"]},
        "looks": {"title": "My <b>Trail</b>", "streamer": "Mara", "streamer_page": "https://example.org/mara", "footer": "", "accent": "#e0a030"},
        "visitors": {"play_here": False, "random": True, "never_random": [*setup.takeout.NEVER_RANDOM, "storm"],
                     "suggest": True, "on_page": False, "my_list": True, "suggest_changes": False},
        "trips": {"count_failed": False}, "translation": {"languages": [{"lang": "ko", "trips": ["trip1"]}]}}
    assert (root / "vodlore.toml.before-setup").read_text(encoding="utf-8") == wizard["text"]
    assert len(wizard["got"]) > 10
    for r in wizard["got"]:
        assert "secret" not in r.text() and "cookies" not in r.text(), r.url
    assert {urlparse(u).hostname for u in page.log["requests"]} == {"127.0.0.1"} and page.log["errors"] == []


def test_setup_says_whose_it_is_and_takes_it_all_back(page, wizard):
    root = wizard["root"]
    page.locator("p.box", has_text=root.name).get_by_text(str(root.resolve())).wait_for()
    page.get_by_role("button", name="Start setup").click()
    page.get_by_role("button", name="Skip this step").click()
    page.get_by_text(f"Archive: {root.name}").wait_for()
    page.get_by_label("days after the stream").fill("30")
    page.get_by_label("Words that never appear").fill("Jane Doe")
    page.get_by_label("Words that never appear").press("Enter")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_label("Name of the site").fill("Only a test")
    page.get_by_role("button", name="Save and next").click()
    heading(page, "What can visitors do?")
    page.get_by_role("link", name="Leave setup, keep what is saved").click()
    heading(page, "Your settings are saved")
    assert "Only a test" in (root / "vodlore.toml").read_text(encoding="utf-8")
    page.get_by_role("button", name="Undo all of this").click()
    heading(page, "Everything is as it was")
    assert (root / "vodlore.toml").read_text(encoding="utf-8") == wizard["text"]
    assert not (root / "data" / "overrides.toml").exists()
    assert page.get_by_role("button", name="Undo all of this").count() == 0 and page.locator("pre").count() == 0
    assert_clean(page)


def test_setup_skipped_writes_nothing(page, wizard):
    root = wizard["root"]
    before = sorted(p.name for p in root.iterdir())
    page.get_by_role("button", name="Skip setup").click()
    heading(page, "Nothing was changed")
    page.go_back()
    page.get_by_role("button", name="Start setup").click()
    for title in ("Where are your streams?", "What stays private?", "How does it look?", "What can visitors do?",
                  "How is a trip told?", "Translate streams?"):
        heading(page, title)
        page.get_by_role("button", name="Skip this step").click()
    heading(page, "Nothing was changed")
    assert page.locator("pre").count() == 0
    page.get_by_role("button", name="Close setup").click()
    heading(page, "Setup is closed")
    assert (root / "vodlore.toml").read_text(encoding="utf-8") == wizard["text"]
    assert sorted(p.name for p in root.iterdir()) == before
    assert_clean(page)


def test_setup_saving_without_a_change_writes_nothing_either(page, wizard):
    page.get_by_role("button", name="Start setup").click()
    for i in range(6):
        page.wait_for_function("t => document.querySelector('.top span')?.textContent === t", arg=f"Step {i + 1} of 6")
        page.locator("button.go").click()
    heading(page, "Nothing was changed")
    assert (wizard["root"] / "vodlore.toml").read_text(encoding="utf-8") == wizard["text"]
    assert_clean(page)


def test_setup_shows_a_file_that_somebody_else_changed(page, wizard):
    page.goto(wizard["server"].address + "#looks")
    heading(page, "How does it look?")
    path = wizard["root"] / "vodlore.toml"
    other = wizard["text"] + '\n[site]\ntitle = "By hand"\n'
    path.write_text(other, encoding="utf-8")
    page.get_by_label("Name of the site").fill("Mine")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("A file changed on the disk").wait_for()
    assert page.get_by_label("Name of the site").input_value() == "By hand" and path.read_text(encoding="utf-8") == other
    wizard["server"].shutdown()
    wizard["server"].server_close()
    page.get_by_label("Name of the site").fill("Mine")
    page.get_by_role("button", name="Save and next").click()
    page.get_by_text("Setup is not running any more").wait_for()
    assert page.get_by_label("Name of the site").input_value() == "Mine", "what was typed stays"


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_setup_fits_the_house_widths_in_both_themes(browser, wizard, scheme):
    for width in (1440, 390):
        pg = browser.new_page(viewport={"width": width, "height": 800}, color_scheme=scheme)
        pg.set_default_timeout(TIMEOUT_MS)
        for name in ("", "channel", "private", "looks", "visitors", "trips", "translation", "done"):
            pg.goto("about:blank")
            pg.goto(f"{wizard['server'].address}#{name}")
            pg.wait_for_selector("h1")
            for d in pg.locator("summary").all():
                d.click()
            assert pg.evaluate("document.documentElement.dataset.theme") == scheme
            wide = pg.evaluate("""() => [...document.querySelectorAll('main, main *')].filter((e) => {
              const r = e.getBoundingClientRect();
              return r.width && (r.right > innerWidth + 0.5 || r.left < -0.5); }).map((e) => e.outerHTML.slice(0, 90))""")
            assert wide == [], (name, width, wide)
            low = pg.evaluate("""() => [...document.querySelectorAll('main .buttons button, main .swatch')]
              .filter((e) => e.getBoundingClientRect().height < 44).length""")
            assert low == 0, (name, width)
            text = pg.locator("main").inner_text()
            assert not re.search(r"\b(null|undefined|NaN)\b|null|\[object", text), (name, text)
            # everything stands inside the panel, and the panel is no taller than what is in it
            box = pg.evaluate("""() => { const m = document.querySelector('main'), r = m.getBoundingClientRect(),
              low = Math.max(...[...m.querySelectorAll('*')].map((e) => e.getBoundingClientRect().bottom));
              return [r.bottom - low, r.height]; }""")
            assert box[0] >= 20 and (box[0] < 40 or box[1] <= 681), (name, width, box)
            if name not in ("", "done"):
                row = pg.evaluate("""() => [...document.querySelectorAll('.top > span:first-child, .top > span > span')].map((e) => {
                  const r = e.getBoundingClientRect(); return [r.top + r.height / 2, r.width]; })""")
                assert len(row) == 7 and all(abs(y - row[0][0]) < 3 and w > 10 for y, w in row), (name, width, row)
        pg.close()


def test_a_line_that_a_program_heard_says_so(page, split_site):
    goto(page, split_site, "words.html?q=world")
    searched(page)
    rows = {A: "", B: ""}
    for li in page.locator("#results li").all():
        rows[next(y for y in rows if y in li.locator(".at").get_attribute("href"))] = li.inner_text()
    assert "heard by a program" in rows[B] and "heard" not in rows[A] and rows[A]
