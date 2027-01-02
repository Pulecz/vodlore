"""A suggestion is sent with one press on the page where it was typed (site/suggest.js, D-269), and one press on the desk,
"Refresh", brings whatever is new (admin_page/desk.js, D-270). A real browser, the program of the server, a made-up Discord."""

import json
import threading

import pytest

from tests.helpers import go
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_send_page import front, people  # noqa: F401  (fixtures)
from tests.test_way import arch  # noqa: F401  (fixture)
from vodlore import admin, recap

pytestmark = pytest.mark.browser
SENT, FORM = ".change-sent", ".change-form"
THANKS = "Sent, thank you! A moderator reads it first."


def waits(front):  # noqa: F811
    """What lies on the server: [(who, state, [titles])]."""
    return [(name, state, [c["title"] for c in json.loads(body)["changes"]]) for name, state, body in front.receiver.read("SELECT name, state, body FROM sent ORDER BY at")]


def dare(pg, front, title, press):  # noqa: F811
    """Type a challenge on the page of the numbers and press."""
    pg.goto(front.site + "year.html")
    pg.get_by_role("button", name="Suggest a challenge").click()
    form = pg.locator(FORM)
    form.get_by_label("The challenge").fill(title)
    form.get_by_role("button", name=press, exact=True).click()
    return form


@pytest.mark.parametrize("how", [{"viewport": {"width": 1366, "height": 768}}, {"viewport": {"width": 412, "height": 915}, "has_touch": True}])
def test_a_challenge_is_sent_with_one_press(people, front, how):  # noqa: F811
    ben = people("Ben", **how)
    dare(ben, front, "Swim in a lake", "Log in with Discord and send it")
    line = ben.locator(f"header + {SENT}")                     # back from Discord, without a second press
    line.wait_for()
    assert line.inner_text() == f"Swim in a lake {THANKS}" and ben.url == front.site + "year.html"
    assert waits(front) == [("Ben", "waiting", ["Swim in a lake"])] and ben.evaluate("kept('changes', {}).list") == []
    ben.reload()
    ben.get_by_role("button", name="Suggest a challenge").wait_for()
    ben.wait_for_load_state("networkidle")
    assert ben.locator(SENT).count() == 0 and len(waits(front)) == 1, "a reload sends nothing twice"
    form = dare(ben, front, "Eat a cactus", "Send it")
    ben.locator(SENT, has_text=f"Eat a cactus {THANKS}").wait_for()
    assert form.count() == 0 and [w[2] for w in waits(front)] == [["Swim in a lake"], ["Eat a cactus"]]
    assert ben.locator(SENT).bounding_box()["height"] < 90, "a line, and not as high as the box beside it"
    again = ben.get_by_role("button", name="Suggest a challenge")
    assert again.evaluate("(b) => b === document.activeElement"), "for the next one"
    again.click()
    form.get_by_text("You are Ben.").wait_for()
    assert ben.locator(SENT).count() == 0 and form.get_by_role("button", name="Collect it, send later").count() == 0
    under = form.locator(".change-row").bounding_box()
    assert form.bounding_box()["y"] + form.bounding_box()["height"] - under["y"] - under["height"] < 20, "no empty room below its buttons"
    assert ben.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert_clean(ben)


def test_what_is_not_sent_says_so_and_is_not_lost(people, front):  # noqa: F811
    zoe = people("not here")                                # Discord knows them, and this server does not
    dare(zoe, front, "Milk a yak", "Log in with Discord and send it")
    box = zoe.locator(".login-failed")
    box.get_by_text("You are not on the Discord server of this site").wait_for()
    box.get_by_role("link", name="My suggestions").click()
    zoe.locator("#suggestions li", has_text="Milk a yak").wait_for()
    assert waits(front) == []

    cleo = people("new here")
    for n in range(4):
        form = dare(cleo, front, f"Dare {n}", "Send it" if n else "Log in with Discord and send it")
        if n < 3:
            cleo.locator(SENT, has_text=f"Dare {n} {THANKS}").wait_for()
    form.get_by_text("That is enough for today. Thank you. It is not sent, and it is in your list:").wait_for()
    assert form.get_by_label("The challenge").input_value() == "Dare 3" and form.get_by_role("link", name="1 suggestion, look at them").is_visible()
    assert len(waits(front)) == 3

    ben = people("Ben")
    front.down()
    form = dare(ben, front, "Ride a goat", "Send it")
    form.get_by_text("There is no answer now. Try again later. It is not sent, and it is in your list:").wait_for()
    front.up()
    form.get_by_role("button", name="Send it", exact=True).click()                      # nobody was asked who it is, so the program says it
    form.get_by_role("button", name="Log in with Discord and send it").click()
    ben.locator(SENT, has_text=f"Ride a goat {THANKS}").wait_for()
    assert waits(front)[-1] == ("Ben", "waiting", ["Ride a goat"]) and ben.evaluate("kept('changes', {}).list") == [], "it leaves the list, too"


