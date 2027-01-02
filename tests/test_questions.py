"""questions.py (D-233): what nobody has answered yet, in one order; the page itself is tried in test_where.py, test_townless.py and test_compare.py."""

import pytest

from tests.helpers import was_in
from tests.test_admin import files
from tests.test_borders import TWO, write
from tests.test_compare import merged  # noqa: F401  (fixture: another list beside ten days in Japan and Taiwan)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture)
from tests.test_where import days, desk, yid  # noqa: F401  (fixture)
from vodlore.door import Refused


def kinds(desk):  # noqa: F811
    return {k["kind"]: (k["n"], k["later"]) for k in desk.questions.list()["kinds"]}


def test_the_kinds_come_in_one_order_and_each_question_once(merged):  # noqa: F811
    root, conn, desk, *_ = merged  # noqa: F811
    write((root, None, conn), (root / "data/diary/places.toml").read_text() + '[[visit]]\ncountry = "KR"\nvideos = ["day00000012"]\n')
    desk.questions.last = None, {}
    said = desk.questions.list()
    assert [k["kind"] for k in said["kinds"]] == ["border", "doubt", "land", "stay", "differ", "town", "way", "bare"]
    assert [k for k, _ in said["items"]] == sorted((k for k, _ in said["items"]), key=[k["kind"] for k in said["kinds"]].index)
    assert said["items"][0] == ("border", yid(12)) and len(set(said["items"])) == len(said["items"])
    for kind, key in said["items"]:
        q = desk.questions.question(kind, key)
        assert q["streams"] and not q.get("gone"), (kind, key)


def test_later_comes_at_the_end_also_for_a_stream_without_a_video(merged):  # noqa: F811
    *_, desk = merged[:3]  # noqa: F811
    items = desk.questions.list()["items"]
    for kind, key in items:
        desk.questions.later({"kind": kind, "key": key})
    assert all(n == later for n, later in kinds(desk).values())
    kind, key = items[3]
    desk.questions.later({"kind": kind, "key": key, "off": True})
    assert desk.questions.list()["items"][0] == (kind, key)


@pytest.mark.parametrize("asked", [{}, {"kind": "stay"}, {"kind": "stay", "key": "../x"}, {"kind": "what", "key": "day00000011"}, {"kind": "differ", "key": "size.day00000011"}, {"kind": "stay", "key": ["day00000011"]}])
def test_no_other_question_can_be_put_off(desk, arch, asked):  # noqa: F811
    before = files(arch[0])
    with pytest.raises(Refused):
        desk.questions.later(asked)
    assert files(arch[0]) == before


def test_what_is_answered_is_asked_no_more(desk, arch):  # noqa: F811
    assert kinds(desk)["stay"] == (2, 0)
    was_in(desk, {"videos": days(11, 14), "codes": [["JP", False]], "towns": [], "who": "Ana"})
    assert desk.questions.question("stay", yid(11))["gone"], "the page has it still, and the next press must not ask it"
    assert kinds(desk) == {"border": (0, 0), "doubt": (0, 0), "land": (0, 0), "stay": (1, 0), "differ": (0, 0), "town": (0, 0), "way": (0, 0), "bare": (1, 0)}
    q = desk.questions.question("stay", yid(11))
    assert q["checked"] and q["streams"][0]["tick"]["by"] == "Ana", "an address of its own opens it all the same"


def test_a_time_that_the_stream_does_not_have_is_refused_with_its_field(desk, arch):  # noqa: F811
    write(arch, TWO)
    before = files(arch[0])
    for parts, field in (([[0, "JP"], ["2:00:00", "KR"]], "from-1"), ([[0, "JP"], ["soon", "KR"]], "from-1"), ([[0, "JP"], ["0:10:00", "JP"]], "from-1"), ([[0, "JP"], ["0:20:00", "KR"], ["0:10:00", "JP"]], "from-2")):
        with pytest.raises(Refused) as e:
            desk.questions.said({"videos": [yid(12)], "parts": parts, "who": "Ana"})
        assert e.value.field == field, parts
    with pytest.raises(Refused):
        desk.questions.said({"videos": days(11, 12), "parts": [[0, "JP"], ["0:10:00", "KR"]], "who": "Ana"})
    assert files(arch[0]) == before


def test_one_stream_shows_its_pictures_on_the_side_they_belong_to(desk, arch):  # noqa: F811
    root, _, conn = arch
    write(arch, TWO)
    chapter(conn, 12, "Crossing into Korea")
    conn.execute("UPDATE chapters SET t=1800 WHERE video_id=12")
    conn.commit()
    (root / "data/pictures/at").mkdir(parents=True)
    for name in ("300_310", "1700_1900", "2400_2410", "x_1"):
        (root / f"data/pictures/at/{yid(12)}_{name}.jpg").write_bytes(b"x")
    desk.questions.last = None, {}
    q = desk.questions.question("border", yid(12))
    assert q["parts"] == [[0, "JP", "Japan"], [1800, "KR", "South Korea"]] and q["length"] == 3600
    assert [(p["t"], p["part"]) for p in q["pictures"]] == [(310, 0), (1900, 1), (2410, 1)], "the second in which it was taken counts"
    assert desk.questions.question("one", yid(12))["parts"][1][0] is None, "outside of the list nothing is proposed"
    with pytest.raises(Refused):
        desk.questions.question("one", "nothing0000")
