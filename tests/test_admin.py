"""The admin`s desk without a browser (T-070 to T-072): what it writes, what it refuses, and that
every change is taken back byte for byte (D-129)."""

import datetime
import http.client
import json
import os
import sys
import threading
import time

import pytest

from tests.helpers import A, B, C, in_towns, seed_archive
from tests.test_geo import TRIP_GPX
from vodlore import admin, archive, db, edits, export, fixes, geo, indexer, nights, search, settle, sounds
from vodlore.door import Refused


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    tdir = root / geo.DIR / "trip1"
    tdir.mkdir(parents=True)
    (tdir / "route.gpx").write_text(TRIP_GPX.format(end="16.2"), encoding="utf-8")
    (tdir / "anchors.csv").write_text(f"lat,lng,youtube_id,timestamp,label\n48.0,16.15,{A},10:00,Camp\n", encoding="utf-8")
    geo.import_all(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    conn.close()
    return root


@pytest.fixture
def desk(arch):
    d = admin.Desk(arch)
    yield d
    d.close()


def files(root):
    """Every file that a person or the desk may write, without the database and the site."""
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and "site/" not in str(p) and not p.name.startswith(("archive.db", ".lock", ".vodlore")) and p.name != "desk.json"}


def line_of(desk, yid, text):
    s = desk.subs(yid)
    line = next(x for x in s["lines"] if text in x["was"])
    return {"video": yid, "rev": s["rev"], "from": line["from"], "to": line["to"]}


def pages(root, *steps):
    """What the button does, in this process."""
    conn, cfg = db.connect(root / "archive.db"), archive.load_config(root / "vodlore.toml")
    for step in steps or ("index", "export"):
        (indexer.index if step == "index" else export.export)(conn, cfg, root)
    conn.close()


# --- subtitles ------------------------------------------------------------------------------

def test_a_line_is_corrected_and_taken_back_byte_for_byte(desk, arch):
    before = files(arch)
    s = desk.fix(line_of(desk, A, "hello world") | {"text": "hello Bonn"})
    assert s["lines"][0]["now"].startswith("hello Bonn") and s["fixes"] == 1
    assert (arch / f"data/fixes/{A}.toml").read_text(encoding="utf-8").endswith("[[fix]]\nat = \"0:00:01\"\nwas = \"world\"\nnow = \"Bonn\"\n")
    state = desk.state()
    assert [d["what"] for d in state["done"]] == ["Subtitle: \"world\" is now \"Bonn\", in t-AA"] and len(state["pending"]) == 1
    state = desk.undo({"ids": [s["saved"]]})
    assert files(arch) == before and state["done"] == [] and state["pending"] == []


def test_a_line_typed_back_to_what_the_captions_say_needs_no_fix(desk, arch):
    desk.fix(line_of(desk, A, "hello world") | {"text": "goodbye world"})
    s = desk.fix(line_of(desk, A, "hello world") | {"text": "hello world"})
    assert s["fixes"] == 0 and "now" not in s["lines"][0]
    assert desk.fix(line_of(desk, A, "hello world") | {"text": "hello world"})["saved"] is None, "nothing to write"


def test_the_same_line_is_corrected_twice_and_comments_stay(desk, arch):
    p = fixes.path_of(arch, A)
    p.parent.mkdir()
    p.write_text("# mine\n[[fix]]\nat = \"0:10\"   # again\nwas = \"again\"\nnow = \"a gain\"\n\n# the end\n", encoding="utf-8")
    old = p.read_bytes()
    first = desk.fix(line_of(desk, A, "hello world") | {"text": "hello Bohn"})["saved"]
    desk.fix(line_of(desk, A, "hello world") | {"text": "hello Bonn"})
    text = p.read_text(encoding="utf-8")
    assert "Bohn" not in text and text.count("[[fix]]") == 2 and "# mine\n" in text and "# again" in text and "# the end" in text
    with pytest.raises(Refused, match="something newer stands in its place"):
        desk.undo({"ids": [first]})
    desk.undo({"ids": [d["id"] for d in desk.state()["done"]]})
    assert p.read_bytes() == old


def test_a_page_that_is_old_writes_nothing(desk, arch):
    asked = line_of(desk, A, "hello world")
    p = fixes.path_of(arch, A)
    p.parent.mkdir()
    p.write_text("[[fix]]\nat = \"0:10\"\nwas = \"again\"\nnow = \"a gain\"\n", encoding="utf-8")
    with pytest.raises(Refused) as e:
        desk.fix(asked | {"text": "hello Bonn"})
    assert e.value.status == 409 and e.value.ask == "reload" and "Bonn" not in p.read_text(encoding="utf-8")


