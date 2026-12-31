"""ideas.py, the desk's list of them, and the page of a country that shows them (T-128, D-165, D-176)."""

import json
import threading

import pytest

from tests.helpers import A, B
from tests.test_admin import files
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_way import arch, told  # noqa: F401  (fixture)
from vodlore import admin, country, export, goal, guide, ideas, takeout
from vodlore.door import Refused

CAVES = {"country": "GE", "name": "Cave town", "what": "600 rooms in a cliff. Who finds the way out?", "links": "https://en.wikipedia.org/wiki/Vardzia\nhttps://youtu.be/dQw4w9WgXcQ",
         "local": "\u10d5\u10d0\u10e0\u10eb\u10d8\u10d0", "by": "Mika"}
LINK = f"https://youtu.be/{B}?t=65"


@pytest.fixture
def desk(arch):  # noqa: F811
    d = admin.Desk(arch[0])
    yield d
    d.close()


def page_of(arch, code):  # noqa: F811
    told(arch)
    return json.loads((arch[0] / f"site/data/country/{code}.json").read_text(encoding="utf-8"))


def write(root, *blocks):
    (root / ideas.FILE).write_text("\n".join("[[idea]]\n" + b for b in blocks), encoding="utf-8")


# --- the desk ------------------------------------------------------------------------------------------

def test_an_idea_is_one_block_and_goes_to_the_site(desk, arch):  # noqa: F811
    root = arch[0]
    before = files(root)
    said = desk.idealist.idea(CAVES)
    assert (root / ideas.FILE).read_text(encoding="utf-8") == ideas.FIRST + (
        '\n\n[[idea]]\ncountry = "GE"\nname = "Cave town"\nwhat = "600 rooms in a cliff. Who finds the way out?"\nlocal = "\u10d5\u10d0\u10e0\u10eb\u10d8\u10d0"\nby = "Mika"\n'
        'links = ["https://en.wikipedia.org/wiki/Vardzia", "https://youtu.be/dQw4w9WgXcQ"]\n')
    assert desk.edits.today()[0]["what"] == "Idea for Georgia: Cave town"
    [one] = said["ideas"]
    changed = desk.idealist.idea(CAVES | {"ref": one["ref"], "what": "Better words", "by": "", "links": ""})
    assert [(i["what"], i["by"], i["links"]) for i in changed["ideas"]] == [("Better words", "", [])]
    ref = changed["ideas"][0]["ref"]
    assert desk.idealist.idea(CAVES | {"ref": ref, "what": "Better words", "by": "", "links": ""})["saved"] is None, "nothing was changed"
    done = desk.idealist.done({"ref": ref, "link": LINK})
    assert (done["ideas"][0]["video"], done["ideas"][0]["t"]) == (B, 65)
    kept = desk.idealist.idea(CAVES | {"ref": done["ideas"][0]["ref"]})
    assert kept["ideas"][0]["video"] == B, "a change of the words leaves it done"
    again = desk.idealist.done({"ref": kept["ideas"][0]["ref"], "again": True})
    assert again["ideas"][0]["video"] is None
    away = desk.idealist.idea({"ref": again["ideas"][0]["ref"], "away": True})
    assert away["ideas"] == []
    for step in (away, again, kept, done, changed, said):
        desk.undo({"ids": [step["saved"]]})
    assert files(root) == before


@pytest.mark.parametrize("bad, why, field", [
    ({"country": ""}, "name of a country", "idea-country"), ({"country": ["GE"]}, "name of a country", "idea-country"), ({"country": "KP"}, "Not going there", "idea-country"),
    ({"name": " \n "}, "What is it called", "idea-name"), ({"name": 5}, "What is it called", "idea-name"), ({"name": "x" * 81}, "At most 80", "idea-name"), ({"what": "x" * 301}, "At most 300", "idea-what"),
    ({"links": "http://plain.example"}, "begins with https", "idea-links"), ({"links": "javascript:alert(1)"}, "begins with https", "idea-links"),
    ({"links": "\n".join(f"https://x.example/{n}" for n in range(6))}, "At most 5", "idea-links"), ({"links": "https://x.example/" + "a" * 300}, "begins with https", "idea-links"),
    ({"links": 'https://x.example/"onload="'}, "begins with https", "idea-links"), ({"what": "Meet Harald there"}, "never appears", "idea-what"), ({"by": "harald"}, "never appears", "idea-by"),
    ({"links": "https://x.example/wiki/Har%61ld_House"}, "never appears", "idea-links")])
