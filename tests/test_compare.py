"""compare.py and differences.py - the list of VODFrogs beside this archive (T-189, D-228). The list here is made up."""

import json

import pytest

from tests.helpers import go, was_in
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_townless import lies, town
from tests.test_where import days, desk, head, heard, open_desk, readable, right, visits, yid  # noqa: F401  (fixtures)
from vodlore import checks, compare, elsewhere, geo, places
from vodlore.door import Refused

UUID = "0f0e0d0c-0b0a-4908-8706-050403020100"


def stream(day, *where, video=None, title="Walk", hours=2, at=10, twitch=None, start=0, gaps=(), home=False):
    """One stream of their list. `day`: of May 2024, or a whole date."""
    day = f"2024-05-{day}" if isinstance(day, int) else day
    vods = [{"platform": "youtube", "native_id": video, "kind": "archive", "duration": hours * 3600, "stream_start": 0, "gaps": [{"at": a, "skip": b} for a, b in gaps]}] if video else []
    vods += [{"platform": "twitch", "native_id": twitch, "duration": hours * 3600, "stream_start": start, "gaps": []}] if twitch else []
    return day, {"id": f"{day}-{title}-{at}", "title": title, "country": where[0][0] if where else None, "city": where[0][1] if where else None,
                 "countries": [{"code": c, "city": t} for c, t in where[1:]], "started_at": f"{day}T{at:02d}:00:00Z", "duration": hours * 3600, "home": home, "vods": vods}


def listed(root, *some):
    (root / compare.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / compare.FILE).write_text(json.dumps({"days": [{"date": day, "streams": [s]} for day, s in some]}), encoding="utf-8")
    return compare.kept(root)


def both(arch, *some, **more):  # noqa: F811
    return compare.Both(arch[2], listed(arch[0], *some), **more)


@pytest.fixture
def merged(desk, arch):  # noqa: F811
    """Japan is said for the first four days, with Osaka on the first; then their list is merged."""
    right(desk, days(11, 14), "JP")
    desk.townless.put({"videos": [yid(11)], "town": town("JP", "Osaka"), "who": "Ana"})
    root, _, conn = arch
    before = files(root)
    some = [stream(11, ("JP", "Sapporo"), video=yid(11)), stream(12, ("JP", "Kobe"), video=yid(12), twitch="123456", start=60, gaps=[(100, 30)]), stream(13, ("KR", "Seoul"), video=yid(13)),
            stream(14, ("JP", "Nowhere at all"), video=yid(14)), stream(15, ("TW", "Tainan"), video=yid(15)),
            stream("2017-06-28", ("KR", "Seoul"), title="First"), stream("2017-06-29", ("KR", None), title="Second"), stream(13, ("KR", None), title="At home, they say", at=2, home=True)]
    b = both(arch, *some)
    item = compare.write(conn, root, b)
    compare.recordings(conn, b)
    desk.reread()
    return root, conn, desk, before, item, some


def own(conn):
    return dict(conn.execute("SELECT title, youtube_id FROM videos WHERE youtube_id GLOB '*.*' AND off_site=0"))


# --- the list -------------------------------------------------------------------------------

def test_what_does_not_look_like_a_stream_is_left_out(tmp_path):
    good = stream(11, ("JP", "Kobe\n<b>"), video="a" * 11)
    bad = [("2024-13-01", good[1] | {"id": "x"}), ("2024-05-12", {"id": 5}), ("2024-05-12", good[1] | {"id": "y", "started_at": "soon"}), ("2024-05-12", good[1] | {"id": "z", "continued": True})]
    odd = ("2024-05-12", good[1] | {"id": "odd", "country": "XX", "duration": -4, "vods": [{"platform": "youtube", "native_id": "../../etc"}, 7, {"platform": "other", "native_id": "1"}]})
    said = listed(tmp_path, good, *bad, odd)
    assert [(s["day"], s["where"], s["seconds"], [v["native"] for v in s["vods"]]) for s in said] == [("2024-05-11", [("JP", "Kobe <b>")], 7200, ["a" * 11]), ("2024-05-12", [], 0, [])]
    assert compare.streams([]) == compare.streams({"days": [3, {"streams": 4}]}) == []


def test_the_list_is_asked_for_with_two_questions_and_kept(tmp_path, capsys):
    asked = []

    def get(url):
        asked.append(url)
        return json.dumps({"id": UUID} if "resolve" in url else {"days": [{"date": "2024-05-11", "streams": [stream(11)[1]]}]}).encode()
    assert len(compare.load(tmp_path, "https://vodfrogs.com/streamer/Somebody/", get)) == 1 == len(compare.kept(tmp_path))
    assert asked == [f"{compare.HOME}/api/streamer-slugs/somebody/resolve", f"{compare.HOME}/api/streamers/{UUID}/calendar"]
    for slug, answer in (("a b", b"{}"), ("nobody", b"{}"), ("html", b"<html>")):
        with pytest.raises(SystemExit):
            compare.load(tmp_path, slug, lambda url, answer=answer: answer)
    assert len(compare.kept(tmp_path)) == 1, "what was kept stays"