@pytest.mark.parametrize("wrong", [{"video": "../../etc/pas"}, {"from": 0, "to": 9999}, {"from": 1, "to": 1}, {"text": 5}, {"text": "x" * 401},
                                   {"from": True}, {"from": "0"}])
def test_a_question_that_no_page_asks_is_refused(desk, arch, wrong):
    before = files(arch)
    with pytest.raises(Refused):
        desk.fix(line_of(desk, A, "hello world") | {"text": "hello Bonn"} | wrong)
    assert files(arch) == before


def test_the_same_mistake_everywhere_is_one_change(desk, arch):
    before = files(arch)
    asked = line_of(desk, A, "hello world") | {"text": "hello Welt"}
    (f,) = desk.elsewhere(asked)["list"]
    assert (f["was"], f["now"], f["streams"], f["times"]) == ("world", "Welt", 2, 2) and {x["video"] for x in f["first"]} == {A, B}
    r = desk.everywhere({"was": "world", "now": "Welt"})
    assert (r["times"], r["streams"]) == (2, 2) and len(desk.state()["done"]) == 1
    pages(arch)
    conn = db.connect(arch / "archive.db")
    assert search.candidates(conn, "welt") == {1, 2} and not search.candidates(conn, "world")
    conn.close()
    desk.undo({"ids": [r["saved"]]})
    assert files(arch) == before
    assert len(desk.state()["pending"]) == 1, "the site still shows it: taking it back is a change too"
    pages(arch)
    assert desk.state()["pending"] == []


def test_a_missing_word_is_no_mistake_of_other_places(desk):
    assert desk.elsewhere(line_of(desk, A, "hello world") | {"text": "hello whole world"})["list"] == []


def test_a_change_waits_until_index_and_export_ran_after_it(desk, arch):
    desk.fix(line_of(desk, A, "hello world") | {"text": "hello Bonn"})
    pages(arch, "export")
    assert len(desk.state()["pending"]) == 1, "an export alone does not read the corrections"
    pages(arch, "index")
    assert len(desk.state()["pending"]) == 1
    pages(arch, "export")
    assert desk.state()["pending"] == []


# --- the map --------------------------------------------------------------------------------

def day_of(trip, day):
    return next(d for d in trip["days"] if d["day"] == day)


def test_a_drawn_day_replaces_the_line_of_the_files_and_goes_again(desk, arch):
    before = files(arch)
    was = desk.trip("trip1")
    assert day_of(was, 1)["by"] == "file"
    t = desk.day({"trip": "trip1", "day": 1, "line": [[16.0, 48.0], [16.0, 48.1]]})
    assert day_of(t, 1)["by"] == "hand" and day_of(t, 1)["km"] == pytest.approx(11.1, abs=0.1)
    assert t["lines"][1] == [[[16.0, 48.0], [16.0, 48.1]]] and t["note"] is None
    assert day_of(t, 1)["seen"] < day_of(t, 1)["km"], "both ends are nights"
    pages(arch, "export")
    out = json.loads((arch / "site/data/geo/trip1/routes.geojson").read_text(encoding="utf-8"))
    assert "16.1" not in json.dumps([f for f in out["features"] if f["properties"]["day"] == 1])
    t = desk.day({"trip": "trip1", "day": 1, "line": None})
    assert day_of(t, 1) == day_of(was, 1)
    desk.undo({"ids": [d["id"] for d in desk.state()["done"]]})
    assert files(arch) == before


@pytest.mark.parametrize("line", [[[16.0, 48.0]], [[16.0, 48.0], [16.0, 95.0]], [[16.0, 48.0], [16.0]], [[16.0, 48.0], "x"], "x",
                                  [[16.0, 48.0], [True, 1]], [[0.0, 0.0]] * 5001])
def test_a_line_that_is_none_is_refused(desk, arch, line):
    before = files(arch)
    with pytest.raises(Refused):
        desk.day({"trip": "trip1", "day": 1, "line": line})
    assert files(arch) == before


def place(trip, name):
    return next((p for p in trip["places"] if p["name"] == name), None)