def test_what_is_refused(desk, arch, bad, why, field):  # noqa: F811
    arch[2].execute("INSERT INTO blocked_words (word) VALUES ('harald')")
    arch[2].commit()
    with pytest.raises(Refused, match=why) as e:
        desk.idealist.idea(CAVES | bad)
    assert e.value.field == field and not (arch[0] / ideas.FILE).exists()


def test_the_same_idea_twice_and_a_file_that_changed(desk):
    [one] = desk.idealist.idea(CAVES)["ideas"]
    with pytest.raises(Refused, match="there already"):
        desk.idealist.idea(CAVES | {"name": "CAVE town"})
    desk.idealist.idea(CAVES | {"country": "AM"})
    with pytest.raises(Refused, match="changed meanwhile"):
        desk.idealist.idea(CAVES | {"ref": one["ref"] | {"name": "Another"}})
    with pytest.raises(Refused, match="no such idea"):
        desk.idealist.idea({"away": True})
    with pytest.raises(Refused, match="no such idea"):
        desk.idealist.done({"link": LINK})


@pytest.mark.parametrize("link, why", [("", "Paste the YouTube link"), (f"https://youtu.be/{B}", "Paste the YouTube link"), ("https://youtu.be/nobodyhasit?t=5", "not on the site"),
                                       (f"https://youtu.be/{B}?t=7200", "only 2:00:00 long"), (f"https://youtu.be/{B}?t=300", "taken out")])
def test_a_second_that_is_none(desk, arch, link, why):  # noqa: F811
    arch[2].execute("UPDATE videos SET cuts='[[290, 310]]' WHERE youtube_id=?", (B,))
    arch[2].commit()
    [one] = desk.idealist.idea(CAVES)["ideas"]
    with pytest.raises(Refused, match=why) as e:
        desk.idealist.done({"ref": one["ref"], "link": link})
    assert e.value.field == "idea-link"


# --- the file -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("block, why", [
    ('name = "x"', "idea 1: country None"), ('country = ["GE"]\nname = "x"', "idea 1"), ('country = "GE"', "idea 1: name is one line"), ('country = "GE"\nname = "a\\nb"', "idea 1: name is one line"),
    ('country = "GE"\nname = "x"\nlinks = "https://x.example"', "idea 1: links are"), ('country = "GE"\nname = "x"\nlinks = ["http://x.example"]', "idea 1: links are"),
    ('country = "GE"\nname = "x"\nvideo = "dQw4w9WgXcQ"', "has the video and t"), ('country = "GE"\nname = "x"\nvideo = "short"\nt = "1:00"', "11-letter"),
    ('country = "GE"\nname = "x"\nvideo = "dQw4w9WgXcQ"\nt = "soon"', "t is the time"), ('country = "GE"\nname = "x"\nday = "Friday"', "day")])
def test_a_broken_file_is_said_and_shows_nothing(desk, arch, capsys, block, why):  # noqa: F811
    root = arch[0]
    write(root, block)
    with pytest.raises(ideas.Broken, match=why):
        ideas.read(root)
    assert "ideas" not in page_of(arch, "GE") and "SKIPPED" in capsys.readouterr().err
    assert str(ideas.FILE) in [name for name, _ in admin.broken_files(root)]
    with pytest.raises(Refused, match="can not be read"):
        desk.idealist.idea(CAVES)


# --- what the site shows ---------------------------------------------------------------------------------

def test_the_page_has_the_open_ones_first_and_nothing_that_is_taken_out(arch):  # noqa: F811
    root, _, conn = arch
    conn.execute("INSERT INTO blocked_words (word) VALUES ('harald')")
    conn.commit()
    write(root, f'country = "JP"\nname = "Old bath"\nvideo = "{B}"\nt = "0:01:05"', 'country = "JP"\nname = "Night train"\nby = "Jo"', 'country = "JP"\nname = "Tea"\nby = "Harald"',
          'country = "JP"\nname = "Inn"\nlinks = ["https://x.example/HARALD-inn"]',
          'country = "GE"\nname = "Cave town"', 'country = "GE"\nname = "A long table"', 'country = "GE"\nname = "Towers"', f'country = "GE"\nname = "Bread"\nvideo = "{A}"\nt = "0:01:05"')
    vid = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (B,)).fetchone()[0]
    assert page_of(arch, "JP")["ideas"] == [{"id": ideas.id_of(arch[2], "JP", "Night train"), "name": "Night train", "by": "Jo"}, {"id": ideas.id_of(arch[2], "JP", "Old bath"), "name": "Old bath", "done": [vid, 65]}]
    assert "arald" not in (root / "site/data/country/JP.json").read_text()
    assert told(arch)["next"] == [{"c": "GE", "said": 2, "ideas": 3}, {"c": "BT", "said": 1}], "one that is done is not wanted any more, and Japan was visited"
    for change in ("UPDATE videos SET cuts='[[60, 70]]' WHERE id=?", "UPDATE videos SET cuts=NULL, held='{\"spans\": [[60, 70]]}' WHERE id=?", "UPDATE videos SET held=NULL, off_site=1 WHERE id=?"):
        conn.execute(change, (vid,))
        assert [i.get("done") for i in ideas.shown(conn, root)["JP"]] == [None, None], "it is open until its second may be seen"
    conn.execute("UPDATE videos SET off_site=0 WHERE id=?", (vid,))
    assert [i.get("done") for i in ideas.shown(conn, root, waiting={vid})["JP"]] == [None, None]
    assert [i.get("done") for i in ideas.shown(conn, root)["JP"]] == [None, [vid, 65]]


