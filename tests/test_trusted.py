"""A team that can be taken back (T-204, D-240): what a new one says waits, what a trusted one says counts, and one press takes
all of one person back."""

import json
import sqlite3

import pytest

from tests.helpers import A, B
from tests.test_admin import arch, desk, files, line_of  # noqa: F401  (fixtures)
from tests.test_corrections import crew, sent
from tests.test_sending import PEOPLE, Visitor, front, yes  # noqa: F401  (fixture)
from tests.test_sending import arch as online  # noqa: F401  (fixture)
from vodlore import edits, fixes, inbox, sending, suggestions, team
from vodlore.door import Refused

ANA, BEN, EVE = ("Ana", "1" * 17, True), ("Ben", "2" * 17, True), ("Eve", "3" * 17, False)
SUBTITLE = {"kind": "subtitle", "video": A, "t": 1.0, "was": "hello world", "now": "hello Koblenz"}
WHERE = {"kind": "where", "video": A, "was": [], "parts": [[0, "JP"]], "towns": None}


def said(root):
    return {(f.was, f.now) for f in fixes.read(root, A)}


def connected(root):
    (root / sending.KEYS).parent.mkdir(parents=True, exist_ok=True)
    (root / sending.KEYS).write_text(f'site = "http://localhost:1/"\nkey = "{"k" * 43}"\n', encoding="utf-8")


def of(root):
    """The files of the archive without the list of the team, what came in and the log."""
    return {k: v for k, v in files(root).items() if not k.startswith(("data/sending", "data/suggestions", "data/desk"))}


def test_a_new_one_waits_and_a_trusted_one_counts(desk):  # noqa: F811
    crew(desk.root, ANA, EVE)
    before = of(desk.root)
    sent(desk, SUBTITLE, WHERE, number=EVE[1], name="Eve")
    assert desk.inbox.take() == 0 and of(desk.root) == before
    (f,) = desk.inbox.list()["files"]
    assert f["voice"] == {"name": "Eve", "trusted": False} and len(f["changes"]) == 2
    sent(desk, SUBTITLE | {"now": "hello Bonn"}, WHERE | {"video": B}, number=ANA[1], name="Ana", stem="sent-bb")
    assert desk.inbox.take() == 2 and said(desk.root) == {("world", "Bonn")}
    assert desk.teamlist.changes(ANA[1])["changes"][0]["what"].endswith(", from Ana") and desk.inbox.list()["answers"] == []


@pytest.mark.parametrize("number", ["", "4" * 17, None, 7])
def test_the_name_alone_opens_nothing(desk, number):  # noqa: F811
    """Everybody can call themselves "Ana"; and a server from before says no number."""
    crew(desk.root, ANA)
    sent(desk, SUBTITLE, WHERE, number=number, name="Ana")
    assert desk.inbox.take() == 0 and said(desk.root) == set()
    desk.inbox.accept({"key": desk.inbox.list()["files"][0]["changes"][0]["key"]})
    assert desk.teamlist.changes(ANA[1])["changes"] == [], "and it is none of hers"


def test_a_line_that_the_owner_corrected_waits(desk):  # noqa: F811
    crew(desk.root, ANA, BEN)
    desk.fix(line_of(desk, A, "hello world") | {"text": "hello Mainz"})
    sent(desk, SUBTITLE | {"was": "hello Mainz"})
    assert desk.inbox.take() == 0
    assert desk.inbox.list()["files"][0]["changes"][0]["doubt"] == "you corrected this line yourself, \"world\" is \"Mainz\" now."
    desk.edits.undo([desk.edits.log()[-1]["id"]])
    sent(desk, SUBTITLE, stem="sent-bb")
    sent(desk, SUBTITLE | {"was": "hello Koblenz", "now": "hello Trier"}, number=BEN[1], name="Ben", stem="sent-cc")
    while desk.inbox.take():                       # the newest file is read first, and fits only after the older one
        pass
    assert said(desk.root) == {("world", "Trier")}, "what the team said, the team may correct"


def test_everything_of_one_person_goes_and_what_is_newer_stays(desk):  # noqa: F811
    crew(desk.root, ANA, BEN)
    connected(desk.root)
    desk.edits.make("mine", [("visit", "data/diary/places.toml", [], [{"kind": "stream", "country": "FR", "video": "zzzzzzzzzzz"}])])
    before = of(desk.root)
    sent(desk, SUBTITLE, WHERE, WHERE | {"video": B, "parts": [[0, "KR"]]}, SUBTITLE | {"t": 10.0, "was": "hello again", "now": "hello once more"})
    assert desk.inbox.take() == 4
    alone = of(desk.root)
    done = desk.teamlist.back({"number": ANA[1]})
    assert (done["went"], done["stayed"]) == (4, []) and of(desk.root) == before, "byte for byte"
    assert desk.inbox.take() == 0 and desk.inbox.list()["files"] == [], "and nobody is asked again"

    for p in (desk.root / suggestions.DIR).glob("*.json"):
        p.replace(p.with_suffix(".aside"))
    (desk.root / edits.LOG).replace(desk.root.parent / "log.aside")
    sent(desk, SUBTITLE, WHERE, WHERE | {"video": B, "parts": [[0, "KR"]]}, SUBTITLE | {"t": 10.0, "was": "hello again", "now": "hello once more"})
    assert desk.inbox.take() == 4 and of(desk.root) == alone
    sent(desk, SUBTITLE | {"was": "hello Koblenz", "now": "hello Trier"}, number=BEN[1], name="Ben", stem="sent-bb")
    assert desk.inbox.take() == 1
    done = desk.teamlist.back({"number": ANA[1]})
    assert done["went"] == 3 and [s.split(",")[0] for s in done["stayed"]] == ["Subtitle: \"world\" is now \"Koblenz\""]
    assert said(desk.root) == {("world", "Trier")} and [p["changes"] for p in done["team"]] == [1, 1]
    assert desk.teamlist.back({"number": BEN[1]})["went"] == 1 and desk.teamlist.back({"number": ANA[1]})["went"] == 1 and of(desk.root) == before


