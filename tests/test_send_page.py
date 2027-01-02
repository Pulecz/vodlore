"""What a visitor and the team see of the program on the server (site/send.js, site/team.js, the desk's part; T-118):
a real browser, the site and the program behind one address, and a made-up Discord."""

import json
import threading

import pytest

from tests.front import KEY, Front
from tests.helpers import B, go, tick_all
from tests.made_up_discord import PEOPLE
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_corrections import crew
from tests.test_receive import IDEA
from tests.test_sending import Visitor
from tests.test_way import arch, told  # noqa: F401  (fixture)
from vodlore import admin, archive, guide, ideas, sending, team, towns

pytestmark = pytest.mark.browser
CAVES = "https://example.org/caves"


@pytest.fixture
def front(arch, tmp_path):  # noqa: F811
    """The site of an archive with one idea of its own, online with the program beside it."""
    root, cfg, conn = arch
    cfg.features |= {"send": True, "suggest_changes": True}
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("\n[features]", "\n[features]\nsend = true\nsuggest_changes = true\n#", 1), encoding="utf-8")
    (root / ideas.FILE).write_text("[[idea]]\ncountry = \"GE\"\nname = \"Cable car\"\nwhat = \"Over the canyon.\"\n", encoding="utf-8")
    told(arch)
    f = Front(root / "site", tmp_path / "server")
    (root / team.DIR).mkdir(parents=True, exist_ok=True)
    (root / sending.KEYS).write_text(f"site = \"{f.site}\"\nkey = \"{KEY}\"\n", encoding="utf-8")
    (root / team.TEAM).write_text(f"[[person]]\nname = \"Ana\"\nnumber = \"{PEOPLE['Ana']['id']}\"\n", encoding="utf-8")
    sending.sync(conn, root)
    yield f
    f.close()


@pytest.fixture
def people(browser, front):  # noqa: F811
    """people("Ben") is a browser of their own, in which Discord knows them."""
    open_ = []

    def one(name, **how):
        c = browser.new_context(extra_http_headers={"X-Who": name}, **how)
        c.set_default_timeout(8000)
        pg = c.new_page()
        pg.log = {"requests": [], "failed": [], "console": [], "errors": []}
        pg.on("request", lambda r: pg.log["requests"].append(r.url))
        pg.on("response", lambda r: r.status >= 400 and pg.log["failed"].append(f"{r.status} {r.url}"))
        pg.on("console", lambda m: m.type == "error" and pg.log["console"].append(m.text))
        pg.on("pageerror", lambda e: pg.log["errors"].append(str(e)))
        open_.append(c)
        return pg
    yield one
    for c in open_:
        c.close()


def idea_names(pg):
    return pg.locator("#ideas h3").all_inner_texts()


def country(pg, front, code="GE"):
    pg.goto(f"{front.site}country.html?c={code}")
    pg.locator(".sending").get_by_role("button", name="I have an idea").wait_for()
    return pg


