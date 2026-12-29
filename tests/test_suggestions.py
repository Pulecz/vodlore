"""What a helper sends (T-075): a stranger`s file is data, each change is answered once, and what
the site hides stays hidden."""

import json

import pytest

from tests.helpers import A
from tests.test_admin import arch, desk, files, pages  # noqa: F401  (fixtures)
from vodlore import db, diary, edits, fixes, moments, suggestions
from vodlore.door import Refused

SUBTITLE = {"kind": "subtitle", "video": A, "t": 1.0, "was": "hello world", "now": "hello Koblenz"}
MOMENT = {"kind": "moment", "video": A, "t": 10, "title": "The goat steals the map", "seconds": 25, "tags": ["goats"]}
PLACE = {"kind": "place", "trip": "trip1", "of": "Nowhere", "at": [48.1, 16.1], "name": "Old mill", "lat": 48.1, "lng": 16.1}


def text(*changes, **more):
    return json.dumps({"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24", "changes": list(changes)} | more)


def send(desk, *changes, name="ana-2026-12-24.json"):  # noqa: F811
    return desk.inbox.open({"name": name, "text": text(*changes)})


def keys(desk):  # noqa: F811
    return {c["tag"]: c["key"] for f in desk.inbox.list()["files"] for c in f["changes"]}


def exported(root):
    pages(root)
    return {str(p.relative_to(root / "site/data")): p.read_text(encoding="utf-8") for p in (root / "site/data").rglob("*.json")}


# --- the file ---------------------------------------------------------------------------------

def test_a_file_of_the_site_is_read():
    found = suggestions.parse(text(SUBTITLE | {"note": " it is  the city "}, MOMENT, PLACE))
    assert found["from"] == "Ana" and [c["kind"] for c in found["changes"]] == ["subtitle", "moment", "place"]
    assert found["changes"][0]["note"] == "it is the city" and found["changes"][1]["note"] == ""
    a, b = (suggestions.key(suggestions.parse(text(SUBTITLE | n))["changes"][0]) for n in ({}, {"note": "other"}))
    assert a == b, "the same change with another note is the same question"


@pytest.mark.parametrize("bad, says", [
    ("", "cut off"), ("{", "cut off"), ("[]", "no suggestions"), ("[" * 100_000, "cut off"), ("{\"vodlore\": \"list\"}", "no suggestions"),
    (text(SUBTITLE, version=2), "newer version"), (text(SUBTITLE, version=True), "newer version"), (text(), "1 to 200"),
    (text(*[SUBTITLE] * 201), "1 to 200"), (text(SUBTITLE, changes={}), "1 to 200"), (text(SUBTITLE, run="rm"), "no site writes: run"),
    (text(SUBTITLE, made="today"), "no day"), (text(SUBTITLE, **{"from": "x" * 61}), "too long"), (text(SUBTITLE, **{"from": ["a"]}), "no text"),
    (text("x"), "no known kind"), (text({"kind": ["subtitle"]}), "no known kind"), (text({"kind": "cut", "video": A}), "no known kind"),
    (text(SUBTITLE | {"path": "../../x"}), "no site writes: path"), (text({k: v for k, v in SUBTITLE.items() if k != "was"}), "has no"),
    (text(SUBTITLE | {"video": "../../etc/x"}), "names no stream"), (text(SUBTITLE | {"video": 7}), "names no stream"),
    (text(SUBTITLE | {"t": -1}), "can not be"), (text(SUBTITLE | {"t": True}), "can not be"), (text(SUBTITLE | {"t": float("nan")}), "can not be"),
    (text(SUBTITLE | {"t": float("inf")}), "can not be"), (text(SUBTITLE | {"t": "1"}), "can not be"), (text(SUBTITLE | {"now": "a" * 401}), "too long"),
    (text(SUBTITLE | {"now": "ab\u202ecd"}), "can not be seen"), (text(SUBTITLE | {"now": "ab\u0000"}), "can not be seen"),
    (text(SUBTITLE | {"now": "ab\nnow = \"x\""}), "can not be seen"), (text(SUBTITLE | {"now": "\ud800"}), "can not be seen"),
    (text(SUBTITLE | {"was": " "}), "empty text"), (text(SUBTITLE | {"now": "hello  world"}), "changes nothing"),
    (text(MOMENT | {"title": ""}), "empty text"), (text(MOMENT | {"seconds": 61}), "1 to 60"), (text(MOMENT | {"seconds": 2.5}), "1 to 60"),
    (text(MOMENT | {"tags": ["a"] * 9}), "8 tags"), (text(MOMENT | {"tags": "a"}), "8 tags"), (text(MOMENT | {"tags": [["a"]]}), "no text"),
    (text(PLACE | {"trip": "../x"}), "names no trip"), (text(PLACE | {"trip": "a/b"}), "names no trip"), (text(PLACE | {"at": [1]}), "no position"),
    (text(PLACE | {"lat": 91}), "can not be"), (text(PLACE | {"lng": None}), "can not be"), (text(SUBTITLE) + " " * 256 * 1024, "larger than"),
])
def test_a_file_that_is_not_as_the_site_writes_it_is_refused_whole(desk, bad, says):  # noqa: F811
    before = files(desk.root)
    with pytest.raises(suggestions.Broken, match=says):
        suggestions.parse(bad)
    with pytest.raises(Refused, match="was not opened") as e:
        desk.inbox.open({"name": "evil\u202e.json\n", "text": bad})
    assert "\u202e" not in str(e.value) and files(desk.root) == before and desk.inbox.list()["files"] == []


