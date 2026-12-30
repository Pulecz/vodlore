"""goal.py - the goal and the streamer's own count, and the desk's part of it (T-122, D-163)."""

import json

import pytest

from tests.helpers import A, B, C, seed_archive, was_in
from tests.test_admin import files
from tests.test_stays import arch as ten_days, chapter  # noqa: F401  (fixture)
from vodlore import admin, edits, export, goal, places, stays
from vodlore.door import Refused

TEXT = f'''[[goal]]
countries = 100

[[own]]
countries = 40
video = "{B}"
t = "0:00:03"

[[own]]
countries = 31
day = "2024-02-02"
'''


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path)
    cfg.site = {"place_delay_days": 0}
    places.add(conn, root, "NO", [A])
    (root / goal.FILE).write_text(TEXT, encoding="utf-8")
    yield root, cfg, conn
    conn.close()


@pytest.fixture
def desk(ten_days):  # noqa: F811
    ten_days[2].commit()
    d = admin.Desk(ten_days[0])
    yield d
    d.close()


def test_both_numbers_stand_beside_the_countries(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    told = json.loads((root / "site/data/places.json").read_text())
    assert told["goal"] == 100 and told["own"] == [[31, "2024-02-02"], [40, "2024-03-05", 2, 3]], "in the order of the days"
    assert not export.diary_pending(conn, root / "site", None, cfg)
    (root / goal.FILE).write_text(TEXT.replace("40", "41"), encoding="utf-8")
    assert export.diary_pending(conn, root / "site", None, cfg), "update sees the edited file"


@pytest.mark.parametrize("change, left", [
    ("UPDATE videos SET off_site=1, hidden=1 WHERE id=2", [40, "2024-03-05"]),
    ("UPDATE videos SET cuts='[[0,10]]' WHERE id=2", [40, "2024-03-05"]),
    ("UPDATE videos SET held='{\"rev\":\"x\",\"spans\":[[0,9]]}' WHERE id=2", [40, "2024-03-05"]),
    ("UPDATE videos SET stream_date=NULL WHERE id=2", None)])
def test_a_second_that_nobody_may_see_is_no_link(arch, change, left):
    root, _, conn = arch
    conn.execute(change)
    got = [x for x in goal.build(conn, root)["own"] if x[0] == 40]
    assert got == ([left] if left else [])


def test_a_count_waits_with_the_places_of_its_stream(arch):
    root, _, conn = arch
    assert [x[0] for x in goal.build(conn, root, waiting={2})["own"]] == [31]


@pytest.mark.parametrize("text, why", [
    ("[[goal]]\ncountries = 0", "goal 1: countries is a whole number"), ("[[goal]]\ncountries = true", "goal 1: countries is a whole number"),
    ("[[goal]]\ncountries = 5\n[[goal]]\ncountries = 6", "there is one goal"), ("[[own]]\ncountries = 5", "own 1: write the video and t"),
    (f'[[own]]\ncountries = 5\nvideo = "{A}"', "own 1: write the video and t"), ('[[own]]\ncountries = 5\nvideo = "short"\nt = "1:00"', "11-letter"),
    ('[[own]]\ncountries = 5\nday = "2.11.2024"', "day looks like"), ("[[own]]\ncountries = 5\nday = 2024-11-02", "day looks like"),
    (f'[[own]]\ncountries = 5\nvideo = "{A}"\nt = "soon"', "a time looks like"), ("[[gaol]]\ncountries = 5", "unknown section 'gaol'"),
    ("[[never]]\ncountry = \"Iceland\"", "never 1: country is the code"), ("[[never]]\ncountry = [\"IS\"]", "never 1: country is the code"), ("[[never]]\ncountries = 5", "never 1")])
def test_a_broken_file_says_where_and_the_site_shows_the_rest(arch, capsys, text, why):
    root, cfg, conn = arch
    with pytest.raises(goal.Broken, match=why):
        goal.parse(text)
    (root / goal.FILE).write_text(text, encoding="utf-8")
    export.export(conn, cfg, root)
    assert "SKIPPED" in capsys.readouterr().err
    assert "goal" not in json.loads((root / "site/data/places.json").read_text())


def link(day, t):
    return f"https://youtu.be/day{day:08d}?t={t}"


def test_the_desk_writes_the_goal_and_the_count_and_takes_them_back(desk):
    before = files(desk.root)
    first = desk.where.goal({"countries": 100})
    assert first["count"]["goal"] == 100 and desk.where.goal({"countries": 100})["saved"] is None
    said = desk.where.own({"countries": 40, "link": link(18, 65)})
    (own,) = said["count"]["own"]
    assert (own["n"], own["day"], own["t"]) == (40, "2024-05-18", 65)
    assert goal.read(desk.root) == (100, [{"n": 40, "video": "day00000018", "t": 65, "day": None}], [])
    changed = desk.where.own({"countries": 41, "link": link(18, 65), "ref": own["ref"]})
    assert [e["n"] for e in changed["count"]["own"]] == [41]
    gone = desk.where.own({"ref": changed["count"]["own"][0]["ref"], "away": True})
    assert gone["count"]["own"] == []
    for item in (gone, changed, said, first):
        desk.undo({"ids": [item["saved"]]})
    assert files(desk.root) == before


@pytest.mark.parametrize("asked, field", [
    ({"countries": None, "link": link(18, 65)}, "own-n"), ({"countries": 0, "link": link(18, 65)}, "own-n"), ({"countries": 5.5, "link": link(18, 65)}, "own-n"),
    ({"countries": 40, "link": ""}, "own-link"), ({"countries": 40, "link": "https://youtu.be/day00000018"}, "own-link"),
    ({"countries": 40, "link": "https://example.org/?v=day00000018&t=5"}, "own-link"), ({"countries": 40, "link": link(18, 3600)}, "own-link"),
    ({"countries": 40, "link": "https://youtu.be/nobodyhasit?t=5"}, "own-link")])
def test_a_wrong_count_is_refused_at_its_field(desk, asked, field):
    with pytest.raises(Refused) as e:
        desk.where.own(asked)
    assert e.value.field == field and not (desk.root / goal.FILE).exists()


def test_a_second_that_is_cut_is_no_place_for_a_count(desk, ten_days):  # noqa: F811
    _, _, conn = ten_days
    with conn:
        conn.execute("UPDATE videos SET cuts=? WHERE youtube_id=?", ("[[60,70]]", "day00000018"))
    with pytest.raises(Refused, match="taken out of the site"):
        desk.where.own({"countries": 40, "link": link(18, 65)})
    assert desk.where.own({"countries": 40, "link": link(18, 75)})["saved"]


def test_a_broken_file_is_said_and_nothing_is_written_over_it(desk):
    (desk.root / goal.FILE).parent.mkdir(parents=True, exist_ok=True)
    (desk.root / goal.FILE).write_text("[[goal]]\ncountries = 'many'\n", encoding="utf-8")
    assert "can not be read" in desk.where.list()["count"]["broken"]
    assert str(goal.FILE) in [name for name, _ in admin.broken_files(desk.root)]
    with pytest.raises(Refused, match="Correct it by hand"):
        desk.where.goal({"countries": 100})


def test_a_country_that_only_a_chapter_names_is_offered_once(desk, ten_days):  # noqa: F811
    root, _, conn = ten_days
    chapter(conn, 13, "Rain", "The Vatican in one hour", "Vatican again")
    chapter(conn, 16, "Thinking of Peru")
    conn.commit()
    count = desk.where.list()["count"]
    assert [(r["code"], r["video"], r["t"], r["text"], r["by"]) for r in count["lost"]] == [
        ("VA", "day00000013", 60, "The Vatican in one hour", "chapter"), ("PE", "day00000016", 0, "Thinking of Peru", "chapter")]
    assert [c["code"] for c in count["lost"][0]["with"]] == ["JP"] and count["found"] == 0 and count["proposed"] == 2
    said = was_in(desk, {"videos": ["day00000013"], "codes": [["JP", False], ["VA", False]], "who": "Ana"})
    assert places.read(root)[0] == {"day00000013": {"JP": "stream", "VA": "stream"}}
    assert [r["code"] for r in said["count"]["lost"]] == ["PE"] and said["count"]["found"] == 2
    assert desk.where.nobody({"code": "PE"})["count"]["lost"] == [] and len(desk.where.nobody({"code": "PE", "aside": False})["count"]["lost"]) == 1
    with pytest.raises(Refused):
        desk.where.nobody({"code": "XX"})


def test_what_names_a_country_is_read_only_on_the_site(ten_days):  # noqa: F811
    conn = ten_days[2]
    chapter(conn, 13, "The Vatican in one hour")
    assert [c for c, _ in stays.lost(conn, set())][0] in ("JP", "TW") and "VA" in dict(stays.lost(conn, {"JP", "TW"}))
    conn.execute("UPDATE videos SET off_site=1 WHERE id=13")
    assert "VA" not in dict(stays.lost(conn, {"JP", "TW"}))


def test_the_kinds_of_the_file_leave_each_other_alone(arch):
    text = (arch[0] / goal.FILE).read_text(encoding="utf-8")
    assert [e["countries"] for e in edits.KINDS["own"].entries(text)] == [40, 31] and edits.KINDS["goal"].entries(text) == [{"countries": 100}]
    assert C not in text