def test_from_a_thought_to_the_page_of_everybody(people, front, arch):  # noqa: F811
    ben, bob, ana = people("Ben"), people("Bob"), people("Ana")
    country(ben, front)
    assert "learns your name and your number there" in ben.locator(".sending").inner_text()
    ben.click("#have-idea")
    form = ben.locator(".sending form")
    form.wait_for()                                          # back from Discord, and it goes on where the press was
    assert ben.url == front.site + "country.html?c=GE" and "You are Ben." in ben.locator(".who-line").inner_text()
    form.get_by_role("button", name="Send it to the team").click()
    assert form.get_by_role("status").inner_text() == "An idea needs a name."
    form.get_by_label("What is it called?").fill("Cave town")
    form.get_by_label("Links, one in a line").fill("http://example.org")
    form.get_by_role("button", name="Send it to the team").click()
    assert "each begins with https://" in form.get_by_role("status").inner_text()
    form.get_by_label("Links, one in a line").fill(CAVES)
    form.get_by_label("Links, one in a line").fill("https://example.org:99999/caves")
    form.get_by_role("button", name="Send it to the team").click()
    assert "each begins with https://" in form.get_by_role("status").inner_text(), "a browser can not open that port"
    form.get_by_label("Links, one in a line").fill(CAVES)
    form.get_by_label("Why is it fun").fill("600 rooms in a cliff, on Friday.")
    assert not form.get_by_label("Show my name beside it: Ben").is_checked()
    form.get_by_label("Show my name beside it: Ben").check()
    form.get_by_role("button", name="Send it to the team").click()
    ben.locator(".waits li", has_text="Cave town").wait_for()
    assert "as soon as the team says yes" in ben.locator(".sending > [role=status]").inner_text() and idea_names(ben) == ["Cable car"]
    assert_clean(ben)
    country(bob, front)
    assert "Cave town" not in bob.content(), "nobody else sees it"

    ana.goto(front.site + "words.html")
    assert ana.locator("header nav").get_by_text("Team", exact=True).count() == 0 and ben.locator("header nav").get_by_text("Team", exact=True).count() == 0
    ana.locator("#site-footer").get_by_role("link", name="For the team").click()
    ana.get_by_role("button", name="Log in with Discord").click()
    row = ana.locator(".team-rows li")
    row.wait_for()
    assert "people who logged in with Discord" in ana.locator("#team-page").inner_text()
    ana.goto(front.site + "words.html")
    ana.locator("header nav").get_by_role("link", name="Team", exact=True).click()          # this browser knows them now
    row.wait_for()
    assert ana.locator("header nav [aria-current]").inner_text() == "Team" and "Ben" in row.inner_text() and "wants their name beside it" in row.inner_text() and "on the server since 1 Jun 2024" in row.inner_text() and "Friday" in row.inner_text()
    row.get_by_role("button", name="Change the text").click()
    row.get_by_label("Why is it fun").fill("600 rooms in a cliff.")
    row.get_by_role("button", name="Yes", exact=True).click()
    ana.locator(".answered", has_text="Yes to Cave town.").wait_for()
    assert country(bob, front) and idea_names(bob) == ["Cable car", "Cave town"] and "Friday" not in bob.content() and "an idea of Ben" in bob.locator("#ideas").inner_text()
    ana.get_by_role("button", name="Undo").click()
    row.get_by_role("button", name="Yes", exact=True).wait_for()
    assert country(bob, front) and idea_names(bob) == ["Cable car"], "it waits again"
    row.get_by_role("button", name="No", exact=True).click()
    ana.locator(".answered", has_text="No to Cave town.").wait_for()
    assert_clean(ana)
    ana.reload()
    ana.get_by_text("Nothing waits.").wait_for()
    assert country(ben, front).locator(".waits").count() == 0, "a no is not explained"