def test_an_idea_makes_update_export(arch):  # noqa: F811
    root, cfg, conn = arch
    told(arch)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    write(root, 'country = "JP"\nname = "Night train"')
    assert export.diary_pending(conn, root / "site", None, cfg), "Japan was visited, so only its page shows it"


def test_a_country_nobody_goes_to_wants_nothing(arch):  # noqa: F811
    root, _, conn = arch
    write(root, 'country = "KP"\nname = "A walk"')
    assert "KP" not in str(told(arch)["next"]) and goal.never(root) == ["KP"]
    rows = [["KP", "North Korea", "Asia", 1, [], []]]
    assert country.wanted(conn, root, rows) == [{"c": "KP", "said": 3, "ideas": 1}], "the list of the page leaves it out before"
    assert takeout.blocked_of(conn) == []


# --- in a browser ------------------------------------------------------------------------------------------

@pytest.mark.browser
def test_an_idea_from_the_message_to_the_page(page, arch):  # noqa: F811
    root, cfg, conn = arch
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#wishes")
    box = page.locator("#ideas-box")
    box.get_by_label("Paste a message from Discord").fill("Mika \u2014 12/28/2026 3:14 PM\nin Georgia there is a town of 600 rooms in a cliff (https://en.wikipedia.org/wiki/Vardzia), you have to see it")
    assert box.get_by_label("Whose idea?").input_value() == "Mika" and box.get_by_label("Country", exact=True).input_value() == "Georgia"
    assert box.get_by_label("Links, one in a line").input_value() == "https://en.wikipedia.org/wiki/Vardzia"
    assert box.get_by_label("Why is it fun").input_value().startswith("in Georgia there is a town of 600 rooms in a cliff (")
    page.click("#idea-save")
    page.locator("#said", has_text="What is it called?").wait_for()
    box.get_by_label("What is it called?").fill("Cave town")
    box.get_by_label("Why is it fun").fill("600 rooms in a cliff.")
    box.get_by_label("letters of the country").fill(CAVES["local"])
    page.click("#idea-save")
    box.locator("#ideas li", has_text="Cave town, Georgia").wait_for()
    assert box.locator("#ideas .text").inner_text().split("\n")[:2] == ["Cave town, Georgia", "600 rooms in a cliff."]
    assert page.locator("#pending").bounding_box()["y"] < 25 and page.viewport_size["width"] == 1280, "the header is one line"
    assert box.get_by_label("What is it called?").input_value() == "", "ready for the next one"
    box.get_by_role("button", name="Change Cave town").click()
    box.get_by_label("Whose idea?").fill("Mika K.")
    page.click("#idea-save")
    box.locator("#ideas li", has_text="an idea of Mika K.").wait_for()
    box.get_by_role("button", name="Cave town: it was done").click()
    box.get_by_label("Where Cave town was done").fill("https://youtu.be/")
    box.locator("#ideas").get_by_role("button", name="Save").click()
    page.locator("#said", has_text="Paste the YouTube link").wait_for()
    box.get_by_label("Where Cave town was done").fill(LINK)
    box.locator("#ideas").get_by_role("button", name="Save").click()
    box.locator("#ideas .kind", has_text="done").wait_for()
    page.locator("#said button", has_text="Undo").click()
    box.locator("#ideas .kind", has_text="open").wait_for()
    for of in ("console", "failed"):                  # the refusals, each a 422
        page.log[of] = [e for e in page.log[of] if "422" not in e]
    assert_clean(page)
    server.shutdown()
    server.server_close()
    server.desk.close()

    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        page.set_viewport_size({"width": 390, "height": 800})
        goto(page, site, "country.html?c=GE")
        row = page.locator(".ideas li")
        assert row.locator("h3").inner_text() == "Cave town" and "an idea of Mika K." in row.inner_text()
        assert page.locator(".own-name").count() == 0, "this browser has no Georgian, and its English answer is no name in their letters"
        link = row.get_by_role("link", name="Wikipedia")
        assert link.get_attribute("rel") == "noopener noreferrer nofollow" and link.get_attribute("target") == "_blank"
        row.get_by_role("button", name="Show the name large").click()
        large = page.get_by_role("dialog", name="Cave town")
        assert CAVES["local"] in large.inner_text() and "Cave town, Georgia" in large.inner_text()
        assert float(large.locator("p").first.evaluate("(e) => parseFloat(getComputedStyle(e).fontSize)")) >= 40
        assert large.bounding_box()["width"] == 390 and large.evaluate("(e) => getComputedStyle(e).backgroundColor") == "rgb(255, 255, 255)"
        page.keyboard.press("Escape")
        page.wait_for_function("!document.querySelector('dialog')")
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        goto(page, site, "country.html?c=BR")
        assert page.locator(".own-name").inner_text() == "Brasil" and page.locator(".own-name").get_attribute("lang") == "pt"
        page.wait_for_load_state("networkidle")
        goto(page, site, "map.html?v=countries")
        page.locator("#pull").click()
        page.locator("#ahead").click()
        page.locator(".where-next li", has_text="Georgia").wait_for()
        assert page.locator(".where-next li").first.inner_text().split("\n") == ["Georgia", "1 idea, said on stream 2 times"]
        page.wait_for_load_state("networkidle")
        page.evaluate("localStorage.setItem('language', 'ko')")
        goto(page, site, "country.html?c=GE")
        page.locator(".ideas li").wait_for()
        assert page.locator("html").get_attribute("lang") == "ko" and page.locator(".own-name").count() == 0, "nor is it one on the Korean page"
        page.wait_for_load_state("networkidle")
        assert_clean(page)


