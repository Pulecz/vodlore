"""The admin`s desk in a real browser (T-070 to T-072): words corrected beside the video, a day drawn
on the map, everything on the site after one press and gone after another."""

import datetime
import json
import subprocess
import threading
from pathlib import Path

import pytest

from tests.helpers import A, B, C, give_pictures, go, requires_ffmpeg, seed_archive, write_srt
from tests.test_admin import files, pages
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_geo import TRIP_GPX, write
from vodlore import admin, db, export, geo, indexer, sounds

pytestmark = pytest.mark.browser
AXE = Path(__file__).parent / "vendor/axe.min.js"
RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
TUBE = "https://www.youtube-nocookie.com"
# What YouTube`s player answers to a page that listens (D-130), and no more.
SPEAKS = """<!doctype html><title>player</title><script>
const got = [];
let t = Number(new URLSearchParams(location.search).get("start")), state = 1;
const say = (event) => parent.postMessage(JSON.stringify({ event, id: 1, info: { currentTime: t, playerState: state } }), "*");
addEventListener("message", (e) => {
  const m = JSON.parse(e.data);
  if (m.event === "listening") return say("initialDelivery");
  got.push([m.func, ...m.args]);
  if (m.func === "seekTo") { say("infoDelivery"); t = m.args[0]; }      // the old time once more, as the real one may
  if (m.func === "pauseVideo") state = 2;
  if (m.func === "playVideo") state = 1;
  say("infoDelivery");
});
setInterval(() => { if (state === 1) { t += 0.25; say("infoDelivery"); } }, 25);
</script>"""


@pytest.fixture
def desk(tmp_path, page):  # noqa: F811
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    write_srt(root / f"data/subs/{A}.en.srt", [(5, "so on Thursday we ride from cove lens to Bonn"), (12, "that is sixty kilometers and it is flat"),
                                               (20, "I promise it is flat"), (28, "thank you for watching")])
    write_srt(root / f"data/subs/{B}.en.srt", [(2, "we will be in cove lens tomorrow"), (9, "Cove lens, how do you say it")])
    conn.execute("UPDATE videos SET index_dirty=1, title='River <img src=x onerror=alert(1)> ride' WHERE youtube_id=?", (A,))
    conn.commit()
    tdir = root / geo.DIR / "trip1"
    write(tdir / "route.gpx", TRIP_GPX.format(end="16.2"))
    write(tdir / "anchors.csv", f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n")
    give_pictures(root, A)
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    conn.close()
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address)
    page.wait_for_function("() => document.getElementById('title').textContent !== '\u2026'")
    yield {"root": root, "server": server, "url": server.address, "files": files(root)}
    if server.desk.job.thread:
        server.desk.job.thread.join(60)
    server.shutdown()
    server.server_close()
    server.desk.close()


def tube(page, html):  # noqa: F811
    asked = []
    page.route(f"{TUBE}/**", lambda route: (asked.append(route.request.url), route.fulfill(body=html, content_type="text/html")))
    return asked


def line(page, text):  # noqa: F811
    return page.locator("#lines > li", has_text=text)


def open_stream(page, words="river"):  # noqa: F811
    go(page, "subtitles")
    page.fill("#which", words)
    page.locator("#streams li").first.wait_for()
    page.wait_for_function("() => document.querySelectorAll('#streams li').length === 1")
    page.locator("#streams a").click()
    page.wait_for_selector("#lines li")


def player(page):  # noqa: F811
    return next(f for f in page.frames if f.url.startswith(TUBE))


def said(page, text):  # noqa: F811
    page.wait_for_function("(t) => { const s = document.getElementById('said'); return !s.hidden && s.textContent.includes(t); }", arg=text)


# --- subtitles ------------------------------------------------------------------------------

def test_a_wrong_word_is_corrected_everywhere_put_on_the_site_and_taken_back(page, desk):  # noqa: F811
    root = desk["root"]
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Correct").click()
    page.fill("#text", "so on Thursday we ride from Koblenz to Bonn")
    box = page.locator("#elsewhere section")
    box.get_by_role("heading", name="\"cove lens\" stands in 2 streams, 3 times").wait_for()
    page.keyboard.press("Enter")
    said(page, "Saved.")
    assert page.input_value("#text") == "that is sixty kilometers and it is flat", "the next line is open"
    assert page.evaluate("document.activeElement.id") == "text"
    assert line(page, "Koblenz").locator("del").text_content() == "cove lens"
    page.keyboard.press("Escape")
    line(page, "thank you").get_by_role("button", name="Correct").click()
    page.click("#nobody")
    said(page, "nobody said this")
    assert line(page, "thank you").locator("em").text_content() == "nobody said this"
    line(page, "Koblenz").get_by_role("button", name="Correct").click()
    page.locator("#text").press_sequentially(" ")
    box.get_by_role("button", name="Make it Koblenz in all 3").click()
    said(page, "Corrected 2 times in 1 stream.")
    go(page, "start")
    page.get_by_text("3 changes are not on the site yet").wait_for()
    page.click("#write")
    page.get_by_text("Every change is on the site").wait_for(timeout=60_000)
    lines = (root / f"site/data/v/{B}.json").read_text(encoding="utf-8") if (root / f"site/data/v/{B}.json").exists() else ""
    words = {p.name.rsplit("_", 1)[0] for p in (root / "site/data/words").glob("*.json")}
    assert "koblenz" in words and "cove" not in words and "cove lens" not in lines
    page.get_by_role("button", name="Undo all of it").click()
    page.get_by_text("Nothing yet.").wait_for()
    assert files(root) == desk["files"]
    page.get_by_text("3 changes are not on the site yet").wait_for()
    assert_clean(page)


