"""Counters (T-093, D-143): what is said is counted as the Words page counts it, what happened is
counted by a person, and both keep to what the site hides."""

import contextlib
import json
import sqlite3

import pytest

from tests.helpers import A, B, C, write_srt
from tests.test_admin import arch, desk, files  # noqa: F401  (fixtures)
from tests.test_suggestions import exported as pages_of
from tests.test_suggestions import keys, send
from vodlore import archive, counters, db, edits, indexer, recap, settle
from vodlore.door import Refused


def make(desk, **more):  # noqa: F811
    said = desk.counting.counter({"name": "Cats petted", "words": ["bear"], "every": True, "show": True} | more)
    said["counters"][-1].pop("ref")
    return said["counters"][-1]


def settled(desk):  # noqa: F811
    """The page once every stream is read."""
    desk.counting.list()
    if desk.counting.reader.thread:
        desk.counting.reader.thread.join()
    return desk.counting.list()


def exported(root):
    """`vodlore index`, then `vodlore export`."""
    conn, cfg = db.connect(root / "archive.db"), archive.load_config(root / "vodlore.toml")
    settle.corrections(conn, cfg, root)
    settle.files(conn, root)
    conn.close()
    return pages_of(root)


def on_site(root):
    return {c["name"]: c for c in json.loads(exported(root).get("counters.json", "[]"))}


def tomorrow(root, *entries, yid=A):
    """New captions of a stream."""
    write_srt(root / f"data/subs/{yid}.en.srt", list(entries))


def test_every_mention_is_the_number_of_the_words_page(desk, arch):  # noqa: F811
    assert make(desk, words=["bear", "hello"])["n"] == 4
    pages = exported(arch)
    (c,) = json.loads(pages["counters.json"])
    of = {w: n for name, text in pages.items() if name.startswith("words/index-") for w, (n, *_) in json.loads(text).items()}
    assert c["n"] == of["bear"] + of["hello"] == 4 and c["q"] == "bear|hello"
    assert c["years"] == [["2023", 1], ["2024", 3]] and c["trips"] == {"1": [3, [["2023-06-01", 1], ["2024-03-01", 2]]]}
    assert json.loads(pages["meta.json"])["counters"] == [], "nobody can add to a number that the words make"


def test_a_phrase_is_read_once_and_again_when_its_captions_change(desk, arch, monkeypatch):  # noqa: F811
    make(desk, words=["hello again", "old bear"])
    c = settled(desk)["counters"][0]
    assert (c["n"], c["unread"]) == (2, 0) and on_site(arch)["Cats petted"]["n"] == 2
    with monkeypatch.context() as m:
        m.setattr(counters, "occurrences", lambda words, q: pytest.fail("read again"))
        assert settled(desk)["counters"][0]["n"] == 2 and on_site(arch)["Cats petted"]["n"] == 2
    tomorrow(arch, (1, "hello again"), (5, "hello again"), (9, "hello again"))
    assert on_site(arch)["Cats petted"]["n"] == 4
    with desk.db() as conn:
        assert conn.execute("SELECT count(*) FROM counted").fetchone()[0] == 2
    desk.counting.counter({"ref": edits.KINDS["counter"].entries((arch / counters.FILE).read_text())[0], "name": "Cats", "words": ["bear"], "every": True})
    with desk.db() as conn:
        assert conn.execute("SELECT count(*) FROM counted").fetchone()[0] == 0, "nobody asks for these words any more"


