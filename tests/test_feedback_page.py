"""The button "Feedback" in a real browser (T-185): the box, the calculation, the desk that reads it and the list of the team."""

import json
import re
import threading

import pytest

from tests.front import KEY, Front
from tests.helpers import go
from tests.made_up_discord import PEOPLE
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_send_page import people  # noqa: F401  (fixture)
from tests.test_way import arch, told  # noqa: F401  (fixture)
from vodlore import admin, archive, sending, team

pytestmark = pytest.mark.browser
BOX = "#feedback-box"


def online(arch, tmp_path, login):  # noqa: F811
    root, cfg, conn = arch
    cfg.features |= {"feedback": True, "send": login}
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("\n[features]", f"\n[features]\nfeedback = true\nsend = {str(login).lower()}\n#", 1), encoding="utf-8")
    told(arch)
    f = Front(root / "site", tmp_path / "server", login=login)
    (root / team.DIR).mkdir(parents=True, exist_ok=True)
    (root / sending.KEYS).write_text(f"site = \"{f.site}\"\nkey = \"{KEY}\"\n", encoding="utf-8")
    (root / team.TEAM).write_text(f"[[person]]\nname = \"Ana\"\nnumber = \"{PEOPLE['Ana']['id']}\"\n", encoding="utf-8")
    sending.sync(conn, root)
    return f


@pytest.fixture
def front(arch, tmp_path, request):  # noqa: F811
    """A site with the button; `ALONE` is one without a login: what an owner has who has no application at Discord."""
    f = online(arch, tmp_path, login=getattr(request, "param", True))
    yield f
    f.close()


ALONE = pytest.mark.parametrize("front", [False], indirect=True)


def write(pg, text):
    if not pg.locator(BOX).is_visible():
        pg.click("#feedback")
    pg.locator(f"{BOX} textarea").fill(text)
    pg.locator(f"{BOX} button.go").click()
    pg.locator(BOX).get_by_text("Sent. Thank you.").wait_for()
    assert pg.locator(f"{BOX} textarea").input_value() == ""


@ALONE
def test_from_a_visitor_to_the_desk_and_away(page, people, front, arch):  # noqa: F811
    ben = people("Ben")
    ben.goto(front.site + "country.html?c=GE")
    ben.click("#feedback")
    said = ben.locator(BOX).inner_text()
    assert "The team reads it" in said and "without your name" in said and "Log in" not in said
    assert ben.evaluate("document.activeElement.tagName") == "TEXTAREA"
    ben.locator(f"{BOX} button.go").click()
    ben.get_by_text("Write something first.").wait_for()
    write(ben, "The map is slow.\nAnd <b>I</b> miss the towns.")
    write(ben, "Buy watches at https://watches.example")
    assert [u.split("/send/")[1] for u in ben.log["requests"] if "/send/" in u] == ["proof", "feedback"] * 2, "nobody is asked who they are"
    assert_clean(ben)
    server = admin.Server(arch[0])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address)
        page.locator("#people-count", has_text="2").wait_for()
        go(page, "feedback")
        rows = page.locator("#feedback-list > li")
        rows.first.wait_for()
        assert "The map is slow.\nAnd <b>I</b> miss the towns." in rows.first.inner_text() and rows.first.locator("a").get_attribute("href") == front.site + "country.html?c=GE"
        assert rows.nth(1).locator("a").count() == 1, "the address in the text is no link"
        rows.first.get_by_role("button", name="Delete").click()
        page.locator("#said", has_text="Deleted.").wait_for()
        assert rows.count() == 1 and page.locator("#people-count").inner_text() == "1"
        page.locator("#said").get_by_role("button", name="Undo").click()
        rows.nth(1).wait_for()
        page.click("#feedback-all")
        assert page.evaluate("document.activeElement.id") == "feedback-sweep"
        page.click("#feedback-sweep")
        page.locator("#feedback-none").wait_for()
        assert page.locator("#people-count").inner_text() == "" and page.log["errors"] == page.log["failed"] == []
        ben.route("**/send/feedback", lambda r: r.fulfill(status=429, content_type="text/html", body="<h1>429 Too Many Requests</h1>"))
        ben.locator(f"{BOX} textarea").fill("The seventh in a minute")
        ben.locator(f"{BOX} button.go").click()
        ben.get_by_text("Too many at once. Try again.").wait_for()
        ben.unroute("**/send/feedback")
        front.down()
        page.click("#refresh")
        page.locator("#said", has_text="the program does not run").wait_for()
        assert "What people wrote stays there." in page.locator("#page-feedback").inner_text() and page.get_by_role("button", name="Look again").count() == 0
        ben.locator(f"{BOX} textarea").fill("Is somebody there?")
        ben.locator(f"{BOX} button.go").click()
        ben.get_by_text("There is no answer now. Try again later.").wait_for()
        assert ben.locator(f"{BOX} textarea").input_value() == "Is somebody there?", "nothing that was written is lost"
        front.up()
        ben.locator(f"{BOX} button.go").click()
        ben.get_by_text("Sent. Thank you.").wait_for()
    finally:
        server.shutdown(), server.server_close()


