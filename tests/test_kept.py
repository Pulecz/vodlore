"""What a visitor`s own browser keeps (T-074, T-076): the fan`s list of moments and the helper`s
suggestions. Neither sends anything; a list travels in its link, suggestions as a file."""

import json
import threading

import pytest

from tests.helpers import A, B, C, give_pictures, seed_archive
from tests.test_browser import TIMEOUT_MS, _served, altered, assert_clean, browser, goto, page, searched  # noqa: F401
from tests.test_desk import AXE, RULES, SPEAKS, said, tube
from tests.test_geo import TRIP_GPX, write
from vodlore import admin, export, fixes, geo, moments

pytestmark = pytest.mark.browser


@pytest.fixture(scope="module")
def kept_site(tmp_path_factory):
    root, cfg, conn = seed_archive(tmp_path_factory.mktemp("arch") / "arch", collection=True)
    cfg.features["suggest_changes"] = True
    toml = root / "vodlore.toml"              # the desk writes this site too, and reads its settings there
    text = toml.read_text(encoding="utf-8")
    assert text.count("\n[features]") == 1
    toml.write_text(text.replace("\n[features]", "\n[features]\nsuggest_changes = true\n#", 1), encoding="utf-8")
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=65", "Fish market")], tags=["food"], start=True)
    moments.add(conn, root, [(f"https://youtu.be/{B}?t=3", "The wrong bus"), (f"https://youtu.be/{C}?t=7", "Breakfast")], tags=["fails"])
    write(root / "data/collections/trip1.toml", f"""title = "Trip One"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n
[[videos]]\nyoutube_id = "{C}"\nday = 2\n""")
    write(root / geo.DIR / "trip1/route.gpx", TRIP_GPX.format(end="16.2"))
    geo.import_all(conn, root)
    give_pictures(root, A, B)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        yield s


def ready(page):  # noqa: F811
    page.locator("#cards .card").first.wait_for()


def card(page, title):  # noqa: F811
    return page.locator(".card", has_text=title)


def titles(page):  # noqa: F811
    return page.locator("#my-list .list-text b").all_inner_texts()


def keep(page, *names):  # noqa: F811
    for name in names:
        card(page, name).get_by_role("button", name="Keep").click()
    page.wait_for_function("(n) => document.querySelectorAll('#my-list li').length === n", arg=len(names))


def test_a_list_is_kept_named_ordered_and_opens_from_its_link_in_another_browser(browser, page, kept_site):  # noqa: F811
    goto(page, kept_site, "moments.html")
    ready(page)
    assert page.locator("#my-list").is_hidden()
    keep(page, "The wrong bus", "Fish market", "Breakfast")
    assert titles(page) == ["The wrong bus", "Fish market", "Breakfast"]
    assert card(page, "Fish market").locator(".keep").get_attribute("aria-pressed") == "true"
    page.fill("#my-list .list-name input", "  Soup & <b>noodles</b> ")
    page.get_by_role("button", name="Move up: Breakfast").click()
    page.wait_for_function("() => document.querySelectorAll('#my-list b')[1].textContent === 'Breakfast'")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Move up: Breakfast", "pressed again, it goes on"
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#my-list b').textContent === 'Breakfast'")
    page.get_by_label("How long: Breakfast").select_option("45")
    page.get_by_role("button", name="Take out of the list: Fish market").click()
    page.get_by_text("2 moments, 1 minute 5.").wait_for()
    page.reload()
    page.locator("#my-list li").first.wait_for()
    assert titles(page) == ["Breakfast", "The wrong bus"] and page.input_value("#my-list .list-name input") == "Soup & <b>noodles</b>"
    with page.expect_download() as d:
        page.get_by_role("button", name="Save as a file").click()
    assert d.value.suggested_filename == "soup-b-noodles-b.json"
    assert json.loads(d.value.path().read_text(encoding="utf-8")) == {"file": "list", "version": 1, "name": "Soup & <b>noodles</b>", "moments": [
        {"video": C, "t": "0:00:07", "seconds": 45, "title": "Breakfast"}, {"video": B, "t": "0:00:03", "seconds": 20, "title": "The wrong bus"}]}
    page.evaluate("Object.defineProperty(navigator, 'clipboard', { value: undefined })")
    page.get_by_role("button", name="Copy the link").click()
    link = page.locator(".list-link").input_value()
    assert_clean(page)

    other = browser.new_context().new_page()                       # another browser, with a list of its own
    other.set_default_timeout(TIMEOUT_MS)
    goto(other, kept_site, "moments.html")
    ready(other)
    keep(other, "Fish market")
    other.goto("about:blank")
    other.goto(link)
    other.get_by_role("heading", name="Soup & <b>noodles</b>").wait_for()
    assert titles(other) == ["Breakfast", "The wrong bus"] and other.locator("#my-list select").count() == 0
    other.get_by_role("button", name="Add it to my list").click()
    other.wait_for_function("() => document.querySelectorAll('#my-list select').length === 3")
    assert titles(other) == ["Fish market", "Breakfast", "The wrong bus"] and "#" not in other.url
    other.context.close()


