"""Counters and challenges in a real browser (T-093, D-143): made on the desk by somebody who never
saw a terminal, shown on the site, and sent in by a helper."""

import json
import threading

import pytest

from tests.helpers import A, B, C, give_pictures, go, seed_archive, write_srt
from tests.test_admin import files
from tests.test_browser import browser, goto, page, searched  # noqa: F401
from tests.test_desk import SPEAKS, line, said, tube
from tests.test_kept import checked
from vodlore import admin, export, indexer

pytestmark = pytest.mark.browser


@pytest.fixture
def desk(tmp_path, page):  # noqa: F811
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    toml = root / "vodlore.toml"
    text = toml.read_text(encoding="utf-8")
    toml.write_text(text.replace("\n[features]", "\n[features]\nsuggest_changes = true\n#", 1).replace("\n[site]", "\n[site]\nplace_delay_days = 0\n#", 1), encoding="utf-8")
    write_srt(root / f"data/subs/{A}.en.srt", [(5, "look a cat it says meow"), (62, "meow meow"), (900, "that cat again meow"), (2000, "I once had a cat"), (3000, "good night")])
    write_srt(root / f"data/subs/{C}.ko.srt", [(3, "a meow from the cat")])
    write_srt(root / f"data/subs/{B}.en.srt", [(2, "no animal here but meow")])
    conn.execute("UPDATE videos SET index_dirty=1")
    conn.commit()
    give_pictures(root, A, C)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    conn.close()
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(f"{server.address}#counters")
    page.get_by_role("button", name="New counter").wait_for()
    yield {"root": root, "server": server, "url": server.address, "files": files(root), "site": server.desk.see()}
    if server.desk.job.thread:
        server.desk.job.thread.join(60)
    server.shutdown()
    server.server_close()
    server.desk.close()


def new_counter(page, name, words, every=False):  # noqa: F811
    page.get_by_role("button", name="New counter").click()
    page.get_by_label("Its name").fill(name)
    page.get_by_label("Words to look for").fill(words)
    page.get_by_label("Every time it is said" if every else "Only what somebody confirms").check()
    page.keyboard.press("Enter")
    page.locator("#counters li", has_text=name).wait_for()


def written(page):  # noqa: F811
    """Put it on the site, as the operator does."""
    go(page, "start")
    page.click("#write")
    page.get_by_text("Every change is on the site").wait_for(timeout=60_000)


