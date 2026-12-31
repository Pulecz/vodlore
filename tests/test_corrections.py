"""Where a stream was, corrected from home (T-119, D-235): the change in a file, what here says something else, and what the team says counts at once."""

import json

import pytest

from tests.helpers import A
from tests.test_borders import TWO, write
from tests.test_sending import NONE, PEOPLE, Visitor, front, yes  # noqa: F401  (fixture)
from tests.test_sending import arch as online  # noqa: F401  (fixture)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture)
from tests.test_townless import lies
from tests.test_where import days, desk, right, visits, yid  # noqa: F401  (fixture)
from vodlore import checks, inbox, sending, suggestions, team, towns
from vodlore.diary import Broken

WHERE = {"kind": "where", "video": yid(12), "was": ["JP"], "parts": [[0, "JP"], [1800, "KR"]], "towns": [["KR", "Busan"]]}


def text(*changes, name="Mika"):
    return suggestions.filed(name, "2026-12-30", list(changes))


MIKA = "1" * 17


def crew(root, *people):
    """The list of the team: (name, number, trusted)."""
    (root / team.TEAM).parent.mkdir(parents=True, exist_ok=True)
    (root / team.TEAM).write_text("".join(f'[[person]]\nname = "{n}"\nnumber = "{i}"\n' + "trusted = true\n" * bool(t) for n, i, t in people), encoding="utf-8")


def sent(desk, *changes, stem="sent-aa", number=MIKA, name="Mika"):  # noqa: F811
    """A file as the sync writes it, after a yes of Mika, who is trusted unless a test said something else."""
    if not (desk.root / team.TEAM).exists():
        crew(desk.root, ("Mika", MIKA, True))
    folder = desk.root / suggestions.DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{stem}.json").write_text(json.dumps({"name": f"sent by {name}", "text": text(*changes, name=name), "team": number}), encoding="utf-8")


def doubt(desk):  # noqa: F811
    (f,) = desk.inbox.list()["files"]
    return f["changes"][0]["doubt"]


def test_a_correction_is_read():
    (c,) = suggestions.parse(text(WHERE))["changes"]
    assert c == WHERE | {"note": ""}
    assert suggestions.parse(text(WHERE | {"towns": None, "was": [], "parts": [[0, "FR"], [None, "MC"], [900, "FR"]]}))["changes"][0]["parts"] == [[0, "FR"], [None, "MC"], [900, "FR"]]


@pytest.mark.parametrize("bad", [
    {"parts": []}, {"parts": [[5, "JP"]]}, {"parts": [[None, "JP"]]}, {"parts": [[0, "Japan"]]}, {"parts": [[0, "JP"], [60, "JP"]]}, {"parts": [[0, "JP"], [60, "KR"], [30, "JP"]]}, {"parts": [[0, "JP"], [0, "KR"]]},
    {"parts": [[0, "JP"], [90, "KR"], [None, "JP"], [90, "KR"]]}, {"parts": [[0, "JP"], [True, "KR"]]}, {"parts": [[0, "JP"]] * 7}, {"parts": "JP"}, {"parts": [[0, ["JP"]]]}, {"was": "JP"}, {"was": [3]}, {"towns": [["TW", "Tainan"]]}, {"towns": [["KR", ""]]},
    {"towns": [["KR", "x\u202ey"]]}, {"towns": [["KR", "Busan"]] * 13}, {"towns": [[["KR"], "Busan"]]}, {"video": "../x"}, {"t": 5}])
def test_what_no_page_writes_is_refused(bad):
    with pytest.raises(Broken):
        suggestions.parse(text(WHERE | bad))


def test_what_the_team_says_counts_at_once_with_its_undo(desk, arch):  # noqa: F811
    root, _, conn = arch
    before = visits(root)
    sent(desk, WHERE, WHERE | {"video": yid(15), "parts": [[0, "TW"]], "towns": [["TW", "Tainan"]], "was": []})
    assert desk.inbox.take() == 2 and desk.inbox.take() == 0
    assert visits(root)[yid(12)] == "JPKR" and lies(conn) == {yid(12): ["Busan"], yid(15): ["Tainan"]}
    assert [r[1:] for r in conn.execute("SELECT * FROM borders")] == [(1800, "JP", "KR")]
    assert "Mika" in (root / "data/checks/countries.toml").read_text() and desk.inbox.list() == {"files": [], "answers": []}, "nobody is asked, and nobody waits for an answer"
    log = [i for i in desk.edits.log() if not i["undone"]]
    assert [i["what"].endswith(", from Mika") for i in log] == [True, True]
    desk.edits.undo([i["id"] for i in log])
    desk.reread_ticks()
    assert visits(root) == before and lies(conn) == {}
    assert [f["of"] for f in desk.inbox.list()["files"]] == [2] and desk.inbox.take() == 0, "taken back is asked, and does not count again by itself"


def test_a_file_that_was_opened_here_had_no_yes_of_the_team(desk, arch):  # noqa: F811
    before = visits(arch[0])
    desk.inbox.open({"name": "mika.json", "text": text(WHERE)})
    assert desk.inbox.take() == 0 and visits(arch[0]) == before and doubt(desk) is None
    (row,) = desk.inbox.list()["files"][0]["changes"]
    assert (row["before"], row["after"]) == ([["nobody has said it yet", False]], [["Japan, from 0:30:00 on South Korea (Busan)", True]])
    desk.inbox.accept({"key": row["key"]})
    assert visits(arch[0])[yid(12)] == "JPKR"