def test_an_emptied_list_can_be_brought_back(page, kept_site):  # noqa: F811
    goto(page, kept_site, "moments.html")
    ready(page)
    keep(page, "The wrong bus", "Breakfast")
    page.get_by_role("button", name="Empty the list").click()
    page.get_by_text("The list is empty.").wait_for()
    assert page.locator(".keep[aria-pressed=true]").count() == 0
    page.get_by_role("button", name="Bring it back").click()
    page.locator("#my-list li").nth(1).wait_for()
    assert titles(page) == ["The wrong bus", "Breakfast"]


def test_the_list_plays_one_after_another(page, kept_site):  # noqa: F811
    asked = tube(page, SPEAKS)
    goto(page, kept_site, "moments.html")
    ready(page)
    keep(page, "The wrong bus", "Breakfast")
    assert asked == [], "nothing from outside before the press"
    page.get_by_role("button", name="Play all").click()
    page.get_by_text("That was the list.").wait_for()
    assert len(asked) == 2 and f"/embed/{B}?" in asked[0] and "start=3" in asked[0] and "end=23" in asked[0]
    assert f"/embed/{C}?" in asked[1] and "start=7" in asked[1] and "end=27" in asked[1]
    page.get_by_role("button", name="Play it once more").click()
    page.locator(".player-title", has_text="The wrong bus").wait_for()
    assert page.locator("#my-list [aria-current] b").inner_text() == "The wrong bus"
    page.keyboard.press("Escape")
    assert page.locator(".player").count() == 0 and page.locator("#my-list [aria-current]").count() == 0


def test_a_player_that_says_nothing_is_helped_on_by_a_press(page, kept_site):  # noqa: F811
    asked = tube(page, "<title>mute</title>")
    page.add_init_script("performance.now = ((real) => () => real() * 100)(performance.now.bind(performance))")     # five seconds are short
    goto(page, kept_site, "moments.html")
    ready(page)
    keep(page, "The wrong bus", "Breakfast")
    page.get_by_role("button", name="Play all").click()
    page.get_by_text("1 of 2. Press Next when it is over").wait_for()
    assert "end=23" in asked[0], "it stops there by itself"
    page.get_by_role("button", name="Next").click()
    page.locator(".player-title", has_text="Breakfast").wait_for()
    assert len(asked) == 2


def test_moments_from_elsewhere_get_a_name_and_a_lost_stream_says_so(page, kept_site):  # noqa: F811
    tube(page, "<title>player</title>")
    goto(page, kept_site, "words.html?q=hello")
    searched(page)
    page.locator("#results .play").first.click()
    page.locator(".player .keep").click()
    page.locator(".player .keep", has_text="Kept").wait_for()
    goto(page, kept_site, f"moments.html#list=%00x&m={A}.6.20,zzzzzzzzzzz.5.20,evil,{B}.3.999")
    page.locator("#my-list li").nth(2).wait_for()
    assert titles(page) == ["intro", "A stream that is not on this site any more", "The wrong bus"], "the chapter names it"
    assert page.locator("#my-list li").nth(1).locator("button").count() == 0
    page.get_by_role("button", name="Show my own list").click()
    page.wait_for_function("() => document.querySelectorAll('#my-list li').length === 1")
    page.evaluate("localStorage.setItem(Object.keys(localStorage).find((k) => k.startsWith('list ')), '{\"items\": [null, {\"y\": \"<b>\"}, 3]}')")
    goto(page, kept_site, "moments.html")
    ready(page)
    assert page.locator("#my-list").is_hidden(), "what is no moment is not shown"


def test_a_browser_that_keeps_nothing_says_so(page, kept_site):  # noqa: F811
    page.add_init_script("Storage.prototype.setItem = () => { throw new Error('full'); }")
    goto(page, kept_site, "moments.html")
    ready(page)
    keep(page, "The wrong bus")
    assert "keeps nothing" in page.locator("#my-list").inner_text()