def test_the_player_is_loaded_by_a_press_and_steered(page, desk):  # noqa: F811
    asked = tube(page, SPEAKS)
    open_stream(page)
    assert asked == [] and page.locator(".screen img").count() == 1, "nothing from outside before the press"
    line(page, "cove lens").get_by_role("button", name="Play from").click()
    page.wait_for_function("() => document.getElementById('pause').textContent === 'Go on'")
    assert len(asked) == 1 and f"/embed/{A}?" in asked[0] and "start=4" in asked[0] and "enablejsapi=1" in asked[0]
    got = player(page).evaluate("got")
    assert got[0][:2] == ["seekTo", pytest.approx(4.4)] and got[-1] == ["pauseVideo"], "from just before the line, to the next one"
    line(page, "I promise").get_by_role("button", name="Play from").click()
    page.wait_for_function("() => tube.at > 20")
    page.get_by_role("button", name="Pause").click()
    page.select_option("#speed", "0.75")
    page.get_by_role("button", name="3 seconds back").click()
    got = player(page).evaluate("got")
    assert ["seekTo", pytest.approx(19.4), True] in got and ["setPlaybackRate", 0.75] in got and len(asked) == 1, "one player, steered"
    line(page, "cove lens").get_by_role("button", name="Play from").click()      # back: the old time comes once more, and is not its end
    page.wait_for_function("() => tube.at > 11 && tube.at < 16 && document.getElementById('pause').textContent === 'Go on'")
    page.get_by_role("button", name="Another stream").click()
    page.wait_for_selector("#which")
    assert len(page.frames) == 1, "it does not play on behind another page"


def test_a_player_that_does_not_answer_is_started_again_at_the_line(page, desk):  # noqa: F811
    asked = tube(page, "<!doctype html><title>mute</title>")
    page.clock.install()
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Play from").click()
    page.frame_locator(".screen iframe").locator("html").wait_for()
    page.clock.run_for(6000)
    page.locator("#silent").wait_for()
    assert page.locator("#pause").is_disabled()
    line(page, "I promise").get_by_role("button", name="Play from").click()
    page.wait_for_function("() => document.querySelector('.screen iframe').src.includes('start=19')")
    assert [("start=4" in u, "start=19" in u) for u in asked][:2] == [(True, False), (False, True)]


def test_another_window_is_not_the_player(page, desk):  # noqa: F811
    """Whatever sends messages to this page is no player: only the frame it opened is."""
    open_stream(page)
    page.evaluate("window.postMessage(JSON.stringify({ event: 'infoDelivery', info: { currentTime: 99, playerState: 1 } }), '*')")
    assert page.evaluate("new Promise((done) => setTimeout(() => done([tube.at, tube.speaks]), 50))") == [0, False]


def test_a_change_made_elsewhere_is_shown_and_what_was_typed_stays(page, desk):  # noqa: F811
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Correct").click()
    page.fill("#text", "so on Friday we ride from Koblenz to Bonn")
    write(desk["root"] / f"data/fixes/{A}.toml", "[[fix]]\nat = \"0:00:12\"\nwas = \"sixty\"\nnow = \"sixteen\"\n")
    page.keyboard.press("Enter")
    said(page, "changed since the page read them")
    assert page.input_value("#text") == "so on Friday we ride from Koblenz to Bonn" and line(page, "sixteen").count() == 1
    page.keyboard.press("Enter")
    said(page, "Saved.")
    text = (desk["root"] / f"data/fixes/{A}.toml").read_text(encoding="utf-8")
    assert "sixteen" in text and "Koblenz" in text and "Friday" in text


