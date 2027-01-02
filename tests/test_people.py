"""Who else is in a stream (T-229, D-267): the file, what counts by itself and what is asked, the desk, the filter on the site,
and what a viewer says."""

import json
import threading

import pytest

from tests.helpers import A, B, C, seed_archive
from tests.test_browser import _served, assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_corrections import text
from vodlore import admin, export, people, suggestions, team
from vodlore.door import Refused

MARA, NILS = "https://www.twitch.tv/mara", "https://www.youtube.com/@nils"
WITH = {"kind": "with", "video": C, "name": "Mara", "link": ""}


def guest(name, link, **more):
    return f"[[guest]]\nname = \"{name}\"\nlink = \"{link}\"\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in more.items())


@pytest.fixture
def arch(tmp_path):
    """The first stream names Mara in its title, a chapter of the second one does."""
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    cfg.features |= {"suggest_changes": True}
    conn.execute("UPDATE videos SET title='A walk w/ MARALIVE and others' WHERE youtube_id=?", (A,))
    conn.execute("INSERT OR REPLACE INTO chapters (video_id, seq, t, title) SELECT id, 1, 30, 'Mara is here' FROM videos WHERE youtube_id=?", (B,))
    conn.commit()
    (root / people.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / people.FILE).write_text(guest("Mara", MARA, titles=["maralive"]), encoding="utf-8")
    yield root, cfg, conn
    conn.close()


def on(conn, root):
    key = dict(conn.execute("SELECT id, youtube_id FROM videos"))
    return {g["name"]: [key[v] for v in g["on"]] for g in people.build(conn, root) or []}


@pytest.mark.parametrize("bad, why", [
    ("[[guest]]\nname = \"Mara\"\n", "Nobody is on this list without one"), (guest("Mara", "http://example.org"), "begins with https"), (guest("Mo", MARA), "3 to 60"),
    (guest("Mara", MARA, titles=["x"]), "3 to 60"), (guest("Mara", MARA) + guest("MARA", NILS), "guest 1 already"), (guest("Mara", MARA) + guest("Nils", NILS, titles=["mara"]), "guest 1 already"),
    (guest("Mara", MARA, here=[A], not_here=[A]), "under here and under not_here"), (guest("Mara", MARA, here=["../x"]), "a list of youtube ids"), (guest("Mara", MARA, home="here"), "home")])
def test_what_can_not_be_in_the_file(bad, why):
    with pytest.raises(people.Broken, match=why):
        people.parse(bad)


@pytest.mark.parametrize("title, yes", [("with Mara", True), ("MARA!", True), ("mara_tv", True), ("Maralive2", False), ("Tamara", False), ("maralive and more", True), ("Marathon", False), ("", False)])
def test_a_name_is_a_word_of_its_own(title, yes):
    assert bool(people.named({"name": "Mara", "titles": ["maralive"]}).search(title)) is yes


def test_a_title_counts_and_a_chapter_only_asks(arch):
    root, cfg, conn = arch
    assert on(conn, root) == {"Mara": [A]}
    export.export(conn, cfg, root)
    said, meta = (json.loads((root / "site/data" / f).read_text(encoding="utf-8")) for f in ("people.json", "meta.json"))
    assert [(g["name"], g["link"], len(g["on"]), g["aka"]) for g in said] == [("Mara", MARA, 1, ["maralive"])] and (meta["people"], meta["with"]) == (1, True)
    (root / people.FILE).write_text(guest("Mara", MARA, titles=["maralive"], here=[B], not_here=[A]), encoding="utf-8")
    assert export.diary_pending(conn, root / "site", None, cfg) and on(conn, root) == {"Mara": [B]}
    (root / people.FILE).unlink()
    export.export(conn, cfg, root)
    assert not (root / "site/data/people.json").exists() and "people" not in json.loads((root / "site/data/meta.json").read_text(encoding="utf-8")), "whoever wants to be gone is gone"


def test_a_name_that_never_appears_is_not_in_the_list(arch):
    root, _, conn = arch
    conn.execute("INSERT INTO blocked_words VALUES ('maralive')")
    assert "aka" not in people.build(conn, root)[0], "nor is another name of theirs"
    conn.execute("INSERT INTO blocked_words VALUES ('mara')")
    assert people.build(conn, root) is None


def test_the_button_waits_for_the_new_program_on_the_server(arch):
    root, cfg, conn = arch
    cfg.features["send"] = True

    def shown():
        export.export(conn, cfg, root)
        return json.loads((root / "site/data/meta.json").read_text(encoding="utf-8"))["with"]
    assert shown() is False
    (root / team.DIR).mkdir(parents=True, exist_ok=True)
    (root / team.STATE).write_text(json.dumps({"wants": {}, "waiting": 0, "at": 1.0, "team": "", "came": [], "pending": [], "handled": [], "asks": [], "kinds": ["with"]}), encoding="utf-8")
    assert shown() is True