def test_two_counters_and_a_challenge_from_the_first_press_to_the_site(page, desk):  # noqa: F811
    asked = tube(page, SPEAKS)
    new_counter(page, "Meows", "meow", every=True)
    said(page, "Meows is made. Only you see it so far.")
    row = page.locator("#counters li", has_text="Meows")
    assert row.locator(".how-many").inner_text() == "6"
    row.get_by_role("button", name="Put it on the site: Meows").click()
    said(page, "on the site once the site is written")
    new_counter(page, "Cats petted", "cat")
    page.get_by_role("link", name="Look at 3 places").click()
    places = page.locator("#places > li")
    places.nth(2).wait_for()
    assert [t.split(",")[1].strip() for t in page.locator("#places .small .muted").all_inner_texts()] == ["1 March 2024", "1 March 2024", "1 June 2023"]
    places.nth(0).get_by_role("button", name="Play here").click()
    places.nth(0).locator("iframe").wait_for()
    assert f"/embed/{A}?" in asked[0]
    checked(page)
    places.nth(0).get_by_role("button", name="Counts:").click()
    page.wait_for_function("() => document.querySelectorAll('#places > li').length === 2")
    places.nth(1).get_by_role("button", name="Counts:").click()
    page.wait_for_function("() => document.querySelectorAll('#places > li').length === 1")
    places.nth(0).get_by_role("button", name="No:").click()
    page.get_by_role("heading", name="Cats petted: no place to look at").wait_for()
    # what nobody says aloud, while somebody looks at the stream
    page.locator("#so-far summary").click()
    page.locator("#so-far a").first.click()
    page.select_option("#counting", label="Cats petted")
    line(page, "good night").get_by_role("button", name="+1 at 0:50:00").click()
    said(page, "Counted.")
    assert page.locator("#lines .plus[aria-pressed=true]").count() == 2
    checked(page)
    go(page, "counters")
    row = page.locator("#counters li", has_text="Cats petted")
    row.locator(".how-many", has_text="3").wait_for()
    row.get_by_role("button", name="Put it on the site: Cats petted").click()
    said(page, "on the site once")
    page.get_by_role("button", name="New challenge").click()
    page.keyboard.press("Enter")
    said(page, "A name of one line is needed")
    assert page.evaluate("document.activeElement.id") == "challenge-title"
    page.get_by_label("The challenge").fill("500 km by bicycle")
    page.get_by_text("It can be counted, for example").click()
    page.get_by_label("How far").fill("470")
    page.get_by_role("button", name="Write it down").click()
    said(page, "Out of how many? Or leave all three empty.")
    assert page.evaluate("document.activeElement.id") == "challenge-of"
    page.get_by_label("Out of how many").fill("500")
    page.get_by_label("Of what").fill("km")
    page.get_by_label("Its moment").fill(f"https://youtu.be/{A}?t=62")
    checked(page)
    page.get_by_role("button", name="Write it down").click()
    page.locator("#challenges li", has_text="Trip One, not finished, 470 of 500 km").wait_for()
    written(page)

    page.goto(f"{desk['site']}trip.html?c=trip1")
    box = page.locator(".box-count", has_text="Cats petted")
    box.wait_for()
    assert "3 counted by hand" in box.inner_text() and box.locator("a.pill").all_inner_texts() == ["Day 2, 0:00:03", "Day 1, 0:00:05", "Day 1, 0:50:00"]
    assert box.locator("a.pill").first.get_attribute("href") == f"stream.html?v={C}&t=3"
    meows = page.locator(".box-count", has_text="Meows")
    cols, one, two = (w.bounding_box() for w in (page.locator("#trip-cols"), box, meows))
    assert one["y"] >= cols["y"] + cols["height"] and one["y"] == two["y"], "side by side, under both columns"
    page.locator(".challenge", has_text="500 km by bicycle").get_by_text("470 of 500 km").wait_for()
    checked(page)
    meows.get_by_role("link", name="said 5 times").click()
    page.wait_for_url("**/words.html*")
    page.locator("#summary").wait_for(state="attached")
    searched(page)
    assert "5 times in 2 videos" in page.locator("#summary").inner_text(), "the Words page says the same number"
    page.goto(f"{desk['site']}year.html")
    meows = page.locator(".box-count", has_text="Meows")
    meows.wait_for()
    assert [a.get_attribute("aria-label") for a in meows.locator(".plot a").all()] == ["2023: 1 counted", "2024: 5 counted"]
    assert page.locator(".box-count", has_text="Cats petted").locator(".plot a").count() == 2
    checked(page)

    page.goto(desk["url"])
    page.get_by_role("button", name="Undo all of it").click()
    page.wait_for_function("() => document.querySelectorAll('#page-start .side [aria-label^=\"Undo:\"]').length === 0")
    assert files(desk["root"]) == desk["files"]
    assert page.log["errors"] == []


def test_a_new_word_is_read_beside_the_page(page, desk, monkeypatch):  # noqa: F811
    from vodlore import counters
    going, real = threading.Event(), counters.occurrences
    monkeypatch.setattr(counters, "occurrences", lambda *a: (going.wait(20), real(*a))[1])
    new_counter(page, "Cats petted", "the cat, a cat")
    page.get_by_text("Reading the streams, once for new words").wait_for()
    going.set()
    page.get_by_role("link", name="Look at 3 places").wait_for()
    assert page.locator("#count-reading").inner_text() == ""