@requires_ffmpeg
def test_the_sound_on_this_computer_is_played_checked_and_gone(page, desk):  # noqa: F811
    root, asked = desk["root"], tube(page, SPEAKS)
    (root / sounds.DIR).mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:duration=60", "-c:a", "aac", "-b:a", "48k", str(root / sounds.DIR / f"{A}.m4a")], check=True)
    (root / "data/heard" / f"{A}.en.srt").write_bytes((root / f"data/subs/{A}.en.srt").read_bytes())
    conn = db.connect(root / "archive.db")
    conn.execute("UPDATE videos SET subs_path=?, duration=60 WHERE youtube_id=?", (f"data/heard/{A}.en.srt", A))
    conn.commit()
    conn.close()
    go(page, "subtitles")
    page.get_by_role("heading", name="not checked yet: 1").wait_for()
    page.fill("#which", A)
    page.wait_for_function("() => document.querySelectorAll('#streams li').length === 1")
    page.locator("#streams a").click()
    page.wait_for_function("() => document.querySelector('#bar audio')?.duration > 59")
    # a line plays from there at once and runs on into the next; the row that runs is marked
    line(page, "I promise").get_by_role("button", name="Play from").click()
    page.wait_for_function("() => tube.playing && tube.at > 19.4")
    page.wait_for_function("() => document.querySelector('#lines .here')?.textContent.includes('I promise')")
    page.evaluate("() => { document.querySelector('#bar audio').currentTime = 29; }")        # the bar is dragged
    page.wait_for_function("() => tube.playing && document.querySelector('#lines .here').textContent.includes('thank you')")
    page.click("#pause")
    page.wait_for_function("() => document.getElementById('pause').textContent === 'Go on'")
    page.check("#stop")
    line(page, "cove lens").get_by_role("button", name="Play from").click()
    page.evaluate("() => { document.querySelector('#bar audio').playbackRate = 8; }")
    page.wait_for_function("() => !tube.playing && tube.at >= 12.2 && tube.at < 16")                  # to the end of the line
    page.evaluate("() => { document.querySelector('#bar audio').playbackRate = 1; }")
    line(page, "cove lens").get_by_role("button", name="Play from").click()
    page.wait_for_function("() => tube.playing && !document.querySelector('#bar audio').seeking")
    # dragged on, so no line ends it, also when a tick of the clock comes before the browser says that it was dragged
    page.evaluate("() => { const a = document.querySelector('#bar audio'); a.currentTime = 30; a.dispatchEvent(new Event('timeupdate')); }")
    page.wait_for_function("() => tube.playing && tube.at > 31")
    page.click("#somewhere")
    page.wait_for_function("() => tube.playing")
    assert asked == [], "nothing from outside so far"
    page.get_by_role("button", name="Picture from YouTube").click()
    page.wait_for_function("() => tube.speaks && !tube.local")
    assert len(asked) == 1 and page.locator("#bar audio").count() == 0
    page.get_by_role("button", name="Sound from this computer").click()
    page.wait_for_function("() => tube.local && tube.playing")
    assert len(page.frames) == 1
    page.click("#checked")
    said(page, "Checked. The sound is deleted")
    assert sounds.kept(root) == [] and page.locator("#checked").count() == 0 and "checked on" in page.inner_text("#facts")
    page.get_by_role("button", name="Play here").wait_for()
    page.get_by_role("button", name="Another stream").click()
    page.wait_for_selector("#which")
    assert page.locator("#to-check").count() == 0 and page.log["errors"] == []


@requires_ffmpeg
def test_the_list_goes_along_until_somebody_scrolls_it(page, desk):  # noqa: F811
    root = desk["root"]
    (root / sounds.DIR).mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=440:duration=60", "-c:a", "aac", "-b:a", "48k", str(root / sounds.DIR / f"{A}.m4a")], check=True)
    write_srt(root / f"data/subs/{A}.en.srt", [(t, f"this is second {t}") for t in range(1, 60)])
    open_stream(page)
    page.wait_for_function("() => document.querySelector('#bar audio')?.duration > 59")
    seen = """(n) => { const l = document.getElementById('lines').getBoundingClientRect(), h = document.querySelector('#lines .here'), r = h?.getBoundingClientRect();
        return h && Number(h.textContent.match(/second (\\d+)/)[1]) >= n && r.top >= l.top - 1 && r.bottom <= l.bottom + 1; }"""
    page.click("#pause")
    page.evaluate("() => { document.querySelector('#bar audio').currentTime = 40; }")
    page.wait_for_function(seen, arg=40)
    assert page.evaluate("() => window.scrollY") < 20, "the page itself stays"
    page.evaluate("() => { document.getElementById('lines').scrollTop = 0; }")
    page.wait_for_function("(n) => Number(document.querySelector('#lines .here').textContent.match(/second (\\d+)/)[1]) >= n", arg=43)
    assert page.evaluate("() => document.getElementById('lines').scrollTop") == 0, "who reads elsewhere is left there"


@requires_ffmpeg
def test_a_sound_that_is_gone_or_broken_gives_way_to_youtube(page, desk):  # noqa: F811
    root = desk["root"]
    (root / sounds.DIR).mkdir(parents=True)
    (root / sounds.DIR / f"{A}.m4a").write_bytes(b"no sound at all")
    open_stream(page)
    said(page, "The sound can not be played")
    page.get_by_role("button", name="Play here").wait_for()
    assert page.locator("#bar audio").count() == 0 and page.locator("#checked").count() == 0, "its words are YouTube's"