def test_the_desk_asks_about_chapters(arch):
    root, _, conn = arch
    desk = admin.Desk(root)
    (g,), one = (desk.guestlist.list({"name": "Mara"})[k] for k in ("guests", "one"))
    assert (g["n"], g["asks"]) == (1, 1) and [(s["video"], s["chapter"], s["t"]) for s in one["asks"]] == [(B, "Mara is here", 30)]
    desk.guestlist.said({"name": "Mara", "all": True, "yes": True})
    assert on(conn, root) == {"Mara": [A, B]} and desk.guestlist.list()["guests"][0]["asks"] == 0
    desk.guestlist.said({"name": "Mara", "videos": [A], "yes": False})
    assert on(conn, root) == {"Mara": [B]}
    desk.edits.undo([desk.edits.log()[-1]["id"]])
    assert on(conn, root) == {"Mara": [A, B]}
    for asked, where in (({"name": "Nils", "link": ""}, "guest-link"), ({"name": "Nils", "link": "twitch.tv/nils"}, "guest-link"), ({"name": "N", "link": NILS}, "guest-name"), ({"name": "Nils", "link": NILS, "titles": "a, b"}, "guest-titles")):
        with pytest.raises(Refused) as e:
            desk.guestlist.guest(asked)
        assert e.value.field == where
    with pytest.raises(Refused, match="on the list already"):
        desk.guestlist.guest({"name": "Nils", "link": NILS, "titles": "Maralive"})
    desk.guestlist.guest({"was": "Mara", "name": "Mara K", "link": MARA, "titles": "mara, maralive"})
    assert on(conn, root) == {"Mara K": [A, B]}, "the answers stay"
    desk.guestlist.guest({"away": "Mara K"})
    assert on(conn, root) == {}
    desk.close()


def took(desk, change):
    desk.inbox.open({"name": "ben.json", "text": text(change, name="Ben")})
    (row,) = desk.inbox.list()["files"][0]["changes"]
    if row["why"]:
        return row["why"]
    desk.inbox.accept({"key": row["key"]})
    return row["after"]


@pytest.mark.parametrize("change, says", [
    ({}, [["Mara", True]]), ({"name": "maralive"}, [["Mara", True]]), ({"name": "Nils", "link": NILS}, [["Nils", True], [f", new on the list of guests, with the channel {NILS}", False]]),
    ({"name": "Nils"}, "Nobody of this name is on the list of guests, and Ben gave no address of their channel."), ({"video": A}, "The site says already that Mara is there.")])
def test_what_a_viewer_says(arch, change, says):
    root, _, conn = arch
    desk = admin.Desk(root)
    before = on(conn, root)
    assert took(desk, WITH | change) == says
    if isinstance(says, list):
        assert on(conn, root)[says[0][0]] == ([A, C] if says[0][0] == "Mara" else [C])
        desk.edits.undo([desk.edits.log()[-1]["id"]])
    assert on(conn, root) == before
    desk.close()


@pytest.mark.parametrize("bad", [{"link": "http://example.org"}, {"link": "javascript:alert(1)"}, {"name": ""}, {"name": "x" * 61}, {"video": "../x"}, {"t": 5}])
def test_what_no_page_writes_is_refused(bad):
    with pytest.raises(suggestions.Broken):
        suggestions.parse(text(WITH | bad))


@pytest.mark.parametrize("note, yes", [
    ("Dinner with Mara and Nils", True), ("walk w/ Mara", True), ("Cooking, Nils & Mara at the lake", True), ("[Mara POV] the ferry", True), ("Mara joins at the harbour", True), ("Nils, Mara", True),
    ("a call with Mara", False), ("walks without Mara", False), ("talking about Nils and Mara", False), ("Mara's favourite cake", False), ("looking for Mara", False), ("Mara", False), ("called Nils / lunch with Mara", True)])
def test_a_note_says_it_plainly_or_somebody_reads_it(note, yes):
    assert any(people.plainly(note, m) for m in people.named({"name": "Mara", "titles": []}).finditer(note)) is yes