@pytest.mark.parametrize("width", [1366, 390])
def test_from_the_first_page_to_the_form(people, front, arch, width):  # noqa: F811
    """T-181: which country, then its page, and there the form, also when Discord comes between."""
    ben = people("Ben", viewport={"width": width, "height": 844})
    ben.goto(front.site)
    ben.locator("#videos > li").first.wait_for()
    ben.locator("#give a:visible, #to-idea:visible").click()
    ben.get_by_role("heading", name="An idea for which country?").wait_for()
    assert "log in with Discord" in ben.locator("#country-page > .hint").inner_text() and ben.locator("#country-page section h2").first.inner_text() == "Where next?"
    assert ben.locator("#country-page section").first.locator("li").all_inner_texts() == ["Georgia\n1 idea, said on stream 2 times", "Bhutan\nsaid on stream once"]
    ben.get_by_role("searchbox", name="the name of a country").press_sequentially("portu")
    ben.keyboard.press("Enter")
    ben.wait_for_url("**/country.html?c=PT#have-idea")
    ben.wait_for_function("document.activeElement.id === 'have-idea'")
    shown = "(e) => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }"
    assert ben.locator("#have-idea").evaluate(shown) and ben.locator(".sending form").count() == 0, "nobody is sent to Discord without a press"
    ben.keyboard.press("Enter")
    ben.locator(".sending form").wait_for()                  # over Discord and back
    ben.goto(front.site + "country.html?idea")
    ben.get_by_role("link", name="Georgia").first.click()
    ben.locator(".sending form").get_by_label("What is it called?").wait_for()       # logged in: at once
    assert ben.evaluate("document.activeElement.closest('.sending form') !== null")
    lines = ben.locator(".sending form").evaluate("(f) => [...f.children].map((e) => { const r = document.createRange(); r.selectNodeContents(e); const b = r.getBoundingClientRect(); return [b.top, b.bottom]; })")
    assert all(below[0] >= above[1] - 1 for above, below in zip(lines, lines[1:])), "no line of the form lies on another"
    box, name = ben.locator("label.tick input").bounding_box(), ben.locator("label.tick").evaluate("(e) => { const r = document.createRange(); r.selectNodeContents(e.lastChild); return r.getBoundingClientRect().x; }")
    assert 0 < name - box["x"] - box["width"] < 20, "the box stands beside its words"
    assert ben.evaluate("document.documentElement.scrollWidth") <= width
    assert_clean(ben)