def test_an_answer_that_comes_late_does_not_undo_a_newer_one(page, desk, monkeypatch):  # noqa: F811
    from vodlore import counters
    going, real, held = threading.Event(), counters.occurrences, []
    monkeypatch.setattr(counters, "occurrences", lambda *a: (going.wait(20), real(*a))[1])

    def slow(route):
        if route.request.method != "GET":
            return route.continue_()
        r = route.fetch()
        if held or r.json()["reading"]["runs"]:
            return route.fulfill(response=r)
        held.append((route, r))                          # what the program knew then, and it is still on its way
    page.route("**/counters", slow)
    new_counter(page, "Cats petted", "the cat, a cat")
    page.get_by_text("Reading the streams, once for new words").wait_for()
    with page.expect_request(lambda r: r.method == "GET" and r.url.endswith("/counters")):
        going.set()
    while not held:
        page.wait_for_timeout(20)
    new_counter(page, "Meows", "meow", every=True)
    with page.expect_response("**/counters"):
        held[0][0].fulfill(response=held[0][1])
    page.wait_for_function("() => new Promise((done) => setTimeout(done, 0, true))")
    assert page.locator("#counters li").count() == 2


def test_a_form_that_is_not_saved_stays(page, desk):  # noqa: F811
    page.get_by_role("button", name="New counter").click()
    page.get_by_label("Its name").fill("Buses missed")
    page.get_by_role("button", name="New challenge").click()
    said(page, "The open form is not saved")
    go(page, "start")
    page.locator("#pending").wait_for()
    go(page, "counters")
    assert page.get_by_label("Its name").input_value() == "Buses missed"
    go(page, "start")
    page.click("#close")
    said(page, "Something is not saved yet")
    go(page, "counters")
    page.get_by_role("button", name="Leave it").click()
    new_counter(page, "Buses missed", "")
    page.get_by_role("button", name="Change Buses missed").click()
    page.get_by_role("button", name="Take it away").click()
    page.wait_for_function("() => document.querySelectorAll('#counters li').length === 0")


NUMBERS = [               # how far, out of how many, of what, how it went; the refusal, or what is kept
    ("", "", "", "open", None, (None, None, "")),
    ("", "1", "", "open", None, (0, 1, "")),                      # what somebody typed, and the form said "both or none" (T-228)
    ("", "5", "km", "done", None, (5, 5, "km")),
    ("", "5", "", "failed", None, (0, 5, "")),
    ("0", "1", "", "open", None, (0, 1, "")),
    ("3", "", "", "open", "Out of how many? Or leave all three empty.", None),
    ("", "", "km", "open", "Out of how many? Or leave all three empty.", None),
    ("3", "0", "", "open", '"Out of how many" is more than 0.', None),
    ("three", "5", "", "open", "That is no number.", None)]


def test_the_numbers_of_a_challenge_may_stay_empty(page, desk):  # noqa: F811
    """T-228, D-264: each number alone, both, none. Whoever says only how many is not asked for the rest."""
    new_counter(page, "Cats petted", "")
    page.get_by_role("button", name="Put it on the site: Cats petted").click()
    said(page, "on the site once")
    written(page)                                             # with the switch for suggestions, as in vodlore.toml
    page.goto(f"{desk['site']}year.html")
    form, ask = page.locator(".change-form"), page.locator("#years-numbers button.change")          # it says "Suggested" after the first
    for n, (have, of, unit, status, wrong, kept) in enumerate(NUMBERS):
        ask.click()
        form.get_by_label("The challenge").fill(f"A driver's license {n}")
        form.get_by_label("How it went").select_option(status)
        if have or of or unit:
            form.get_by_text("It can be counted, for example").click()
            for label, value in (("How far", have), ("Out of how many", of), ("Of what", unit)):
                form.get_by_label(label).fill(value)
        form.get_by_role("button", name="Put it in my list").click()
        if wrong:
            form.get_by_text(wrong).wait_for()
            assert form.locator("[aria-invalid=true]").count() == 1
            form.get_by_role("button", name="Leave it").click()
        form.wait_for(state="detached")
        one = page.evaluate("(name) => suggestions().list.find((c) => c.title === name) || null", f"A driver's license {n}")
        assert (one and (one["have"], one["of"], one["unit"], one["status"])) == (kept and (*kept, status)), NUMBERS[n]