def test_a_place_is_moved_with_its_moments_hidden_and_shown_again(desk, arch):
    before = files(arch)
    t = desk.trip("trip1")
    camp = place(t, "Camp")
    assert camp["moments"] == 1 and not camp["changed"]
    t = desk.place({"trip": "trip1", "do": "save", "ref": camp["ref"], "name": "Camp by the lake", "lat": 48.02, "lng": 16.16})
    moved = place(t, "Camp by the lake")
    assert (moved["lat"], moved["lng"], moved["moments"], moved["changed"]) == (48.02, 16.16, 1, True) and place(t, "Camp") is None
    t = desk.place({"trip": "trip1", "do": "save", "ref": moved["ref"], "name": "Camp", "lat": 48.03, "lng": 16.16})
    assert place(t, "Camp")["lat"] == 48.03, "changed twice, still one block"
    assert (arch / "data/geo/trip1/by-hand.toml").read_text(encoding="utf-8").count("[[place]]") == 1
    t = desk.place({"trip": "trip1", "do": "hide", "ref": place(t, "Camp")["ref"]})
    assert place(t, "Camp") is None and [h["of"] for h in t["hidden"]] == ["Camp"]
    t = desk.place({"trip": "trip1", "do": "back", "ref": {k: t["hidden"][0][k] for k in ("of", "at")}})
    assert place(t, "Camp") == camp
    t = desk.place({"trip": "trip1", "do": "add", "ref": None, "name": "Ferry", "lat": 48.0, "lng": 16.1})
    t = desk.place({"trip": "trip1", "do": "away", "ref": place(t, "Ferry")["ref"]})
    assert place(t, "Ferry") is None
    desk.undo({"ids": [d["id"] for d in desk.state()["done"]]})
    assert files(arch) == before


def test_whether_somebody_slept_at_a_place_is_said_and_taken_back(desk, arch):
    """A camp on a route is far from both its ends, so it shows until a person says more."""
    before = files(arch)
    camp = place(desk.trip("trip1"), "Camp")
    assert (camp["bed"], camp["told"], camp["seen"]) == (None, False, True)
    t = desk.place({"trip": "trip1", "do": "slept", "ref": camp["ref"]})
    camp = place(t, "Camp")
    assert (camp["bed"], camp["told"], camp["seen"]) == (True, True, False) and "bed = true" in (arch / "data/geo/trip1/by-hand.toml").read_text()
    t = desk.place({"trip": "trip1", "do": "save", "ref": camp["ref"], "name": "Camp by the lake", "lat": 48.02, "lng": 16.16})
    assert place(t, "Camp by the lake")["bed"] is True, "moved, and still a bed"
    t = desk.place({"trip": "trip1", "do": "awake", "ref": camp["ref"]})
    assert place(t, "Camp by the lake")["bed"] is False
    t = desk.place({"trip": "trip1", "do": "add", "ref": None, "name": "Ferry", "lat": 48.3, "lng": 16.1})
    assert place(t, "Ferry")["seen"] and not place(desk.place({"trip": "trip1", "do": "slept", "ref": place(t, "Ferry")["ref"]}), "Ferry")["seen"]
    with pytest.raises(Refused):
        desk.place({"trip": "trip1", "do": "slept", "ref": None})
    said = [d["what"] for d in desk.state()["done"]]
    assert any(w.startswith("Nobody slept at Camp by the lake") for w in said) and any(w.startswith("Somebody slept at Ferry") for w in said)
    desk.undo({"ids": [d["id"] for d in desk.state()["done"]]})
    assert files(arch) == before


def test_changes_are_taken_back_one_by_one_in_any_order(desk, arch):
    t = desk.place({"trip": "trip1", "do": "add", "ref": None, "name": "Ferry", "lat": 48.0, "lng": 16.1})
    first = t["saved"]
    t = desk.place({"trip": "trip1", "do": "add", "ref": None, "name": "Bridge", "lat": 48.0, "lng": 16.12})
    desk.undo({"ids": [first]})
    t = desk.trip("trip1")
    assert place(t, "Bridge") and not place(t, "Ferry")
    desk.undo({"ids": [d["id"] for d in desk.state()["done"]]})
    assert not (arch / "data/geo/trip1/by-hand.toml").exists()


