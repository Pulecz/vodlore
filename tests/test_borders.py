"""A stream in two countries (T-197, D-232): the [[border]] blocks of places.toml, what is asked about them, and the game that shows one side only."""

import datetime

import pytest

from tests.helpers import tick_all, was_in, write_srt
from tests.test_admin import files
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_where import desk, visits, yid  # noqa: F401  (fixture)
from vodlore import borders, checks, db, guess, indexer, places, settle

TWO = f'[[visit]]\ncountry = "JP"\nvideos = ["{yid(12)}"]\n[[visit]]\ncountry = "KR"\nvideos = ["{yid(12)}"]\n'


def block(t="0:30:00", gone="JP", came="KR", video=yid(12)):
    return f'[[border]]\nvideo = "{video}"\nt = "{t}"\nfrom = "{gone}"\nto = "{came}"\n'


def write(arch, text):  # noqa: F811
    root, _, conn = arch
    (root / places.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / places.FILE).write_text(text, encoding="utf-8")
    places.apply(conn, root)
    return places.parts(conn)


def talk(arch, day, *lines):  # noqa: F811
    root, cfg, conn = arch
    write_srt(root / f"data/subs/{yid(day)}.en.srt", list(lines))
    if not db.has_fts(conn):
        db.create_fts(conn)
    conn.commit()
    indexer.index(conn, cfg, root)


# --- the file --------------------------------------------------------------------------------

def test_a_stream_is_in_one_country_and_then_in_the_other(arch):  # noqa: F811
    said = write(arch, TWO + block() + block("0:45:00", "KR", "JP"))
    assert said == {12: [(0, "JP"), (1800, "KR"), (2700, "JP")]}
    assert [places.code_at(["JP", "KR"], said[12], t) for t in (0, 1799, 1800, 2699, 2700, 9999)] == ["JP", "JP", "KR", "KR", "JP", "JP"]
    assert places.code_at(["JP"], None, 5) == "JP" and places.code_at(["JP", "KR"], None, 5) is None
    assert write(arch, TWO) == {}, "gone from the file, gone from the database"


@pytest.mark.parametrize("text, why", [
    (block("soon"), "t is a time"), (block(gone="XX"), "border 1"), (block(came="JP"), "from one country into another"), (block("0:00:00"), "after the start"),
    (block(video="short"), "11 letters"), (block() + block("0:45:00", "FR", "JP"), "leaves FR"), (block() + block(), "from 0:30:00 on")])
def test_a_border_that_can_not_be_is_said_and_changes_nothing(arch, capsys, text, why):  # noqa: F811
    before = write(arch, TWO + block())
    assert write(arch, TWO + text) == before
    assert why in " ".join(capsys.readouterr().err.split())


def test_a_border_into_a_country_that_the_stream_is_not_in_is_left_out(arch, capsys):  # noqa: F811
    assert write(arch, TWO.split("[[visit]]\ncountry = \"KR\"")[0] + block()) == {}
    assert "1 border(s) with a country that the stream is not in, left out" in capsys.readouterr().err


# --- which are asked -------------------------------------------------------------------------

def test_the_model_two_countries_and_talk_are_asked_in_this_order(arch):  # noqa: F811
    root, _, conn = arch
    talk(arch, 14, (5, "hello chat"), (1200, "tomorrow we cross the border I think"), (3000, "good night"))
    write(arch, TWO + "".join(f'[[visit]]\ncountry = "JP"\nvideos = ["{yid(d)}"]\n' for d in (11, 13, 14)))
    conn.execute("INSERT INTO read_where (video_id, country, crossed, certainty, t, said, asked, maker) VALUES (13, 'JP', 'KR', 'sure', 900, 'now we are in Korea', 'x', 'm')")
    assert borders.unseen(conn) == [(13, "sure", "JP", "KR"), (12, "two", "", ""), (14, "said", "JP", "")]
    assert borders.waiting(conn) == {12, 13, 14}, "the game leaves them out"
    tick_all(conn, root, "border", but=[yid(12), yid(13)])
    assert borders.waiting(conn) == {12, 13}, "no border: somebody has looked"
    write(arch, (root / places.FILE).read_text() + block())
    assert borders.waiting(conn) == {13}, "one that is said is not asked"


def test_an_archive_without_the_index_of_captions_still_asks_for_two_countries(arch):  # noqa: F811
    write(arch, TWO)
    assert not db.has_fts(arch[2])
    assert borders.waiting(arch[2]) == {12}


def test_the_second_comes_from_a_chapter_and_from_nothing_else(arch):  # noqa: F811
    _, _, conn = arch
    write(arch, TWO)
    assert borders.propose(conn, 12, "", "")["parts"][1][0] is None, "nobody says when"
    chapter(conn, 12, "Welcome to Korea")
    assert borders.propose(conn, 12, "", "")["parts"][1][0] is None, "the first minutes are no border"
    conn.execute("UPDATE chapters SET t=2400, title='Crossing into Korea' WHERE video_id=12 AND title LIKE '%Korea'")
    said = borders.propose(conn, 12, "KR", "JP")
    assert said["parts"] == [[0, "JP"], [2400, "KR"]], "the model had them the wrong way round, the chapter knows"
    assert [2400, "Crossing into Korea", "chapter"] in said["lines"]


