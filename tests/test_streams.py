"""The page "Streams" of the admin's desk without a browser (T-073, D-137): streams put into trips,
their days, title, date, chapters and moments; every change taken back byte for byte."""

import json
import tomllib

import pytest

from tests.helpers import A, B, C
from tests.test_admin import arch, desk, files, pages  # noqa: F401  (fixtures)
from vodlore import archive, chapters, collections, db, edits, settle, streams
from vodlore.door import Refused

D, E = "DDDDDDDDDDD", "EEEEEEEEEEE"
TRIP = "data/collections/trip1.toml"


@pytest.fixture
def page(desk, arch):  # noqa: F811
    """The desk's page, with two more streams that are in no trip: D the day after A, E without a date."""
    conn = db.connect(arch / "archive.db")
    conn.executemany("INSERT INTO videos (youtube_id, title, stream_date, duration, subs_status) VALUES (?,?,?,3600,?)",
                     [(D, "Ferry \"day\"", "2024-03-02", "none"), (E, "No date", None, "none")])
    conn.commit()
    conn.close()
    desk.reread()
    return desk.streams_page


def ask(page, where="none", **more):
    return [s["video"] for s in page.list({"in": where, **more})["list"]]


def trip(arch):  # noqa: F811
    return {e["youtube_id"]: (e.get("day"), e.get("part")) for e in tomllib.loads((arch / TRIP).read_text())["videos"]}


def mark(page, yid):
    return {"video": yid, "mark": page.stream(yid)["mark"]}


# --- the list -------------------------------------------------------------------------------

def test_the_list_holds_what_is_asked_for(page):
    assert ask(page) == [B, D, E] and ask(page, "new") == []
    assert ask(page, "trip1") == [C, A], "the last day first"
    assert ask(page, "all", q="ferry") == [D] and ask(page, "all", q="2024-03") == [B, D, A]
    assert ask(page, "nothing-like-it") == []
    assert ask(page, "all", q=f"https://youtu.be/{A}?t=60") == ask(page, "all", q=f"https://www.youtube.com/watch?v={A}") == [A], "a pasted link finds its stream"
    said = page.list({"in": "all", "n": "2"})
    assert said["of"] == 5 and len(said["list"]) == 2
    assert next(s for s in page.list({"in": "all"})["list"] if s["video"] == A)["in"] == [{"slug": "trip1", "title": "Trip One", "day": 1, "part": None}]
    assert [(t["slug"], t["of"]) for t in said["trips"]] == [("trip1", 2)]


# --- trips ----------------------------------------------------------------------------------

def test_streams_come_into_a_trip_with_their_day_and_every_other_line_stays(page, desk, arch):  # noqa: F811
    before, old = files(arch), (arch / TRIP).read_text()
    r = page.put({"videos": [E, D, B], "into": "trip1"})
    text = (arch / TRIP).read_text()
    # A is day 1 (1 March), C lies in 2023 with day 2: the numbers are the operator's
    assert r["n"] == 3 and trip(arch) == {A: (1, None), C: (2, 1), D: (2, 2), B: (3, None), E: (None, None)}
    assert text.startswith(old.split("[[videos]]")[0]) and "# sync = false" in text
    assert f'youtube_id = "{D}"  # 2024-03-02 Ferry "day"' in text and f'"{E}"  # undated No date' in text
    assert set(ask(page, "trip1")) == {A, B, C, D, E} and ask(page) == [], "the database has read the file"
    assert page.put({"videos": [D], "into": "trip1"})["saved"] is None, "it is there already"
    desk.undo({"ids": [r["saved"]]})
    assert files(arch) == before and ask(page) == [B, D, E]


def test_a_new_trip_and_a_new_tag(page, desk, arch):  # noqa: F811
    before = files(arch)
    first = page.put({"videos": [B, D], "into": None, "title": "K\u00fcste & \"Meer\"", "kind": "trip"})
    assert first["slug"] == "kuste-meer"
    raw = tomllib.loads((arch / "data/collections/kuste-meer.toml").read_text())
    assert raw["title"] == "K\u00fcste & \"Meer\"" and raw["kind"] == "trip"
    assert [(e["youtube_id"], e["day"]) for e in raw["videos"]] == [(D, 1), (B, 2)], "by date"
    again = page.put({"videos": [E], "into": None, "title": "K\u00fcste Meer", "kind": "tag"})
    assert again["slug"] == "kuste-meer-2" and tomllib.loads((arch / "data/collections/kuste-meer-2.toml").read_text())["videos"] == [{"youtube_id": E}]
    korean = page.put({"videos": [E], "into": None, "title": "\ud55c\uad6d", "kind": "trip"})
    assert collections.SLUG_RE.match(korean["slug"]) and korean["slug"].startswith("trip-20")
    desk.undo({"ids": [first["saved"], again["saved"], korean["saved"]]})
    assert files(arch) == before and not (arch / "data/collections/kuste-meer.toml").exists()