def test_finding_in_a_stream(page, desk):  # noqa: F811
    open_stream(page)
    page.fill("#find", "flat")
    page.get_by_text("1 of 2, Enter goes to the next").wait_for()
    page.press("#find", "Enter")
    page.get_by_text("2 of 2, Enter goes to the next").wait_for()
    page.locator("#lines .here", has_text="I promise").wait_for()
    page.fill("#find", "nowhere")
    page.get_by_text("not in this stream").wait_for()


def test_an_open_line_is_not_lost(page, desk):  # noqa: F811
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Correct").click()
    page.fill("#text", "half a line")
    go(page, "map")
    page.wait_for_selector("#day-list li")
    go(page, "subtitles")
    assert page.input_value("#text") == "half a line"
    page.get_by_role("button", name="Another stream").click()
    said(page, "Save it or leave it first.")
    line(page, "I promise").get_by_role("button", name="Correct").click()
    said(page, "Save this line or leave it first.")
    assert page.input_value("#text") == "half a line"


# --- the map --------------------------------------------------------------------------------

def open_map(page):  # noqa: F811
    go(page, "map")
    page.wait_for_selector("#day-list li")
    page.wait_for_function("() => { const m = document.getElementById('sheet').map; return m && m.getLayer('draft-points') && m.loaded(); }")


def spot(page, lng, lat):  # noqa: F811
    page.wait_for_function("() => !map.isMoving()")            # "Open" glides there
    x, y = page.evaluate("([x, y]) => { const m = document.getElementById('sheet').map, p = m.project([x, y]), b = m.getContainer().getBoundingClientRect(); "
                         "return [p.x + b.x, p.y + b.y]; }", [lng, lat])
    return x, y


def wide(page):  # noqa: F811
    """The whole trip in the window, whatever the page showed."""
    page.evaluate("document.getElementById('sheet').map.fitBounds([[15.95, 47.95], [16.35, 48.25]], { animate: false, padding: 80 })")


def day(page, n):  # noqa: F811
    return page.locator("#day-list li", has_text=f"Day {n}")


def test_a_day_is_drawn_dragged_exported_and_taken_back(page, desk):  # noqa: F811
    root = desk["root"]
    open_map(page)
    assert "from a file" in day(page, 1).inner_text()
    page.get_by_role("button", name="Change day 1").click()
    page.get_by_text("2 points, 15 km. Visitors see about").wait_for()
    for _ in range(2):
        page.get_by_role("button", name="Take a point back").click()
    page.get_by_text("No point yet.").wait_for()
    assert page.locator("#keep").is_disabled()
    wide(page)
    for at in ((16.0, 48.0), (16.05, 48.05), (16.1, 48.1), (16.3, 48.2)):
        page.mouse.click(*spot(page, *at))
    page.locator("#measure", has_text="4 points").wait_for()
    page.keyboard.press("Backspace")
    page.locator("#measure", has_text="3 points").wait_for()
    page.mouse.move(*spot(page, 16.1, 48.1))
    page.mouse.down()
    page.mouse.move(*spot(page, 16.15, 48.1), steps=4)
    page.mouse.up()
    page.mouse.click(*spot(page, 16.025, 48.025))
    page.locator("#measure", has_text="4 points").wait_for()
    points = page.evaluate("draft.points")
    want = [(16.0, 48.0), (16.025, 48.025), (16.05, 48.05), (16.15, 48.1)]
    assert len(points) == 4 and all(abs(a - b) < 0.004 for p, q in zip(points, want) for a, b in zip(p, q)), "the last press went between two points"
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("Enter")
    said(page, "Day 1 is saved")
    assert "parts of it lie near a night" in page.inner_text("#said") and "drawn by you" in day(page, 1).inner_text()
    pages(root, "export")
    out = json.loads((root / "site/data/geo/trip1/routes.geojson").read_text(encoding="utf-8"))
    ones = [c for f in out["features"] if f["properties"]["day"] == 1 for c in (sum(f["geometry"]["coordinates"], []) if f["geometry"]["type"] == "MultiLineString" else f["geometry"]["coordinates"])]
    assert ones and max(c[1] for c in ones) > 48.03 and all(abs(c[0] - 16.2) > 0.02 for c in ones), "the export has the drawn line and not the old one"
    page.locator("#said").get_by_role("button", name="Undo").click()
    said(page, "Taken back.")
    assert "from a file" in day(page, 1).inner_text() and files(root) == desk["files"]
    assert_clean(page)


