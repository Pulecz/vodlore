"""Ideas for the site itself and what the streamer says to them (D-265, D-266): the file, the program on the server, the way
back to the archive, and the page."""

import json
import re

import pytest

from tests.front import KEY, Front
from tests.helpers import seed_archive
from tests.made_up_discord import PEOPLE
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_send_page import people  # noqa: F401  (fixture)
from tests.test_sending import Visitor
from vodlore import admin, archive, edits, export, ideas, sending, team
from vodlore.door import Refused

CARDS = """[[idea]]
country = "XX"
name = "A quiet button"
what = "One press, and nothing plays by itself."
size = "s"
robot = true
name_ko = "\uc870\uc6a9\ud55c \ubc84\ud2bc"

[[idea]]
country = "XX"
name = "Two cameras"
size = "l"
needs = "Somebody else has to agree"
see = "moments.html"
see_name = "What there is today"

[[idea]]
country = "GE"
name = "Cable car"
"""


def crew(root, *picks):
    (root / team.DIR).mkdir(parents=True, exist_ok=True)
    (root / team.TEAM).write_text("".join(f"[[person]]\nname = \"{n}\"\nnumber = \"{PEOPLE[n]['id']}\"\n" + "picks = true\n" * (n in picks) for n in ("Ana", "Bob")), encoding="utf-8")


