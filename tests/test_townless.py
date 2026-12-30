"""The desk's list "No town yet" (T-147, D-196): a town for a whole stay with one press, and what follows from it."""

import pytest

from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_where import days, desk, heard, open_desk, readable, right, visits, yid  # noqa: F401  (fixtures)
from vodlore import geo, townless, towns
from vodlore.door import Refused

JP, TW = days(11, 14), days(15, 20)


def town(code, name):
    t = towns.named(code, name)[0]
    return {"code": code, "name": t.name, "at": [t.lat, t.lon]}


def lies(conn):
    out = {}
    for y, name in conn.execute("SELECT v.youtube_id, t.name FROM towns t JOIN videos v ON v.id=t.video_id ORDER BY v.id, t.name"):
        out.setdefault(y, []).append(name)
    return out


def test_only_stays_with_a_country_and_without_a_town(desk, arch):  # noqa: F811
    conn = arch[2]
    assert desk.townless.list()["rows"] == [] and desk.where.list()["bare"] == 0, "nobody said a country yet"
    right(desk, JP, "JP")
    right(desk, TW, "TW")
    said = desk.townless.list()
    assert [(r["name"], len(r["streams"]), r["once"]) for r in said["rows"]] == [("Taiwan", 6, True), ("Japan", 4, True)] and said["streams"] == 10 == desk.where.list()["bare"]
    desk.townless.put({"videos": JP[:3], "town": town("JP", "Osaka"), "who": "Ana"})
    row = next(r for r in desk.townless.list()["rows"] if r["code"] == "JP")
    assert [s["video"] for s in row["streams"]] == JP[3:] and row["of"] == 4
    assert [(t["name"], t["back"], t["days"]) for t in row["towns"]] == [("Osaka", False, ["2024-05-11", "2024-05-13"])]
    assert lies(conn) == dict.fromkeys(JP[:3], ["Osaka"]) and visits(arch[0]) == dict.fromkeys(JP, "JP") | dict.fromkeys(TW, "TW")
    assert not geo.returns(conn) & {i for (i,) in conn.execute("SELECT id FROM videos WHERE youtube_id=?", (JP[0],))}


def test_a_town_beside_another_one_and_back_again(desk, arch):  # noqa: F811
    right(desk, JP, "JP")
    before = files(arch[0])
    first = desk.townless.put({"videos": JP, "town": town("JP", "Osaka"), "who": "Ana"})["saved"]
    second = desk.townless.put({"videos": JP[:1], "town": town("JP", "Kobe"), "who": "Ben"})["saved"]
    assert lies(arch[2])[JP[0]] == ["Kobe", "Osaka"] and lies(arch[2])[JP[1]] == ["Osaka"]
    assert desk.townless.put({"videos": JP, "town": town("JP", "Osaka"), "who": "Ana"}) == {"saved": None, "note": None}
    assert desk.edits.today()[0]["what"] == "Kobe, Japan: 1 stream, 2024-05-11"
    desk.undo({"ids": [second]})
    desk.undo({"ids": [first]})
    assert files(arch[0]) == before and lies(arch[2]) == {}


@pytest.mark.parametrize("asked, status", [
    ({"videos": JP, "town": {"code": "JP", "name": "Osaka", "at": [1, 2]}, "who": "Ana"}, 400),
    ({"videos": JP, "town": None, "who": "Ana"}, 400),
    ({"videos": [], "town": town("JP", "Osaka"), "who": "Ana"}, 400),
    ({"videos": ["x" * 11], "town": town("JP", "Osaka"), "who": "Ana"}, 404),
    ({"videos": [*JP, TW[0]], "town": town("JP", "Osaka"), "who": "Ana"}, 422),
    ({"videos": JP, "town": town("JP", "Osaka"), "who": " "}, 422)])
def test_what_is_wrong_writes_nothing(desk, arch, asked, status):  # noqa: F811
    right(desk, JP, "JP")
    before = files(arch[0])
    with pytest.raises(Refused) as e:
        desk.townless.put(asked)
    assert e.value.status == status
    assert files(arch[0]) == before