def test_a_private_place_hides_and_needs_a_second_yes_to_go(desk, arch):
    t = desk.private({"trip": "trip1", "name": "home", "lat": 48.0, "lng": 16.1, "km": 1.5})
    assert (arch / nights.FILE).stat().st_mode & 0o777 == 0o600
    assert day_of(t, 1)["seen"] < day_of(desk.trip("trip1"), 1)["km"] - 2 and len(t["private"]) == 1
    ref = t["private"][0]["ref"]
    with pytest.raises(Refused) as e:
        desk.private({"trip": "trip1", "ref": ref})
    assert e.value.ask == "Take the private place away"
    t = desk.private({"trip": "trip1", "ref": ref, "sure": True})
    assert t["private"] == []
    done = " ".join(d["what"] for d in desk.state()["done"])
    assert "home" not in done and "48" not in done, "the list of today names no private place"


def test_a_trip_that_is_not_there(desk):
    for call in (lambda: desk.trip("nowhere"), lambda: desk.day({"trip": "nowhere", "day": 1, "line": [[1, 1], [2, 2]]}),
                 lambda: desk.day({"trip": None, "day": 1, "line": None})):
        with pytest.raises(Refused, match="no trip"):
            call()


# --- what waits -----------------------------------------------------------------------------

def rows(desk):
    return {w["key"]: w for w in desk.state()["waiting"]}


def test_new_streams_are_named_with_the_trip_they_follow(desk, arch):
    today = datetime.date.today()
    conn = db.connect(arch / "archive.db")
    conn.execute("UPDATE videos SET stream_date=? WHERE youtube_id IN (?,?)", ((today - datetime.timedelta(days=5)).isoformat(), A, C))
    conn.execute("UPDATE videos SET stream_date=? WHERE youtube_id=?", ((today - datetime.timedelta(days=3)).isoformat(), B))
    conn.commit()
    conn.close()
    row = rows(desk)["new"]
    assert row["head"] == "1 new stream belongs to no trip yet" and "1 of them began on days that belong to Trip One" in row["text"]
    assert row["go"] == "#streams"


def test_the_list_of_what_waits_has_no_old_stream_that_stays_hidden(desk, arch):
    """D-196: with two thousand of them nobody would find the one that is new."""
    today, conn = datetime.date.today(), db.connect(arch / "archive.db")
    for yid, days in ((A, 200), (B, 100), (C, 1)):
        (arch / f"data/subs/{yid}.{'ko' if yid == C else 'en'}.srt").write_text("1\n00:20:00,000 --> 00:20:02,000\nour hotel\n", encoding="utf-8")
        conn.execute("UPDATE videos SET stream_date=?, index_dirty=1 WHERE youtube_id=?", ((today - datetime.timedelta(days=days)).isoformat(), yid))
    conn.commit()

    def look(*towns):
        in_towns(arch, *towns)
        settle.corrections(conn, archive.load_config(arch / "vodlore.toml"), arch)
        pages(arch, "index")
        state = desk.state()
        rule = next(p for p in state["protected"] if p["name"].startswith("Hotels of towns"))
        return next(w for w in state["waiting"] if w["key"] == "held"), rule
    row, rule = look(("Oslo", 59.9, 10.7, A, B))
    assert row["head"] == "Minutes of 2 new streams wait" and {x["video"] for x in row["list"]} == {A, C}, "A is part of a trip that goes on"
    assert all("which stay hidden" in x["text"] for x in row["list"])
    assert rule["on"] and rule["text"] == "3 streams, 1 of them because no town is written down"
    row, rule = look(("Oslo", 59.9, 10.7, A), ("Bergen", 60.4, 5.3, B), ("Alta", 70.0, 23.3, C))
    assert "wait until" in row["head"] and rule["text"] == "0 streams"
    (arch / "vodlore.toml").write_text("[site]\nhold_returns = false\n", encoding="utf-8")
    assert not look(("Oslo", 59.9, 10.7, A, B))[1]["on"]
    conn.close()


def test_what_fits_no_more_is_named_and_forgotten(desk, arch):
    p = fixes.path_of(arch, A)
    p.parent.mkdir()
    p.write_text("[[fix]]\nat = \"0:01\"\nwas = \"goodbye\"\nnow = \"hello\"\n", encoding="utf-8")
    pages(arch, "index")
    row = rows(desk)["lost"]
    assert row["head"] == "1 correction does not fit any more" and row["list"][0]["text"] == "\"goodbye\" was \"hello\""
    desk.forget({"video": A, **row["list"][0]["forget"]})
    assert not p.exists()
    pages(arch, "index")
    assert "lost" not in rows(desk)