def test_a_person_counts_one_place_for_each_twenty_minutes(desk, arch):  # noqa: F811
    tomorrow(arch, (10, "a cat"), (700, "the cat"), (1100, "cat"), (1300, "cat again"), (3000, "last cat"))
    exported(arch)
    make(desk, words=["cat"], every=False)
    c = settled(desk)["counters"][0]
    assert (c["n"], c["open"]) == (0, 3)
    asked = {"id": c["id"]}
    left = desk.counting.places(asked)
    assert [(p["t"], p["text"]) for p in left["list"]] == [(10, "a cat"), (1300, "cat again"), (3000, "last cat")]
    desk.counting.count(asked | {"video": A, "t": 10, "yes": True})
    desk.counting.count(asked | {"video": A, "t": 1300, "yes": False})
    said = desk.counting.places(asked)
    assert [p["t"] for p in said["list"]] == [3000] and [p["t"] for p in said["counted"]] == [10] and said["n"] == 1
    # what nobody says aloud: a "+1" beside a line; it answers what lies near it
    r = desk.counting.count(asked | {"video": A, "t": 2500, "yes": True})
    assert r["counts"] == [{"id": c["id"], "t": 10}, {"id": c["id"], "t": 2500}] and desk.counting.places(asked)["of"] == 0
    site = on_site(arch)["Cats petted"]
    assert site["n"] == 2 and site["at"] == [[1, 10], [1, 2500]] and site["trips"] == {"1": [2, [["2024-03-01", 2]]]}
    desk.counting.count(asked | {"video": A, "t": 2500, "away": True})
    assert desk.counting.places(asked)["of"] == 1 and on_site(arch)["Cats petted"]["n"] == 1


def test_off_the_site_until_it_is_switched_on_and_undo_gives_the_old_files_back(desk, arch):  # noqa: F811
    before = files(arch)
    c = make(desk, show=False)
    assert "counters.json" not in exported(arch)
    ref = edits.KINDS["counter"].entries((arch / counters.FILE).read_text())[0]
    r = desk.counting.counter({"ref": ref, "name": c["name"], "words": c["words"], "every": True, "show": True})
    assert on_site(arch)["Cats petted"]["n"] == 2 and desk.edits.log()[-1]["what"] == "Counter on the site: \"Cats petted\""
    desk.undo({"ids": [r["saved"]]})
    assert "counters.json" not in exported(arch)
    desk.undo({"ids": [i["id"] for i in desk.edits.log()]})
    assert files(arch) == before


def test_what_was_counted_goes_with_its_counter_and_comes_back(desk, arch):  # noqa: F811
    c = make(desk, every=False, words=[])
    for t in range(0, 600, 60):
        desk.counting.count({"id": c["id"], "video": A, "t": t, "yes": True})
    before = files(arch)
    ref = edits.KINDS["counter"].entries((arch / counters.FILE).read_text())[0]
    with pytest.raises(Refused, match="10 answers go with it"):
        desk.counting.counter({"ref": ref, "away": True})
    r = desk.counting.counter({"ref": ref, "away": True, "sure": True})
    assert r["counters"] == [] and not (arch / counters.FILE).exists()
    log = json.loads((arch / edits.LOG).read_text())         # as an older desk wrote it for a long file: taken back entry by entry
    log["changes"][-1]["files"][0]["before"] = False
    (arch / edits.LOG).write_text(json.dumps(log))
    desk.undo({"ids": [r["saved"]]})
    have, was = (tuple(map(sorted, map(list, counters.parse(t)[1:]))) for t in ((arch / counters.FILE).read_text(), before[str(counters.FILE)].decode()))
    assert have == was and desk.counting.list()["counters"][0]["n"] == 10


@pytest.mark.parametrize("sql", ["UPDATE videos SET cuts=~[[0, 30]]~ WHERE id=1", "UPDATE videos SET off_site=1 WHERE id=1", "UPDATE videos SET stream_date=~2099-01-01~ WHERE id=1"])
def test_a_confirmed_one_is_hidden_with_its_minute(desk, arch, sql):  # noqa: F811
    c = make(desk, every=False, words=[])
    desk.counting.count({"id": c["id"], "video": A, "t": 10, "yes": True})
    desk.counting.count({"id": c["id"], "video": C, "t": 10, "yes": True})
    conn = db.connect(arch / "archive.db")
    counters.apply(conn, arch)
    assert counters.build(conn)[0]["n"] == 2
    conn.execute(sql.replace("~", "\x27"))
    conn.commit()
    waiting = {v for (v,) in conn.execute("SELECT id FROM videos WHERE stream_date > ~2098~".replace("~", "\x27"))}
    (c,) = counters.build(conn, waiting)
    conn.close()
    assert c["n"] == 1 and c["at"] == [[3, 10]] and c["trips"]["1"][0] == 1