def check(desk, conn):  # noqa: F811
    right(desk, days(12, 12), "JP")


def chapters_say(desk, conn):  # noqa: F811
    chapter(conn, 12, "Hello Taiwan")
    conn.commit()


def model_says(desk, conn):  # noqa: F811
    conn.execute("INSERT INTO read_where (video_id, country, crossed, certainty, asked, maker) VALUES (12, 'TW', '', 'sure', 'x', 'm')")
    conn.commit()


@pytest.mark.parametrize("make, change, says", [
    (check, {}, "Ana checked it on "),
    (chapters_say, {}, "A chapter names Taiwan: \"Hello Taiwan\", "),
    (model_says, {}, "The model on this computer read Taiwan, and is sure."),
    (lambda *_: None, {"towns": [["KR", "Nowhere at all"]]}, "Not in the list of towns, and left out: Nowhere at all, South Korea.")])
def test_it_waits_for_the_owner_when_something_here_says_something_else(desk, arch, make, change, says):  # noqa: F811
    root, _, conn = arch
    make(desk, conn)
    before = visits(root)
    sent(desk, WHERE | change)
    assert desk.inbox.take() == 0 and visits(root) == before and doubt(desk).startswith(says)
    (row,) = desk.inbox.list()["files"][0]["changes"]
    desk.inbox.accept({"key": row["key"]})
    assert visits(root)[yid(12)] == "JPKR" and desk.inbox.list()["files"] == []


def test_a_second_that_somebody_looked_at_and_a_town_that_somebody_said_wait_too(desk, arch):  # noqa: F811
    write(arch, TWO)
    seoul = towns.named("KR", "Seoul")[0]
    desk.questions.said({"videos": [yid(12)], "parts": [[0, "JP"], ["0:20:00", "KR"]], "towns": [{"code": "KR", "name": seoul.name, "at": [seoul.lat, seoul.lon], "videos": [yid(12)]}], "who": "Ana"})
    sent(desk, WHERE | {"was": ["JP", "KR"]})
    assert desk.inbox.take() == 0
    assert "Ana looked at the border on " in doubt(desk) and "Japan, from 0:20:00 on South Korea." in doubt(desk) and "Ana said Seoul on " in doubt(desk)


@pytest.mark.parametrize("change, why", [({"video": "nothing0000"}, "not in the archive"), ({"parts": [[0, "JP"], [90_000, "KR"]]}, "not that long"), ({"parts": [[0, "XX"]], "towns": None}, "no country with the code XX")])
def test_what_can_not_be_is_only_refused(desk, arch, change, why):  # noqa: F811
    sent(desk, WHERE | change)
    assert desk.inbox.take() == 0
    (row,) = desk.inbox.list()["files"][0]["changes"]
    assert why in row["why"]


def test_a_server_that_was_taken_over_changes_a_few_and_not_all(desk, arch, monkeypatch):  # noqa: F811
    monkeypatch.setitem(inbox.AT_ONCE, "where", 3)
    sent(desk, *(WHERE | {"video": yid(n), "parts": [[0, "KR"]], "towns": None, "was": []} for n in range(11, 17)))
    assert desk.inbox.take() == 3 and sum(v == "KR" for v in visits(arch[0]).values()) == 3


def test_an_airport_stays_and_the_same_again_is_answered(desk, arch):  # noqa: F811
    root, _, conn = arch
    desk.questions.said({"videos": [yid(12)], "codes": [["JP", False], ["QA", True]], "who": "Ana"})
    conn.execute("DELETE FROM checks")
    conn.commit()
    (root / checks.DIR / "countries.toml").replace(root / checks.DIR / "countries.before")
    sent(desk, WHERE)
    assert desk.inbox.take() == 1
    assert conn.execute("SELECT country, kind FROM visits WHERE video_id=12 ORDER BY 1").fetchall() == [("JP", "stream"), ("KR", "stream"), ("QA", "transit")]
    sent(desk, WHERE | {"note": "once more"}, stem="sent-bb")
    assert desk.inbox.take() == 0 and desk.inbox.list()["files"] == []


def test_from_discord_to_the_archive(front, online, capsys):  # noqa: F811
    """The team's own counts with the next sync; one of somebody else waits for a yes first."""
    root, conn = online
    crew(root, ("Ana", PEOPLE["Ana"]["id"], True))
    change = {"kind": "where", "video": A, "was": [], "parts": [[0, "JP"]], "towns": None}
    file = json.dumps({"file": "suggestions", "version": 1, "from": "", "made": "2026-12-30", "changes": [change]})
    assert Visitor(front, "Ben").post("/send", {"file": file}) == (200, {"sent": 1})
    assert sending.sync(conn, root) == NONE | {"waiting": 1} and not (root / "data/diary/places.toml").exists()
    yes(front)
    assert sending.tell(conn, root) and "1 correction(s) of the team count now" in capsys.readouterr().out
    assert visits(root) == {A: "JP"}
    assert Visitor(front, "Ana").post("/send", {"file": file.replace("JP", "KR")}) == (200, {"sent": 1})
    assert sending.tell(conn, root) and "correction(s)" not in capsys.readouterr().out, "Ben said something else: the owner is asked"
    assert visits(root) == {A: "JP"}
