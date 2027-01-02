"""Where a stream was, answered on its own page: country and towns with one press, each town with what speaks for
it, and of several places with one name the right one (D-280)."""

import pytest

from tests.helpers import go
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_towns import answer, found, noted, title, town
from tests.test_where import days, desk, heard, open_desk, readable, visits, yid  # noqa: F401  (fixtures)
from vodlore import towns

CITY, VILLAGE = (t[1:3] for t in towns.named("JP", "Nagasaki"))      # 400,000 people, and 1,000 km away 11,000


def at(conn, day):
    return [(t[2].lat, t[2].lon) for t in towns.Finder(conn, {n: ["JP"] for n in range(11, 21)}).of(day)]


# --- the right one of several ------------------------------------------------------------------------

def test_the_large_one_is_meant_when_only_its_own_name_speaks(arch):  # noqa: F811
    conn = arch[2]
    for day in (12, 13, 14):
        title(conn, day, "Nagasaki at last")
    assert [at(conn, day) for day in (12, 13, 14)] == [[CITY]] * 3, "the same name on three days helps the village no more than the city"


def test_a_little_help_of_others_does_not_make_a_village_of_a_city(arch):  # noqa: F811
    """A town of 65,000 people lies beside the village. Its name in one chapter is not enough, a pin of the map is."""
    conn = arch[2]
    title(conn, 12, "Nagasaki at last")
    chapter(conn, 13, "The people of Tendo")
    assert CITY in at(conn, 12)
    conn.execute("INSERT INTO towns (video_id, name, country, lat, lon) SELECT 13, name, country, ?, ? FROM (SELECT 'Tendo' name, 'JP' country)", towns.named("JP", "Tendo")[0][1:3])
    assert at(conn, 12) == [VILLAGE], "somebody confirmed the town beside it for the day after"


def test_how_far_it_is_and_which_other_one_it_can_be(desk, arch):  # noqa: F811
    conn = arch[2]
    title(conn, 12, "Nagasaki at last")
    conn.commit()
    answer(desk, [yid(11)], ["JP"], town("Sasebo", "JP", yid(11)))
    answer(desk, [yid(12)], ["JP"], {"code": "JP", "name": "Nagasaki", "at": list(VILLAGE), "videos": [yid(12)]})
    [it] = desk.questions.question("one", yid(12))["towns"]
    assert it["far"] == {"km": 1110, "of": -1}, "from the town of the day before"
    assert [(s["at"], s["km"]) for s in it["same"]] == [(list(CITY), 49)]
    answer(desk, [yid(12)], ["JP"], {"code": "JP", "name": "Nagasaki", "at": list(CITY), "videos": [yid(12)]})
    [it] = desk.questions.question("one", yid(12))["towns"]
    assert it["far"]["km"] == 49 and "same" not in it, "nothing to doubt"


@pytest.mark.parametrize("after, km", [("Sasebo", 1110), ("Tendo", None), (None, None)])
def test_a_town_that_would_mean_there_and_back_in_a_few_days_is_doubted(desk, arch, after, km):  # noqa: F811
    """Both sides have to be known and near each other: a journey on to somewhere else is no reason to ask."""
    answer(desk, [yid(11)], ["JP"], town("Sasebo", "JP", yid(11)))
    answer(desk, [yid(12)], ["JP"], {"code": "JP", "name": "Nagasaki", "at": list(VILLAGE), "videos": [yid(12)]})
    if after:
        answer(desk, [yid(13)], ["JP"], town(after, "JP", yid(13)))
    [it] = desk.questions.question("one", yid(12))["towns"]
    assert it.get("jump") == km


def test_every_town_says_why_it_is_there(desk, arch):  # noqa: F811
    conn = arch[2]
    title(conn, 12, "Ramen in Osaka")
    chapter(conn, 12, "Lunch", "Osaka by night")
    conn.execute("INSERT INTO towns (video_id, name, country, lat, lon, source) VALUES (11, 'Tokyo', 'JP', 35.69, 139.69, 'vodfrogs')")
    conn.commit()
    [it] = desk.questions.question("one", yid(12))["towns"]
    assert [(w["by"], w.get("text"), w["video"]) for w in it["why"]] == [("title", "Ramen in Osaka", yid(12)), ("chapter", "Osaka by night", yid(12))]
    [it] = desk.questions.question("one", yid(11))["towns"]
    assert desk.questions.question("one", yid(11))["guess"], "nobody noted a country, the days around it say one"
    assert it["why"] == [{"by": "list"}, {"by": "said", "n": 1, "t": it["why"][1]["t"], "video": yid(11)}]
    answer(desk, [yid(13)], ["JP"], town("Kyoto", "JP", yid(13)))
    [it] = desk.questions.question("one", yid(13))["towns"]
    assert it["why"][0]["by"] == "hand" and it["why"][0]["who"] == "Ana"


@pytest.mark.parametrize("name, is_one", [
    ("Osaka street food", True), ("Osaka", True), ("From Osaka Street to Osaka", True), ("Osaka night market", True),
    ("Osaka Street", False), ("Lunch in Osaka Park", False), ("Osaka Road by night", False)])