@pytest.mark.parametrize("words", [["bear", "hello"], ["hello again", "old bear", "a bear", "the bear", "bear"]])
def test_what_is_said_counts_only_in_streams_that_show(desk, arch, words):  # noqa: F811
    make(desk, words=words)
    settled(desk)
    conn = db.connect(arch / "archive.db")
    (was,) = counters.build(conn)
    (fresh,) = counters.build(conn, {1})
    assert fresh["n"] == was["n"] and was["trips"]["1"][0] - fresh["trips"]["1"][0] == was["trips"]["1"][1][1][1] > 0, "a trip leaves the fresh one out"
    conn.execute("UPDATE videos SET off_site=1 WHERE id=1")
    conn.commit()
    (c,) = counters.build(conn)
    conn.close()
    assert c["n"] == was["n"] - was["trips"]["1"][1][1][1] == desk.counting.list()["counters"][0]["n"] and c["trips"]["1"] == fresh["trips"]["1"]


def test_a_stream_that_left_the_trip_counts_there_no_more(desk, arch):  # noqa: F811
    c = make(desk, words=[], every=False, trip="trip1")
    for yid in (A, C):
        desk.counting.count({"id": c["id"], "video": yid, "t": 5, "yes": True})
    assert on_site(arch)["Cats petted"]["n"] == 2
    path = arch / "data/collections/trip1.toml"
    path.write_text(path.read_text().replace(A, B))
    assert on_site(arch)["Cats petted"]["at"] == [[3, 5]]


def test_a_minute_that_is_cut_can_not_be_counted(desk, arch):  # noqa: F811
    c = make(desk, words=[], every=False)
    (arch / "data/overrides.toml").write_text(f"[videos.{A}]\ncut = [\"0:09-0:20\"]\n")
    exported(arch)
    with pytest.raises(Refused, match="taken out of the site"):
        desk.counting.count({"id": c["id"], "video": A, "t": 12, "yes": True})
    assert desk.counting.count({"id": c["id"], "video": A, "t": 30, "yes": True})["saved"]


def test_a_blocked_word_and_a_cut_minute_are_in_no_number(desk, arch):  # noqa: F811
    make(desk, words=["bear", "hello"])
    make(desk, name="The bear", words=["bear world"])
    (arch / "data/overrides.toml").write_text(f"blocked_words = [\"bear\"]\n[videos.{A}]\ncut = [\"0:09-0:20\"]\n")
    site = on_site(arch)
    assert site["Cats petted"]["n"] == 1 and site["Cats petted"]["q"] == "hello" and "The bear" not in site and "The" not in site


def test_only_the_streams_of_its_trip(desk, arch):  # noqa: F811
    assert make(desk, trip="trip1")["n"] == 1, "one bear is in no trip"
    c = on_site(arch)["Cats petted"]
    assert (c["n"], c["trip"], list(c["trips"])) == (1, 1, ["1"])
    c = make(desk, name="Two", trip="trip1", every=False)
    assert [p["video"] for p in (settled(desk), desk.counting.places({"id": c["id"]}))[1]["list"]] == [C]
    with pytest.raises(Refused, match="not part of the trip"):
        desk.counting.count({"id": c["id"], "video": B, "t": 1, "yes": True})
    assert [x["id"] for x in desk.subs(B)["counters"]] == [] and [x["id"] for x in desk.subs(A)["counters"]] == [c["id"]]


@pytest.mark.parametrize("more, why", [
    ({"name": " "}, "one line"), ({"name": "x" * 81}, "at most 80"), ({"words": []}, "name the words"), ({"words": ["?!"]}, "no word in it"),
    ({"words": [f"w{i}" for i in range(21)]}, "At most 20"), ({"trip": "nowhere"}, "no such trip"), ({"ref": {"id": "x"}}, "changed since")])
def test_a_counter_that_can_not_be_is_refused(desk, arch, more, why):  # noqa: F811
    before = files(arch)
    with pytest.raises(Refused, match=why):
        make(desk, **more)
    assert files(arch) == before


