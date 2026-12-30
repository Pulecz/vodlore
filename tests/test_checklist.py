"""Six questions about every stream, each with a tick of its own (T-115, D-160)."""

import json

import pytest

from tests.helpers import A, B, C, tick_all
from tests.test_admin import arch, desk, files  # noqa: F401  (fixtures)
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_desk import desk as open_desk  # noqa: F401  (fixture: the desk in a browser)
from vodlore import admin, checklist, checks, db, edits, settle
from vodlore.door import Refused


def tick(desk, yid, point, who="Ana", **more):  # noqa: F811
    return desk.checklist.tick({"video": yid, "point": point, "who": who, **more})


def state(desk, yid):  # noqa: F811
    return {c["point"]: c["state"] for c in desk.streams_page.stream(yid)["checklist"]}


def change(root, *steps):
    conn = db.connect(root / "archive.db")
    for sql, *values in steps:
        conn.execute(sql, values)
    conn.commit()
    conn.close()


def test_every_point_has_its_own_tick_and_undo(desk, arch):  # noqa: F811
    before = files(arch)
    assert set(state(desk, A).values()) == {"none"} and list(state(desk, A)) == list(checklist.POINTS) == [p for p in checks.POINTS if p != "border"]
    r = tick(desk, A, "challenges")
    assert state(desk, A) == dict.fromkeys(checklist.POINTS, "none") | {"challenges": "checked"}
    assert next(c for c in r["checklist"] if c["point"] == "challenges") | {"day": 0} == {
        "point": "challenges", "name": "Challenges", "page": "streams", "now": "", "none": True, "state": "checked", "day": 0, "by": "Ana"}, "there is none is an answer, too"
    text = (arch / "data/checks/challenges.toml").read_text(encoding="utf-8")
    assert text.startswith("# Streams that somebody searched for challenges.") and f'"{A}" = ["' in text and '", "Ana", ""]' in text
    assert tick(desk, A, "challenges", who="Ben")["saved"] is None, "it was said already"
    tick(desk, A, "private")
    desk.undo({"ids": [r["saved"]]})
    assert state(desk, A) == dict.fromkeys(checklist.POINTS, "none") | {"private": "checked"}
    assert tick(desk, A, "private", off=True)["saved"] and files(arch) == before


@pytest.mark.parametrize("point,sql", [
    ("day", ("UPDATE videos SET stream_date='2024-03-09' WHERE youtube_id=?", A)),
    ("day", ("UPDATE video_collections SET day=7 WHERE video_id=(SELECT id FROM videos WHERE youtube_id=?)", A)),
    ("challenges", ("INSERT INTO challenges SELECT 9, 1, 'Eat ten', 'open', NULL, NULL, NULL, NULL, id, 60 FROM videos WHERE youtube_id=?", A)),
    ("moments", ("INSERT INTO moments SELECT id, 77, 'A bird', '[]', 0, NULL FROM videos WHERE youtube_id=?", A)),
    ("moments", ("INSERT INTO chapters SELECT id, 99, 77, 'A bird' FROM videos WHERE youtube_id=?", A)),
    ("subtitles", ("UPDATE videos SET subs_sha1='another' WHERE youtube_id=?", A)),
    ("private", ("UPDATE videos SET cuts='[[10, 20]]' WHERE youtube_id=?", A)),
])
def test_what_changes_asks_for_another_look(desk, arch, point, sql):  # noqa: F811
    tick(desk, A, point)
    tick(desk, B, point)
    change(arch, sql)
    assert (state(desk, A)[point], state(desk, B)[point]) == ("changed", "checked")
    assert tick(desk, A, point)["saved"] and state(desk, A)[point] == "checked"


def test_what_does_not_concern_a_point_leaves_its_tick(desk, arch):  # noqa: F811
    for point in checklist.HERE:
        tick(desk, A, point)
    change(arch, ("UPDATE videos SET title='Another title', fixes='x' WHERE youtube_id=?", A), ("INSERT INTO visits SELECT id, 'JP', 'stream' FROM videos WHERE youtube_id=?", A))
    assert set(state(desk, A).values()) == {"checked", "none"}


def test_what_is_true_now_is_said_for_a_person():
    assert checks.told("moments", "1 moments, 14 chapters, 1f2e3d4c") == "1 moment, 14 chapters"
    assert checks.told("moments", "0 moments, 1 chapters, 1f2e3d4c") == "1 chapter" and checks.told("moments", "") == ""
    assert checks.told("private", "600-720 3000-3060") == "2 stretches taken out" and checks.told("private", "1-2") == "1 stretch taken out"
    assert checks.told("subtitles", "0123456789ab") == "there are captions" and checks.told("subtitles", "") == ""


def test_how_far_it_is_and_what_comes_next(desk, arch):  # noqa: F811
    first = desk.checklist.overview()
    assert first["point"] == "countries" and first["page"] == "where" and first["next"] == C, "the oldest one"
    said = desk.checklist.overview({"point": "moments"})
    dated = [y for y in said["years"] if y["year"] != "undated"]
    assert dated == [{"year": "2023", "all": 1, "done": 0}, {"year": "2024", "all": 2, "done": 0}] and said["all"] == sum(y["all"] for y in said["years"])
    seen, at = [], said["next"]
    while at:
        seen.append(at)
        at = tick(desk, at, "moments")["next"]
    assert len(seen) == said["all"] and seen[-3:] == [B, A, C], "the newest first, and each once"
    done = desk.checklist.overview({"point": "moments"})
    assert done["next"] is None and {p["point"]: p["done"] for p in done["points"]} == dict.fromkeys(checklist.POINTS, 0) | {"moments": said["all"]}