def test_a_day_is_drawn_without_a_mouse(page, desk):  # noqa: F811
    open_map(page)
    page.get_by_role("button", name="Change day 2").press("Enter")
    page.locator("#measure", has_text="2 points").wait_for()
    page.fill("#spot", "north of the river")
    page.press("#spot", "Enter")
    said(page, "A position is two numbers")
    page.fill("#spot", "48.25, 16.25")
    page.press("#spot", "Enter")
    page.locator("#measure", has_text="3 points").wait_for()
    page.locator("#keep").press("Enter")
    said(page, "Day 2 is saved")
    line_ = json.loads((desk["root"] / "data/geo/trip1/by-hand.geojson").read_text(encoding="utf-8"))["features"][0]
    assert line_["properties"]["day"] == 2 and line_["geometry"]["coordinates"][-1] == [16.25, 48.25]


def test_places_are_moved_hidden_shown_and_protected(page, desk):  # noqa: F811
    root = desk["root"]
    open_map(page)
    page.mouse.click(*spot(page, 16.15, 48.0))
    assert page.input_value("#name") == "Camp"
    page.get_by_text("1 moment of the streams stands here").wait_for()
    assert page.locator("#unseen, #awake").count() == 0, "visitors see it"
    page.click("#slept")
    said(page, "Somebody slept here.")
    page.locator("#beds").get_by_role("button", name="Open Camp, where somebody slept").click()
    assert page.inner_text("#unseen") == "You said that somebody slept here, so visitors do not see it." and page.locator("#slept").count() == 0
    page.click("#awake")
    said(page, "Nobody slept here.")
    page.locator("#beds").wait_for(state="detached")
    page.mouse.click(*spot(page, 16.15, 48.0))
    page.mouse.click(*spot(page, 16.12, 48.05))
    page.fill("#name", "Camp by the lake")
    page.click("#keep")
    said(page, "Saved.")
    page.fill("#find-place", "lake")
    page.get_by_role("button", name="Open Camp by the lake").click()
    page.get_by_role("button", name="Hide it").click()
    said(page, "Hidden.")
    page.get_by_role("button", name="Show Camp again").click()
    said(page, "It shows again.")
    page.get_by_role("button", name="Private place").click()
    page.fill("#name", "home")
    page.fill("#km", "2")
    page.mouse.click(*spot(page, 16.1, 48.0))
    page.get_by_role("button", name="Protect it").click()
    said(page, "Protected.")
    assert "home" in (root / "data/private.toml").read_text(encoding="utf-8")
    assert "home" not in page.evaluate("fetch('state').then((r) => r.text())")
    page.get_by_role("button", name="Open home").click()
    page.get_by_role("button", name="Take it away").click()
    said(page, "Everything inside this circle can then be on the site again.")
    page.get_by_role("button", name="Yes, take it away").click()
    said(page, "Taken away.")
    go(page, "start")
    page.get_by_role("button", name="Undo all of it").click()
    page.get_by_text("Nothing yet.").wait_for()
    assert files(root) == desk["files"]


def test_a_half_drawn_line_is_not_lost(page, desk):  # noqa: F811
    open_map(page)
    page.get_by_role("button", name="Change day 1").click()
    wide(page)
    page.mouse.click(*spot(page, 16.1, 48.1))
    page.get_by_role("button", name="Change day 2").click()
    said(page, "Save it or leave it first.")
    go(page, "start")
    page.get_by_role("button", name="Close the desk").click()
    said(page, "Something is not saved yet.")
    go(page, "map")
    page.keyboard.press("Tab")
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Change day 1").wait_for()
    assert files(desk["root"]) == desk["files"]


# --- the first page -------------------------------------------------------------------------

def test_a_site_that_was_not_written_says_why(page, desk):  # noqa: F811
    from vodlore import archive
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Correct").click()
    page.fill("#text", "so")
    page.keyboard.press("Enter")
    said(page, "Saved.")
    page.keyboard.press("Escape")
    go(page, "start")
    with archive.Lock(desk["root"]):
        page.click("#write")
        page.get_by_role("heading", name="The site was not written").wait_for(timeout=60_000)
    assert "another" in page.inner_text("#page-start pre")
    assert page.inner_text("#pending") == "The site was not written" and page.inner_text("#pending-list summary") == "1 change"


def test_the_settings_and_the_site_open_beside_it(page, desk):  # noqa: F811
    with page.expect_popup() as p:
        page.get_by_role("button", name="Settings").click()
    p.value.get_by_role("heading", name="Set up your archive").or_(p.value.get_by_role("heading", name="Your archive is set up")).wait_for()
    with page.expect_popup() as p:
        page.get_by_role("link", name="See the site").click()
    p.value.wait_for_selector("#videos > li")
    page.get_by_role("button", name="Close the desk").click()
    page.get_by_role("heading", name="The desk is closed").wait_for()
    assert desk["server"].closed.wait(5)


