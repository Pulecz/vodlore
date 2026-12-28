"""Proposals for chosen moments (T-079, D-138): the loud minutes of the unusual chapters, and never one
that the site hides."""

import json

import pytest

from tests.helpers import A, B, C, seed_archive, write_srt
from tests.test_admin import arch, desk  # noqa: F401  (fixtures)
from vodlore import db, indexer, moments, proposals

NAMES = {A: [(0, "Good morning"), (300, "Eating a big scorpion"), (900, "Walking on"), (3550, "Eating a last scorpion")],
         B: [(200, "The big swing over a river"), (700, "Good morning")], C: [(150, "Walking over a river"), (800, "Scorpion museum of Xanadu")]}


@pytest.fixture
def loud(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    write_srt(root / f"data/subs/{A}.en.srt", [(310, "so here it is"), (420, "[Laughter] no way"), (430, "wow [Laughter]"), (440, "whoa"), (700, "[Laughter]")])
    write_srt(root / f"data/subs/{B}.en.srt", [(10, "[Laughter] wow wow wow"), (260, "nothing much")])
    write_srt(root / f"data/subs/{C}.ko.srt", [(3, "old bear"), (300, "wow")])
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    conn.execute("DELETE FROM chapters")
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(ids[y], i, t, n) for y, cs in NAMES.items() for i, (t, n) in enumerate(cs)])
    conn.execute("UPDATE videos SET index_dirty=1")
    conn.commit()
    indexer.index(conn, cfg, root)
    conn.execute("UPDATE videos SET held=NULL")                 # what an index of so few words holds back
    yield conn
    conn.close()


def found(conn, left=(), have=()):
    return {p["video"]: p for p in proposals.find(conn, set(left), have)}


def test_the_loudest_minute_of_an_unusual_chapter(loud):
    ps = proposals.find(loud, set())
    assert (ps[0]["video"], ps[0]["name"], ps[0]["chapter"]) == (A, "Eating a big scorpion", 300), "the best one first"
    assert ps[0]["t"] == 412, "a little before the first of the loud marks that stand together"
    assert found(loud)[B]["name"] == "The big swing over a river" and found(loud)[B]["t"] == 200, "nothing loud in it: where it begins"
    assert len(ps) == len({p["video"] for p in ps}), "one of each stream"


def test_what_is_never_proposed(loud):
    names = {p["name"] for p in proposals.find(loud, set())}
    assert "Good morning" not in names and "Eating a last scorpion" not in names, "a name used twice; the end of a stream"
    assert A not in found(loud, left=[proposals.key(A, 300)]) and A not in found(loud, have=[(A, 500)])


@pytest.mark.parametrize("sql, value", [
    ("UPDATE videos SET held=? WHERE youtube_id='" + A + "'", json.dumps({"spans": [[800, 850]]})), ("UPDATE videos SET cuts=? WHERE youtube_id='" + A + "'", "[[305, 310]]"),
    ("UPDATE videos SET off_site=? WHERE youtube_id='" + A + "'", 1), ("INSERT INTO blocked_words VALUES (?)", "scorpion"),
    ("UPDATE chapters SET title=? WHERE t=300", "Eating a scorpion in the big hotel room")])
def test_nothing_hidden_is_proposed(loud, sql, value):
    assert found(loud)[A]["name"] == "Eating a big scorpion"
    loud.execute(sql, (value,))
    assert A not in found(loud)


def test_kept_and_refused_on_the_desk(desk, arch):  # noqa: F811
    conn = db.connect(arch / "archive.db")
    conn.execute("DELETE FROM chapters")
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,0,?,?)", [(1, 300, "Eating a big scorpion"), (2, 200, "The big swing over a river"), (3, 150, "Scorpion over a river")])
    conn.execute("UPDATE videos SET held=NULL")
    conn.commit()
    conn.close()
    ps = desk.proposed()
    assert ps["of"] == 3
    first, second, third = ps["list"]
    s = desk.propose({"video": first["video"], "chapter": first["chapter"], "t": first["t"], "title": "A name of mine", "keep": True})
    assert s["done"][0]["what"] == "Moment: \"A name of mine\"" and s["proposed"]["of"] == 2
    assert moments.read(arch)[first["video"], first["t"]]["title"] == "A name of mine"
    assert desk.propose({"video": second["video"], "chapter": second["chapter"], "keep": False})["proposed"]["of"] == 1
    desk.found = None, []
    assert [p["video"] for p in desk.proposed()["list"]] == [third["video"]], "an answer is remembered"