def test_a_new_trip_is_taken_back_although_a_day_changed_since(page, desk, arch):  # noqa: F811
    first = page.put({"videos": [B, D], "into": None, "title": "Coast", "kind": "trip"})
    p = arch / "data/collections/coast.toml"
    p.write_text(p.read_text() + "\n# a note of mine\n")
    desk.undo({"ids": [first["saved"]]})
    assert p.read_text().strip() == "# a note of mine"


def test_out_of_a_trip_and_back(page, desk, arch):  # noqa: F811
    before = files(arch)
    r = page.out({"videos": [A, B], "from": "trip1"})
    text = (arch / TRIP).read_text()
    assert r["n"] == 1 and trip(arch) == {C: (2, None)} and "t-AA" not in text and "t-CC" in text, "its comment goes with it"
    assert page.out({"videos": [B], "from": "trip1"})["saved"] is None
    desk.undo({"ids": [r["saved"]]})
    assert files(arch) == before


@pytest.mark.parametrize("wrong", [
    {"videos": [], "into": "trip1"}, {"videos": "x", "into": "trip1"}, {"videos": ["../../etc/x"], "into": "trip1"}, {"videos": [B], "into": "../trip1"},
    {"videos": [B], "into": "not-there"}, {"videos": [B], "into": None, "title": "", "kind": "trip"}, {"videos": [B], "into": None, "title": "X", "kind": "holiday"},
    {"videos": ["ZZZZZZZZZZZ"], "into": "trip1"}])
def test_what_no_page_asks_is_refused(page, arch, wrong):  # noqa: F811
    before = files(arch)
    with pytest.raises(Refused):
        page.put(wrong)
    assert files(arch) == before


def test_no_file_beside_the_trips_is_written(page, arch):  # noqa: F811
    outside = arch / "data/outside.toml"
    outside.write_text((arch / TRIP).read_text())
    before = files(arch)
    for do, asked in ((page.put, {"videos": [B], "into": "../outside"}), (page.out, {"videos": [A], "from": "../outside"})):
        with pytest.raises(Refused, match="no such trip"):
            do(asked)
    assert files(arch) == before


def test_a_broken_trip_file_is_named_and_stays(page, desk, arch):  # noqa: F811
    (arch / TRIP).write_text("title = \n")
    with pytest.raises(Refused, match="can not be read"):
        page.put({"videos": [B], "into": "trip1"})
    assert (arch / TRIP).read_text() == "title = \n"
    assert any(TRIP in w["head"] for w in desk.state()["waiting"])


def of(*rows):
    """A trip of [(date, day, part)], and what 'numbered' needs to know about it."""
    ids = [f"{i:011d}" for i in range(len(rows))]
    return [streams._entry(y, d, p) for y, (_, d, p) in zip(ids, rows)], {y: (r[0], i) for i, (y, r) in enumerate(zip(ids, rows))}


@pytest.mark.parametrize("rows, new, want", [
    ([], ["2024-03-01", "2024-03-04"], [(1, None), (2, None)]),
    ([("2024-03-01", 1, None), ("2024-03-04", 4, None)], ["2024-03-07"], [(7, None)]),              # counts every day
    ([("2024-03-01", 1, None), ("2024-03-04", 2, None)], ["2024-03-07"], [(3, None)]),              # counts days with a stream
    ([("2024-03-01", 1, None), ("2024-03-04", 4, None)], ["2024-03-02"], [(2, None)]),
    ([("2024-03-01", 1, None), ("2024-03-04", 2, None)], ["2024-03-02"], [(1, 2)]),                 # no number is free
    ([("2024-03-02", 1, None)], ["2024-03-01"], [(0, None)]),
    ([("2024-03-02", 0, None)], ["2024-03-01"], [(None, None)]),
    ([("2024-03-01", 1, 1), ("2024-03-01", 1, 2)], ["2024-03-01", "2024-03-01"], [(1, 3), (1, 4)]),
])
def test_days_go_on_as_the_trip_counts(rows, new, want):
    have, when = of(*rows)
    ids = [f"new{i:08d}" for i in range(len(new))]
    drop, add = streams.numbered(have, ids, when | {y: (d, 100 + i) for i, (y, d) in enumerate(zip(ids, new))})
    added = {e["youtube_id"]: (e.get("day"), e.get("part")) for e in add if e["youtube_id"] in ids}
    assert [added[y] for y in ids] == want
    for a in drop:                      # nothing the trip has gets another day
        assert next(e for e in add if e["youtube_id"] == a["youtube_id"])["day"] == a["day"]