def test_switched_off_nothing_of_it_is_there(page, kept_site):  # noqa: F811
    altered(page, kept_site, "meta", lambda m: m | {"features": {"my_list": False}})
    goto(page, kept_site, "moments.html")
    ready(page)
    assert page.locator(".keep, .change, #my-list:visible").count() == 0
    goto(page, kept_site, "words.html?q=hello")
    searched(page)
    assert page.locator(".change").count() == 0 and page.locator("#suggestions").is_hidden()
    assert not any("suggest.js" in u for u in page.log["requests"]), "a site without helpers never loads it"
    assert_clean(page, allow_404_under="/data/words/")


# --- the helper ---------------------------------------------------------------------------------

def test_a_row_of_the_words_page_is_one_line_and_its_button_a_pencil(browser, kept_site):  # noqa: F811
    long = {v: {**x, "title": f"[Part 2] {'A very long title of a stream ' * 6}"} for v, x in json.loads((kept_site["root"] / "site/data/videos.json").read_text()).items()}
    look = """(li) => { const q = (s) => li.querySelector(s), box = (s) => q(s).getBoundingClientRect(), name = q('.stream-name');
      return { height: li.getBoundingClientRect().height, cut: name.scrollWidth > name.clientWidth, tip: name.title, said: box('.said').width, need: q('.said').scrollWidth,
        part: box('.nth').right <= box('.change').left, words: getComputedStyle(q('.change .words')).opacity, room: box('.change').width }; }"""

    def row(**more):
        ctx = browser.new_context(**more)
        pg = ctx.new_page()
        pg.route("**/data/videos.json", lambda r: r.fulfill(json=long))
        pg.goto(f"{kept_site['url']}/words.html?q=world")
        li = pg.locator("#results li", has_text="hello")
        li.wait_for()
        return ctx, pg, li
    for width in (1280, 3100):
        ctx, pg, li = row(viewport={"width": width, "height": 900})
        at = li.evaluate(look)
        assert at["height"] < 45 and at["said"] > at["need"] - 1 and at["part"] and at["room"] < 32 and at["words"] == "0", (width, at)
        assert at["cut"] == (width == 1280) and at["tip"].startswith("A very long title"), (width, at)
        button = li.get_by_role("button", name="Suggest a change")
        button.hover()
        assert li.evaluate(look)["words"] == "1" and li.evaluate(look)["height"] == at["height"], "its words come, and nothing moves"
        pg.mouse.move(0, 0)
        li.locator(".play").focus()
        pg.keyboard.press("Tab")
        assert li.evaluate(look)["words"] == "1", "with the keyboard, too"
        pg.keyboard.press("Enter")
        pg.locator(".change-form").wait_for()
        assert pg.locator(".change-form").bounding_box()["width"] > li.bounding_box()["width"] - 30, "the form has the whole row"
        ctx.close()
    ctx, pg, li = row(viewport={"width": 820, "height": 1100}, has_touch=True, is_mobile=True)
    at = li.evaluate(look)
    assert at["words"] == "1" and at["room"] > 80 and at["part"], "a finger can not point at it first"
    ctx.close()


def test_the_name_of_the_site_leads_to_the_first_page(page, kept_site):  # noqa: F811
    for name in ("words", "stats", "moments", "map", "trip", "country", "index"):
        goto(page, kept_site, f"{name}.html?c={'JP' if name == 'country' else 'trip1'}")
        link = page.locator("header h1 a")
        page.wait_for_function("document.getElementById('site-title').textContent !== '\\u2026'")
        assert link.bounding_box()["height"] >= 24 and link.evaluate("(a) => getComputedStyle(a).color === getComputedStyle(document.body).color"), name
        link.click()
        page.wait_for_url("**/index.html")
        page.locator("#videos > li").first.wait_for()


