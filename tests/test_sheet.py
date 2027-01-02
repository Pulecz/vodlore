"""The sheet of a year on the page "Where" (T-132, D-168): many stays with one press, each with an Undo of its own."""

import pytest

from tests.helpers import was_in
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_where import days, desk, heard, open_desk, readable, refused, right, visits, yid  # noqa: F401  (fixtures)
from vodlore import towns, where
from vodlore.door import Refused

JP, TW = days(11, 14), days(15, 20)


def answer(videos, code, *names):
    lies = [{"code": code, "name": t.name, "at": [t.lat, t.lon], "videos": v} for name, v in names for t in towns.named(code, name)[:1]]
    return {"videos": videos, "codes": [[code, False]], "towns": lies}


def test_the_sheet_holds_what_needs_no_closer_look(desk, arch):  # noqa: F811
    conn = arch[2]
    chapter(conn, 13, "Arriving in Osaka", "Osaka by night")
    conn.commit()
    assert desk.where.list()["sheets"] == [("2024", 2)] and desk.where.sheet("2023")["rows"] == []
    first, second = desk.where.sheet("2024")["rows"]
    assert (first["name"], first["n"], first["state"], first["videos"], first["says"]) == ("Japan", 4, "clear", JP, 2)
    assert [s["title"] for s in first["streams"]][1:3] == ["Food", "Rain"] and first["pic"] is None
    assert [(t["name"], t["videos"], t["sure"]) for t in first["towns"]] == [("Osaka", [yid(13)], True)]
    assert first["towns"] == [{k: t[k] for k in t if k not in ("why", "far", "same")} for t in desk.where.stay(yid(11))["towns"]], "the same as on the page of the stay, which says more about each"
    assert second["name"] == "Taiwan"
    desk.questions.later({"kind": "stay", "key": yid(15)})
    assert [r["name"] for r in desk.where.sheet("2024")["rows"]] == ["Japan"], "left for later is not asked here"
    right(desk, JP, "JP")
    [row] = desk.where.sheet("2024")["rows"]
    assert (row["name"], row["state"]) == ("Japan", "checked"), "its towns are not checked"
    was_in(desk, {"videos": JP, "codes": [["JP", False]], "towns": [], "who": "Ana"})
    assert desk.where.sheet("2024")["rows"] == [] and desk.where.list()["sheets"] == []


def test_a_stay_that_is_not_clear_is_on_no_sheet(desk, arch):  # noqa: F811
    conn = arch[2]
    conn.execute("UPDATE videos SET title=\x27Peru \U0001F1F5\U0001F1EA\x27 WHERE id=16")
    conn.commit()
    states = {s["name"]: s["state"] for s in desk.where.list()["stays"]}
    assert states["Japan"] == "clear" and "open" in states.values(), states
    assert [r["name"] for r in desk.where.sheet("2024")["rows"]] == [n for n, s in states.items() if s == "clear"]


def test_one_press_is_as_many_changes_as_rows(desk, arch):  # noqa: F811
    root = arch[0]
    before = files(root)
    said = desk.where.rights({"who": "Ana", "rows": [answer(JP, "JP", ("Osaka", [yid(13)])), answer(TW, "TW")]})
    assert len(set(said["each"])) == 2 and said["saved"] == said["each"] and said["checked"] == 10 and said["who"] == "Ana"
    assert visits(root) == dict.fromkeys(JP, "JP") | dict.fromkeys(TW, "TW")
    assert [(i["what"]) for i in desk.edits.today()] == ["Taiwan: 6 streams, 2024-05-15 to 2024-05-20", "Japan: 4 streams, 2024-05-11 to 2024-05-14; 1 town"]
    desk.undo({"ids": [said["each"][0]]})
    assert visits(root) == dict.fromkeys(TW, "TW") and not (root / towns.FILE).exists(), "the first alone, though the second came after it"
    assert desk.where.rights({"who": "Ben", "rows": [answer(TW, "TW")]})["each"] == [None], "it was said already"
    desk.undo({"ids": said["each"]})
    assert files(root) == before