def test_a_sight_of_the_travel_guide_becomes_an_idea(people, front, arch, monkeypatch):  # noqa: F811
    root, cfg, conn = arch
    monkeypatch.setattr(guide, "_all", lambda: {"JP": [guide.Sight("JP", 35.0, 135.77, 8, "Moss Garden", "Green in every shade.", "Kyoto/West")]})
    (root / towns.FILE).write_text("\n".join(towns.block("Kyoto", "JP", (35.02, 135.75), [(B, "")], "x")) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    tick_all(conn, root)
    told(arch)
    ben = country(people("Ben"), front, "JP")
    ben.locator(".town .about-place summary").click()
    ben.get_by_role("button", name="Suggest this: Moss Garden").click()
    form = ben.locator(".sending form")
    form.wait_for()                                          # Discord came between, and the sight is still known
    assert form.get_by_label("What is it called?").input_value() == "Moss Garden"
    assert form.get_by_label("Links, one in a line").input_value() == "https://en.wikivoyage.org/wiki/Kyoto/West" and form.get_by_label("Why is it fun").input_value() == ""
    form.get_by_label("Why is it fun").fill("Best in the rain.")
    form.get_by_role("button", name="Send it to the team").click()
    ben.locator(".waits li", has_text="Moss Garden").wait_for()
    assert_clean(ben)
    ben.goto(f"{front.site}stream.html?v={B}")                # and from the page of the stream, with the form of the country
    ben.locator(".about-place summary").first.click()
    ben.get_by_role("link", name="Suggest this").click()
    form.wait_for()
    assert form.get_by_label("What is it called?").input_value() == "Moss Garden" and form.get_by_label("Links, one in a line").input_value() == "https://en.wikivoyage.org/wiki/Kyoto/West"
    assert ben.evaluate("location.search + location.hash") == "?c=JP#ideas", "a page that is loaded again asks nothing"


def test_a_link_that_no_browser_opens_costs_only_itself(people, front, arch):  # noqa: F811
    root = arch[0]
    path = root / "site/data/country/GE.json"
    said = json.loads(path.read_text(encoding="utf-8"))
    (idea,) = said["ideas"]
    idea["links"] = ["https://[x", "https://maps.google.example.org/", "https://www.google.com/maps/@1,2", "https://www.google.com/mapsx", CAVES]
    path.write_text(json.dumps(said), encoding="utf-8")
    ben = country(people("Ben"), front)
    assert ben.locator(".idea-links a").all_inner_texts() == ["maps.google.example.org", "Google Maps", "google.com", "example.org"]
    assert_clean(ben)


def test_i_want_to_see_this(people, front, arch):  # noqa: F811
    root, _, conn = arch
    ben, bob = people("Ben"), people("Bob")
    country(ben, front)
    want = ben.get_by_role("button", name="I want to see this: Cable car")
    want.click()
    ben.locator(".want[aria-pressed=true]").wait_for()      # the press that led to Discord counts
    assert want.inner_text().split() == [*"I want to see this".split(), "1"]
    ben.reload()
    ben.locator(".want[aria-pressed=true]").wait_for()
    country(bob, front).locator(".want").click()
    bob.locator(".want[aria-pressed=true]", has_text="2").wait_for()
    bob.locator(".want").click()
    bob.locator(".want[aria-pressed=false]", has_text="1").wait_for()
    assert_clean(bob)
    sending.sync(conn, root)
    told(arch)
    front.down()
    for pg in (ben, bob):
        pg.goto(front.site + "country.html?c=GE")
        pg.get_by_text("Sending an idea does not work at the moment.").wait_for()
        assert idea_names(pg) == ["Cable car"] and "1 person wants to see this" in pg.locator("#ideas").inner_text(), "the last copy"
        assert pg.locator(".want").count() == 0 and pg.locator("#failure").count() == 0 and not pg.log["errors"]


def test_a_report_and_what_the_team_does_with_it(people, page, front, arch):  # noqa: F811
    root, _, conn = arch
    ben, ana = people("Ben"), people("Ana")
    country(ben, front).get_by_role("button", name="Report: Cable car").click()
    ben.locator(".who-line").wait_for()
    ben.get_by_role("button", name="Report: Cable car").click()
    ben.get_by_label("What is wrong with it?").fill("It is closed")
    ben.get_by_role("button", name="Tell the team").click()
    ben.get_by_text("The team was told. Thank you.").wait_for()
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    row = ana.locator(".team-rows li")
    row.wait_for()
    assert "Cable car" in row.inner_text() and "It is closed" in row.inner_text() and "1 report" in row.inner_text()
    row.get_by_role("button", name="Take it away").click()
    ana.locator(".answered").wait_for()
    assert idea_names(country(ben, front)) == []
    ana.get_by_role("button", name="Undo").click()
    row.get_by_role("button", name="Take it away").click()
    ana.locator(".answered").wait_for()
    said = sending.sync(conn, root)
    assert (said["gone"], said["asks"]) == (0, 1) and len(ideas.read(root)) == 1, "the owner typed it, so the desk asks"
    assert_clean(ana)
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address + "#team")
        asks = page.locator("#team-asks")
        asks.get_by_role("button", name="Take it away: Cable car").click()
        page.locator("#said", has_text="Cable car is taken away.").wait_for()
        assert asks.locator("li").count() == 0 and ideas.read(root) == []
        page.locator("#said").get_by_role("button", name="Undo").click()
        page.locator("#said", has_text="Taken back.").wait_for()
        go(page, "wishes")
        page.locator("#ideas li", has_text="Cable car, Georgia").wait_for()
        assert sending.sync(conn, root)["asks"] == 0 and len(ideas.read(root)) == 1, "and it stays"
        assert_clean(page)
    finally:
        server.shutdown(), server.server_close(), server.desk.close()


def test_somebody_is_ignored(people, front, arch):  # noqa: F811
    ben, ana = people("Ben"), people("Ana")
    country(ben, front).click("#have-idea")
    ben.get_by_label("What is it called?").fill("<img src=x onerror=alert(1)>")
    ben.get_by_role("button", name="Send it to the team").click()
    ben.locator(".waits li").wait_for()
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    ana.get_by_text("<img src=x onerror=alert(1)>").wait_for()
    ana.get_by_role("button", name="Ignore this person").click()
    ana.get_by_role("button", name="Ignore them").click()
    ana.get_by_role("button", name="Listen to them again").wait_for()
    assert ana.get_by_text("Nothing waits.").is_visible() and country(ben, front).locator(".waits li").count() == 1, "they are not told"
    ana.get_by_role("button", name="Listen to them again").click()
    ana.get_by_role("button", name="Listen to them again").wait_for(state="detached")
    assert_clean(ana), assert_clean(ben)