@ALONE
def test_what_should_go_is_asked_at_the_bottom_and_never_answered_in_public(page, people, front, arch):  # noqa: F811
    """D-276: one box, two questions; the desk keeps the promise of the second."""
    meta = json.loads((arch[0] / "site/data/meta.json").read_text(encoding="utf-8"))
    ben = people("Ben")
    ben.route("**/data/meta.json", lambda r: r.fulfill(json=meta | {"site": meta["site"] | {"made_by": "Sam"}}))
    ben.goto(front.site + "country.html?c=GE")
    door, box, text = ben.get_by_role("button", name="Say what should go"), ben.locator(BOX), ben.locator(f"{BOX} textarea")
    door.click()
    text.wait_for()
    said = box.inner_text()
    assert "What should go away?" in said and "never stands on the site" in said and "What's new" not in said
    assert "Tell Sam." in ben.locator("#site-footer").inner_text() and door.get_attribute("aria-expanded") == "true"
    text.fill("The minute with my door")
    ben.click("#feedback")
    said = box.inner_text()
    assert "What is wrong" in said and "without your name" in said and door.get_attribute("aria-expanded") == "false", "the other question"
    door.click()
    assert text.input_value() == "The minute with my door" and ben.evaluate("document.activeElement.tagName") == "TEXTAREA"
    ben.locator(f"{BOX} button.go").click()
    box.get_by_text("Sent. Thank you.").wait_for()
    assert "Answers stand" not in box.inner_text()
    text.press("Escape")
    assert box.is_hidden() and ben.evaluate("document.activeElement.id") == "should-go"
    write(ben, "The map is slow.")
    assert_clean(ben)
    server = admin.Server(arch[0])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address)
        go(page, "feedback")
        rows = page.locator("#feedback-list > li")
        rows.nth(1).wait_for()
        gone = rows.filter(has_text="Should go away: The minute with my door")
        assert gone.get_by_role("button", name="Answer").count() == 0 and gone.get_by_role("button", name="Delete").count() == 1 and "country.html?c=GE" in gone.inner_text()
        assert rows.filter(has_text="The map is slow.").get_by_role("button", name="Answer").count() == 1
    finally:
        server.shutdown(), server.server_close()