@pytest.fixture
def front(tmp_path):
    """An archive with two cards, online; Ana is on the team, and Bob, the streamer, may pick."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.features |= {"send": True, "ideas": True}
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("\n[features]", "\n[features]\nsend = true\nideas = true\n#", 1), encoding="utf-8")
    (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text(CARDS, encoding="utf-8")
    export.export(conn, cfg, root)
    f = Front(root / "site", tmp_path / "server")
    crew(root, "Bob")
    (root / sending.KEYS).write_text(f"site = \"{f.site}\"\nkey = \"{KEY}\"\n", encoding="utf-8")
    sending.sync(conn, root)
    f.root, f.conn, f.cfg = root, conn, cfg
    yield f
    f.close()
    conn.close()


def cards(f):
    return {c["name"]: c for c in ideas.cards(f.conn, f.root)}


def picks(f):
    return {i["name"]: i.get("pick") for i in ideas.read(f.root)}


@pytest.mark.parametrize("extra, why", [
    ("size = \"xl\"", "size is one of"), ("pick = \"maybe\"", "pick is one of"), ("robot = \"yes\"", "robot is true or false"), ("see = \"moments.html\"", "see_name the words"),
    ("see = \"http://example.org\"\nsee_name = \"x\"", "see is a page"), ("see = \"javascript:alert(1)\"\nsee_name = \"x\"", "see is a page"), ("needs = \"" + "x" * 161 + "\"", "at most 160"),
    ("video = \"aaaaaaaaaaa\"\nt = 5", "only an idea for a country")])
def test_what_can_not_be_in_the_file(extra, why):
    with pytest.raises(ideas.Broken, match=re.escape(why)):
        ideas.parse(f"[[idea]]\ncountry = \"XX\"\nname = \"A\"\n{extra}\n")


def test_a_card_of_a_country_is_none():
    with pytest.raises(ideas.Broken, match="belongs to an idea for the site"):
        ideas.parse("[[idea]]\ncountry = \"GE\"\nname = \"A\"\nsize = \"s\"\n")


def test_the_cards_of_the_page(front):
    said = json.loads((front.root / "site" / ideas.NAME).read_text(encoding="utf-8"))
    assert [(c["name"], c.get("size"), c.get("robot")) for c in said] == [("A quiet button", "s", True), ("Two cameras", "l", None)]
    assert said[0]["ko"] == {"name": "\uc870\uc6a9\ud55c \ubc84\ud2bc"} and said[1]["see"] == "moments.html"
    assert "XX" not in ideas.shown(front.conn, front.root), "no country gets them"
    front.conn.execute("INSERT INTO blocked_words VALUES ('cameras')")
    assert list(cards(front)) == ["A quiet button"]
    front.cfg.features["ideas"] = False
    export.export(front.conn, front.cfg, front.root)
    assert not (front.root / "site" / ideas.NAME).exists()


def test_only_the_streamer_picks_and_it_comes_home(front):
    ana, bob, one = Visitor(front, "Ana"), Visitor(front, "Bob"), cards(front)["A quiet button"]["id"]
    assert (ana.get("/me")[1]["picks"], bob.get("/me")[1]["picks"]) == (False, True)
    assert ana.post("/pick", {"id": one, "pick": "yes"}) == (403, {"error": "Only the streamer picks."})
    assert bob.post("/pick", {"id": one, "pick": "perhaps"})[0] == 422 and bob.post("/pick", {"id": "nothing", "pick": "yes"})[0] == 404
    of_country = next(i["id"] for i in ideas.known(front.conn, front.root) if i["country"] == "GE")
    assert bob.post("/pick", {"id": of_country, "pick": "yes"})[0] == 404, "an idea for a country is not picked"
    assert bob.post("/pick", {"id": one, "pick": "yes"}) == (200, {}) and ana.get("/ideas")[1]["picks"] == {one: "yes", cards(front)["Two cameras"]["id"]: ""}
    sending.sync(front.conn, front.root)
    assert picks(front) == {"A quiet button": "yes", "Two cameras": None, "Cable car": None} and cards(front)["A quiet button"]["pick"] == "yes"
    assert "robot = true" in (front.root / ideas.FILE).read_text(encoding="utf-8"), "the rest of the card stays"
    book = edits.Edits(front.root)
    assert book.log()[-1]["what"] == "Bob says yes, do it: A quiet button"

    book.undo([book.log()[-1]["id"]])
    sending.sync(front.conn, front.root), sending.sync(front.conn, front.root)
    assert picks(front)["A quiet button"] is None and ana.get("/ideas")[1]["picks"][one] == "", "an Undo of the desk stays"
    bob.post("/pick", {"id": one, "pick": "no"})
    sending.sync(front.conn, front.root)
    assert picks(front)["A quiet button"] == "no" and list(cards(front)) == ["Two cameras"]
    bob.post("/pick", {"id": one, "pick": ""})
    sending.sync(front.conn, front.root), sending.sync(front.conn, front.root)
    assert picks(front)["A quiet button"] is None and bob.get("/ideas")[1]["picks"][one] == ""


def test_a_newer_answer_is_not_lost_between_two_syncs(front):
    bob, one = Visitor(front, "Bob"), cards(front)["A quiet button"]["id"]
    bob.post("/pick", {"id": one, "pick": "yes"})
    sending.sync(front.conn, front.root)                                   # taken here; the server hears of it with the next one
    bob.post("/pick", {"id": one, "pick": "later"})
    assert bob.get("/ideas")[1]["picks"][one] == "later"
    sending.sync(front.conn, front.root)
    assert picks(front)["A quiet button"] == "later"


def test_somebody_whose_tick_is_gone_picks_no_more(front):
    bob, one = Visitor(front, "Bob"), cards(front)["A quiet button"]["id"]
    crew(front.root)
    sending.sync(front.conn, front.root)
    assert bob.get("/me")[1]["picks"] is False and bob.post("/pick", {"id": one, "pick": "yes"})[0] == 403


def test_an_idea_for_the_site_goes_the_way_of_the_others(front):
    ben, ana = Visitor(front, "Ben"), Visitor(front, "Ana")
    assert ben.post("/send", {"idea": {"country": "XX", "name": "A dark map", "what": "For the night.", "links": []}, "named": True})[0] == 200
    (row,) = ana.get("/waiting")[1]["rows"]
    ana.post("/answer", {"id": row["id"], "yes": True})
    assert ben.get("/ideas")[1]["ideas"]["XX"][0]["name"] == "A dark map"
    sending.sync(front.conn, front.root)
    assert cards(front)["A dark map"]["by"] == "Ben" and "size" not in cards(front)["A dark map"]


def test_without_the_page_the_server_takes_none(front):
    toml = front.root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("ideas = true", "ideas = false"), encoding="utf-8")
    sending.sync(front.conn, front.root)
    assert Visitor(front, "Ben").post("/send", {"idea": {"country": "XX", "name": "A", "what": "", "links": []}, "named": False}) == (422, {"error": "This country takes no ideas."})


def test_the_desk_picks_too(front):
    desk = admin.Desk(front.root)
    rows = {i["name"]: i for i in desk.idealist.list()["ideas"]}
    assert rows["A quiet button"]["land"] == "This site" and ["XX", "This site"] == desk.idealist.list()["world"][0]
    said = desk.idealist.pick({"ref": rows["A quiet button"]["ref"], "pick": "later"})
    assert picks(front)["A quiet button"] == "later" and said["saved"]
    sending.sync(front.conn, front.root)
    assert Visitor(front, "Ana").get("/ideas")[1]["picks"][cards(front)["A quiet button"]["id"]] == "later"
    with pytest.raises(Refused):
        desk.idealist.pick({"ref": rows["Cable car"]["ref"], "pick": "yes"})
    ref = next(i["ref"] for i in desk.idealist.list()["ideas"] if i["name"] == "A quiet button")
    desk.idealist.idea({"ref": ref, "country": "XX", "name": "A silent button", "what": "", "links": "", "local": "", "by": ""})
    assert (picks(front)["A silent button"], next(i for i in ideas.read(front.root) if i["name"] == "A silent button")["size"]) == ("later", "s"), "a change of the text keeps the rest"
    desk.close()


def test_a_server_from_before_says_nothing_of_picks(front, monkeypatch):
    """The program there is renewed by hand, so for some days the old one answers."""
    real = sending._ask

    def old(keys, asked, seconds):
        said = real(keys, {k: v for k, v in asked.items() if k not in ("pickers", "picked", "took")}, seconds)
        return {k: v for k, v in said.items() if k not in ("picks", "kinds")}
    monkeypatch.setattr(sending, "_ask", old)
    sending.sync(front.conn, front.root)
    assert picks(front)["A quiet button"] is None and team.state(front.root)["kinds"] == [] and Visitor(front, "Bob").get("/me")[1]["picks"] is False


# --- the page ---------------------------------------------------------------------------------------


def open_(pg, f, wait=".next-card button"):
    pg.goto(f.site + "ideas.html")
    pg.locator(wait).first.wait_for()
    return pg


def names(pg, where="#next"):
    return pg.locator(f"{where} .next-card h3").all_inner_texts()


@pytest.mark.browser
def test_the_whole_way_of_an_idea(people, front):  # noqa: F811
    ben, ana, bob = people("Ben"), people("Ana"), people("Bob")
    open_(ben, front)
    assert names(ben, "#near") == ["A quiet button"] and names(ben, "#far") == ["Two cameras"] and ben.locator(".of-robot").count() == 1
    assert "idea of the robot" in ben.locator("#near li").inner_text() and ben.locator(".picks").count() == 0 and ben.locator("#can .can-do").count() >= 2
    ben.locator("#near .want").click()                                     # to Discord and back: the press counts
    ben.locator("#near .want[aria-pressed=true] b", has_text="1").wait_for()
    ben.locator("#have-idea").click()
    form = ben.locator("#own form")
    form.get_by_label("What is it called?").fill("A dark map")
    form.get_by_label("What would it do").fill("For the night.")
    form.get_by_role("button", name="Send it to the team").click()
    ben.locator("#own .waits li", has_text="A dark map").wait_for()

    ana.goto(front.site + "team.html")
    ana.get_by_role("button", name="Log in with Discord").click()
    row = ana.locator(".team-rows li")
    row.get_by_role("link", name="for this site").wait_for()
    row.get_by_role("button", name="Yes", exact=True).click()
    ana.locator(".answered").wait_for()

    open_(bob, front)
    assert "A dark map" in names(bob) and bob.locator(".picks").count() == 0
    bob.get_by_role("button", name="I have an idea").click()
    bob.locator(".picks").first.wait_for()
    assert "You may pick" in bob.locator("#may-pick").inner_text()
    card = bob.locator(".next-card", has_text="Two cameras")
    card.get_by_role("button", name="Yes, do it").click()
    card.locator(".picked", has_text="Picked").wait_for()
    assert bob.evaluate("document.activeElement.textContent") == "Yes, do it"
    bob.locator(".next-card", has_text="A dark map").get_by_role("button", name="No", exact=True).click()
    bob.locator(".next-card[data-pick=no]", has_text="A dark map").wait_for()
    open_(ben, front)
    assert names(ben) == ["A quiet button", "Two cameras"] and ben.locator(".picked").inner_text() == "Picked", "a no takes it off the page"

    sending.sync(front.conn, front.root)
    assert picks(front) == {"A quiet button": None, "Two cameras": "yes", "Cable car": None, "A dark map": "no"}
    export.export(front.conn, front.cfg, front.root)
    book = edits.Edits(front.root)
    book.undo([i["id"] for i in book.log() if "yes, do it" in i["what"]])
    export.export(front.conn, front.cfg, front.root)
    sending.sync(front.conn, front.root)
    open_(ben, front)
    assert ben.locator(".picked").count() == 0
    for pg in (ben, ana, bob):
        assert_clean(pg)


@pytest.mark.browser
def test_without_an_answer_the_page_stays(people, front):  # noqa: F811
    front.down()
    ben = people("Ben", viewport={"width": 390, "height": 844})
    open_(ben, front, "#own .side-meta >> text=does not work at the moment")
    assert names(ben) == ["A quiet button", "Two cameras"] and ben.locator(".next-card button").count() == 0 and ben.locator("#can details[open]").count() == 0
    assert ben.evaluate("document.documentElement.scrollWidth") == 390 and ben.log["errors"] == []
    front.up()


@pytest.mark.browser
def test_a_refusal_stands_at_the_card(people, front):  # noqa: F811
    ben = open_(people("Ben"), front)
    ben.locator("#near .want").click()
    ben.locator("#near .want[aria-pressed=true]").wait_for()
    front.down()
    ben.locator("#near .want").click()
    ben.locator("#near [role=status]", has_text="There is no answer now.").wait_for()
    front.up()


@pytest.mark.browser
def test_the_words_of_a_card_in_another_language(people, front):  # noqa: F811
    ben = people("Ben")
    ben.add_init_script("localStorage.setItem('language', 'ko')")
    open_(ben, front)
    assert names(ben) == ["\uc870\uc6a9\ud55c \ubc84\ud2bc", "Two cameras"], "one without its words stays English"