def test_what_the_archive_could_not_read_is_put_away(people, front, arch, monkeypatch):  # noqa: F811
    root, _, conn = arch
    Visitor(front, "Ana").post("/send", {"idea": IDEA | {"name": "<b>Cave</b> town"}})
    monkeypatch.setattr(sending, "_idea", lambda x: None)
    sending.sync(conn, root), sending.sync(conn, root)
    team_page = people("Ana")
    team_page.goto(front.site + "team.html")
    team_page.get_by_role("button", name="Log in with Discord").click()
    team_page.get_by_text("The computer of the site could not read it.").wait_for()
    assert team_page.get_by_role("heading", name="Not taken by the site").is_visible() and team_page.get_by_text("<b>Cave</b> town").is_visible()
    team_page.get_by_role("button", name="Delete").click()
    team_page.get_by_role("heading", name="Not taken by the site").wait_for(state="detached")
    assert_clean(team_page)


def test_who_is_not_on_the_team_sees_their_number(people, front):
    ben = people("Ben")
    ben.goto(front.site + "team.html")
    ben.get_by_role("button", name="Log in with Discord").click()
    ben.locator(".own-number").wait_for()
    assert ben.locator(".own-number").inner_text() == PEOPLE["Ben"]["id"] and ben.locator(".team-rows").count() == 0
    ben.get_by_role("button", name="Log out").click()
    ben.get_by_role("button", name="Log in with Discord").wait_for()
    assert_clean(ben)


def test_a_login_that_fails_says_why_once(people, front):
    finn = people("not here")
    country(finn, front).click("#have-idea")
    finn.get_by_role("alert").wait_for()
    assert "You are not on the Discord server of this site" in finn.get_by_role("alert").inner_text() and finn.url == front.site + "country.html?c=GE"
    finn.locator("#have-idea").wait_for()
    finn.reload()
    finn.locator("#have-idea").wait_for()
    assert finn.get_by_role("alert").count() == 0 and finn.locator(".sending form").count() == 0
    front.discord.mood = "down"
    finn.click("#have-idea")
    finn.get_by_role("alert").wait_for()
    assert "Discord does not answer now" in finn.get_by_role("alert").inner_text()


def test_the_list_of_changes_is_sent_with_one_press(people, front, arch):  # noqa: F811
    root, _, conn = arch
    ben, ana = people("Ben"), people("Ana")
    ben.goto(front.site + "words.html#suggestions")
    box = ben.locator("#suggestions")
    ben.locator("#suggestions h2").wait_for(state="attached")
    assert box.is_hidden(), "nothing is suggested yet"
    ben.evaluate("""() => keep("changes", { from: "", list: [{ kind: "moment", video: "dQw4w9WgXcQ", t: 2467, title: "The goat steals the map", seconds: 25, tags: [], about: "x" }] })""")
    box.get_by_role("button", name="Log in with Discord to send them").click()
    box.get_by_role("button", name="Send them to the team").click()
    box.get_by_text("Sent. The team sees each change before it counts.").wait_for()
    assert box.locator(".change-rows li").count() == 0
    assert_clean(ben)
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    ana.get_by_text("The goat steals the map").wait_for()
    ana.get_by_role("button", name="Yes", exact=True).click()
    ana.locator(".answered", has_text="the changes of Ben").wait_for()
    assert sending.sync(conn, root)["changes"] == 1