def test_notes_of_other_people_are_asked_about_and_never_shown(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET title='A lake' WHERE youtube_id=?", (A,))
    conn.commit()
    (root / people.NOTES).write_text(f"{A}\tThe zeppelin day with Mara\n\n{B}\tzeppelin talk about Mara\n{C}\tzeppelin, nobody\n{'D' * 11}\twith Mara\n", encoding="utf-8")
    desk = admin.Desk(root)
    (g,), one = (desk.guestlist.list({"name": "Mara"})[k] for k in ("guests", "one"))
    assert (g["n"], g["asks"], g["plain"], g["noted"]) == (0, 0, 1, 1), "a stream is asked about once"
    assert [(s["video"], s["plain"]) for s in one["notes"]] == [(B, False), (A, True)]
    desk.guestlist.said({"name": "Mara", "all": "notes", "yes": True})
    assert on(conn, root) == {"Mara": [A]}
    desk.guestlist.said({"name": "Mara", "videos": [B], "yes": False})
    (g,) = desk.guestlist.list()["guests"]
    assert (g["n"], g["asks"], g["plain"], g["noted"]) == (1, 0, 0, 0)
    export.export(conn, cfg, root)
    assert not [f for f in (root / "site").rglob("*") if f.is_file() and b"zeppelin" in f.read_bytes()]
    for bad in ("no tab here", "../x\ttext", f"{A} text"):
        (root / people.NOTES).write_text(bad + "\n", encoding="utf-8")
        with pytest.raises(Refused, match="line 1"):
            desk.guestlist.list()
    desk.close()


# --- in a browser --------------------------------------------------------------------------------------


@pytest.mark.browser
def test_the_filter_the_stream_and_the_search_say_the_same(page, arch):  # noqa: F811
    root, cfg, conn = arch
    (root / people.FILE).write_text(guest("Mara", MARA, titles=["maralive"], here=[B]) + guest("Nils", NILS, here=[A]), encoding="utf-8")
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        page.goto(s["url"] + "/index.html")
        page.locator("#videos > li").first.wait_for()
        page.locator("#f-title").click()
        page.get_by_role("button", name="Streamer", exact=True).click()
        assert page.locator("#fits .pills:not(.kinds) button").all_inner_texts() == ["Mara 2", "Nils 1"]
        page.locator("#f-title").fill("maralive")             # as a title writes her
        page.locator("#fits").get_by_role("button", name="Mara").click()
        page.wait_for_function("document.querySelectorAll('#videos > li').length === 2")
        assert page.url.endswith("?who=Mara")
        page.locator("#videos").get_by_role("link", name="A walk w/ MARALIVE").first.click()
        about = page.locator("#stream-about")
        about.get_by_role("link", name="Nils", exact=True).wait_for()
        page.get_by_role("button", name="Who else is here?").click()
        form = page.locator(".change-form")
        form.get_by_label("Who is here?").fill("Olga")
        form.get_by_role("button", name="Put it in my list").click()
        assert "Only people with a public channel" in form.get_by_role("status").inner_text()
        form.get_by_label("Their channel").fill("https://www.twitch.tv/olga")
        form.get_by_role("button", name="Put it in my list").click()
        form.wait_for(state="detached")
        page.goto(s["url"] + "/words.html?q=world&who=Nils")
        page.locator("#results li").first.wait_for()
        kept = page.evaluate("Object.entries(localStorage).filter(([k]) => k.startsWith('changes ')).map(([, v]) => JSON.parse(v).list)")[0]
        assert [(c["kind"], c["video"], c["name"], c["link"]) for c in kept] == [("with", A, "Olga", "https://www.twitch.tv/olga")]
        suggestions.parse(text({k: v for k, v in kept[0].items() if k not in ("about", "words")}))
        assert_clean(page)


@pytest.mark.browser
def test_notes_on_the_page_of_the_guests(page, arch):  # noqa: F811
    root, _, conn = arch
    (root / people.NOTES).write_text(f"{B}\ta call with Mara\n{C}\tlunch with Mara <b>\n", encoding="utf-8")
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#guests/Mara")
    page.locator("#guest-notes li").nth(1).wait_for()
    assert page.locator("#guest-notes b").all_inner_texts() == ["a call with Mara", "lunch with Mara <b>"], "a text is a text"
    page.get_by_role("button", name="Yes to 1 note about Mara").click()
    page.locator("#said", has_text="Mara is in 1 stream more.").wait_for()
    page.get_by_role("button", name="No: a call with Mara").click()
    page.locator("#guest-notes li").first.wait_for(state="detached")
    assert on(conn, root) == {"Mara": [A, C]}
    assert page.log["errors"] == []
    server.shutdown()
    server.server_close()


@pytest.mark.browser
def test_the_page_of_the_guests(page, arch):  # noqa: F811
    root, _, conn = arch
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#guests")
    page.locator("#guests li", has_text="Mara").wait_for()
    page.get_by_label("Name", exact=True).fill("Nils O'Hara")
    page.get_by_role("button", name="Put on the list").click()
    page.locator("#said", has_text="Somebody without a public channel does not belong on this list.").wait_for()
    page.get_by_label("Their channel").fill(NILS)
    page.get_by_role("button", name="Put on the list").click()
    page.locator("#guests li", has_text="Nils O'Hara").wait_for()
    page.locator("#guests").get_by_role("link", name="Mara", exact=True).click()
    page.locator("#guest-asks li", has_text="Mara is here").get_by_role("button", name="Yes").click()
    page.wait_for_function("() => document.querySelectorAll('#guest-on li').length === 2")
    assert on(conn, root)["Mara"] == [A, B]
    page.locator("#said").get_by_role("button", name="Undo").click()
    page.locator("#guest-asks li").first.wait_for()
    assert on(conn, root)["Mara"] == [A] and page.log["errors"] == [] and [x[:3] for x in page.log["failed"]] == ["422"], "the refusal"
    server.shutdown(), server.server_close()
    server.desk.close()
