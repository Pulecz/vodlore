"""doubts.py (D-285): a stream that somebody checked is asked for again when its title or a chapter says another country."""

import pytest

from tests.helpers import was_in
from tests.test_browser import browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: Japan on 11 to 14, Taiwan on 15 to 17, then days at home)
from tests.test_where import days, desk, head, heard, open_desk, readable, yid  # noqa: F401  (fixtures)
from vodlore import admin, doubts
from vodlore.door import Refused


def titled(conn, day, title):
    conn.execute("UPDATE videos SET title=? WHERE id=?", (title, day))
    conn.commit()


def japan(desk, *more):  # noqa: F811
    """One press for a stay that was too long: Japan up to the first day of Taiwan."""
    was_in(desk, {"videos": days(11, 15), "codes": [["JP", False]], "towns": [], "who": "Ana"})
    for some, code in more:
        was_in(desk, {"videos": days(*some), "codes": [[code, False]], "towns": [], "who": "Ana"})


def found(conn, left=()):
    conn.commit()
    return {vid: (d["code"], d["how"], d["t"]) for vid, d in doubts.of(conn, left).items()}


def test_a_title_that_names_another_country_is_asked_for_although_somebody_said_yes(desk, arch):  # noqa: F811
    conn = arch[2]
    assert found(conn) == {}, "nobody checked anything, and the stays ask"
    japan(desk)
    assert found(conn) == {15: ("TW", "title", None)}
    assert found(conn, [doubts.key(yid(15), "TW")]) == {}


@pytest.mark.parametrize("title", ["Before Norway", "Packing, tomorrow Norway!", "Norway tmr", "Making some Norway food", "Norway vs Japan, a quiz", "Twitch from Norway to Japan", "Inner Mongolia night",
                                   "New Mexico", "Little Norway", "Chad and me", "Japan, and home"])
def test_a_country_that_is_only_talked_about_is_no_doubt(desk, arch, title):  # noqa: F811
    japan(desk, ((15, 17), "TW"))
    titled(arch[2], 12, title)
    assert found(arch[2]) == {}


@pytest.mark.parametrize("title, doubt", [
    ("Norway, day 2", ("NO", "title", None)),
    ("Japan and Norway in one day", ("NO", "new", None)),                      # nobody was in Norway so far
    ("Japan and Taiwan in one day", None),                                     # a place that is known is only named
    ("\U0001F1EF\U0001F1F5 \U0001F1F9\U0001F1FC two flags", ("TW", "flag", None)),
    ("Short one before Japan", (None, "ahead", None)),
    ("Last day before leaving Japan", None),
    ("Tainan by night", ("TW", "towns", None)),                                # a town of the stay after it
    ("Tainan dreams in Osaka", None)])
def test_what_a_title_says(desk, arch, title, doubt):  # noqa: F811
    japan(desk, ((15, 17), "TW"))
    titled(arch[2], 14, title)
    assert found(arch[2]) == ({14: doubt} if doubt else {})


@pytest.mark.parametrize("names, doubt", [
    (("Hello", "Arrived to Taiwan"), ("TW", "came", 60)),
    (("Hello", "We've reached Tainan"), ("TW", "came", 60)),
    (("Hello", "Talking about Norway"), None),
    (("Hello", "Walking through Norway"), ("NO", "new", 60)),
    (("Walk in Tainan",), None),                                               # one town in a chapter is too little
    (("Walk in Tainan", "Train to Hualien"), ("TW", "towns", 0)),
    (("Walk in Tainan", "Train to Hualien", "Walk in Osaka"), None)])
def test_what_the_chapters_say(desk, arch, names, doubt):  # noqa: F811
    japan(desk, ((15, 17), "TW"))
    titled(arch[2], 14, "The station")                                        # without the flag it had
    chapter(arch[2], 14, *names)
    assert found(arch[2]) == ({14: doubt} if doubt else {})


@pytest.mark.parametrize("asked", [{}, {"video": "../x"}, {"video": "day00000014", "code": "XX"}, {"video": 5, "code": "NO"}])
def test_no_other_doubt_can_be_settled(desk, asked):  # noqa: F811
    with pytest.raises(Refused):
        desk.questions.doubt(asked)
    assert desk.edits.left() == []


def test_a_no_ends_it_for_good_and_can_be_taken_back(desk, arch):  # noqa: F811
    japan(desk)
    asks = lambda: [i for i in desk.questions.list()["items"] if i[0] == "doubt"]  # noqa: E731
    assert asks() == [("doubt", yid(15))]
    desk.questions.doubt({"video": yid(15), "code": "TW"})
    assert asks() == [] and desk.questions.question("doubt", yid(15))["gone"]
    desk.questions.doubt({"video": yid(15), "code": "TW", "again": True})
    assert asks() == [("doubt", yid(15))]


@pytest.fixture
def long_stay(arch):  # noqa: F811
    """Two streams of Taiwan under the yes for Japan, before the desk opens."""
    d = admin.Desk(arch[0])
    japan(d)
    titled(arch[2], 14, "Norway by boat")
    d.close()


@pytest.mark.browser
def test_the_question_its_no_its_undo_and_the_other_country(page, arch, long_stay, open_desk):  # noqa: F811
    head(page, "Was this really Japan?", "Somebody checked it, and the title names Norway.", "Norway by boat")
    page.keyboard.press("r")
    head(page, "Was this really Japan?", "names Taiwan.")
    heard(page, "It stays, and is not asked again.")
    page.keyboard.press("u")
    head(page, "Was this really Japan?", "names Norway.")
    page.click("#press-change")
    assert all(name in page.locator("#change-rows").inner_text() for name in ("Japan", "Norway"))
    page.click("#change-leave")
    readable(page)
    page.get_by_role("button", name="It was Norway").click()
    head(page, "Was this really Japan?", "names Taiwan.")
    page.get_by_role("button", name="It was Taiwan").click()
    page.wait_for_function("() => !document.getElementById('question').textContent.startsWith('Was this really')")
    have = dict(arch[2].execute("SELECT video_id, country FROM visits WHERE video_id IN (13, 14, 15)"))
    assert have == {13: "JP", 14: "NO", 15: "TW"}