def test_a_helper_counts_and_dares_from_the_site_alone(page, desk, tmp_path):  # noqa: F811
    new_counter(page, "Cats petted", "")
    page.get_by_role("button", name="Put it on the site: Cats petted").click()
    said(page, "on the site once")
    written(page)
    tube(page, SPEAKS)
    page.goto(f"{desk['site']}words.html?q=meow&c=trip1")
    searched(page)
    page.locator("#results .play").first.click()
    form = page.locator(".change-form")
    page.get_by_role("button", name="Suggest this moment").click()
    form.get_by_label("What is it?").select_option(label="Once more: Cats petted")
    assert form.locator("input").count() == 1, "nothing to type but a note"
    checked(page)
    form.get_by_role("button", name="Put it in my list").click()
    page.locator("#suggestions li", has_text="Once more: Cats petted").wait_for()
    page.goto(f"{desk['site']}trip.html?c=trip1")
    page.get_by_role("button", name="Suggest a challenge").click()
    form.get_by_label("The challenge").fill("Eat a bug")
    assert not form.get_by_label("How far").is_visible(), "most challenges can not be counted, and nobody is asked for numbers"
    form.get_by_text("It can be counted, for example").click()
    form.get_by_label("How far").fill("3")
    page.keyboard.press("Enter")
    form.get_by_text("Out of how many? Or leave all three empty.").wait_for()
    form.get_by_label("Out of how many").fill("5,5")
    checked(page)
    page.keyboard.press("Enter")
    page.goto(f"{desk['site']}year.html")                     # one of no trip, from the page of all years
    page.get_by_role("button", name="Suggest a challenge").click()
    form.get_by_label("The challenge").fill("100 countries")
    checked(page)
    page.keyboard.press("Enter")
    page.get_by_role("link", name="3 suggestions, look at them").click()
    page.locator("#suggestions li").nth(2).wait_for()
    with page.expect_download() as d:
        page.get_by_role("button", name="Save them as a file").click()
    data = json.loads(d.value.path().read_text(encoding="utf-8"))
    assert [(c["kind"], c.get("trip")) for c in data["changes"]] == [("count", None), ("challenge", "trip1"), ("challenge", "0")] and data["changes"][1] == {
        "kind": "challenge", "trip": "trip1", "title": "Eat a bug", "status": "done", "have": 3, "of": 5.5, "unit": "", "video": None, "t": None}
    d.value.save_as(tmp_path / "ana.json")
    page.goto(desk["url"])
    page.get_by_role("button", name="Open a file of suggestions").wait_for()
    page.set_input_files("#suggestions-file", tmp_path / "ana.json")
    rows = page.locator(".suggestion")
    rows.nth(2).wait_for()
    assert "Cats petted: 1" in rows.nth(0).inner_text() and "Eat a bug, done, 3 of 5.5" in rows.nth(1).inner_text()
    checked(page)
    for left in (2, 1, 0):
        rows.nth(0).get_by_role("button", name="Accept").click()
        page.wait_for_function("(n) => document.querySelectorAll('.suggestion').length === n", arg=left)
    assert "Eat a bug" in (desk["root"] / "data/diary/trips.toml").read_text(encoding="utf-8")
    go(page, "counters")
    page.locator("#challenges li", has_text="no trip, done").wait_for()
    page.get_by_role("button", name="Change 100 countries").click()
    assert page.get_by_label("Of the trip").locator("option:checked").inner_text() == "no trip, for everything"
    page.get_by_role("button", name="Leave it").click()
    written(page)
    page.goto(f"{desk['site']}year.html")
    page.get_by_role("region", name="Challenges").locator(".challenge", has_text="100 countries").wait_for()


@pytest.mark.parametrize("width", [390, 1024, 1440])
def test_the_page_fits(page, desk, width):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 900})
    new_counter(page, "Cats petted by somebody who is not the streamer at all", "cat, meow")
    page.locator("#counters a").click()
    page.locator("#places > li").first.wait_for()
    checked(page)
    page.get_by_role("button", name="Change Cats").click()
    checked(page)