def suggest_three(page, site):  # noqa: F811
    """A subtitle, a moment and a place, and the file that is saved of them."""
    goto(page, site, "words.html?q=world")
    searched(page)
    row = page.locator("#results li", has_text="hello")
    row.get_by_role("button", name="Suggest a change").click()
    form = page.locator(".change-form")
    form.wait_for()
    assert page.evaluate("document.activeElement.value") == "hello world hello again"
    page.keyboard.press("Enter")
    form.get_by_text("Nothing is changed yet.").wait_for()
    form.get_by_label("What was said").fill("hello Koblenz hello again")
    form.get_by_label("Something the team should know").fill("it is <i>the</i> city")
    form.get_by_role("button", name="Keep this suggestion").click()
    page.locator("#suggestions li").wait_for()
    assert form.count() == 0 and page.evaluate("document.activeElement.textContent") == "Suggested"
    goto(page, site, "moments.html")
    ready(page)
    card(page, "The wrong bus").get_by_role("button", name="Suggest a change").click()
    form.get_by_label("What happens here").fill("The right bus")
    form.get_by_label("Tags").fill("fails, buses ,buses")
    form.get_by_role("button", name="Keep this suggestion").click()
    page.get_by_role("link", name="2 suggestions, look at them").wait_for()
    goto(page, site, "map.html?c=trip1")
    page.locator("#days button", has_text="Intro").first.click()
    page.locator(".place").get_by_role("button", name="Suggest a change").click()
    form.wait_for()
    assert page.evaluate("document.activeElement.value") == "Intro" and page.locator("#days .change-form").count() == 1
    form.get_by_label("Where it is").fill("somewhere")
    form.get_by_role("button", name="Keep this suggestion").click()
    form.get_by_text("A position looks like").wait_for()
    form.get_by_label("Name of the place").fill("Old mill")
    form.get_by_label("Where it is").fill("48.02, 16.05")
    form.get_by_role("button", name="Keep this suggestion").click()
    page.get_by_role("link", name="3 suggestions, look at them").click()
    page.locator("#suggestions li").nth(2).wait_for()
    page.fill("#suggest-from", "Ana")
    with page.expect_download() as d:
        page.get_by_role("button", name="Save them as a file").click()
    return d.value


def test_a_helper_saves_three_changes_as_a_file_and_nothing_is_sent(page, kept_site):  # noqa: F811
    d = suggest_three(page, kept_site)
    data = json.loads(d.path().read_text(encoding="utf-8"))
    assert d.suggested_filename == f"ana-{data['made']}.json" and (data["file"], data["version"], data["from"]) == ("suggestions", 1, "Ana")
    assert data["changes"] == [
        {"kind": "subtitle", "video": A, "t": 1, "was": "hello world hello again", "now": "hello Koblenz hello again", "note": "it is <i>the</i> city"},
        {"kind": "moment", "video": B, "t": 3, "title": "The right bus", "seconds": 20, "tags": ["fails", "buses"]},
        {"kind": "place", "trip": "trip1", "of": "Intro", "at": [48.0, 16.05], "name": "Old mill", "lat": 48.02, "lng": 16.05}]
    assert page.locator("#suggestions .side-meta").nth(1).inner_text() == "Subtitle, Trip One, day 1, 0:00:01"
    page.get_by_role("button", name="Take back: Old mill").click()
    page.wait_for_function("() => document.querySelectorAll('#suggestions li').length === 2")
    page.get_by_role("button", name="Empty this list").click()
    page.get_by_text("Something was heard wrong?").wait_for()
    assert_clean(page, allow_404_under="/data/")


def test_a_suggested_moment_starts_in_the_player(page, kept_site):  # noqa: F811
    tube(page, "<title>player</title>")
    goto(page, kept_site, "words.html?q=bear")
    searched(page)
    page.locator("#results .play").first.click()
    page.get_by_role("button", name="Suggest this moment").click()
    page.keyboard.press("Enter")
    page.get_by_text("A moment needs a name.").wait_for()
    page.keyboard.press("Escape")
    assert page.locator(".change-form").count() == 0 and page.locator(".player").count() == 1, "one step back, not two"
    page.get_by_role("button", name="Suggest this moment").click()
    page.get_by_label("What happens here").fill("A bear")
    page.keyboard.press("Enter")
    page.locator("#suggestions li", has_text="A bear").wait_for()


@pytest.fixture
def desk(kept_site, page):  # noqa: F811
    server = admin.Server(kept_site["root"])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield server
    if server.desk.job.thread:
        server.desk.job.thread.join(60)
    server.shutdown()
    server.server_close()
    server.desk.close()