@pytest.mark.parametrize("text, says", [
    ("[[counter]]\nid = \"A b\"", "counter 1: id is a short name"), ("[[counter]]\nid = \"a\"", "needs a name"),
    ("[[counter]]\nid = \"a\"\nname = \"A\"\nevery = true", "needs words"), ("[[counter]]\nid = \"a\"\nname = \"A\"\nwords = [\"?\"]", "words look like"),
    ("[[counter]]\nid = \"a\"\nname = \"A\"\n" * 2, "two counters"), ("[[count]]\ncounter = \"a\"", "no counter ~a~"),
    ("[[counter]]\nid = \"a\"\nname = \"A\"\n[[count]]\ncounter = \"a\"\nvideo = \"AAAAAAAAAAA\"\nt = \"soon\"", "count 1: a time looks like"),
    ("[[counter]]\nid = \"a\"\nname = \"A\"\nshow = 1", "show is true or false"), ("[[counters]]", "unknown section")])
def test_a_broken_file_says_where_and_the_last_good_one_holds(desk, arch, capsys, text, says):  # noqa: F811
    make(desk)
    exported(arch)
    (arch / counters.FILE).write_text(text)
    capsys.readouterr()
    assert on_site(arch)["Cats petted"]["n"] == 2 and says.replace("~", "\x27") in capsys.readouterr().err.replace("\n", " ")
    assert any(w["key"] == "broken" and "counters.toml" in w["head"] for w in desk.state()["waiting"])
    with pytest.raises(Refused, match="Correct it by hand first"):
        desk.counting.list()
    assert desk.subs(A)["counters"] == [], "the subtitles work without it"


def test_words_that_change_while_they_are_read_are_read_again(desk, arch, monkeypatch):  # noqa: F811
    make(desk, words=["bear"], show=False)
    conn, cfg, real = db.connect(arch / "archive.db"), archive.load_config(arch / "vodlore.toml"), counters.occurrences

    def slow(words, q):                      # an index comes in between, and does not wait for the reader
        tomorrow(arch, (1, "nothing"))
        with contextlib.closing(db.connect(arch / "archive.db")) as other:
            other.execute("PRAGMA busy_timeout=0")
            indexer.index(other, cfg, arch)
        return real(words, q)
    monkeypatch.setattr(counters, "occurrences", slow)
    counters.read_streams(conn, ["hello again"])
    assert counters.said(conn, ["hello again"]) == {} and counters.unread(conn, ["hello again"]) == []
    conn.close()


def test_the_index_waits_for_the_desk_and_does_not_fail(desk, arch, monkeypatch):  # noqa: F811
    conn, cfg, real = db.connect(arch / "archive.db"), archive.load_config(arch / "vodlore.toml"), indexer._word_ids

    def found(*a):                           # what a reader of the desk writes in the middle of it has to wait
        with contextlib.closing(sqlite3.connect(arch / "archive.db")) as other, pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("PRAGMA busy_timeout=0")
            other.execute("INSERT INTO counted VALUES ('x', 2, '[]')")
        return real(*a)
    monkeypatch.setattr(indexer, "_word_ids", found)
    tomorrow(arch, (1, "nothing"))
    assert indexer.index(conn, cfg, arch) == 1
    conn.close()


# --- challenges ---------------------------------------------------------------------------------

BIKE = {"trip": "trip1", "title": "500 km by bicycle", "status": "open", "have": 470, "of": 500, "unit": "km", "note": "Too windy.",
        "link": f"https://youtu.be/{A}?t=1h0m0s"}


def test_a_challenge_is_written_changed_in_its_place_and_taken_back(desk, arch):  # noqa: F811
    (arch / recap.FILE).parent.mkdir(parents=True, exist_ok=True)
    (arch / recap.FILE).write_text("# mine\n[[words]]\ntrip = \"trip1\"\nwords = [\"bear\"]\n\n[[challenge]]\ntrip = \"trip1\"   # the short one\ntitle = \"Eat a bug\"\nstatus = \"done\"\n")
    before = files(arch)
    with pytest.raises(Refused, match="only 1:00:00 long"):
        desk.counting.challenge(BIKE)
    r = desk.counting.challenge(BIKE | {"link": f"https://youtu.be/{A}?t=62"})
    assert [(c["title"], c["in"], c.get("t")) for c in r["challenges"]] == [("Eat a bug", "Trip One", None), ("500 km by bicycle", "Trip One", "0:01:02")]
    r = desk.counting.challenge({**r["challenges"][0], "status": "failed", "have": "", "of": None})
    text = (arch / recap.FILE).read_text()
    assert "trip = \"trip1\"   # the short one\ntitle = \"Eat a bug\"\nstatus = \"failed\"\n" in text and text.startswith("# mine\n")
    shown = json.loads(exported(arch)["recap.json"])["1"]["challenges"]
    assert [(c["title"], c["status"]) for c in shown] == [("Eat a bug", "failed"), ("500 km by bicycle", "open")] and shown[1]["have"] == 470
    r = desk.counting.challenge({"ref": r["challenges"][0]["ref"], "away": True})
    assert len(r["challenges"]) == 1
    desk.undo({"ids": [i["id"] for i in desk.edits.log()]})
    assert files(arch) == before