def test_a_street_that_is_called_like_a_town_is_none(arch, name, is_one):  # noqa: F811
    conn = arch[2]
    chapter(conn, 13, name, name)
    assert bool(found(conn, 13)) == is_one


def test_the_next_stream_is_the_nearest_that_nobody_checked(desk, arch):  # noqa: F811
    conn = arch[2]
    assert desk.checklist.after(conn, yid(13)) == yid(14), "a newer one first"
    for day in range(14, 21):
        answer(desk, [yid(day)], ["JP"])
    assert desk.checklist.after(conn, yid(13)) == yid(12), "then the older ones"
    desk.questions.later({"kind": "one", "key": yid(12)})
    assert desk.streams_page.stream(yid(13))["next"] == yid(11), "one that was put off comes last"


# --- in a real browser -------------------------------------------------------------------------------

def opened(page, day, *more):  # noqa: F811
    """The page of this stream with the answer on it."""
    page.wait_for_function("([v, more]) => window.location.hash.endsWith(v) && one?.video === v && byId('one-right') && more.every((m) => byId('one-where').innerText.includes(m))", arg=[yid(day), list(more)])


@pytest.mark.browser
def test_country_and_towns_are_one_press_and_the_next_stream_opens(page, arch, open_desk):  # noqa: F811
    root, _, conn = arch
    title(conn, 12, "Ramen in Osaka")
    conn.commit()
    before = files(root)
    go(page, f"streams/{yid(12)}")
    opened(page, 12, "Japan", "Osaka", "in the title", "nobody looked")
    assert page.inner_text("#one-right").split("\n")[:2] == ["Right, next one", "Japan: Osaka"]
    assert page.locator("#one-undo").is_disabled()
    page.fill("#check-who", "Ana")
    page.locator("#one-title").click()                         # out of the field, or R is a letter of the name
    page.keyboard.press("r")
    heard(page, "12 May: Japan, with Osaka.")
    opened(page, 13)
    assert visits(root) == {yid(12): "JP"} and noted(conn) == {(12, "Osaka")}
    page.keyboard.press("r")
    heard(page, "13 May: Japan.")
    opened(page, 14)
    assert visits(root) == dict.fromkeys(days(12, 13), "JP")
    page.keyboard.press("u")
    heard(page, "Taken back.")
    opened(page, 13, "nobody looked")
    page.keyboard.press("l")
    heard(page, "It comes again at the end.")
    opened(page, 14)
    page.click("#one-undo")
    opened(page, 13)
    page.keyboard.press("ArrowLeft")
    opened(page, 12, "Ana, ")
    page.keyboard.press("ArrowRight")
    opened(page, 13)
    readable(page)
    assert set(files(root)) >= set(before)
    assert_clean(page)


@pytest.mark.browser
def test_a_change_is_saved_by_the_same_button_and_the_right_place_is_beside_the_wrong_one(page, arch, open_desk):  # noqa: F811
    root, _, conn = arch
    conn.execute("INSERT INTO towns (video_id, name, country, lat, lon, source) VALUES (11, 'Sasebo', 'JP', ?, ?, 'hand')", towns.named("JP", "Sasebo")[0][1:3])
    conn.execute("INSERT INTO towns (video_id, name, country, lat, lon, source) VALUES (12, 'Nagasaki', 'JP', ?, ?, 'hand')", VILLAGE)
    conn.commit()
    go(page, f"streams/{yid(12)}")
    opened(page, 12, "1,110 km from the day before", "Or the Nagasaki with", "409,118 people, 49 km away")
    readable(page)
    page.get_by_role("button", name="409,118 people").click()
    page.locator("#one-right", has_text="Save, next one").wait_for()
    page.fill("#check-who", "Ana")
    page.keyboard.press("ArrowRight")                          # in a field it moves the cursor
    assert page.evaluate("one.video") == yid(12)
    page.click("#one-right")
    heard(page, "12 May: Japan, with Nagasaki.")
    opened(page, 13)
    assert conn.execute("SELECT lat, lon FROM towns WHERE video_id=12").fetchall() == [CITY]
    page.click("#one-change-add")
    page.locator("#one-right", has_text="Say the country first").wait_for()
    page.get_by_label("Country", exact=True).fill("Taiwan")
    page.get_by_label("The next country, from when on").fill("20:00")
    page.click("#one-right")                                   # the name was never taken by Enter
    heard(page, "13 May: Japan until 0:20:00, then Taiwan.")
    opened(page, 14)
    assert visits(root)[yid(13)] == "JPTW"
    assert_clean(page)


@pytest.mark.browser
def test_the_queue_says_which_towns_go_along(page, arch, open_desk):  # noqa: F811
    conn = arch[2]
    title(conn, 12, "Ramen in Osaka")
    conn.commit()
    page.reload()
    page.locator("#along", has_text="Osaka").wait_for()
    assert "in the title" in page.inner_text("#along")
    assert "Osaka" in page.inner_text("#press-right")
    page.fill("#my-name", "Ana")
    page.click("#press-right")
    heard(page, "Japan: 4 streams")
    assert noted(conn) == {(12, "Osaka")}
    page.evaluate("(v) => { window.location.hash = `#check/one/${v}`; }", yid(12))      # an address of before
    opened(page, 12, "Osaka")
    assert_clean(page)