@pytest.mark.parametrize("rows, status", [
    ([], 400), ("x", 400), ([1], 400), ([answer(JP, "JP")] * (where.ROWS + 1), 400),
    ([answer(JP, "JP"), answer([yid(14)], "TW")], 400),                       # one stream twice
    ([answer(JP, "JP"), answer(["x" * 11], "TW")], 404),
    ([answer(JP, "JP"), answer(TW, "XX")], 422),
    ([answer(JP, "JP"), answer(TW, "TW") | {"towns": [{"code": "TW", "name": "Atlantis", "at": [1, 2], "videos": TW}]}], 400),
])
def test_a_wrong_row_is_found_before_the_first_is_written(desk, arch, rows, status):  # noqa: F811
    before = files(arch[0])
    with pytest.raises(Refused) as e:
        desk.where.rights({"who": "Ana", "rows": rows})
    assert e.value.status == status and files(arch[0]) == before


def test_what_is_written_when_a_file_breaks_meanwhile_is_read(desk, arch, monkeypatch):  # noqa: F811
    one = desk.where._answer

    def broken(asked, who, about):
        if asked["codes"] == [["TW", False]]:
            raise Refused(409, "A file can not be read")
        return one(asked, who, about)
    monkeypatch.setattr(desk.where, "_answer", broken)
    with pytest.raises(Refused):
        desk.where.rights({"who": "Ana", "rows": [answer(JP, "JP"), answer(TW, "TW")]})
    assert desk.where.list()["checked"] == 4, "the first row stays, and the page knows it"


@pytest.mark.browser
def test_a_year_is_confirmed_with_one_press(page, arch, open_desk):  # noqa: F811
    root, _, conn = arch
    chapter(conn, 13, "Arriving in Osaka", "Osaka by night")
    conn.commit()
    before = files(root)
    page.get_by_role("link", name="The sheet of 2024: 2 stays").click()
    page.locator("#sheet-rows > li").nth(1).wait_for()
    count = page.locator("#sheet-count")
    assert count.inner_text() == "2 of 2 stays, 10 streams"
    assert page.locator("#sheet-rows .titles").first.inner_text().splitlines()[0].startswith("11 May") and page.locator("#sheet-rows details").count() == 2
    page.get_by_text("All 4 titles").click()
    page.locator("#sheet-rows details .titles li").nth(3).wait_for()
    readable(page)
    osaka, second = page.get_by_role("checkbox", name="Osaka"), page.locator(f"#land-{yid(15)}")
    assert osaka.is_checked()
    osaka.uncheck()
    page.locator("#sheet-all").uncheck()
    assert count.inner_text() == "0 of 2 stays, 0 streams" and page.locator("#sheet-right").is_disabled()
    page.locator(f"#on-{yid(11)}").check()
    second.fill("Atlantis")
    second.blur()
    heard(page, "\"Atlantis\" is not in the list of countries.")
    page.click("#sheet-right")
    assert visits(root) == {}, "a name that is no country stops the press"
    second.fill("south korea")
    second.blur()
    page.wait_for_function("() => document.getElementById(\x27sheet-count\x27).textContent === \x272 of 2 stays, 10 streams\x27")
    page.fill("#sheet-who", "Ana")
    page.click("#sheet-right")
    heard(page, "2 stays of 2024 confirmed.")
    assert visits(root) == dict.fromkeys(JP, "JP") | dict.fromkeys(TW, "KR") and not (root / towns.FILE).exists()
    page.get_by_text("That was all of them for 2024.").wait_for()
    page.get_by_role("button", name="Take it back: South Korea").click()
    page.wait_for_function("() => document.getElementById(\x27sheet-count\x27)?.textContent === \x271 of 1 stay, 6 streams\x27")
    assert visits(root) == dict.fromkeys(JP, "JP") and page.locator("#sheet-done li").count() == 1
    page.get_by_role("button", name="Take it back: Japan").click()
    page.wait_for_function("() => document.getElementById(\x27sheet-count\x27)?.textContent === \x272 of 2 stays, 10 streams\x27")
    assert files(root) == before
    page.get_by_role("link", name="Look closer: Japan").click()
    page.locator("#question", has_text="Was this Japan?").wait_for()
    assert_clean(page)