def test_many_are_collected_and_a_line_in_korean(people, front):  # noqa: F811
    ben = people("Ben")
    ben.goto(front.site + "words.html?q=hello")
    ben.locator("#results li").first.get_by_role("button", name="Suggest a change").click()
    form = ben.locator(FORM)
    form.get_by_label("What was said").fill("hallo world")
    form.get_by_role("button", name="Collect it, send later").click()
    ben.locator("#suggestions li", has_text="hallo world").wait_for()
    assert waits(front) == []
    mika = people("Ben", locale="ko-KR", viewport={"width": 412, "height": 915})
    mika.goto(front.site + "year.html")
    mika.locator("#years-numbers button.change").click()
    form = mika.locator(FORM)
    form.locator("input").first.fill("Hike")
    form.get_by_role("button", name="\ub514\uc2a4\ucf54\ub4dc\ub85c \ub85c\uadf8\uc778\ud558\uace0 \ubcf4\ub0b4\uae30").click()
    mika.locator(SENT, has_text="Hike \ubcf4\ub0c8\uc5b4\uc694, \uace0\ub9c8\uc6cc\uc694!").wait_for()
    assert mika.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert_clean(mika)


def test_refresh_brings_a_challenge_to_the_page_that_is_open(page, people, front, arch):  # noqa: F811
    root = arch[0]
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address + "#start")
        page.locator("#after-that").wait_for()
        fresh, said = page.locator("header #refresh"), page.locator("#said")
        fresh.click()
        said.get_by_text("Nothing new.").wait_for()
        ana, ben = people("Ana"), people("Ben")
        dare(ana, front, "Climb a volcano", "Log in with Discord and send it")
        ana.locator(SENT, has_text="Climb a volcano Sent. It waits for whoever runs the site.").wait_for()
        dare(ben, front, "Swim in a lake", "Log in with Discord and send it")
        ben.locator(SENT, has_text=THANKS).wait_for()
        fresh.click()
        said.get_by_role("link", name="1 suggestion is new").wait_for()
        assert said.get_by_role("link", name="1 thing waits for a yes of the team").get_attribute("href") == front.site + "team.html"
        row = page.locator("#page-start .suggestion", has_text="Climb a volcano")
        row.wait_for()                                         # the list was read before, when it was empty
        row.get_by_role("button", name="Accept").click()
        row.wait_for(state="detached")
        assert "Climb a volcano" in (root / recap.FILE).read_text(encoding="utf-8")
        for part in ("check", "streams", "subtitles", "map", "year", "countries", "places", "counters", "game", "news", "feedback", "wishes", "guests", "team"):
            page.goto(f"{server.address}#{part}")
            page.wait_for_function("(p) => document.body.dataset.page === p", arg=part)
            fresh.click()
            said.get_by_text("Nothing new.").or_(said.get_by_role("link", name="1 thing waits for a yes of the team")).wait_for()
            page.wait_for_function("!document.getElementById('refresh').disabled")
            assert page.locator(f"#page-{part}").is_visible() and page.log["errors"] == [], part
        go(page, "news")
        page.goto(f"{server.address}#team")
        name = page.locator("#team-name")
        name.fill("Mi")
        fresh.click()
        said.get_by_text("half written, so it stays as it is").wait_for()
        assert name.input_value() == "Mi"
        front.down()
        fresh.click()
        said.get_by_text("the program does not run").wait_for()
        assert page.log["errors"] == []
    finally:
        server.shutdown(), server.server_close()