def test_five_words_lead_to_every_page_and_old_addresses_still_do(page, desk):  # noqa: F811
    page.set_viewport_size({"width": 390, "height": 800})
    parts = page.locator("#parts a")
    page.locator("#after-that").wait_for()
    assert [a.split()[0] for a in parts.all_inner_texts()] == ["Start", "Check", "Streams", "Site", "People"]
    assert len({a.bounding_box()["y"] for a in parts.all()}) == 1, "one row, on a phone, too"
    seen = {"start", "check"}
    for word, names in (("Streams", ["All streams", "Subtitles", "Map"]), ("Site", ["Year", "Countries", "Places", "Counters", "Game", "What's new"]), ("People", ["Feedback", "Ideas", "Guests", "The team"])):
        parts.filter(has_text=word).click()
        page.locator("#pages a", has_text=names[0]).wait_for()
        assert page.locator("#pages a").all_inner_texts() == names
        for name in names:
            page.locator("#pages a", has_text=name).click()
            page.locator("#pages [aria-current]", has_text=name).wait_for()
            at = page.evaluate("document.body.dataset.page")
            page.locator(f"#page-{at} > *").first.wait_for()
            seen.add(at)
            assert page.evaluate("document.documentElement.scrollWidth") <= 390, at
            assert parts.filter(has_text=word).get_attribute("aria-current") == "page"
    assert seen == set(page.evaluate("Object.keys(PAGES)"))
    parts.filter(has_text="Start").click()
    parts.filter(has_text="Site").click()
    page.locator("#pages [aria-current]", has_text="What's new").wait_for()          # the page of it that was open last
    for old, new in (("waiting", "start"), ("where", "check"), (f"where/{A}", f"check/stay/{A}"), ("where/towns", "check/bare"), ("where/vodfrogs", "check/differ"), ("where/2023", "countries/2023")):
        assert page.evaluate("([name, ...rest]) => leadsTo(name, rest)", old.split("/")) == f"#{new}"
    page.evaluate("location.hash = '#waiting'")
    page.wait_for_function("() => location.hash === '#start'")
    page.locator("#after-that").wait_for()