def test_a_broken_file_of_the_operator_is_named(desk, arch):
    (arch / "data/overrides.toml").write_text("[videos", encoding="utf-8")
    assert rows(desk)["broken"]["head"] == "data/overrides.toml is not read"


def test_somebody_asks_to_keep_something_out(desk, arch):
    conn = db.connect(arch / "archive.db")
    (arch / f"data/subs/{B}.en.srt").write_text("1\n00:05:00,000 --> 00:05:02,000\nplease delete the VOD\n", encoding="utf-8")
    conn.execute("UPDATE videos SET index_dirty=1 WHERE youtube_id=?", (B,))
    conn.commit()
    conn.close()
    pages(arch)
    before = files(arch)
    (a,) = desk.asked()["list"]
    state = desk.cut({"video": B, "from": a["from"], "to": a["to"]})
    assert state["done"][0]["what"].startswith("Taken out: ")
    assert desk.asked()["list"] == [], "answered, though the site does not know it yet"
    desk.undo({"ids": [state["done"][0]["id"]]})
    assert files(arch) == before
    assert desk.leave({"video": B, "from": a["from"]})["list"] == [] and desk.asked()["of"] == 0, "remembered"


def test_what_is_switched_off_is_said(desk, arch):
    assert all(p["on"] for p in desk.state()["protected"][:3])
    (arch / "vodlore.toml").write_text("[site]\nhide_nights = false\n", encoding="utf-8")
    off = desk.state()["protected"][0]
    assert not off["on"] and "none" not in off and "where the streamer slept is on the map" in off["text"]
    (arch / "vodlore.toml").write_text("[site]\nplace_delay_days = 0\n", encoding="utf-8")
    at_once = next(p for p in desk.state()["protected"] if p["name"] == "Places show at once")
    assert not at_once["on"] and at_once["none"], "no tick, and no warning either"


# --- files ----------------------------------------------------------------------------------

def test_a_file_this_page_can_not_change_safely_stays_as_it_is(arch):
    p = fixes.path_of(arch, A)
    p.parent.mkdir()
    text = "fix = [{at = \"0:10\", was = \"again\", now = \"a gain\"}]\n"          # legal TOML, no [[fix]] blocks
    p.write_text(text, encoding="utf-8")
    with pytest.raises(Refused, match="Nothing was changed"):
        edits.Edits(arch).make("x", [("fix", f"data/fixes/{A}.toml", [], [{"at": "0:01", "was": "world", "now": "Bonn"}])])
    assert p.read_text(encoding="utf-8") == text


def test_a_text_that_does_not_hold_what_was_asked_is_not_written(arch, monkeypatch):
    monkeypatch.setattr(edits.KINDS["fix"], "add", lambda text, entry: text + "# lost\\n")
    with pytest.raises(Refused, match="can not change safely"):
        edits.Edits(arch).make("x", [("fix", f"data/fixes/{A}.toml", [], [{"at": "0:01", "was": "world", "now": "Bonn"}])])
    assert not fixes.path_of(arch, A).exists()


def test_words_with_every_sign_come_back_from_the_file(arch):
    e = edits.Edits(arch)
    for now in ("a \"quoted\" word", "back\\slash", "tab\\t", "[[fix]]", "\u00fc\u4e2d", "# no comment", "\u0027\u0027\u0027"):
        entry = {"at": "0:01", "was": "world", "now": now}
        item = e.make("x", [("fix", f"data/fixes/{A}.toml", [], [entry])])
        assert fixes.read(arch, A)[0].now == now
        e.undo([item["id"]])
    assert not fixes.path_of(arch, A).exists()


def test_nothing_is_half_written_when_the_disk_says_no(arch, monkeypatch):
    e = edits.Edits(arch)
    e.make("x", [("fix", f"data/fixes/{A}.toml", [], [{"at": "0:01", "was": "world", "now": "Bonn"}])])
    before, log = files(arch), (arch / edits.LOG).read_bytes()

    def full(fd):
        raise OSError(28, "No space left on device", "x")
    monkeypatch.setattr(edits.os, "fsync", full)
    with pytest.raises(Refused, match="No space left"):
        e.make("y", [("fix", f"data/fixes/{B}.toml", [], [{"at": "0:01", "was": "world", "now": "Bonn"}])])
    assert files(arch) == before and (arch / edits.LOG).read_bytes() == log


# --- the door -------------------------------------------------------------------------------

