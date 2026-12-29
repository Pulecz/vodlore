"""The places that chapters name (T-125), and where a town of a stream is named."""

import pytest

from tests.helpers import A, B, seed_archive
from vodlore import sights, takeout


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield conn
    conn.close()


def chapters(conn, vid, *rows):
    conn.execute("DELETE FROM chapters WHERE video_id=?", (vid,))
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(vid, i, t, title) for i, (t, title) in enumerate(rows)])
    conn.commit()


@pytest.mark.parametrize("title, kind, name", [
    ("Exploring Norwood National Park", "nature", "Norwood National Park"),
    ("Checking out the Harbor Museum!!", "sights", "Harbor Museum"),
    ("Misty mountain temple", "sights", "Misty mountain temple"),           # the last word says what it is
    ("Temple waterfall", "nature", "Temple waterfall"),
    ("Temple by the lake", "sights", "Temple by the lake"),                 # but not after "by"
    ("Festival at River Park", "fun", "Festival at River Park"),
    ("Norwood theme park", "fun", "Norwood theme park"),
    ("Back at Old Pier Night Market part 2", "food", "Old Pier Night Market"),
    ("Main Market Square", "sights", "Main Market Square"),
    ("Exploring & dining at Pier Market", "food", "Pier Market"),
    ("Exploring the market", "food", "Exploring the market"),               # it has no name: the line stays
    ("Pleasure Pier (north side)", "sights", "Pleasure Pier (north side)"),
])
def test_the_kind_and_the_name(title, kind, name):
    assert sights.read(title) == (kind, name)


@pytest.mark.parametrize("title", [
    "Heading to the market", "Talking about the castle", "Waddling back to the beach", "Minecraft castle", "Closed museum", "Trying to find the park",
    "Castle Hotel", "Dinner", "Tomorrow: the waterfall", "x" * 90 + " park"])
def test_what_is_no_place(title):
    assert sights.read(title) is None


def test_each_place_once_and_nothing_that_may_not_show(arch):
    conn = arch
    chapters(conn, 1, (10, "Exploring Norwood Park"), (50, "Dinner"), (90, "The Norwood park again"), (200, "Pier Market"), (300, "Break in at the castle"), (400, "Old Tower"))
    chapters(conn, 2, (0, "Norwood Park"))
    assert sights.find(conn, never=takeout.phrases(["break in"])) == {1: [(10, "nature", "Norwood Park"), (200, "food", "Pier Market"), (400, "sights", "Old Tower")], 2: [(0, "nature", "Norwood Park")]}
    assert 2 not in sights.find(conn, waiting={2})
    conn.execute("UPDATE videos SET cuts=? WHERE youtube_id=?", ("[[190, 210]]", A))
    conn.execute("INSERT INTO blocked_words (word) VALUES (?)", ("tower",))
    conn.execute("UPDATE videos SET off_site=1 WHERE youtube_id=?", (B,))
    assert sights.find(conn, never=takeout.phrases(["break in"])) == {1: [(10, "nature", "Norwood Park")]}


def test_where_a_town_is_named_first(arch):
    conn = arch
    conn.executemany("INSERT INTO towns (video_id, country, name, lat, lon) VALUES (?,?,?,0,0)", [(1, "NO", "Stony Bay"), (1, "NO", "Norwood"), (2, "NO", "Norwood")])
    chapters(conn, 1, (5, "Heading to Stony Bay"), (60, "Hello Stony Bay!"), (90, "Stony Bay market"), (120, "Hotel in Norwood"), (150, "Norwoods best cafe"))
    chapters(conn, 2, (7, "Norwood"))
    assert sights.towns(conn) == {(1, "NO", "Stony Bay"): 60, (2, "NO", "Norwood"): 7}
    assert sights.towns(conn, waiting={1}) == {(2, "NO", "Norwood"): 7}



def test_the_most_unusual_names_of_a_country(arch, monkeypatch):
    conn = arch
    score = {"The goat steals breakfast": 5, "Singing on a roof": 4, "Goat, again": 3, "Talking about goats": 9, "Goat market": 8, "Goat hotel": 7}
    monkeypatch.setattr(sights.proposals, "rare", lambda names: score)
    chapters(conn, 1, *((n * 10, x) for n, x in enumerate([*score, "Dinner"])))
    chapters(conn, 2, (7, "Goat, again"))
    chapters(conn, 3, (8, "The goat steals breakfast"))
    codes = {1: ["NO"], 2: ["NO"], 3: ["NO", "SE"]}
    assert sights.best(conn, codes) == {"NO": [(1, 0, "The goat steals breakfast"), (2, 7, "Goat, again")]}, "one of a stream, no talk, no place, no hotel"
    assert sights.best(conn, codes, most=1) == {"NO": [(1, 0, "The goat steals breakfast")]}
    assert sights.best(conn, codes, waiting={1}) == {"NO": [(2, 7, "Goat, again")]}