def test_the_admin_accepts_one_refuses_one_and_takes_it_back(page, kept_site, desk, tmp_path):  # noqa: F811
    root = kept_site["root"]
    before = {p: p.read_bytes() for d in ("fixes", "diary", "geo") for p in (root / "data" / d).rglob("*") if p.is_file()}
    path = tmp_path / "from-ana.json"
    suggest_three(page, kept_site).save_as(path)
    page.goto(desk.address)
    page.get_by_role("button", name="Open a file of suggestions").wait_for()
    for text, says in (("{\"vodlore\": \"suggestions\"", "cut off"), ("x" * 300_000, "larger than 256 KB"),
                       (path.read_text(encoding="utf-8").replace("\"note\"", "\"onload\""), "no site writes: onload")):
        (tmp_path / "evil.json").write_text(text, encoding="utf-8")
        page.set_input_files("#suggestions-file", tmp_path / "evil.json")
        said(page, says)
    assert sum(u.endswith("/open") for u in page.log["requests"]) == 2, "the large one was not even read"
    page.set_input_files("#suggestions-file", path)
    box = page.locator("section", has=page.get_by_role("heading", name="Suggestions from Ana"))
    box.wait_for()
    assert "from-ana.json, 3 changes" in box.inner_text() and "Ana writes: it is <i>the</i> city" in box.inner_text()
    rows = box.locator(".suggestion")
    assert rows.nth(0).locator("del").all_inner_texts() == ["world"] and rows.nth(0).locator("ins").all_inner_texts() == ["Koblenz"]
    assert "moved 2.2 km to the north" in rows.nth(2).inner_text()
    asked = tube(page, SPEAKS)
    rows.nth(1).get_by_role("button", name="Play here").click()
    rows.nth(1).locator("iframe").wait_for()
    assert f"/embed/{B}?" in asked[0] and "start=0" in asked[0]
    rows.nth(0).get_by_role("button", name="Accept").click()
    page.wait_for_function("() => document.querySelectorAll('.suggestion').length === 2")
    rows.nth(0).get_by_role("button", name="Refuse").click()
    page.wait_for_function("() => document.querySelectorAll('.suggestion').length === 1")
    assert "3 changes, 2 done" in box.inner_text()
    page.get_by_text("1 change is not on the site yet").wait_for()
    page.click("#write")
    page.get_by_text("Every change is on the site").wait_for(timeout=60_000)
    assert "Koblenz" in (root / "site/data/tokens/1.json").read_text(encoding="utf-8")
    assert "right bus" not in (root / "site/data/moments.json").read_text(encoding="utf-8")
    assert [f.now for f in fixes.read(root, A)] == ["Koblenz"]
    checked(page)
    page.get_by_role("button", name="Undo all of it").click()
    page.wait_for_function("() => document.querySelectorAll('.suggestion').length === 3")
    after = {p: p.read_bytes() for d in ("fixes", "diary", "geo") for p in (root / "data" / d).rglob("*") if p.is_file()}
    assert after == before
    page.click("#write")
    page.get_by_text("Every change is on the site").wait_for(timeout=60_000)
    assert "Koblenz" not in (root / "site/data/tokens/1.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("width", [390, 1024, 1440])
def test_lists_and_forms_fit_and_a_screen_reader_can_use_them(page, kept_site, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    goto(page, kept_site, "moments.html")
    ready(page)
    keep(page, "The wrong bus", "Fish market")
    card(page, "Breakfast").get_by_role("button", name="Suggest a change").click()
    page.get_by_label("What happens here").fill("Soup")
    checked(page)
    page.keyboard.press("Enter")
    goto(page, kept_site, "words.html?q=hello")
    searched(page)
    page.locator("#results .change").first.click()
    page.locator(".change-form").wait_for()
    page.locator("#suggestions li").wait_for()
    checked(page)
    goto(page, kept_site, "map.html?c=trip1")
    page.locator("#days button", has_text="Intro").first.click()
    page.locator(".place .change").click()
    page.locator("#days .change-form").wait_for()
    seen = page.locator(".change-form").bounding_box()
    assert seen["x"] >= 0 and seen["x"] + seen["width"] <= width and seen["y"] >= 0 and seen["y"] < 850, "the box on the map would cut it off"
    page.evaluate("scrollTo(0, 0)")                 # else a button of the map is half under the header, as on every page that is scrolled
    checked(page)
    page.wait_for_function("""() => {            // its cross can be reached, once the map has come to rest
      const room = document.getElementById('map'), box = document.querySelector('.maplibregl-popup-content').getBoundingClientRect();
      const r = room.getBoundingClientRect();
      return !room.map.isMoving() && box.left >= r.left && box.right <= r.right; }""")
    page.locator(".maplibregl-popup-close-button").click()
    page.locator("#days button", has_text="Intro").first.click()
    page.locator(".place .change").click()
    page.locator(".place .change[aria-expanded=true]").wait_for()
    assert page.locator(".change-form").count() == 1, "a second box has its own form, and only one is open"
    page.locator(".maplibregl-popup-close-button").click()
    page.get_by_role("button", name="Leave it").click()
    assert page.evaluate("document.activeElement.id") == "place-change", "whoever uses the keyboard is not thrown to the top"


def checked(page):  # noqa: F811
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), "wider than the window"
    page.evaluate(AXE.read_text(encoding="utf-8"))
    found = page.evaluate("(rules) => axe.run(document, { runOnly: rules }).then((r) => r.violations.map((v) => `${v.id}: ${v.nodes[0].html}`))", RULES)
    assert found == []