# --- the answer ------------------------------------------------------------------------------

def test_an_answer_is_one_change_and_comes_back_byte_for_byte(desk, arch):  # noqa: F811
    root, _, conn = arch
    write(arch, TWO)
    settle.corrections(conn, arch[1], root)
    before = files(root)
    said = was_in(desk, {"videos": [yid(12)], "parts": [[0, "JP"], ["0:30:00", "KR"], ["45:00", "JP"]], "who": "Ana"})
    assert places.parts(conn) == {12: [(0, "JP"), (1800, "KR"), (2700, "JP")]} and borders.unseen(conn) == []
    assert desk.edits.today()[0]["what"].startswith("Japan, from 0:30:00 on South Korea, from 0:45:00 on Japan")
    assert was_in(desk, {"videos": [yid(12)], "parts": [[0, "JP"], [1800, "KR"], [2700, "JP"]], "who": "Ben"})["saved"] is None, "it was said already"
    desk.undo({"ids": [said["saved"]]})
    assert files(root) == before and places.parts(conn) == {} and borders.waiting(conn) == {12}


def test_the_second_country_is_added_and_another_answer_takes_the_border_away(desk, arch):  # noqa: F811
    root, _, conn = arch
    was_in(desk, {"videos": [yid(12)], "parts": [[0, "JP"], ["0:30:00", "KR"]], "who": "Ana"})
    assert visits(root)[yid(12)] == "JPKR" and len(places.parts(conn)[12]) == 2
    was_in(desk, {"videos": [yid(12)], "codes": [["JP", False]], "who": "Ana"})
    assert visits(root)[yid(12)] == "JP" and places.parts(conn) == {} and "[[border]]" not in (root / places.FILE).read_text()
    assert borders.waiting(conn) == set(), "with one country it is asked only when somebody speaks of a border"


def test_only_one_country_is_an_answer_too(desk, arch):  # noqa: F811
    root, _, conn = arch
    write(arch, TWO)
    was_in(desk, {"videos": [yid(12)], "parts": [[0, "JP"]], "who": "Ana"})
    assert visits(root)[yid(12)] == "JP" and checks.holding(conn, "border").keys() == {12}


# --- the game -------------------------------------------------------------------------------

def test_a_picture_belongs_to_the_side_on_which_it_was_taken():
    pieces = [(0, "FR"), (3600, "IT")]
    own = {(1, t): _picture(t, taken) for t, taken in ((600, 640), (1200, 1290), (3300, 3400), (3500, 3700), (3590, 3900), (4000, 4060), (5000, 5010))}
    assert guess.shots(own, (), {1: pieces}) == {(1, "FR"): [600, 1200, 3300], (1, "IT"): [4000, 5000]}, "3500 lies too close, and 3590 on both sides"


class _File:
    def __init__(self, name, size):
        self.name, self.stem, self.size = name, name[:-4], size

    def stat(self):
        return type("Stat", (), {"st_size": self.size})()


def _picture(t, taken):
    return _File(f"v0000000001_{t}_{taken}.jpg", 1000 + t)


def test_the_game_shows_one_side_only_and_never_a_stream_that_waits(arch):  # noqa: F811
    conn = arch[2]
    lands = ("NO", "CH", "DE", "JP", "KR", "FR")
    conn.executemany("INSERT INTO videos (id, youtube_id, title) VALUES (?, ?, 'x')", [(n, f"w{n:010}") for n in range(100, 700)])
    conn.executemany("INSERT INTO borders VALUES (?, 3600, 'NO', 'CH')", [(n,) for n in range(100, 140)])
    countries = [[code, code, "x", 1, [*range(100 * (i + 1) + 40, 100 * (i + 2)), *(range(100, 140) if code in ("NO", "CH") else ())], []] for i, code in enumerate(lands)]
    seen = {n: [100, 200, 300] for n in range(140, 700)} | {(n, "NO"): [60, 90] for n in range(100, 140)} | {(n, "CH"): [4000, 5000] for n in range(100, 140)}
    small, skip = set(range(100, 700)), set(range(150, 160))
    game = guess.build(conn, countries, small, set(), datetime.date(2026, 2, 1), seen=seen, skip=skip)
    asked = [q for ten in game["days"] for q in ten]
    crossed = [q for q in asked if q[0] < 140]
    assert crossed and all(q[2] == ([60, 90] if q[1] == "NO" else [4000, 5000]) for q in crossed)
    assert not skip & {q[0] for q in asked} and all(len({q[0] for q in ten}) == 10 for ten in game["days"])