def test_the_first_part_is_the_stream_that_began_first():
    have, when = of(("2024-03-01", 1, None))
    drop, add = streams.numbered(have, ["n" * 11], when | {"n" * 11: ("2024-03-01", -5)})
    assert drop == have and {e["youtube_id"]: e["part"] for e in add} == {have[0]["youtube_id"]: 2, "n" * 11: 1}


# --- one stream -----------------------------------------------------------------------------

def test_title_date_and_day_are_one_change(page, desk, arch):  # noqa: F811
    before = files(arch)
    r = page.about({**mark(page, A), "title": "The \"long\" ride", "date": "2024-03-03", "hidden": True, "trips": [{"slug": "trip1", "day": 5, "part": 2}]})
    assert (r["title"], r["date"], r["hidden"], r["trips"][0]["day"], r["trips"][0]["part"]) == ("The \"long\" ride", "2024-03-03", True, 5, 2)
    text = (arch / TRIP).read_text()
    assert f'youtube_id = "{A}"\nday = 5\npart = 2\n# 2024-03-01  t-AA' in text, "its block stays where it is"
    same = page.about({**mark(page, A), "title": r["title"], "date": r["date"], "hidden": True, "trips": [{"slug": "trip1", "day": 5, "part": 2}]})
    assert same["saved"] is None
    back = page.about({**mark(page, A), "title": r["youtube"]["title"], "date": "2024-03-01", "hidden": False, "trips": [{"slug": "trip1", "day": 1, "part": None}]})
    assert (back["title"], back["date"], back["hidden"]) == ("t-AA", "2024-03-01", False)
    assert "long" not in (arch / "data/overrides.toml").read_text() and (arch / TRIP).read_bytes() == before[TRIP]
    desk.undo({"ids": [back["saved"], r["saved"]]})
    assert files(arch) == before and page.stream(A)["title"] == "t-AA"


def test_a_page_that_is_old_or_wrong_writes_nothing(page, arch):  # noqa: F811
    before = files(arch)
    for wrong in ({"video": A, "mark": "old", "title": "x"}, {**mark(page, A), "date": "2024-13-01"}, {**mark(page, A), "trips": [{"slug": "other", "day": 1}]},
                  {**mark(page, A), "trips": [{"slug": "trip1", "day": -1, "part": None}]}, {**mark(page, A), "trips": [{"slug": "trip1", "day": None, "part": 2}]},
                  {**mark(page, A), "trips": [{"slug": "trip1", "day": True, "part": None}]}):
        with pytest.raises(Refused):
            page.about(wrong)
    assert files(arch) == before


def test_chapters_by_hand_survive_a_fetch_and_go_back_to_youtubes(page, desk, arch):  # noqa: F811
    before = files(arch)
    (arch / "data/info").mkdir(exist_ok=True)
    (arch / f"data/info/{A}.info.json").write_text(json.dumps({"title": "t-AA", "chapters": [{"start_time": 5.0, "title": "intro"}, {"start_time": 90.0, "title": "the end"}]}))
    conn = db.connect(arch / "archive.db")
    conn.execute("UPDATE videos SET info_path=? WHERE youtube_id=?", (f"data/info/{A}.info.json", A))
    conn.commit()
    r = page.chapters({**mark(page, A), "list": [{"t": "2:00", "title": "Bonn"}, {"t": "0:00:05", "title": " In  troduction "}]})
    assert r["by_hand"] and r["chapters"] == [{"t": 5, "title": "In troduction"}, {"t": 120, "title": "Bonn"}]
    from vodlore import fetch
    vid = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (A,)).fetchone()[0]
    fetch._apply_info(conn, archive.Config(), arch, vid, arch / f"data/info/{A}.info.json", 1)
    conn.commit()
    assert [t for (t,) in conn.execute("SELECT title FROM chapters WHERE video_id=? ORDER BY seq", (vid,))] == ["In troduction", "Bonn"]
    settle.corrections(conn, archive.Config(), arch)
    conn.commit()
    pages(arch)
    assert "In troduction" in (arch / "site/data/titles.json").read_text()
    back = page.chapters({**mark(page, A), "list": None})
    assert not back["by_hand"] and [c["title"] for c in back["chapters"]] == ["intro", "the end"], "from the file that fetch left"
    assert not (arch / f"data/chapters/{A}.toml").exists()
    assert conn.execute("SELECT export_dirty FROM videos WHERE id=?", (vid,)).fetchone()[0] == 1
    conn.close()
    (arch / f"data/info/{A}.info.json").unlink()
    desk.undo({"ids": [r["saved"], back["saved"]]})
    assert files(arch) == before