# --- the merge -------------------------------------------------------------------------------

def test_gaps_are_filled_and_nothing_of_ours_is_touched(merged):
    root, conn, desk, *_ = merged  # noqa: F811
    said = visits(root)
    assert {y: said[y] for y in days(11, 14)} == dict.fromkeys(days(11, 14), "JP") and said[yid(15)] == "TW"
    assert lies(conn) | {} == {yid(11): ["Osaka"], yid(12): ["Kobe"], yid(15): ["Tainan"], own(conn)["First"]: ["Seoul"]}
    assert dict(conn.execute("SELECT name, source FROM towns")) == {"Osaka": "", "Kobe": "vodfrogs", "Tainan": "vodfrogs", "Seoul": "vodfrogs"}
    assert set(own(conn)) == {"First", "Second", "At home, they say"}
    assert conn.execute("SELECT v.youtube_id, native, shifts FROM recordings JOIN videos v ON v.id=video_id").fetchall() == [(yid(12), "123456", "[[0, -60], [100, -30]]")]


def test_the_second_run_finds_nothing_and_undo_gives_back_the_files(merged, arch):  # noqa: F811
    root, conn, desk, before, item, some = merged  # noqa: F811
    again = both(arch, *some)
    assert (again.new, again.lands, again.spots) == ([], [], []) and compare.write(conn, root, again) is None
    desk.undo({"ids": [item["id"]]})
    after = files(root)
    assert {k: v for k, v in after.items() if "desk" not in k and "others" not in k} == {k: v for k, v in before.items() if "desk" not in k}
    assert own(conn) == {}
    third = both(arch, *some)
    assert third.off == 3 and not third.new, "what was taken off stays off"
    assert len(both(arch, *some, again=True).new) == 3


def test_a_country_that_our_own_streams_of_these_days_deny_is_asked(merged):
    _, conn, desk, *_ = merged  # noqa: F811
    y = own(conn)["At home, they say"]
    assert y not in visits(merged[0])
    assert ("country", "", "KR", [y]) in [(r["what"], r["ours"], r["theirs"], [s["video"] for s in r["streams"]]) for r in desk.differences.list()["rows"]]


def test_a_town_from_there_opens_no_hotel_line_until_somebody_says_it_is_right(merged):
    _, conn, desk, *_ = merged  # noqa: F811
    vid = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    assert {vid[yid(12)], vid[yid(15)]} <= geo.returns(conn) and vid[yid(11)] not in geo.returns(conn)
    was_in(desk, {"videos": [yid(12)], "codes": [["JP", False]], "towns": [town("JP", "Kobe") | {"videos": [yid(12)]}], "who": "Ana"})
    assert vid[yid(12)] not in geo.returns(conn) and vid[yid(15)] in geo.returns(conn)


def test_streams_without_a_video_do_not_say_which_country_was_first(merged):
    _, conn, desk, *_ = merged  # noqa: F811
    until = checks.sure_until(conn)
    assert until and until > "2018", "an own stream that nobody ticked does not hold it back"
    [land] = [r for r in desk.differences.list()["lands"] if r["codes"] == "KR"]
    assert [s["title"] for s in land["streams"]] == ["First", "Second"]
    was_in(desk, {"videos": [s["video"] for s in land["streams"]], "codes": [["KR", False]], "who": "Ana"})
    assert desk.differences.list()["lands"] == []


@pytest.mark.parametrize("name, lat", [("Springfield, Missouri", 37), ("Springfield, Illinois", 39), ("Los Angeles", 34)])
def test_a_name_that_several_places_have_is_read_with_its_state_or_its_size(arch, name, lat):  # noqa: F811
    spot = both(arch).place("US", name, "x", "2024-05-11")
    assert int(spot[1]) == lat


def test_a_day_that_is_two_days_off_is_asked_and_one_is_only_another_clock(arch):  # noqa: F811
    b = both(arch, stream(12, ("JP", "Kobe"), video=yid(11)), stream(16, ("TW", None), video=yid(14)))
    assert [(o["video"], o["what"], o["there"]) for o in b.other] == [(yid(14), "day", "2024-05-16")] and [v for v, _ in b.lands] == [yid(11)]


# --- the desk ----------------------------------------------------------------------------------

def rows(desk):  # noqa: F811
    return {(r["what"], r["streams"][0]["video"]): r for r in desk.differences.list()["rows"]}