def test_on_a_phone_and_in_korean(people, front):
    ben = people("Ben", viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True)
    ben.add_init_script("localStorage.setItem('language', 'ko')")
    ben.goto(front.site + "country.html?c=GE")
    ben.locator("#have-idea").tap()
    ben.locator(".sending form").wait_for()
    said = ben.locator("#ideas").inner_text().replace("Cable car", "").replace("Over the canyon.", "").replace("Ben", "")
    assert not [w for w in said.split() if w.isascii() and w.isalpha()], said
    assert ben.evaluate("document.documentElement.scrollWidth") <= 360
    ben.goto(front.site + "team.html")
    ben.locator(".own-number").wait_for()
    said = ben.locator("#team-page").inner_text().replace("Ben", "")
    assert not [w for w in said.split() if w.isascii() and w.isalpha()] and ben.evaluate("document.documentElement.scrollWidth") <= 360


def test_a_site_that_takes_nothing_asks_nobody(page, arch, tmp_path):  # noqa: F811
    root = arch[0]
    told(arch)
    f = Front(root / "site", tmp_path / "server")
    try:
        for at in ("country.html?c=GE", "team.html"):
            page.goto(f.site + at)
            page.wait_for_load_state("networkidle")
        assert page.get_by_text("This site takes nothing that somebody sends.").is_visible()
        assert not [u for u in page.log["requests"] if "/send/" in u]
        assert_clean(page)
    finally:
        f.close()


def test_the_desk_knows_the_team_and_asks_the_server(page, people, front, arch):  # noqa: F811
    root = arch[0]
    ana = people("Ana")
    country(ana, front).click("#have-idea")
    ana.get_by_label("What is it called?").fill("Cave town")
    ana.get_by_role("button", name="Send it to the team").click()
    ana.get_by_text("It is on the page.").wait_for()
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address + "#team")
        box = page.locator("#team-box")
        box.get_by_label("Number at Discord").fill("Ben#1234")
        box.get_by_label("Name", exact=True).fill("Ben")
        page.click("#team-add")
        page.locator("#said", has_text="15 to 20 digits").wait_for()
        box.get_by_label("Number at Discord").fill(PEOPLE["Ben"]["id"])
        page.click("#team-add")
        box.locator("#team li", has_text="Ben").wait_for()
        box.locator("#team-new").wait_for()
        assert [p["name"] for p in team.team(root)] == ["Ana", "Ben"]
        page.click("#refresh")
        page.locator("#said a", has_text="1 idea is new").wait_for()
        assert box.locator("#team-new").count() == 0, "now it knows"
        go(page, "wishes")
        page.locator("#ideas li", has_text="Cave town, Georgia").wait_for()
        go(page, "team")
        assert people("Ben").goto(front.site + "team.html") and front.receiver.read("SELECT COUNT(*) FROM team") == [(2,)]
        box.get_by_role("button", name="Take off the list: Ben").click()
        page.locator("#said", has_text="Ben is off the team").wait_for()
        page.locator("#said").get_by_role("button", name="Undo").click()
        box.locator("#team li", has_text="Ben").wait_for()
        assert page.log["errors"] == [] and [f.split("/")[-1] for f in page.log["failed"]] == ["person"], "the number that is none"
        front.down()
        page.click("#refresh")
        page.locator("#said", has_text="the program does not run").wait_for()
        page.goto(server.address + "#start")
        page.click("#write")
        page.locator("#silent", has_text="the server gave no answer").wait_for(timeout=60_000)
        assert "the program does not run" in page.locator("#page-start pre").inner_text()
    finally:
        server.shutdown(), server.server_close()
    assert json.loads((root / team.STATE).read_text())["waiting"] == 0