@pytest.fixture
def opened(arch):
    s = admin.Server(arch).open()
    yield s
    s.shutdown()
    s.server_close()
    s.desk.close()


def call(s, method, path, body=None, key=True, **head):
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10)
    c.request(method, f"/{s.key}/{path}" if key else f"/{path}", body=None if body is None else json.dumps(body),
              headers={"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in head.items()}})
    r = c.getresponse()
    out = r.status, r.read(), dict(r.getheaders())
    c.close()
    return out


def test_only_this_page_gets_an_answer(opened, arch):
    before = files(arch)
    cut = {"video": A, "from": 0, "to": 60}
    assert call(opened, "GET", "state")[0] == 200
    assert call(opened, "GET", "state", key=False)[0] == 404
    assert call(opened, "GET", "state", Host="evil.example")[0] == 421
    assert call(opened, "POST", "cut", cut, Origin="http://evil.example")[0] == 403
    assert call(opened, "POST", "cut", cut, Sec_Fetch_Site="cross-site")[0] == 403
    assert files(arch) == before
    assert call(opened, "POST", "cut", cut)[0] == 200 and files(arch) != before


def test_the_door_gives_only_its_own_files(opened, arch):
    (arch / "data/tiles").mkdir()
    (arch / "data/tiles/world.pmtiles").write_bytes(bytes(range(200)))
    status, body, head = call(opened, "GET", "tiles/world.pmtiles", Range="bytes=10-19")
    assert (status, body, head["Content-Range"]) == (206, bytes(range(10, 20)), "bytes 10-19/200")
    assert call(opened, "GET", "vendor/maplibre-gl.css")[0] == 200
    assert call(opened, "GET", "vendor/fonts/Noto%20Sans%20Medium/0-255.pbf")[0] == 200
    for name in ("vendor/../../vodlore.toml", "vendor/..%2F..%2Fvodlore.toml", "tiles/../../vodlore.toml", "tiles/..pmtiles", "pictures/../../x.jpg",
                 "vodlore.toml", "archive.db", "vendor/", "vendor/README.txt"):
        assert call(opened, "GET", name)[0] == 404, name


def test_the_sound_goes_out_in_pieces_and_a_player_may_hang_up(opened, arch, capsys):
    (arch / sounds.DIR).mkdir(parents=True)
    big = bytes(range(256)) * 40_000                                      # 10 MB, more than a connection holds
    (arch / sounds.DIR / f"{A}.m4a").write_bytes(big)
    status, body, head = call(opened, "GET", f"sound/{A}")
    assert (status, body == big, head["Content-Type"], head["Accept-Ranges"]) == (200, True, "audio/mp4", "bytes")
    status, body, head = call(opened, "GET", f"sound/{A}", Range="bytes=9999990-")
    assert (status, body == big[9_999_990:], head["Content-Range"]) == (206, True, f"bytes 9999990-{len(big) - 1}/{len(big)}")
    c = http.client.HTTPConnection("127.0.0.1", opened.server_port, timeout=10)
    c.request("GET", f"/{opened.key}/sound/{A}", headers={"Range": "bytes=0-"})
    c.getresponse().read(1000)
    c.close()
    assert call(opened, "GET", f"sound/{A}", Range="bytes=0-9")[1] == big[:10] and capsys.readouterr().err == ""
    for name in (f"sound/{B}", "sound/", f"sound/{A}.m4a", "sound/../../vodlore.toml"):
        assert call(opened, "GET", name)[0] == 404, name
    assert "media-src 'self'" in head["Content-Security-Policy"]


def test_a_player_that_reads_nothing_for_long_is_let_go(opened, arch, capsys, monkeypatch):
    (arch / sounds.DIR).mkdir(parents=True)
    (arch / sounds.DIR / f"{A}.m4a").write_bytes(bytes(20_000_000))
    over, pieces = threading.Event(), admin.Handler._pieces

    def watched(self, *args):
        try:
            pieces(self, *args)
        finally:
            over.set()
    monkeypatch.setattr(admin.Handler, "_pieces", watched)
    monkeypatch.setattr(admin.Handler, "timeout", 0.2)
    c = http.client.HTTPConnection("127.0.0.1", opened.server_port, timeout=10)
    c.request("GET", f"/{opened.key}/sound/{A}")
    assert c.getresponse().read(1000) and over.wait(10)
    c.close()
    assert call(opened, "GET", "state")[0] == 200 and capsys.readouterr().err == ""


def test_checked_deletes_the_sound_and_is_remembered(opened, arch):
    (arch / sounds.DIR).mkdir(parents=True)
    (arch / sounds.DIR / f"{A}.webm").write_bytes(b"x" * 1000)
    heard = arch / f"data/heard/{A}.en.srt"
    heard.write_bytes(next((arch / "data/subs").glob(f"{A}.*")).read_bytes())
    conn = db.connect(arch / "archive.db")
    conn.execute("UPDATE videos SET subs_path=? WHERE youtube_id=?", (f"data/heard/{A}.en.srt", A))
    conn.commit()
    conn.close()
    listed = json.loads(call(opened, "GET", "streams?q=")[1])
    assert listed["unchecked"] == 1 and [(s["video"], s["sound"], s["heard"]) for s in listed["check"]] == [(A, True, True)]
    assert json.loads(call(opened, "GET", f"streams?q={A}")[1])["check"] == [], "who looks for one stream gets that one"
    s = json.loads(call(opened, "GET", f"subs/{A}")[1])
    assert (s["heard"], s["sound"], s["checked"]) == (True, True, None)
    s = json.loads(call(opened, "POST", "checked", {"video": A})[1])
    assert (s["sound"], s["freed"]) == (False, 1000) and s["checked"] and sounds.kept(arch) == [] and heard.exists()
    assert json.loads(call(opened, "GET", "streams?q=")[1])["unchecked"] == 0
    assert call(opened, "POST", "checked", {"video": "../../etc/x"})[0] == 400


def test_no_script_from_outside_and_one_frame(opened):
    rules = dict(r.split(" ", 1) for r in call(opened, "GET", "")[2]["Content-Security-Policy"].split("; "))
    assert rules["script-src"] == "\u0027self\u0027" and rules["frame-src"] == "https://www.youtube-nocookie.com" and rules["connect-src"] == "\u0027self\u0027"


def test_putting_it_on_the_site_runs_index_and_export(opened, arch, monkeypatch):
    asked = line_of(opened.desk, A, "hello world")
    assert call(opened, "POST", "fix", asked | {"text": "hello Bonn"})[0] == 200
    assert json.loads(call(opened, "POST", "write", {})[1])["job"]["runs"]
    opened.desk.job.thread.join(60)
    job = json.loads(call(opened, "GET", "job")[1])
    assert job["failed"] is None and not job["runs"]
    assert json.loads(call(opened, "GET", "state")[1])["pending"] == []
    assert list((arch / "site/data/words").glob("bonn*.json"))


def test_a_run_that_fails_is_shown_and_nothing_is_lost(opened, arch):
    opened.desk.fix(line_of(opened.desk, A, "hello world") | {"text": "hello Bonn"})
    with archive.Lock(arch):
        opened.desk.write({})
        opened.desk.job.thread.join(60)
    state = opened.desk.state()
    assert "another" in state["job"]["failed"] and len(state["pending"]) == 1


def test_the_command_ends_when_the_page_is_closed(arch, capsys, monkeypatch):
    made = []
    real = admin.Server
    monkeypatch.setattr(admin, "Server", lambda *a: made.append(real(*a)) or made[0])
    t = threading.Thread(target=lambda: admin.run(arch, browser=False))
    t.start()
    end = time.monotonic() + 10
    while not made and time.monotonic() < end:
        time.sleep(0.01)
    made[0].desk.fix(line_of(made[0].desk, A, "hello world") | {"text": "hello Bonn"})
    assert call(made[0], "POST", "close", {})[0] == 200
    t.join(10)
    assert not t.is_alive()
    said = capsys.readouterr().out
    assert "The desk is closed." in said and "1 change not on the site yet" in said and "vodlore index" in said
    assert sys.modules["vodlore.setup"], "and the wizard was never opened"


def test_an_archive_brings_no_program_of_its_own(tmp_path, monkeypatch):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    (root / "vodlore").mkdir()
    for name in ("vodlore/__init__.py", "vodlore/cli.py", "json.py"):
        (root / name).write_text(f"open({str(tmp_path / 'ran')!r}, 'w').close()")
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTHONPATH", os.environ.get("PYTHONPATH", "").rstrip(":") + ":")          # an empty entry is this folder, too
    job = admin.Job(".")
    job._run()
    assert job.failed is None and (root / "site/data/meta.json").exists() and not (tmp_path / "ran").exists()