def test_each_answer_is_one_change_with_its_undo(merged):
    root, conn, desk, *_ = merged  # noqa: F811
    before = {k: v for k, v in files(root).items() if "desk" not in k}
    assert set(rows(desk)) == {("country", yid(13)), ("country", own(conn)["At home, they say"]), ("town", yid(11)), ("town", yid(14))}
    ask = {"videos": [yid(11)], "what": "town", "theirs": "Sapporo JP", "who": "Ana"}
    for do, more, want in (("ours", {}, ["Osaka"]), ("theirs", {}, ["Sapporo"]), ("town", {"town": town("JP", "Sapporo")}, ["Osaka", "Sapporo"])):
        saved = desk.differences.answer(ask | {"do": do} | more)["saved"]
        assert lies(conn)[yid(11)] == want and ("town", yid(11)) not in rows(desk), do
        desk.undo({"ids": [saved]})
        assert ("town", yid(11)) in rows(desk) and {k: v for k, v in files(root).items() if "desk" not in k} == before
    desk.differences.answer({"videos": [yid(13)], "what": "country", "theirs": "KR", "do": "theirs", "who": "Ana"})
    assert places.read(root)[0][yid(13)] == {"KR": "stream"} and lies(conn)[yid(13)] == ["Seoul"]


def test_a_town_that_was_not_there_does_not_come_back(merged, arch):  # noqa: F811
    root, conn, desk, _, _, some = merged  # noqa: F811
    was_in(desk, {"videos": [yid(12)], "codes": [["JP", False]], "towns": [], "who": "Ana"})
    assert yid(12) not in lies(conn)
    assert compare.Both(conn, compare.kept(root), compare.told(desk.edits)).spots == []


@pytest.mark.parametrize("asked, status", [
    ({"videos": [yid(11)], "what": "town", "theirs": "Sapporo JP", "do": "burn"}, 400), ({"videos": [yid(11)], "what": "town", "theirs": "Kobe JP", "do": "ours"}, 409),
    ({"videos": [yid(14)], "what": "town", "theirs": "Nowhere at all JP", "do": "theirs"}, 422), ({"videos": ["../x"], "what": "town", "theirs": "", "do": "ours"}, 400),
    ({"videos": [yid(11)], "what": "town", "theirs": "Sapporo JP", "do": "town", "town": {"code": "JP", "name": "Made up", "at": [1, 2]}}, 400)])
def test_what_can_not_be_is_refused(merged, asked, status):
    before = files(merged[0])
    with pytest.raises(Refused) as e:
        merged[2].differences.answer(asked | {"who": "Ana"})
    assert e.value.args[0] == status or getattr(e.value, "status", None) == status or getattr(e.value, "code", None) == status
    assert files(merged[0]) == before


def test_an_own_stream_has_its_page_in_where_and_in_streams(merged):
    _, conn, desk, *_ = merged  # noqa: F811
    y = own(conn)["First"]
    assert elsewhere.is_own(y) and desk.where.stay(y)["streams"][0]["video"] == y and desk.streams_page.stream(y)["title"] == "First"


@pytest.mark.browser
def test_what_the_other_list_says_is_asked_one_by_one(merged, open_desk, page):  # noqa: F811
    root, conn = merged[:2]
    go(page, "check/differ")
    page.reload()
    page.fill("#my-name", "Ana")
    asked = []
    while page.locator("#check-head b").first.inner_text() == "Another list says something else":
        question = page.inner_text("#question")
        assert question not in asked
        asked.append(question)
        if question == "Osaka or Sapporo?":
            readable(page)
            page.get_by_role("button", name="Osaka yours").click()
            heard(page, "Yours stays.")
            page.locator("#said").get_by_role("button", name="Undo").click()
            head(page, question)
            page.click("#press-change")
            page.get_by_label("Another town in Japan").fill("Nagoya")
            page.click("#change-save")
            heard(page, "Japan")
        else:
            page.click("#press-later")
            heard(page, "It comes again at the end.")
        page.wait_for_function("(q) => document.getElementById('question').textContent !== q", arg=question)
        if len(asked) == 4:
            break
    assert "Osaka or Sapporo?" in asked and "Nagoya" in lies(conn)[yid(11)] and len(asked) == 4
    go(page, "check/land")
    head(page, "Was this South Korea?", "2 streams", "These streams are not on YouTube.")
    page.click("#press-right")
    heard(page, "South Korea: 2 streams.")
    page.log["failed"].clear()
    assert page.log["errors"] == []


@pytest.mark.browser
def test_a_town_from_there_is_one_press(merged, open_desk, page):  # noqa: F811
    root, conn = merged[:2]
    vid = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    go(page, "check/town")
    page.reload()
    page.fill("#my-name", "Ana")
    page.locator("#question", has_text="Kobe").wait_for()
    assert vid[yid(12)] in geo.returns(conn)
    page.click("#press-right")
    heard(page, "Japan: 2 streams.")
    assert vid[yid(12)] not in geo.returns(conn) and "Kobe" in lies(conn)[yid(12)]