@pytest.mark.parametrize("more, field", [
    ({"title": ""}, "name"), ({"status": "maybe"}, "challenge-status"), ({"of": None}, "challenge-of"), ({"have": -1}, "challenge-have"), ({"of": 0}, "challenge-of"),
    ({"trip": "nowhere"}, "challenge-trip"), ({"link": "https://example.org"}, "challenge-link"), ({"link": f"https://youtu.be/{B}?t=1"}, "challenge-link"),
    ({"unit": "x" * 41}, "challenge-unit")])
def test_a_challenge_that_can_not_be_is_refused(desk, arch, more, field):  # noqa: F811
    with pytest.raises(Refused) as e:
        desk.counting.challenge(BIKE | {"link": ""} | more)
    assert e.value.field == field and not (arch / recap.FILE).exists()


# --- from a helper ------------------------------------------------------------------------------

COUNT = {"kind": "count", "video": A, "t": 700, "counter": "cats-petted"}
DARE = {"kind": "challenge", "trip": "trip1", "title": "Eat a bug", "status": "done", "have": 3, "of": 5, "unit": "bugs", "video": A, "t": 12}


def test_a_helper_counts_and_writes_a_challenge(desk, arch):  # noqa: F811
    make(desk, every=False, words=[])
    send(desk, COUNT, DARE | {"note": "at the market"})
    shown = {c["tag"]: c for f in desk.inbox.list()["files"] for c in f["changes"]}
    assert shown["Count"]["before"] == [["Cats petted: 0", False]] and shown["Count"]["after"] == [["Cats petted: 1", True]]
    assert shown["Challenge"]["after"] == [["Eat a bug", True], [", done, 3 of 5 bugs", False]] and shown["Challenge"]["where"] == "Trip One, day 1"
    for tag in ("Count", "Challenge"):
        desk.inbox.accept({"key": keys(desk)[tag]})
    assert desk.inbox.list()["answers"][0]["text"].splitlines()[-2:] == ["- one more for \"Cats petted\"", "- the challenge \"Eat a bug\""]
    pages = exported(arch)
    (one,), ((cid, *rest),) = json.loads(pages["counters.json"]), json.loads(pages["meta.json"])["counters"]
    assert one["at"] == [[1, 700]] and rest == ["Cats petted", None] and one["id"] == cid
    send(desk, COUNT | {"t": 2000, "counter": cid}, name="new.json")                # a helper has the id of the site
    desk.inbox.accept({"key": keys(desk)["Count"]})
    assert "one more for \"Cats petted\"" in desk.inbox.list()["answers"][0]["text"]
    assert json.loads(pages["recap.json"])["1"]["challenges"] == [{"title": "Eat a bug", "status": "done", "have": 3, "of": 5, "unit": "bugs", "v": 1, "t": 12}]
    send(desk, COUNT | {"t": 730}, DARE | {"status": "failed"}, name="b.json")
    why = {c["tag"]: c["why"] for f in desk.inbox.list()["files"] for c in f["changes"]}
    assert "counted already" in why["Count"] and "of this name already" in why["Challenge"]