def test_the_next_one_is_the_next_from_here(desk, arch):  # noqa: F811
    """Who begins in the middle of a year goes on from there, and comes back to the start at the end."""
    assert tick(desk, A, "day")["next"] == C, "the next older one"
    assert tick(desk, C, "day")["next"] == desk.checklist.overview({"point": "day"})["next"]


def test_the_subtitles_of_a_heard_stream_are_one_answer(desk, arch):  # noqa: F811
    """The button on the page Subtitles and the point of the list are the same tick."""
    assert desk.subs(A)["checked"] is None
    r = desk.checked({"video": A, "who": "Ana"})
    assert r["checked"] and r["saved"] and state(desk, A)["subtitles"] == "checked"
    desk.undo({"ids": [r["saved"]]})
    assert desk.subs(A)["checked"] is None
    (arch / "data/heard").mkdir(exist_ok=True)
    (arch / "data/heard/checked.json").write_text(json.dumps({A: "2026-12-26"}))
    assert desk.subs(A)["checked"] == "2026-12-26", "said before there was a list"


@pytest.mark.parametrize("asked", [{"point": "countries"}, {"point": "nothing"}, {"point": None}, {"who": " "}, {"who": "x" * 41}, {"video": "nothinghere"}, {"video": 5}])
def test_an_answer_that_is_none_writes_nothing(desk, arch, asked):  # noqa: F811
    before = files(arch)
    with pytest.raises(Refused):
        desk.checklist.tick({"video": A, "point": "day", "who": "Ana"} | asked)
    assert files(arch) == before


def test_a_broken_list_is_named_and_not_written_over(desk, arch):  # noqa: F811
    tick(desk, A, "day")
    path = arch / "data/checks/day.toml"
    path.write_text("this is no list", encoding="utf-8")
    assert [name for name, _ in admin.broken_files(arch)] == ["data/checks/day.toml"]
    with pytest.raises(Refused, match="Correct it by hand first"):
        tick(desk, B, "day")
    assert path.read_text(encoding="utf-8") == "this is no list"
    conn = db.connect(arch / "archive.db")
    settle.files(conn, arch)
    assert checks.holding(conn, "day"), "what it said before still holds"
    conn.close()


def test_every_point_can_be_ticked_from_a_file(arch):  # noqa: F811
    conn = db.connect(arch / "archive.db")
    for point in checks.POINTS:
        tick_all(conn, arch, point)
        assert checks.sure_until(conn, point) is None, point
        assert edits.KINDS[f"tick {point}"].first == checks.first(point)
    conn.close()


# --- in a real browser -------------------------------------------------------------------------------

@pytest.mark.browser
def test_the_list_on_the_page_of_a_stream(page, open_desk):  # noqa: F811
    root, address = open_desk["root"], open_desk["url"]
    page.locator("#far li").first.wait_for()
    page.select_option("#far-point", "challenges")
    page.get_by_role("link", name="The newest one that nobody checked").click()
    page.locator("#checks li").first.wait_for()
    assert page.locator("#checks li").count() == 7
    assert page.locator("#checks li", has=page.locator("button")).count() == 5, "countries and towns are answered on another page, so they have a link alone"
    challenges = page.locator("#check-challenges")
    assert "none" in challenges.inner_text() and challenges.get_attribute("aria-pressed") == "false"
    page.fill("#check-who", "Ana")
    challenges.click()
    page.wait_for_function("() => document.getElementById('said').textContent.includes('Challenges: checked.')")
    assert page.evaluate("document.activeElement.id") == "check-challenges"
    assert '"Ana", ""]' in (root / "data/checks/challenges.toml").read_text()
    here = page.url
    page.locator("#check-next").click()
    page.wait_for_function("(u) => location.href !== u && document.querySelector('#check-challenges')?.ariaPressed === 'false'", arg=here)
    assert page.input_value("#check-who") == "Ana"
    page.goto(address + "#start")
    page.reload()
    page.wait_for_function("() => document.querySelector('#far-done')?.textContent === '1'")
    page.get_by_role("button", name="Undo", exact=False).first.click()
    page.wait_for_function("() => document.querySelector('#far-done')?.textContent === '0'")
    assert files(root) == open_desk["files"]
    assert_clean(page)


@pytest.mark.browser
def test_both_pages_are_readable_for_everybody(page, open_desk):  # noqa: F811
    from tests.test_desk import AXE, RULES
    for name in ("start", f"streams/{A}"):
        page.goto(open_desk["url"] + f"#{name}")
        page.locator("#far li" if name == "start" else "#checks li").first.wait_for()
        for scheme in ("dark", "light"):
            page.emulate_media(color_scheme=scheme)
            page.set_viewport_size({"width": 390, "height": 800})
            assert page.evaluate("document.documentElement.scrollWidth") <= 390, name
            page.set_viewport_size({"width": 1280, "height": 800})
            page.evaluate(AXE.read_text(encoding="utf-8"))
            found = page.evaluate("(tags) => axe.run(document, { runOnly: tags }).then((r) => r.violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(' '))]))", RULES)
            assert found == [], (name, scheme)