def test_one_change_goes_and_the_others_stay(desk):  # noqa: F811
    sent(desk, SUBTITLE, WHERE)
    desk.inbox.take()
    (one, two) = desk.teamlist.changes(ANA[1])["changes"]
    assert desk.teamlist.back({"number": ANA[1], "ids": [two["id"]]})["went"] == 1
    assert [c["id"] for c in desk.teamlist.changes(ANA[1])["changes"]] == [one["id"]] and desk.inbox.list()["files"] == []
    for bad in ({"number": "../x"}, {"number": ANA[1], "ids": "all"}, {"number": ANA[1], "ids": [True]}, {}):
        with pytest.raises(Refused):
            desk.teamlist.back(bad)


def test_who_is_off_the_list_can_still_be_taken_back(desk):  # noqa: F811
    crew(desk.root, ANA)
    connected(desk.root)
    sent(desk, SUBTITLE, WHERE)
    desk.inbox.take()
    now = desk.teamlist.person({"away": ANA[1]})
    assert now["team"] == [] and now["gone"] == [{"number": ANA[1], "name": "Ana", "changes": 2}]
    assert desk.teamlist.back({"number": ANA[1]})["gone"] == []


def test_trust_is_a_line_in_the_file_with_an_undo(desk):  # noqa: F811
    crew(desk.root, BEN, EVE)
    before = (desk.root / team.TEAM).read_text(encoding="utf-8")
    mark = team.mark(team.team(desk.root))
    desk.teamlist.person({"trust": EVE[1], "yes": True})
    assert [p["trusted"] for p in team.team(desk.root)] == [True, True] and team.mark(team.team(desk.root)) == mark, "the server does not have to know"
    desk.teamlist.person({"trust": EVE[1], "yes": False})
    assert sorted(p["name"] for p in team.team(desk.root) if p["trusted"]) == ["Ben"]
    desk.edits.undo([i["id"] for i in desk.edits.log()])
    assert (desk.root / team.TEAM).read_text(encoding="utf-8") == before
    for bad in ({"trust": "9" * 17, "yes": True}, {"trust": EVE[1], "yes": "true"}):
        with pytest.raises(Refused):
            desk.teamlist.person(bad)
    with pytest.raises(team.Broken, match="trusted is true or false"):
        team.parse_team(before + "trusted = 1\n")


def test_the_log_keeps_thousands_of_one_person(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(edits, "KEEP", 2)
    for n in range(4):
        desk.edits.make(f"theirs {n}", [], group=f"{edits.TEAM}{ANA[1]}")
        desk.edits.make(f"mine {n}", [])
    assert [i["what"] for i in desk.edits.log() if i.get("group")] == [f"theirs {n}" for n in range(4)] and len(desk.edits.log()) == 6


def test_an_answer_that_settles_two_questions_is_known_by_both(desk):  # noqa: F811
    """What takes a town of VODFrogs away answers their question, too; the correction was then asked again."""
    sent(desk, WHERE)
    key = desk.inbox.list()["files"][0]["changes"][0]["key"]
    desk.edits.make("both", [], answer=f"{key}\nvodfrogs:town:x")
    assert desk.inbox.list()["files"] == [] and desk.inbox.take() == 0


def test_a_hundred_subtitles_at_one_look(desk, monkeypatch):  # noqa: F811
    monkeypatch.setitem(inbox.AT_ONCE, "subtitle", 1)
    sent(desk, SUBTITLE, SUBTITLE | {"t": 10.0, "was": "hello again", "now": "hello once more"}, WHERE)
    assert desk.inbox.take() == 2 and desk.inbox.take() == 1


def test_the_server_says_who_said_yes(front, online):  # noqa: F811
    root, conn = online
    file = suggestions.filed("", "2026-12-30", [WHERE])
    assert Visitor(front, "Ben").post("/send", {"file": file}) == (200, {"sent": 1})
    sending.sync(conn, root)
    yes(front)
    assert Visitor(front, "Ana").post("/send", {"file": file.replace("JP", "KR")}) == (200, {"sent": 1})
    assert PEOPLE["Ana"]["id"] not in "".join(map(str, front.receiver.read("SELECT * FROM sent"))), "in the database it is a mark"
    sending.sync(conn, root)
    boxes = [json.loads(p.read_text(encoding="utf-8")) for p in (root / suggestions.DIR).glob("sent-*.json")]
    assert [b["team"] for b in boxes] == [PEOPLE["Ana"]["id"]] * 2 and {suggestions.parse(b["text"])["from"] for b in boxes} == {"Ben", "Ana"}


def test_a_database_from_before(front, online):  # noqa: F811
    """The program is replaced on the server and finds what waits there; who said yes to it is not known."""
    root, conn = online
    Visitor(front, "Ana").post("/send", {"file": suggestions.filed("", "2026-12-30", [WHERE])})
    front.down()
    with sqlite3.connect(front.data / "receive.db") as old:
        old.execute("ALTER TABLE sent DROP COLUMN voice")
    front.up()
    assert sending.sync(conn, root)["changes"] == 1
    (box,) = (root / suggestions.DIR).glob("sent-*.json")
    assert json.loads(box.read_text(encoding="utf-8"))["team"] == ""
    assert Visitor(front, "Ana").post("/send", {"file": suggestions.filed("", "2026-12-30", [WHERE | {"video": B}])}) == (200, {"sent": 1})