def test_a_challenge_of_no_trip_from_the_desk_and_from_a_helper(desk, arch):  # noqa: F811
    r = desk.counting.challenge(BIKE | {"trip": "", "title": "100 countries", "link": ""})
    assert [(c["title"], c["trip"], c["in"]) for c in r["challenges"]] == [("100 countries", "", "no trip")]
    r = desk.counting.challenge({**r["challenges"][0], "link": f"https://youtu.be/{B}?t=1"})          # a stream of no trip
    assert "trip" not in r["challenges"][0]["ref"] and r["challenges"][0]["video"] == B
    with pytest.raises(Refused, match="no such stream"):
        desk.counting.challenge(BIKE | {"trip": "", "link": "https://youtu.be/zzzzzzzzzzz?t=1"})
    send(desk, DARE | {"trip": "0", "video": None, "t": None})
    (found,) = [c for f in desk.inbox.list()["files"] for c in f["changes"]]
    assert found["where"] == "no trip, for everything"
    desk.inbox.accept({"key": found["key"]})
    pages = exported(arch)
    assert [c["title"] for c in json.loads(pages["recap.json"])["0"]["challenges"]] == ["100 countries", "Eat a bug"]
    assert json.loads(pages["meta.json"])["recap"] == 1 and not (arch / "site/data/chapters/0.json").exists(), "it is no trip with a page"
    send(desk, DARE | {"trip": "0", "status": "failed", "video": None, "t": None}, name="b.json")
    assert "of this name already" in desk.inbox.list()["files"][0]["changes"][0]["why"]


def test_the_id_of_a_counter_does_not_tell_its_name(desk, arch):  # noqa: F811
    make(desk, name="Jane Doe laughs", every=False, words=[])
    send(desk, COUNT | {"counter": "jane-doe-laughs"})
    desk.inbox.accept({"key": keys(desk)["Count"]})
    (arch / "data/overrides.toml").write_text("blocked_words = [\"Jane Doe\"]\n", encoding="utf-8")
    pages = exported(arch)
    assert not [p for p, text in pages.items() if "jane" in (p + text).lower() or "doe-" in (p + text).lower()]
    assert [(c["name"], c["n"]) for c in json.loads(pages["counters.json"])] == [("laughs", 1)]
    assert "- one more for \"laughs\"" in desk.inbox.list()["answers"][0]["text"], "nor does the answer to the helper"


def test_a_counter_that_is_not_shown_is_not_named_to_a_helper(desk, arch):  # noqa: F811
    make(desk, name="Rude words", every=False, words=[], show=False)
    send(desk, COUNT | {"counter": "rude-words"})
    desk.inbox.accept({"key": keys(desk)["Count"]})
    text = desk.inbox.list()["answers"][0]["text"]
    assert "- one more for \"a counter\"" in text and "Rude" not in text


@pytest.mark.parametrize("change, why", [
    (COUNT | {"counter": "gone"}, "no such counter"), (COUNT | {"t": 5000}, "not that long"), (DARE | {"trip": "gone"}, "no such trip"),
    (DARE | {"video": B}, "not part of the trip")])
def test_what_does_not_fit_can_only_be_refused(desk, change, why):  # noqa: F811
    make(desk, every=False, words=[])
    send(desk, change)
    ((c,),) = [f["changes"] for f in desk.inbox.list()["files"]]
    assert why in c["why"]
    with pytest.raises(Refused, match=why):
        desk.inbox.accept({"key": c["key"]})


@pytest.mark.parametrize("bad", [COUNT | {"counter": "../x"}, COUNT | {"t": -1}, DARE | {"of": None}, DARE | {"of": 0}, DARE | {"status": "won"},
                                 DARE | {"video": None}, DARE | {"unit": None}, DARE | {"trip": "A/b"}, DARE | {"note2": "x"}])
def test_a_file_that_no_site_writes_is_refused_whole(desk, bad):  # noqa: F811
    with pytest.raises(Refused, match="Nothing was changed"):
        send(desk, COUNT, bad)


def test_a_reader_that_ends_during_the_answer_is_asked_again(desk):  # noqa: F811
    """The page asks until nothing runs. Told "nothing runs" beside numbers from before the end, it
    showed them for good: "Look at 0 places"."""
    class Ending:                                    # alive when the answer begins, gone when it is sent
        asked = 0

        def is_alive(self):
            self.asked += 1
            return self.asked == 1

        def join(self):
            pass
    desk.counting.reader.thread = Ending()
    said = desk.counting.counter({"name": "Cats petted", "words": ["bear"], "every": False, "show": False})
    assert said["counters"][-1]["unread"] and said["reading"]["runs"]
    said = settled(desk)
    assert not said["counters"][-1]["unread"] and not said["reading"]["runs"] and said["counters"][-1]["open"]