@pytest.mark.browser
def test_an_idea_out_of_the_travel_guide(page, arch, monkeypatch):  # noqa: F811
    rows = [guide.Sight("GE", 41.38, 43.28, 8, "Cliff rooms", "600 rooms, say <i>some</i>.", "Vardzia"), guide.Sight("NO", 60.4, 5.3, 8, "Cliff", "High.", "Bergen")]
    monkeypatch.setattr(guide, "_all", lambda: {"GE": rows[:1], "NO": rows[1:]})
    server = admin.Server(arch[0])
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#wishes")
    page.fill("#guide-country", "Nowhere")
    page.fill("#guide-find", "cliff")
    page.click("#guide-look")
    page.get_by_text("Write the name of a country from the list").wait_for()
    page.fill("#guide-country", "")
    page.press("#guide-find", "Enter")
    page.locator("#guide li").nth(1).wait_for()
    page.fill("#guide-country", "Georgia")
    page.press("#guide-country", "Enter")
    page.get_by_text("1 sight, the best first.").wait_for()
    assert page.locator("#guide li .text").inner_text().split("\n") == ["Cliff rooms, Vardzia, Georgia", "600 rooms, say <i>some</i>."]
    page.get_by_role("button", name="Take Cliff rooms").click()
    assert [page.input_value(f"#idea-{n}") for n in ("name", "country", "links", "what")] == ["Cliff rooms", "Georgia", "https://en.wikivoyage.org/wiki/Vardzia", ""]
    assert page.evaluate("document.activeElement.id") == "idea-what", "the reason is for a person to write"
    page.fill("#guide-find", "zzz")
    page.click("#guide-look")
    page.get_by_text("The guide has nothing by that name.").wait_for()
    assert page.locator("#guide li").count() == 0
    assert_clean(page)
    server.shutdown()
    server.server_close()
    server.desk.close()


@pytest.mark.browser
def test_a_country_that_was_visited_has_them_beside_its_places(page, arch):  # noqa: F811
    root, cfg, conn = arch
    write(root, f'country = "JP"\nname = "Old bath"\nby = "Ana"\nvideo = "{B}"\nt = "0:01:05"')
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        goto(page, site, "country.html?c=JP")
        side = page.locator("aside .ideas li")
        assert "Done: 5 March 2024" in side.inner_text() and "an idea of Ana" in side.inner_text()
        assert side.get_by_role("link", name="Done: 5 March 2024").get_attribute("href") == f"stream.html?v={B}&t=65"
        assert page.locator(".own-name").count() == 0
        page.wait_for_load_state("networkidle")
        assert_clean(page)