def test_a_login_in_the_middle_keeps_the_text_and_the_team_reads_it(people, front):  # noqa: F811
    ben, cleo, ana = people("Ben"), people("new here"), people("Ana")
    ben.goto(front.site + "words.html?q=hello")
    ben.click("#feedback")
    ben.locator(f"{BOX} textarea").fill("Two words\nat once?")
    ben.locator(BOX).get_by_role("button", name="Log in with Discord").click()
    ben.locator(BOX).get_by_text("You are Ben.").wait_for()
    assert ben.url == front.site + "words.html?q=hello" and ben.locator(f"{BOX} textarea").input_value() == "Two words\nat once?"
    ben.locator(f"{BOX} button.go").click()
    ben.get_by_text("Sent. Thank you.").wait_for()
    assert not [u for u in ben.log["requests"] if u.endswith("/send/proof")], "a login is worth more than the calculation"
    ben.reload()
    ben.locator("#feedback").wait_for()
    assert ben.locator(BOX).count() == 0, "it opens by itself once"
    front.clock[0] += 3700
    write(ben, "After my hour")                                    # the login is over: it goes out without one
    cleo.goto(front.site)
    write(cleo, "Hello")
    write(cleo, "Hello again")
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").first.click()
    rows = ana.locator("#team-feedback .team-rows > li")
    rows.first.wait_for()
    assert "Ben" in rows.first.inner_text() and "Two words\nat once?" in rows.first.inner_text() and rows.first.locator("a").inner_text() == "words.html?q=hello"
    assert rows.count() == 4 and all("without a login" in rows.nth(n).inner_text() for n in (1, 2, 3))
    rows.first.get_by_role("button", name="Delete", exact=True).click()
    rows.first.get_by_text("Deleted.").wait_for()
    rows.first.get_by_role("button", name="Undo").click()
    rows.first.get_by_role("button", name="Ignore this person").click()
    rows.first.get_by_role("button", name="Ignore them").click()
    ana.wait_for_function("document.querySelectorAll('#team-feedback .team-rows > li').length === 3")
    ana.get_by_role("button", name="Delete all 3 without a login").click()
    ana.get_by_role("button", name="Delete them").click()
    ana.locator("#team-feedback").wait_for(state="detached")
    assert_clean(ana)
    assert_clean(cleo)


@ALONE
@pytest.mark.parametrize("width", [1366, 390])
def test_the_box_on_a_screen(people, front, width):  # noqa: F811
    ben = people("Ben", viewport={"width": width, "height": 700})
    ben.add_init_script("localStorage.setItem('language', 'ko')")
    for at in ("index.html", "words.html", "map.html", "year.html", "guess.html", "help.html", "ideas.html", "news.html"):
        ben.goto(front.site + at)
        button = ben.locator("#feedback")
        button.wait_for()
        assert button.get_attribute("aria-label") == "\ud53c\ub4dc\ubc31"
        assert ben.evaluate("document.querySelector('header').offsetHeight") < (60 if width == 1366 else 110), at
        assert ben.evaluate("document.documentElement.scrollWidth") <= width, at
    ben.click("#feedback")
    said = ben.locator(BOX).inner_text()
    assert not [w for w in re.findall(r"[A-Za-z]{2,}", said)], said
    b = ben.locator(BOX).bounding_box()
    assert b["x"] >= 0 and b["x"] + b["width"] <= width and b["y"] + b["height"] <= 700
    ben.keyboard.type("? / k")
    assert ben.locator(f"{BOX} textarea").input_value() == "? / k", "the keys belong to who writes"
    ben.keyboard.press("Escape")
    assert not ben.locator(BOX).is_visible() and ben.evaluate("document.activeElement.id") == "feedback" and button.get_attribute("aria-expanded") == "false"
    ben.keyboard.press("Enter")
    assert ben.locator(f"{BOX} textarea").input_value() == "? / k", "closed by mistake"
    ben.locator(BOX).screenshot()
    assert_clean(ben)


def test_no_button_and_no_question_without_the_switch(page, arch, tmp_path):  # noqa: F811
    root = arch[0]
    told(arch)
    f = Front(root / "site", tmp_path / "server")
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(f.site)
        page.locator("#theme-toggle").wait_for()
        page.wait_for_load_state("networkidle")
        assert page.locator("#feedback").count() == 0 and not [u for u in page.log["requests"] if "/send/" in u or "feedback.js" in u]
        page.goto(server.address + "#feedback")
        page.get_by_text("The site has no button \"Feedback\" yet.").wait_for()
        assert page.inner_text("#people-count") == ""
        assert_clean(page)
    finally:
        server.shutdown(), server.server_close(), f.close()