# --- answers ----------------------------------------------------------------------------------

def test_each_change_is_shown_beside_what_stands_there(desk):  # noqa: F811
    (f,) = send(desk, SUBTITLE | {"note": "the city"}, MOMENT, PLACE | {"lat": 48.12})["files"]
    assert (f["from"], f["name"], f["of"], f["done"]) == ("Ana", "ana-2026-12-24.json", 3, 0)
    sub, moment, place = f["changes"]
    assert sub["before"] == [["hello", False], ["world", True]] and sub["after"] == [["hello", False], ["Koblenz", True]]
    assert (sub["where"], sub["note"], sub["why"], sub["t"]) == ("Trip One, day 1", "the city", None, 1.0)
    assert moment["before"] == [["nothing here", False]] and moment["after"] == [["The goat steals the map", True], [", 25 seconds, tag: goats", False]]
    assert place["before"] == [["Nowhere", False]] and place["after"] == [["Old mill", True], [", moved 2.2 km to the north", False]]


def test_accepted_is_on_the_site_refused_never_and_undo_gives_the_old_files_back(desk):  # noqa: F811
    root, before = desk.root, files(desk.root)
    old = exported(root)
    send(desk, SUBTITLE, MOMENT, PLACE)
    of = keys(desk)
    desk.inbox.accept({"key": of["Subtitle"]})
    desk.inbox.accept({"key": of["Place"]})
    assert desk.inbox.refuse({"key": of["Moment"]})["files"] == [], "everything is answered"
    assert len(desk.state()["pending"]) == 2, "a refused change waits for no export"
    new = exported(root)
    assert "Koblenz" in new["tokens/1.json"] and "world" not in new["tokens/1.json"]
    assert "Old mill" in new["geo/trip1/markers.json"] and "Nowhere" not in new["geo/trip1/markers.json"]
    assert not any("goat" in t for t in new.values())
    done = desk.state()["done"]
    assert [d["what"].rsplit(", from", 1)[1] for d in done] == [" Ana"] * 3 and done[0]["what"].startswith("Refused: moment")
    with pytest.raises(Refused, match="answered already"):
        desk.inbox.accept({"key": of["Moment"]})
    desk.undo({"ids": [d["id"] for d in done]})
    now = files(root)
    assert {k: v for k, v in now.items() if not k.startswith("data/suggestions/")} == before
    assert set(keys(desk)) == {"Subtitle", "Moment", "Place"}, "they are asked again"
    assert {k: v for k, v in exported(root).items() if k != "meta.json"} == {k: v for k, v in old.items() if k != "meta.json"}