@pytest.mark.parametrize("rows, field", [([], None), ([{"t": "x", "title": "a"}], "chapter-0-t"), ([{"t": "0:01", "title": " "}], "chapter-0-title"),
                                         ([{"t": "1:00:00", "title": "after the end"}], "chapter-0-t"), ([{"t": "5", "title": "a"}, {"t": "0:05", "title": "b"}], None)])
def test_chapters_that_are_none(page, arch, rows, field):  # noqa: F811
    before = files(arch)
    with pytest.raises(Refused) as e:
        page.chapters({**mark(page, A), "list": rows})
    assert e.value.field == field and files(arch) == before


def test_a_chapter_file_that_can_not_be_read_changes_nothing(page, arch, capsys):  # noqa: F811
    page.chapters({**mark(page, A), "list": [{"t": "0:07", "title": "mine"}]})
    p = arch / f"data/chapters/{A}.toml"
    p.write_text("[[chapter]]\nt = 5\n")
    conn = db.connect(arch / "archive.db")
    chapters.apply(conn, arch)
    assert conn.execute("SELECT title FROM chapters").fetchall() == [("mine",)] and "file SKIPPED" in capsys.readouterr().err
    conn.close()


def test_a_moment_is_set_changed_and_taken_away(page, desk, arch):  # noqa: F811
    before = files(arch)
    r = page.moment({**mark(page, A), "t": "0:12", "title": "Hello  again", "tags": ["food", " "], "start": True})
    m = r["moments"][0]
    assert (m["t"], m["title"], m["tags"], m["start"]) == (12, "Hello again", ["food"], True)
    with pytest.raises(Refused, match="already"):
        page.moment({**mark(page, A), "t": "12", "title": "Twice"})
    s = page.moment({**mark(page, A), "t": "0:13", "title": "Hello", "tags": [], "start": False, "ref": m["ref"]})
    assert s["moments"][0]["ref"] == {"video": A, "t": "0:00:13", "title": "Hello"}
    with pytest.raises(Refused):
        page.moment({**mark(page, A), "ref": m["ref"], "away": True})
    gone = page.moment({**mark(page, A), "ref": s["moments"][0]["ref"], "away": True})
    assert gone["moments"] == []
    desk.undo({"ids": [r["saved"], s["saved"], gone["saved"]]})
    assert files(arch) == before


def test_no_moment_in_a_minute_that_is_taken_out(page, desk, arch):  # noqa: F811
    desk.cut({"video": A, "from": 10, "to": 20})
    desk.reread()
    with pytest.raises(Refused, match="taken out"):
        page.moment({**mark(page, A), "t": "0:12", "title": "Hidden"})


def test_two_keys_of_one_file_are_one_change_and_go_back(arch):  # noqa: F811
    e, name = edits.Edits(arch), "data/overrides.toml"
    before = files(arch)
    item = e.make("both", [("title", name, [], [{"video": A, "title": "x"}]), ("date", name, [], [{"video": A, "date": "2024-01-01"}])])
    assert tomllib.loads((arch / name).read_text())["videos"][A] == {"title": "x", "date": "2024-01-01"}
    (arch / name).write_text((arch / name).read_text() + "\n# mine\n")
    e.undo([item["id"]])
    assert "# mine" in (arch / name).read_text() and not tomllib.loads((arch / name).read_text()).get("videos", {}).get(A)
    (arch / name).write_bytes(before[name]) if name in before else (arch / name).unlink()