def test_the_team_says_where_a_stream_was_from_its_page(people, front, arch):  # noqa: F811
    """T-119, D-256: from the page of a stream to the archive, without the computer of the site. The list has no button for it."""
    root, _, conn = arch
    crew(root, ("Ana", PEOPLE["Ana"]["id"], True))
    ana = people("Ana")
    ana.goto(front.site)
    ana.wait_for_selector("#videos > li")
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    ana.get_by_text("Waiting for a yes").wait_for()
    ana.goto(front.site)
    ana.wait_for_selector("#videos > li")
    assert ana.get_by_role("button", name="Where was it?").count() == 0, "a list is for finding a stream, also for the team"
    ana.locator("#videos > li", has_text="t-BB").get_by_role("link", name="t-BB").click()
    beside = ana.locator("#stream-do")
    beside.get_by_role("button", name="Where was it?").click()
    form = ana.locator(".change-form")
    form.get_by_text("Today it says: Japan.").wait_for()
    assert form.get_by_label("Country", exact=True).input_value() == "Japan"
    send = form.get_by_role("button", name="Send it")
    send.click()
    form.get_by_text("Nothing is changed yet.").wait_for()
    assert not form.get_by_label("The other country").is_visible(), "folded: most streams were in one country"
    form.get_by_text("It was in another country later").click()
    form.get_by_label("The other country").fill("Atlantis")
    send.click()
    form.get_by_text("There is no such country in the list.").wait_for()
    form.get_by_label("The other country").fill("south korea")
    form.get_by_label("From when on, for example").fill("half past")
    send.click()
    form.get_by_text("A time looks like 2:09:18.").wait_for()
    form.get_by_label("From when on, for example").fill("1:10:00")
    form.get_by_label("Towns there").last.fill("Busan")
    send.click()
    beside.get_by_role("button", name="Sent").wait_for()
    assert_clean(ana)
    assert sending.tell(conn, root)
    assert conn.execute("SELECT t, gone, came FROM borders").fetchall() == [(4200, "JP", "KR")] and conn.execute("SELECT name FROM towns").fetchall() == [("Busan",)]
    said = told(arch)
    assert said["parts"] == {"2": [[0, "JP"], [4200, "KR"]]}
    ana.reload()
    beside.get_by_role("button", name="Where was it?").click()
    ana.get_by_text("Today it says: Japan, from 1:10:00 on South Korea (Busan).").wait_for()
    assert ana.get_by_label("The other country").input_value() == "South Korea" and ana.get_by_label("The other country").is_visible(), "open where there is one"


def test_a_visitor_says_it_beside_the_player_and_the_team_reads_it_in_words(people, front, arch):  # noqa: F811
    root, _, conn = arch
    crew(root, ("Ana", PEOPLE["Ana"]["id"], True))
    ben, ana = people("Ben"), people("Ana")
    ben.route("https://www.youtube-nocookie.com/**", lambda r: r.fulfill(body="<p>video</p>", content_type="text/html"))
    ben.goto(front.site)
    ben.locator("#videos .play").first.click()
    ben.locator(".player").get_by_role("button", name="Where was it?").click()
    form = ben.locator(".player .change-form")
    for height in (820, 560):
        ben.set_viewport_size({"width": 390, "height": height})
        assert ben.locator(".player").bounding_box()["y"] >= 0, "the player stays on the screen with the form in it"
    form.get_by_label("Country", exact=True).fill("Taiwan")
    form.get_by_role("button", name="Log in with Discord and send it").click()
    ben.locator("header + .change-sent", has_text="Taiwan Sent, thank you! A moderator reads it first.").wait_for()
    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    ana.get_by_text("not Japan, but: Taiwan").wait_for()
    assert sending.sync(conn, root)["changes"] == 0
    ana.get_by_role("button", name="Yes", exact=True).click()
    ana.locator(".answered", has_text="the changes of Ben").wait_for()
    assert sending.tell(conn, root)
    assert conn.execute("SELECT country FROM visits WHERE video_id IN (SELECT id FROM videos WHERE youtube_id=?)", ("B" * 11,)).fetchall() == [("TW",)]