@pytest.mark.browser
def test_a_stay_gets_its_town_with_one_press(page, arch, open_desk):  # noqa: F811
    root, _, conn = arch
    page.evaluate("() => { window.location.hash = '#where'; }")
    for yids, code in ((JP, "JP"), (TW, "TW")):
        page.evaluate("([videos, code]) => ask('right', { videos, codes: [[code, false]], who: 'Ana' })", [yids, code])
    page.reload()
    page.locator("#no-town a").click()
    rows = page.locator("#bare-rows > li")
    rows.nth(1).wait_for()
    assert "10 streams in 2 stays" in page.inner_text("#page-where") and rows.first.locator(".kind").inner_text() == "a country seen once"
    readable(page)
    japan = page.locator(f"#bare-{JP[0]}")
    japan.get_by_label("Another town").fill("osaka")
    japan.get_by_label("Another town").press("Enter")
    japan.get_by_role("button", name="Osaka: hotel talk shows again").wait_for()
    japan.get_by_text("Only some of them").click()
    japan.locator("details input").nth(3).uncheck()
    assert "3 of 4 streams" in japan.inner_text()
    page.fill("#bare-who", "Ana")
    japan.get_by_role("button", name="Osaka: hotel talk shows again").click()
    heard(page, "Osaka: 3 streams. What they say about hotels shows after")
    assert lies(conn) == dict.fromkeys(JP[:3], ["Osaka"])
    rest = page.locator(f"#bare-{JP[3]}")
    assert "1 stream; 3 more of this stay have a town" in rest.inner_text()
    page.select_option("#bare-land", "JP")
    assert rows.count() == 1
    rest.get_by_role("button", name="Osaka").click()
    heard(page, "Osaka: 1 stream.")
    page.locator(f"#bare-{TW[0]}").wait_for()
    page.get_by_role("button", name="Undo").first.click()
    rest.wait_for()
    assert lies(conn) == dict.fromkeys(JP[:3], ["Osaka"])
    assert_clean(page)


@pytest.mark.browser
def test_the_page_and_the_program_agree_on_what_a_second_visit_is(page, open_desk):  # noqa: F811
    """`comesBack` in the page against geo.came_back, for a town with one known visit and streams on both sides of it."""
    import datetime
    import random
    rng, start = random.Random(4), datetime.date(2024, 1, 1)
    day, seen = [start + datetime.timedelta(days=n) for n in range(400)], set()
    for turn in range(600):
        first = rng.randrange(300)
        known = [first]
        while rng.random() < 0.7:
            known.append(min(399, known[-1] + rng.randrange(1, 31)))
        row = [rng.randrange(max(0, first - 40), min(400, known[-1] + 40)) for _ in range(rng.randrange(1, 6))]
        away = sorted({day[n] for n in rng.sample(range(400), rng.choice((0, 2, 8, 30)))} | {day[n] for n in row if rng.random() < 0.2})
        if geo.came_back([day[n] for n in sorted(set(known))], away):
            continue                             # the program says that itself
        new = rng.sample(row, rng.randrange(1, len(row) + 1))
        town = {"back": False, "days": [day[known[0]].isoformat(), day[known[-1]].isoformat()], "away": [d.isoformat() for d in townless._between([day[n] for n in (*known, *row)], away)]}
        said = page.evaluate("([t, days]) => comesBack(t, days.map((date) => ({ date, on: true })))", [town, [day[n].isoformat() for n in new]])
        assert said == geo.came_back(sorted({day[n] for n in (*known, *new)}), away), (known, row, new, away)
        seen.add((said, bool(town["away"])))
    assert len(seen) == 4


@pytest.mark.browser
def test_a_town_that_is_said_can_shut_another_one(page, arch, open_desk):  # noqa: F811
    """D-217: a day in Kobe makes Osaka, before and after it, a town that somebody came back to."""
    page.evaluate("() => { window.location.hash = '#where'; }")
    page.evaluate("([videos, codes]) => ask('right', { videos, codes, who: 'Ana' })", [JP, [["JP", False]]])
    page.evaluate("(asked) => ask('town', asked)", {"videos": JP[:1], "town": town("JP", "Osaka"), "who": "Ana"})
    page.evaluate("() => { window.location.hash = '#where/towns'; }")
    page.locator("#bare-rows > li").first.wait_for()
    page.fill("#bare-who", "Ana")
    row = page.locator(f"#bare-{JP[1]}")
    row.get_by_role("button", name="Osaka: hotel talk shows again").wait_for()
    row.get_by_text("Only some of them").click()
    for n in (1, 2):
        row.locator("details input").nth(n).uncheck()
    row.get_by_label("Another town").fill("kobe")
    row.get_by_label("Another town").press("Enter")
    row.get_by_role("button", name="Kobe: hotel talk shows again").click()
    heard(page, "Kobe: 1 stream.")
    rest = page.locator(f"#bare-{JP[2]}")
    rest.get_by_role("button", name="Osaka: came back here, stays hidden").wait_for()
    assert_clean(page)


def test_the_days_elsewhere_are_few():
    import datetime
    day = [datetime.date(2024, 1, 1) + datetime.timedelta(days=n) for n in range(40)]
    assert townless._between([day[1], day[5], day[5], day[9]], day) == [day[1], day[2], day[5], day[6], day[9]], "one for each gap, and those that are a day here"
    assert townless._between([], day) == townless._between([day[3]], day[4:]) == []