@pytest.mark.parametrize("width", [1440, 768, 390])
def test_every_page_fits_and_a_screen_reader_can_use_it(page, desk, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate(AXE.read_text(encoding="utf-8"))
    found = {}

    def look(where):
        assert page.evaluate("document.documentElement.scrollWidth") <= width, where
        for theme in ("dark", "light"):
            page.evaluate("(t) => { document.documentElement.dataset.theme = t; }", theme)
            for v in page.evaluate("async (tags) => (await axe.run(document, { runOnly: tags })).violations", RULES):
                found.setdefault(v["id"], (v["help"], where, theme, [n["html"][:160] + " | " + n["failureSummary"][-200:] for n in v["nodes"][:3]]))
    page.locator("#after-that").wait_for()
    page.locator("#far li").first.wait_for()
    look("the first page")
    go(page, "streams")
    page.wait_for_selector("#sorted li")
    page.check("#tick-all")
    page.select_option("#into", "+trip")
    look("streams")
    page.locator("#sorted a").first.click()
    page.wait_for_selector("#title-now")
    page.click("#chapter-add")
    page.click("#moment-add")
    look("a stream")
    page.get_by_role("button", name="Remove this chapter").click()          # nothing typed may stay open
    page.get_by_role("button", name="Leave it").click()
    open_stream(page)
    line(page, "cove lens").get_by_role("button", name="Correct").click()
    page.fill("#text", "so on Thursday we ride from Koblenz to Bonn")
    page.locator("#elsewhere section").wait_for()
    look("subtitles")
    open_map(page)
    page.get_by_role("button", name="Change day 1").click()
    look("a day")
    page.click("#drop")
    page.get_by_role("button", name="Private place").click()
    look("a private place")
    page.get_by_role("button", name="Leave it").first.click()
    some_chapters(desk)
    go(page, "year")
    page.wait_for_selector("#year-proposed li")
    page.get_by_text("Look at them").click()
    look("the year")
    assert found == {}, json.dumps(found, indent=1)


def test_a_stream_without_a_name_and_one_that_left_youtube(page, desk):  # noqa: F811
    from vodlore import db
    conn = db.connect(desk["root"] / "archive.db")
    conn.execute("UPDATE videos SET title=NULL, yt_removed_at=1 WHERE youtube_id=?", (C,))
    conn.commit()
    conn.close()
    open_stream(page, "2023-06-01")
    page.get_by_text("not on YouTube any more").wait_for()
    assert page.locator("#start").count() == 0 and page.locator("#again").is_disabled()
    line(page, "old bear").get_by_role("button", name="Correct").click()
    page.fill("#text", "old beer")
    page.keyboard.press("Enter")
    said(page, "Saved.")
    for where, ready in (("check", "#press-right"), ("countries", "#how-many"), (f"streams/{C}", "#checks"), ("streams", "#sorted li"), ("map", "#page-map select")):
        page.evaluate("(h) => { location.hash = h; }", where)
        page.locator(ready).first.wait_for()                      # `page` itself looks for the word "null"


# --- streams ----------------------------------------------------------------------------------

def test_new_streams_get_a_trip_a_chapter_and_a_moment_and_all_goes_back(page, desk):  # noqa: F811
    root, today = desk["root"], datetime.date.today()
    conn = db.connect(root / "archive.db")
    for n, yid in enumerate(("D" * 11, "E" * 11, "F" * 11)):
        conn.execute("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_status) VALUES (?,?,?,7200,'none')",
                     (yid, f"New stream {n + 1}", (today - datetime.timedelta(days=36 - 3 * n)).isoformat()))
    conn.commit()
    conn.close()
    tube(page, SPEAKS)
    go(page, "streams")
    page.wait_for_selector("#sorted li")
    assert page.locator("#sorted a").all_inner_texts() == ["New stream 3", "New stream 2", "New stream 1"], "only what is new"
    assert page.locator("#put").is_hidden()
    page.check("#tick-all")
    page.select_option("#into", "+trip")
    page.click("#put-there")
    said(page, "Give the new trip a name.")
    page.fill("#into-title", "Coast of <b>Spain</b>")
    page.click("#put-there")
    said(page, "3 streams put into Coast of <b>Spain</b>.")
    page.get_by_text("No stream fits.").wait_for()
    page.select_option("#sort-in", "coast-of-b-spain-b")
    page.wait_for_function("() => document.querySelectorAll('#sorted li').length === 3")
    assert page.locator("#sorted .kind").all_inner_texts() == [f"Coast of <b>Spain</b>, day {n}" for n in (3, 2, 1)]
    page.get_by_role("link", name="New stream 2").click()
    page.wait_for_selector("#title-now")
    page.fill("#title-now", "The ferry to Gij\u00f3n")
    page.get_by_label("Day in Coast").fill("7")
    page.click("#save-about")
    said(page, "Saved.")
    assert page.inner_text("#one-title") == "The ferry to Gij\u00f3n"
    assert page.locator("#chapter-here").is_disabled(), "the player has not told a time yet"
    page.click("#one-start")
    page.wait_for_function("() => viewer.at > 3")
    page.click("#chapter-here")
    page.keyboard.type("On board")
    page.click("#moment-here")
    page.fill("#moment-title", "Dolphins")
    page.fill("#moment-tags", "sea, animals")
    page.click("#save-moment")
    said(page, "The moment is saved.")
    assert page.locator("#chapter-rows .name").input_value() == "On board", "what is typed elsewhere stays"
    go(page, "map")
    page.wait_for_selector("#board")
    page.evaluate("() => { window.location.hash = '#streams'; }")
    said(page, "is not saved")
    page.click("#save-chapters")
    said(page, "The chapters are saved.")
    assert 'title = "On board"' in (root / "data/chapters" / f"{'E' * 11}.toml").read_text()
    assert 'title = "Dolphins"' in (root / "data/diary/moments.toml").read_text()
    assert "day = 7" in (root / "data/collections/coast-of-b-spain-b.toml").read_text()
    go(page, "start")
    page.click("#write")
    page.get_by_text("Every change is on the site").wait_for(timeout=60_000)
    assert "Dolphins" in (root / "site/data/moments.json").read_text() and "On board" in (root / "site/data/titles.json").read_text()
    page.get_by_role("button", name="Undo all of it").click()
    page.get_by_text("Nothing yet.").wait_for()
    assert files(root) == desk["files"]
    assert page.log["errors"] == [] and page.log["console"] == []


def test_a_wrong_time_is_shown_where_it_stands(page, desk):  # noqa: F811
    page.goto(desk["url"] + f"#streams/{A}")
    page.wait_for_selector("#chapter-rows li")
    page.click("#chapter-add")
    page.keyboard.type("Second")
    page.fill("#chapter-1-t", "2-77")
    page.click("#save-chapters")
    said(page, "Chapter 2: a time looks like")
    assert page.evaluate("document.activeElement.id") == "chapter-1-t" and page.locator("#chapter-1-t").get_attribute("aria-invalid") == "true"
    page.fill("#chapter-1-t", "0:20")
    page.click("#save-chapters")
    said(page, "The chapters are saved.")
    assert page.locator("#chapter-rows .time").evaluate_all("l => l.map((i) => i.value)") == ["0:00:05", "0:00:20"]
    page.click("#chapters-back")
    said(page, "chapters are back")


def some_chapters(desk):  # noqa: F811
    conn = db.connect(desk["root"] / "archive.db")
    conn.execute("DELETE FROM chapters")
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,0,?,?)",
                     [(1, 300, "Eating a big scorpion"), (2, 200, "The big swing over a river"), (3, 150, "Scorpion over a river")])
    conn.execute("UPDATE videos SET held=NULL")
    conn.execute("UPDATE videos SET title=title || ? WHERE id=2", (" \U0001f1eb\U0001f1ee",))
    conn.commit()
    conn.close()