def test_a_change_that_was_answered_is_not_asked_again_by_a_later_file(desk):  # noqa: F811
    send(desk, SUBTITLE)
    desk.inbox.refuse({"key": keys(desk)["Subtitle"]})
    (f,) = send(desk, SUBTITLE | {"note": "please"}, MOMENT, name="two.json")["files"]
    assert (f["of"], f["done"]) == (2, 1) and [c["tag"] for c in f["changes"]] == ["Moment"]
    said = send(desk, SUBTITLE, name="three.json")
    assert said["said"] == "Every change in three.json was answered before."


def test_an_answer_outlives_the_log(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(edits, "KEEP", 2)
    send(desk, SUBTITLE)
    desk.inbox.accept({"key": keys(desk)["Subtitle"]})
    for t in ("a", "b", "c"):
        desk.place({"trip": "trip1", "do": "add", "name": t, "lat": 48.1, "lng": 16.1})
    assert len(desk.edits.log()) == 2 and desk.inbox.list()["files"] == []


def test_a_moment_that_is_there_is_changed_and_keeps_what_the_helper_does_not_know(desk):  # noqa: F811
    p = desk.root / moments.FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# mine\n[[moment]]\nvideo = \"{A}\"\nt = \"0:10\"\ntitle = \"Goat\"\nstart = true\nclip = 12\n", encoding="utf-8")
    (f,) = send(desk, MOMENT)["files"]
    assert f["changes"][0]["before"] == [["Goat", False], [", 12 seconds", False]]
    desk.inbox.accept({"key": f["changes"][0]["key"]})
    assert moments.read(desk.root) == {(A, 10): {"title": "The goat steals the map", "tags": ["goats"], "start": True, "clip": 12}}
    text = p.read_text(encoding="utf-8")
    assert text.startswith("# mine\n") and text.count("[[moment]]") == 1


@pytest.mark.parametrize("was, now, whole", [
    ("cove lens hello again", "Koblenz hello again", "hello my Koblenz hello again"),
    ("hello my cove", "hi there", "hi there lens hello again")])
def test_a_subtitle_inside_an_older_correction_changes_that(desk, was, now, whole):  # noqa: F811
    path = desk.root / fixes.DIR / f"{A}.toml"
    path.parent.mkdir(parents=True)
    path.write_text("[[fix]]\nat = \"0:01\"\nwas = \"world\"\nnow = \"my cove lens\"\n", encoding="utf-8")
    pages(desk.root)
    send(desk, SUBTITLE | {"was": was, "now": now})
    desk.inbox.accept({"key": keys(desk)["Subtitle"]})
    words, lost = fixes.apply([(1, "hello world"), (10, "hello again")], fixes.read(desk.root, A))
    assert " ".join(w for _, w in words) == whole and not lost


# --- what can only be refused -------------------------------------------------------------------

@pytest.mark.parametrize("change, why", [
    (SUBTITLE | {"was": "hello moon"}, "do not stand there any more"), (SUBTITLE | {"t": 300}, "do not stand there any more"),
    (SUBTITLE | {"video": "zzzzzzzzzzz"}, "not in the archive"), (MOMENT | {"t": 90_000}, "not that long"),
    (PLACE | {"trip": "trip9"}, "no such trip"), (PLACE | {"of": "Somewhere"}, "not on the site any more"),
    (PLACE | {"name": "Hotel Post"}, "gives it away"), (PLACE | {"name": "Day 4"}, "gives it away"),
])
def test_what_does_not_fit_can_only_be_refused(desk, change, why):  # noqa: F811
    before = files(desk.root)
    (f,) = send(desk, change)["files"]
    assert why in f["changes"][0]["why"]
    with pytest.raises(Refused, match=why):
        desk.inbox.accept({"key": f["changes"][0]["key"]})
    assert {k: v for k, v in files(desk.root).items() if not k.startswith("data/suggestions/")} == before
    desk.inbox.refuse({"key": f["changes"][0]["key"]})
    assert desk.inbox.list()["files"] == []


def test_nothing_goes_into_a_hidden_zone_and_a_visible_place_in_one_may_get_its_name(desk):  # noqa: F811
    conn = db.connect(desk.root / "archive.db")
    conn.execute("DELETE FROM hidden_zones")
    conn.execute("INSERT INTO hidden_zones (kind, spot_lng, spot_lat, reach, lng, lat, km) VALUES ('night', 16.1, 48.1, 1, 16.1, 48.1, 1.5)")
    conn.commit()
    conn.close()
    (f,) = send(desk, PLACE, PLACE | {"lat": 48.101}, PLACE | {"lat": 48.3})["files"]
    same, nudged, away = f["changes"]
    assert "gives it away" in nudged["why"] and "zone" not in nudged["why"]
    assert same["why"] is None and away["why"] is None, "the site shows this place already, so its name gives nothing away"
    (f,) = send(desk, PLACE | {"name": "Camp"}, name="b.json")["files"][:1]
    assert "gives it away" in f["changes"][0]["why"]


def test_the_answer_to_a_helper_names_no_refusal(desk):  # noqa: F811
    """T-089: what was taken is named, the rest is a number, the same for every reason."""
    conn = db.connect(desk.root / "archive.db")
    conn.execute("DELETE FROM hidden_zones")
    conn.execute("INSERT INTO hidden_zones (kind, spot_lng, spot_lat, reach, lng, lat, km) VALUES ('night', 16.1, 48.1, 1, 16.1, 48.1, 1.5)")
    conn.commit()
    conn.close()
    hidden, open_ = PLACE | {"name": "Mill by the river", "lat": 48.101}, PLACE | {"name": "Mill by the river", "lat": 48.3}
    texts = []
    for n, place in enumerate((hidden, open_)):
        assert send(desk, SUBTITLE | {"now": f"hello {n}"}, MOMENT | {"t": 20 + n}, place, name=f"{n}.json")["answers"] == []
        of = keys(desk)
        desk.inbox.accept({"key": of["Subtitle"]})
        desk.inbox.refuse({"key": of["Moment"]})
        said = desk.inbox.refuse({"key": of["Place"]})
        (a,) = said["answers"]
        assert a["from"] == "Ana" and f"\"hello world\" is now \"hello {n}\"" in a["text"] and "Not taken: 2." in a["text"]
        for word in ("mill", "river", "nowhere", "trip", "place", "goat", "night", "hidden", "slept", "map"):
            assert word not in a["text"].lower(), word
        texts.append(a["text"].replace(f"hello {n}", ""))
        assert desk.told({"id": a["id"]}) == {"files": [], "answers": []}
        desk.undo({"ids": [i["id"] for i in desk.edits.today() if not i["undone"]]})
        for f in (desk.root / suggestions.DIR).glob("*.json"):
            f.rename(f.with_suffix(".old"))
    assert texts[0] == texts[1], "a hidden place reads like any other"


def test_a_private_place_marked_meanwhile_counts_at_once(desk):  # noqa: F811
    (f,) = send(desk, PLACE | {"lat": 48.3})["files"]
    assert f["changes"][0]["why"] is None
    desk.private({"trip": "trip1", "name": "home", "lat": 48.3, "lng": 16.1, "km": 1})
    (f,) = desk.inbox.list()["files"]
    assert "gives it away" in f["changes"][0]["why"]
    with pytest.raises(Refused, match="gives it away"):
        desk.inbox.accept({"key": f["changes"][0]["key"]})


@pytest.mark.parametrize("column, value", [("cuts", "[[0, 30]]"), ("held", "{\"spans\": [[0, 30]]}"), ("off_site", 1)])
@pytest.mark.parametrize("change", [SUBTITLE, MOMENT])
def test_a_minute_that_is_kept_off_the_site_takes_no_change(desk, change, column, value):  # noqa: F811
    conn = db.connect(desk.root / "archive.db")
    conn.execute(f"UPDATE videos SET {column}=? WHERE youtube_id=?", (value, A))
    conn.commit()
    conn.close()
    (f,) = send(desk, change)["files"]
    assert "kept off the site" in f["changes"][0]["why"] and "Better not tell Ana" in f["changes"][0]["why"]


def test_words_of_a_stranger_stay_words(desk):  # noqa: F811
    evil = "x\" ] [[fix]] at = \"0:01\" \\ # <img src=x onerror=alert(1)>"
    send(desk, SUBTITLE | {"now": evil}, MOMENT | {"title": evil, "tags": ["\"]"]}, PLACE | {"name": evil})
    for key in keys(desk).values():
        desk.inbox.accept({"key": key})
    assert [f.now for f in fixes.read(desk.root, A)] == [evil] or " ".join(
        w for _, w in fixes.apply([(1, "hello world")], fixes.read(desk.root, A))[0]) == evil
    assert moments.read(desk.root)[A, 10]["title"] == evil and moments.read(desk.root)[A, 10]["tags"] == ["\"]"]


# --- where the site`s words stand among the captions ----------------------------------------------

def test_shown_finds_the_words_near_their_second():
    pieces = fixes.split([(1, "we ride"), (2, "we ride"), (30, "we ride up")])
    assert fixes.shown(pieces, [], 30.4, "we ride")[:2] == (4, 6)
    assert fixes.shown(pieces, [], 2, "ride we ride")[:2] == (1, 4)
    assert fixes.shown(pieces, [], 15, "we ride") is None and fixes.shown(pieces, [], 1, "we fly") is None
    f = fixes.Fix(1, "we", "all of us")
    assert fixes.shown(pieces, [f], 1, "us ride we") == (0, 3, ["all", "of"], [])
    gone = fixes.Fix(1, "ride", "")
    assert fixes.shown(pieces, [gone], 1, "we we") == (0, 3, [], [])


def test_two_changes_that_look_alike_are_no_file(desk, monkeypatch):  # noqa: F811
    assert len(suggestions.key(MOMENT)) == 64
    assert len(suggestions.parse(text(MOMENT, MOMENT | {"note": "again"}))["changes"]) == 2, "the same one twice is the same question"
    monkeypatch.setattr(suggestions, "key", lambda c: "x")
    suggestions.parse(text(MOMENT))
    with pytest.raises(suggestions.Broken, match="change 2 can not be told from another"):
        suggestions.parse(text(MOMENT, MOMENT | {"title": "Something else"}))


@pytest.mark.parametrize("n", ["1" + "0" * 400, "-1" + "0" * 400, "NaN", "Infinity", "1e999"])
def test_a_number_of_400_digits_is_refused(desk, n):  # noqa: F811
    with pytest.raises(suggestions.Broken, match="a number that can not be"):
        suggestions.parse(text(MOMENT | {"t": 123454321}).replace("123454321", n))


def test_a_long_address_is_refused_before_anything_is_done_with_it(monkeypatch):
    """The encoder of Python goes through a name again for each different letter in it."""
    worked, good = [], "https://example.org/" + "a" * (diary.ADDRESS - 20)
    monkeypatch.setattr(diary, "_named", lambda host: worked.append(host) or True)
    assert len(good) == 300 and diary.outside(good) and worked == ["example.org"]
    worked.clear()
    for bad in (good + "a", f"https://{'\u4e00' * 293}", f"https://{'\u4e00' * 64}.org/", "https://a..org/"):
        assert not diary.outside(bad)
        with pytest.raises(diary.Broken, match="links are at most 5 addresses"):
            suggestions.idea({"country": "GE", "name": "Cave town", "links": [bad]})
    assert worked == []