def test_the_moments_and_words_of_a_year(page, desk):  # noqa: F811
    """One month after another by keyboard: keep, no, and each taken back where it was said."""
    some_chapters(desk)
    go(page, "year")
    page.wait_for_selector("#year-proposed li")
    page.locator("#pending", has_text="Every change is on the site").wait_for()
    assert page.locator("#months [aria-pressed=true]").inner_text() == "Mar 0" and page.locator("#month-04").is_disabled()
    assert page.locator("#year-proposed li").count() == 2
    page.locator("#year-proposed input").first.fill("Koblenz, eaten")
    page.locator("#year-proposed li").first.get_by_role("button", name="Keep").click()
    said(page, "Kept: Koblenz, eaten.")
    assert page.locator("#month-03").inner_text() == "Mar 1" and page.locator("#year-chosen b").all_inner_texts() == ["Koblenz, eaten"]
    assert page.evaluate("document.activeElement.className") == "play", "the next one is under the finger"
    page.locator("#pending", has_text="1 change is not on the site yet").wait_for()
    page.locator("#year-proposed li").first.get_by_role("button", name="No").click()
    said(page, "No to")
    page.get_by_text("Every proposal of this month has its answer.").wait_for()
    page.locator("#said").get_by_role("button", name="Undo").click()
    said(page, "Taken back.")
    assert page.locator("#year-proposed li").count() == 1
    page.fill("#year-word", "sixty")
    page.keyboard.press("Enter")
    said(page, "\"sixty\" is on the page of 2024.")
    assert "sixty" in (desk["root"] / "data/diary/trips.toml").read_text()
    page.click("#word-sixty")
    said(page, "\"sixty\" is off the page.")
    page.select_option("#year-pick", "2023")
    page.get_by_role("heading", name="What the page of 2023 tells").wait_for()
    page.wait_for_selector("#year-proposed li")
    assert page.locator("#months [aria-pressed=true]").inner_text() == "Jun 0" and page.locator("#year-proposed input").input_value() == "Scorpion over a river"
    go(page, "start")
    page.locator("#page-start .text", has_text="Moment: \"Koblenz, eaten\"").wait_for()
    page.get_by_role("button", name="Undo all of it").click()
    page.get_by_text("Nothing yet.").wait_for()
    assert files(desk["root"]) == desk["files"]
    assert_clean(page)


def test_the_page_of_the_year_puts_its_moments_on_the_site(page, desk):  # noqa: F811
    """Thirty were chosen there, and the uploaded site had five: only the first page said why."""
    some_chapters(desk)
    page.goto(desk["url"].replace("#", "") + "#year")
    page.reload()
    page.locator("#year-proposed li").first.get_by_role("button", name="Keep").click()
    page.get_by_role("button", name="Put it on the site").click()
    page.locator("#pending", has_text="Every change is on the site").wait_for(timeout=30000)
    assert len(json.loads((desk["root"] / "site/data/moments.json").read_text())) == 1
    assert page.locator("#page-year").is_visible() and not page.locator("#write").is_visible()
    assert_clean(page)


def test_a_proposed_moment_is_kept_under_another_name(page, desk):  # noqa: F811
    some_chapters(desk)
    page.click("#propose")
    page.wait_for_selector("#proposed li")
    assert page.locator("#proposed li").count() == 3
    first = page.locator("#proposed li").first
    first.locator("input").fill("Koblenz, eaten")
    first.get_by_role("button", name="Keep").click()
    page.wait_for_function("() => document.querySelectorAll('#proposed li').length === 2")
    page.get_by_role("button", name="Undo: Moment: \"Koblenz, eaten\"").wait_for()
    page.locator("#proposed li").first.get_by_role("button", name="No").click()
    page.wait_for_function("() => document.querySelectorAll('#proposed li').length === 1")
    assert "Koblenz, eaten" in (desk["root"] / "data/diary/moments.toml").read_text()
    page.get_by_role("button", name="Undo: Moment").click()
    page.get_by_text("Nothing yet.").wait_for()
    assert not (desk["root"] / "data/diary/moments.toml").exists()


def test_the_answer_for_a_helper_is_there_when_all_is_answered(page, desk, tmp_path):  # noqa: F811
    f = tmp_path / "ana.json"
    f.write_text(json.dumps({"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24", "changes": [
        {"kind": "moment", "video": A, "t": 10, "title": "The goat", "seconds": 25, "tags": []},
        {"kind": "moment", "video": A, "t": 90, "title": "The sheep", "seconds": 25, "tags": []}]}))
    page.set_input_files("#suggestions-file", f)
    page.get_by_role("button", name="Accept").first.click()
    page.wait_for_function("() => document.querySelectorAll('.suggestion').length === 1")
    assert page.locator("textarea").count() == 0, "one change waits for an answer"
    page.get_by_role("button", name="Refuse").click()
    text = page.locator("textarea").input_value()
    assert "Hello Ana, thank you for your 2 suggestions." in text and "The goat" in text and "The sheep" not in text and "Not taken: 1." in text
    page.get_by_role("button", name="I sent it").click()
    page.wait_for_function("() => !document.querySelector('textarea')")
