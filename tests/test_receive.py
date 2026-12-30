"""The program on the server (receive.py, T-118) against a made-up Discord: who may do what, and every attempt of
spike S10 (D-161), each of which has to be refused."""

import hashlib
import http.client
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest

from tests.made_up_discord import CLIENT, PEOPLE, SECRET, SERVER, Discord
from vodlore import receive, suggestions

KEY = "the key of the computer of the owner"
SITE = "https://site.example/streams/"
IDEA = {"country": "GE", "name": "Cave town", "what": "600 rooms in a cliff", "links": ["https://example.org/caves"]}
MOMENT = {"kind": "moment", "video": "dQw4w9WgXcQ", "t": 2467, "title": "The goat steals the map", "seconds": 25, "tags": ["goats"]}


def a_file(*changes):
    return json.dumps({"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24", "changes": list(changes or [MOMENT])})


@pytest.fixture
def discord():
    d = Discord()
    yield d
    d.go.set()
    d.shutdown()
    d.server_close()


@pytest.fixture
def server(tmp_path, discord):
    s = start(tmp_path / "data", discord)
    s.first = sync(s)
    yield s
    s.shutdown()
    s.server_close()


def start(home, discord):
    clock = [0.0]
    s = receive.Receiver({"site": SITE, "key": hashlib.sha256(KEY.encode()).hexdigest(), "client": CLIENT, "server": SERVER, "secret": SECRET, "port": 0, "data": str(home)},
                         discord=discord.url, now=lambda: time.time() + clock[0])
    s.clock = clock
    threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
    return s


class Browser:
    """Keeps cookies as a browser does. nginx hands SITE + "send/" to the program."""

    def __init__(self, s, cookies=()):
        self.s, self.cookies = s, dict(cookies)

    def ask(self, method, path, body=None, headers=()):
        c = http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=20)
        head = {"Origin": "https://site.example"} | dict(headers)
        if self.cookies:
            head["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        try:
            c.request(method, path, body if isinstance(body, (str, bytes)) or body is None else json.dumps(body), head)
            r = c.getresponse()
            raw = r.read()
        finally:
            c.close()
        self.set = r.headers.get_all("Set-Cookie") or []
        for line in self.set:
            k, _, v = line.split(";")[0].partition("=")
            self.cookies[k] = v
            if not v:
                del self.cookies[k]
        self.to = r.headers.get("Location")
        return r.status, json.loads(raw or b"null")

    def get(self, path):
        return self.ask("GET", path)

    def post(self, path, body, **headers):
        return self.ask("POST", path, body, headers)

    def begin(self, to="country.html?c=GE"):
        self.get(f"/in?{urlencode({'to': to})}")
        return self.to

    def yes(self, link, person):
        """The page of Discord, in a browser without our cookies -> the way back that it gives."""
        at = urlsplit(link)
        c = http.client.HTTPConnection(at.hostname, at.port, timeout=20)
        c.request("GET", f"{at.path}?{at.query}&{urlencode({'as': person})}")
        to = c.getresponse().headers["Location"]
        c.close()
        assert to.startswith(SITE + "send/")
        return "/" + to.removeprefix(SITE + "send/")

    def login(self, person, to="country.html?c=GE"):
        self.get(self.yes(self.begin(to), person))
        return self


def sync(s, team=("Ana",), ideas=(), countries=("GE", "IS"), got=(), back=(), refused=(), key=KEY, feedback=False):
    status, said = Browser(s).post("/sync", {"team": [[PEOPLE[n]["id"], n] for n in team], "ideas": list(ideas), "countries": list(countries), "got": list(got), "back": list(back), "refused": list(refused), "feedback": feedback}, **{"X-Key": key})
    return said if status == 200 else status


def shown(s):
    """{name: how many want it} of what everybody can see."""
    said = Browser(s).get("/ideas")[1]
    return {i["name"]: said["wants"].get(i["id"], 0) for some in said["ideas"].values() for i in some}


def waiting(s):
    return Browser(s).login("Ana").get("/waiting")[1]


# --- who may do what -----------------------------------------------------------------------------

def test_nothing_is_visible_before_a_yes(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    assert ben.to == SITE + "country.html?c=GE" and ben.post("/send", {"idea": IDEA}) == (200, {"sent": 1})
    assert ben.get("/me")[1]["waiting"] == [IDEA], "the sender sees it"
    for who in (Browser(server), Browser(server).login("Bob")):
        assert "Cave" not in json.dumps([who.get("/ideas"), who.get("/me"), who.get("/waiting")]), "and nobody else does"
    (row,) = ana.get("/waiting")[1]["rows"]
    assert (row["idea"], row["name"], row["is"], row["since"]) == (IDEA, "Ben", "member", "2024-06-01")
    assert ana.post("/answer", {"id": row["id"], "yes": True, "idea": IDEA | {"what": "Without the day"}}) == (200, {})
    said = Browser(server).get("/ideas")[1]
    assert said["ideas"] == {"GE": [{"id": row["id"], "name": "Cave town", "what": "Without the day", "links": IDEA["links"]}]} and row["named"] is False, "nobody asked for a name beside it"
    assert ben.get("/me")[1]["waiting"] == [] and ana.get("/waiting")[1]["rows"] == []


def test_what_is_known_is_not_sent_twice(server):
    first = raw(server, "GET /ideas HTTP/1.1\r\nHost: x\r\n\r\n", whole=True)
    mark = re.search("ETag: (.*)\r", first)[1]
    again = raw(server, f"GET /ideas HTTP/1.1\r\nHost: x\r\nIf-None-Match: {mark}\r\n\r\n", whole=True)
    assert again.startswith("HTTP/1.1 304 ") and again.endswith("\r\n\r\n") and "Content-Length" not in again
    Browser(server).login("Ana").post("/send", {"idea": IDEA})
    assert raw(server, f"GET /ideas HTTP/1.1\r\nHost: x\r\nIf-None-Match: {mark}\r\n\r\n").split()[1] == "200"


def test_a_no_leaves_nothing_and_says_nothing(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/send", {"idea": IDEA})
    (row,) = ana.get("/waiting")[1]["rows"]
    assert ana.post("/answer", {"id": row["id"], "yes": False})[0] == 200
    me = ben.get("/me")[1]
    assert me["waiting"] == [] and "no" not in me and shown(server) == {}
    server.clock[0] = 86_400 + 9
    sync(server)
    assert server.read("SELECT COUNT(*) FROM sent") == [(0,)]


def test_an_answer_can_be_taken_back_for_a_day(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/send", {"idea": IDEA})
    (row,) = ana.get("/waiting")[1]["rows"]
    answer = lambda yes: ana.post("/answer", {"id": row["id"], "yes": yes})[0]  # noqa: E731
    for yes, there in ((True, {"Cave town": 0}), (False, {})):
        assert answer(yes) == 200 and shown(server) == there and ana.get("/waiting")[1]["rows"] == []
        assert answer(None) == 200 and shown(server) == {} and ana.get("/waiting")[1]["rows"] == [row] and ben.get("/me")[1]["waiting"] == [IDEA]
    assert answer(None) == 404 and ben.post("/answer", {"id": row["id"], "yes": None})[0] == 403
    answer(True), ben.post("/want", {"id": row["id"], "on": True}), answer(False)
    assert shown(server) == {} and answer(None) == 200 and shown(server) == {"Cave town": 1}, "taken away and put back, with who wants it"
    answer(False)
    server.clock[0] = 86_400 + 9
    sync(server)
    assert Browser(server).login("Ana").post("/answer", {"id": row["id"], "yes": None})[0] == 404
    sync(server, ideas=[(known := ["0123456789ab", "GE", "Cable car"])])
    ana.login("Ana").post("/answer", {"id": known[0], "yes": False})
    assert ana.get("/ideas")[1]["gone"].count(known[0]) == 1
    assert ana.post("/answer", {"id": known[0], "yes": None})[0] == 200 and known[0] not in ana.get("/ideas")[1]["gone"]


def test_what_the_team_sends_counts_at_once(server):
    ana = Browser(server).login("Ana")
    assert ana.get("/me")[1]["is"] == "team" and ana.post("/send", {"idea": IDEA})[0] == 200
    assert shown(server) == {"Cave town": 0} and waiting(server)["rows"] == []


@pytest.mark.parametrize("person, kind", [("Ben", "member"), ("new here", "new"), ("new account", "new"), ("not through the rules", "new")])
def test_who_is_new(server, person, kind):
    b = Browser(server).login(person)
    assert b.get("/me")[1]["is"] == kind and b.post("/send", {"idea": IDEA})[0] == 200
    assert waiting(server)["rows"][0]["is"] == kind


def test_who_is_not_on_the_server_sends_nothing(server):
    b = Browser(server).login("not here")
    assert b.to == SITE + "country.html?c=GE&login=server" and b.post("/send", {"idea": IDEA})[0] == 401


def test_new_people_stand_behind_the_others(server):
    Browser(server).login("new here").post("/send", {"idea": IDEA})
    Browser(server).login("Ben").post("/send", {"idea": IDEA | {"name": "Later"}})
    assert [r["idea"]["name"] for r in waiting(server)["rows"]] == ["Later", "Cave town"]


@pytest.mark.parametrize("path, body", [("/waiting", None), ("/answer", {"id": "x", "yes": True}), ("/ignore", {"person": "x", "on": True})])
def test_only_the_team(server, path, body):
    for who, status in ((Browser(server), 401), (Browser(server).login("Ben"), 403)):
        assert (who.get(path) if body is None else who.post(path, body))[0] == status


def test_off_the_list_is_off_at_once(server):
    ana = Browser(server).login("Ana")
    assert ana.get("/waiting")[0] == 200
    sync(server, team=["Ben"])
    assert ana.get("/waiting")[0] == 403 and ana.get("/me")[1]["is"] == "member"


def test_i_want_to_see_this_is_one_press_for_each(server):
    known = ["0123456789ab", "GE", "Cable car"]
    sync(server, ideas=[known])
    ben, bob = Browser(server).login("Ben"), Browser(server).login("Bob")
    press = lambda who, on=True: who.post("/want", {"id": known[0], "on": on})  # noqa: E731
    assert [press(ben), press(ben), press(bob)] == [(200, {"want": 1}), (200, {"want": 1}), (200, {"want": 2})]
    assert ben.get("/me")[1]["wants"] == {known[0]: 2} and Browser(server).get("/ideas")[1]["wants"] == {known[0]: 2}
    assert press(ben, False) == (200, {"want": 1}) and press(Browser(server))[0] == 401
    assert ben.post("/want", {"id": "ffffffffffff", "on": True})[0] == 404 == ben.post("/want", {"id": ["x"]})[0]


def test_a_report_tells_the_team_and_hides_nothing(server):
    known = ["0123456789ab", "GE", "Cable car"]
    sync(server, ideas=[known])
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/report", {"id": known[0], "why": "It is closed"}), Browser(server).login("Bob").post("/report", {"id": known[0]})
    assert ana.get("/waiting")[1]["reported"] == [{"id": known[0], "name": "Cable car", "country": "GE", "times": 2, "why": ["It is closed"]}]
    assert Browser(server).get("/ideas")[1]["gone"] == []
    ana.post("/answer", {"id": known[0], "yes": True})
    assert ana.get("/waiting")[1]["reported"] == []
    ben.post("/report", {"id": known[0]}), ana.post("/answer", {"id": known[0], "yes": False})
    assert Browser(server).get("/ideas")[1]["gone"] == [known[0]] == sync(server, ideas=[known])["gone"]
    assert ben.post("/want", {"id": known[0], "on": True})[0] == 404
    sync(server, ideas=[known], back=[known[0]])
    assert Browser(server).get("/ideas")[1]["gone"] == [], "the owner put it back"


def test_a_file_of_changes_is_no_idea(server):
    """It gets a yes as well. A report of it, and then its sender ignored, stopped the list of the team until the next sync."""
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/send", {"file": a_file()})
    (row,) = ana.get("/waiting")[1]["rows"]
    assert ana.post("/answer", {"id": row["id"], "yes": True})[0] == 200
    for path, body in (("/report", {"why": "x"}), ("/want", {"on": True}), ("/answer", {"yes": False})):
        assert ana.post(path, {"id": row["id"]} | body)[0] == 404, path
    with server.write() as db:                           # one from before this was refused
        db.execute("INSERT INTO reports (idea, person, why, at) VALUES (?, 'somebody', 'x', 1)", (row["id"],))
    assert ana.get("/waiting")[1]["reported"] == []
    assert ana.post("/ignore", {"person": row["person"], "on": True})[0] == 200
    assert ana.get("/waiting")[0] == 200


def test_who_is_ignored_is_not_told(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    for name in ("One", "Two"):
        ben.post("/send", {"idea": IDEA | {"name": name}})
    one, two = ana.get("/waiting")[1]["rows"]
    ana.post("/answer", {"id": one["id"], "yes": True})
    assert shown(server) == {"One": 0} and ana.post("/ignore", {"person": two["person"], "on": True})[0] == 200
    assert shown(server) == {}, "what was taken from them goes, too"
    assert ben.post("/send", {"idea": IDEA | {"name": "Three"}}) == (200, {"sent": 1})
    assert [i["name"] for i in ben.get("/me")[1]["waiting"]] == ["Three", "Two"]
    said = ana.get("/waiting")[1]
    assert said["rows"] == [] and said["ignored"] == [{"person": two["person"], "name": "Ben"}]
    ana.post("/ignore", {"person": two["person"], "on": False}), ben.post("/send", {"idea": IDEA | {"name": "Four"}})
    assert [r["idea"]["name"] for r in ana.get("/waiting")[1]["rows"]] == ["Four"]


def test_a_name_stands_there_only_when_it_was_asked_for(server):
    ben = Browser(server).login("Ben")
    assert ben.post("/send", {"idea": IDEA, "named": True})[0] == 200 and ben.post("/send", {"idea": IDEA | {"name": "Quiet"}, "named": False})[0] == 200
    assert ben.post("/send", {"idea": IDEA, "named": "yes"})[0] == 422 == ben.post("/send", {"named": True})[0]
    for r in waiting(server)["rows"]:
        Browser(server).login("Ana").post("/answer", {"id": r["id"], "yes": True})
    assert {i["name"]: i.get("by") for i in Browser(server).get("/ideas")[1]["ideas"]["GE"]} == {"Cave town": "Ben", "Quiet": None}
    assert {i["idea"]["name"]: i["by"] for i in sync(server)["ideas"]} == {"Cave town": "Ben", "Quiet": ""}


def test_a_press_and_a_report_of_somebody_who_is_ignored(server):
    known = ["0123456789ab", "GE", "Cable car"]
    sync(server, ideas=[known])
    ben, bob, ana = (Browser(server).login(n) for n in ("Ben", "Bob", "Ana"))
    ben.post("/send", {"idea": IDEA}), ben.post("/want", {"id": known[0], "on": True}), bob.post("/want", {"id": known[0], "on": True})
    person = ana.get("/waiting")[1]["rows"][0]["person"]
    ana.post("/ignore", {"person": person, "on": True})
    assert Browser(server).get("/ideas")[1]["wants"] == {known[0]: 1} == sync(server, ideas=[known])["wants"], "a press of theirs counts for nobody"
    assert ben.get("/me")[1]["wants"] == {known[0]: 2}, "and they see it as it was"
    assert ben.post("/want", {"id": known[0], "on": False}) == (200, {"want": 1}) and ben.post("/want", {"id": known[0], "on": True}) == (200, {"want": 2})
    assert ben.post("/report", {"id": known[0], "why": "read this"}) == (200, {}) and "read this" not in json.dumps(ana.get("/waiting"))
    assert ana.get("/waiting")[1]["reported"] == []


# --- how much of it ------------------------------------------------------------------------------

def large(n=0):
    """A file near the largest size, with a sign in it for which Python takes four bytes a letter."""
    return a_file(*({"kind": "subtitle", "video": "dQw4w9WgXcQ", "t": i, "was": "\U0001f410" + "w" * 390, "now": f"{n} {i} " + "n" * 380, "note": "x" * 290} for i in range(200)))


def test_nobody_fills_the_server(server, monkeypatch):
    ben, bob, new, ana = (Browser(server).login(n) for n in ("Ben", "Bob", "new here", "Ana"))
    assert 200_000 < len(large().encode()) < 256 * 1024
    assert [ben.post("/send", {"file": large(n)})[0] for n in range(6)] == [200] * 4 + [503] * 2, "a megabyte for one person"
    assert ben.post("/send", {"idea": IDEA}) == (200, {"sent": 1}), "a small one still fits"
    assert [new.post("/send", {"file": large(n)})[0] for n in range(3)] == [200, 200, 503]
    assert ben.get("/me")[1]["changes"] == 800
    monkeypatch.setattr(receive, "ALL", 7 * len(large().encode()))
    assert bob.post("/send", {"file": large()})[0] == 503 or bob.post("/send", {"file": large()})[0] == 503, "all together"
    said = ana.get("/waiting")[1]
    ana.post("/ignore", {"person": next(r["person"] for r in said["rows"] if r["name"] == "Ben"), "on": True})
    assert ben.post("/send", {"file": large(9)})[0] == 503, "the same answer as before"


def test_who_is_ignored_takes_no_room_from_the_others(server, monkeypatch):
    size = len(large().encode())
    monkeypatch.setattr(receive, "ALL", 7 * size // 2)
    ben, bob, ana = (Browser(server).login(n) for n in ("Ben", "Bob", "Ana"))
    assert [ben.post("/send", {"file": large(n)})[0] for n in range(3)] == [200] * 3 and ben.post("/send", {"idea": IDEA})[0] == 200
    assert bob.post("/send", {"file": large()})[0] == 503, "all together"
    before = ben.get("/me")
    ana.post("/ignore", {"person": ana.get("/waiting")[1]["rows"][0]["person"], "on": True})
    assert ben.get("/me") == before and before[1]["changes"] == 600 and [i["name"] for i in before[1]["waiting"]] == ["Cave town"], "they see no difference"
    assert [bob.post("/send", {"file": large(n)})[0] for n in range(4)] == [200] * 3 + [503]
    assert server.read("SELECT TOTAL(LENGTH(body)) FROM sent WHERE state='ignored' AND kind='changes'")[0][0] == 0, "and the text is gone"
    assert ben.post("/send", {"file": large(9)})[0] == 503, "their own room is as full as it was"


def test_the_ignored_have_an_end_of_their_own(server, monkeypatch):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/send", {"file": large()})
    ana.post("/ignore", {"person": ana.get("/waiting")[1]["rows"][0]["person"], "on": True})
    monkeypatch.setattr(receive, "ALL", 2 * len(large().encode()))
    assert [ben.post("/send", {"file": large(n)})[0] for n in range(2)] == [200, 503]


def test_a_full_room_of_all_does_not_stop_the_team(server, monkeypatch):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    monkeypatch.setattr(receive, "ALL", 1)
    assert ben.post("/send", {"idea": IDEA})[0] == 503 and ana.post("/send", {"idea": IDEA})[0] == 200
    monkeypatch.setitem(receive.ROOM, "team", 1)
    assert ana.post("/send", {"idea": IDEA})[0] == 503, "its own room has an end"


def just_under(most):
    """A file of `most` bytes as it is sent, without the notes that the server puts in."""
    some = [{"kind": "subtitle", "video": "dQw4w9WgXcQ", "t": i, "was": "\uac00" * 390, "now": f"{i} " + "n" * 100} for i in range(200)]

    def text():
        return json.dumps(json.loads(a_file(*some)), ensure_ascii=False)
    while len(text().encode()) > most - 250:
        some.pop()
    some[0]["now"] += "n" * 200
    return text()


def test_a_file_has_to_fit_as_the_archive_will_read_it(server):
    ben, most = Browser(server).login("Ben"), suggestions.MAX_BYTES
    sent = just_under(most)
    whole = suggestions.filed("Ben", "2026-12-31", suggestions.parse(sent)["changes"])
    assert len(sent.encode()) <= most < len(whole.encode()), "it grows by its notes"
    send = lambda text: ben.ask("POST", "/send", json.dumps({"file": text}, ensure_ascii=False).encode())  # noqa: E731  (as a browser writes it)
    status, said = send(sent)
    assert status == 422 and "larger than 256 KB" in said["error"]
    fits = just_under(most - 5000)
    assert send(fits)[0] == 200
    assert suggestions.parse(suggestions.filed("Ben", "2026-12-31", suggestions.parse(fits)["changes"]))["changes"] == suggestions.parse(fits)["changes"], "and it is read as it was"


def test_what_the_archive_can_not_read_goes_to_the_team_and_is_not_sent_again(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ana.post("/send", {"idea": IDEA}), ben.post("/send", {"file": a_file()}), ben.post("/send", {"idea": IDEA | {"name": "Waits"}})
    rows = {("idea" in r): r["id"] for r in ana.get("/waiting")[1]["rows"]}
    ana.post("/answer", {"id": rows[False], "yes": True})
    said = sync(server)
    idea, change = said["ideas"][0]["id"], said["changes"][0]["id"]
    after = sync(server, refused=[idea, change, rows[True], "ffffffffffff"])
    assert after["ideas"] == [] == after["changes"] and after["waiting"] == 1, "what waits has no yes, so nobody can have refused it"
    assert shown(server) == {}
    assert sorted((r["id"], r["from"], r["idea"], r["changes"]) for r in ana.get("/waiting")[1]["refused"]) == sorted([(idea, "Ana", "Cave town", 1), (change, "Ben", None, 1)])
    assert ben.get("/me")[1]["changes"] == 0, "for them it is over, as after every answer"
    assert ana.post("/answer", {"id": idea, "yes": True})[0] == 404 and ana.post("/answer", {"id": idea, "yes": False})[0] == 200
    ana.post("/ignore", {"person": next(r["person"] for r in ana.get("/waiting")[1]["rows"]), "on": True})
    assert ana.get("/waiting")[1]["refused"] == [] and sync(server)["changes"] == []
    server.clock[0] = 2 * receive.DAY
    sync(server)
    assert server.read("SELECT COUNT(*) FROM sent WHERE state!='ignored'")[0][0] == 0


def test_the_list_of_the_team_stops_and_says_how_many_are_left(server, monkeypatch):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    for n in range(4):
        ben.post("/send", {"file": large(n)})
    monkeypatch.setattr(receive, "LIST", 500_000)
    said = ana.get("/waiting")[1]
    assert len(said["rows"]) == 2 and said["left"] == 2 and len(said["rows"][0]["changes"]["changes"]) == 200
    monkeypatch.setattr(receive, "LIST", 1)
    assert len(ana.get("/waiting")[1]["rows"]) == 1, "never none"


def test_a_sync_stops_too_and_the_rest_comes_with_the_next(server, monkeypatch):
    ana = Browser(server).login("Ana")
    for n in range(4):
        ana.post("/send", {"file": large(n)})
    ana.post("/send", {"idea": IDEA})
    monkeypatch.setattr(receive, "LIST", 500_000)
    got, rounds = [], []
    while not rounds or rounds[-1]:
        said = sync(server, got=got)
        got = [x["id"] for x in said["changes"] + said["ideas"]]
        rounds.append(said["more"])
        assert len(json.dumps(said, ensure_ascii=False).encode()) < 700_000
    assert rounds == [True, False] and len(said["ideas"]) == 1 and sync(server, got=got)["changes"] == []


HEAP = """
import sys, threading
sys.path.insert(0, sys.argv[1])
from vodlore import receive
s = receive.Receiver({"site": sys.argv[2], "key": sys.argv[3], "client": sys.argv[4], "server": sys.argv[5], "secret": sys.argv[6], "port": 0, "data": sys.argv[7]}, discord=sys.argv[8])
print(s.server_port, flush=True)
s.serve_forever()
"""


def test_the_most_that_fits_and_32_who_look_at_once(tmp_path, discord):
    """The server is full, and everything is asked at the same time: the memory stays below what the unit gives (128 MB)."""
    home = str(Path(receive.__file__).parent.parent)
    p = subprocess.Popen([sys.executable, "-I", "-S", "-c", HEAP, home, SITE, hashlib.sha256(KEY.encode()).hexdigest(), CLIENT, SERVER, SECRET, str(tmp_path / "data"), discord.url], stdout=subprocess.PIPE, text=True, env=os.environ | {"MALLOC_ARENA_MAX": "2"})          # as the unit has it
    try:
        s = types.SimpleNamespace(server_port=int(p.stdout.readline()), discord=discord.url)
        sync(s)
        ben, bob, ana = (Browser(s).login(n) for n in ("Ben", "Bob", "Ana"))
        assert [ben.post("/send", {"file": large(n)})[0] for n in range(5)] == [200] * 4 + [503]
        with sqlite3.connect(tmp_path / "data/receive.db") as db:                 # 45 others did the same
            (cols,) = db.execute("SELECT group_concat(name) FROM pragma_table_info('sent') WHERE name NOT IN ('id', 'person')").fetchone()
            for i in range(45):
                db.execute(f"INSERT INTO sent (id, person, {cols}) SELECT lower(hex(randomblob(6))), ?, {cols} FROM sent WHERE person NOT LIKE 'p%'", (f"p{i}",))
        db.close()
        with ThreadPoolExecutor(32) as pool:
            assert {r[0] for r in pool.map(lambda i: Browser(s, ben.cookies).get("/me"), range(32))} == {200}
            (status, said) = pool.submit(Browser(s, ana.cookies).get, "/waiting").result()
            assert status == 200 and said["rows"] and said["left"] > 150
            assert {r[0] for r in pool.map(lambda i: Browser(s, bob.cookies).post("/send", {"file": large(i)}), range(32))} <= {200, 429, 503}
            for r in said["rows"]:
                ana.post("/answer", {"id": r["id"], "yes": True})
            assert sync(s)["more"] is False
        assert ana.get("/waiting")[1]["left"] > 100
        used = int(re.search(r"VmHWM:\s+(\d+) kB", Path(f"/proc/{p.pid}/status").read_text())[1])
        print("the most it used:", used // 1024, "MB")
        assert used < 96 * 1024, "60 MB when this was written"
    finally:
        p.terminate()
        p.wait()
        p.stdout.close()


def test_a_full_disk_stops_one_write_and_not_the_next(server):
    class Full:
        """The database, whose next COMMIT finds no room."""
        def __init__(self, db):
            self.db, self.times = db, 1

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, *values):
            if sql == "COMMIT" and self.times:
                self.times -= 1
                raise sqlite3.OperationalError("database or disk is full")
            return self.db.execute(sql, *values)
    ben = Browser(server).login("Ben")
    server.db = Full(server.db)
    assert ben.post("/send", {"idea": IDEA})[0] == 500 and ben.get("/me")[1]["waiting"] == [], "nothing of it is there"
    assert ben.post("/send", {"idea": IDEA})[0] == 200 and len(waiting(server)["rows"]) == 1


# --- the owner's computer ------------------------------------------------------------------------

def test_what_got_a_yes_goes_to_the_archive_once(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ben.post("/send", {"idea": IDEA}), ben.post("/send", {"file": a_file()})
    assert ben.get("/me")[1]["changes"] == 1 and sync(server)["ideas"] == [] == sync(server)["changes"]
    for r in ana.get("/waiting")[1]["rows"]:
        ana.post("/answer", {"id": r["id"], "yes": True})
    said = sync(server)
    (idea,), (change,) = said["ideas"], said["changes"]
    assert idea == {"idea": IDEA, "id": idea["id"], "by": ""} and change["from"] == "Ben" and change["changes"] == [MOMENT | {"note": ""}]
    assert sync(server)["ideas"] == [idea], "a sync that was cut off is asked again"
    known = [idea["id"], "GE", "Cave town"]
    ben.post("/want", {"id": idea["id"], "on": True})
    said = sync(server, ideas=[known], got=[change["id"]])
    assert said["ideas"] == [] == said["changes"] and said["wants"] == {idea["id"]: 1} and shown(server) == {"Cave town": 1}, "the pages may be older"
    assert sync(server)["wants"] == {} and shown(server) == {}, "the archive took it away"


def test_an_idea_that_the_archive_does_not_show_goes(server):
    ana = Browser(server).login("Ana")
    ana.post("/send", {"idea": IDEA})
    (idea,) = sync(server)["ideas"]
    sync(server, got=[idea["id"]])
    assert shown(server) == {}


@pytest.mark.parametrize("key", ["", "wrong", hashlib.sha256(KEY.encode()).hexdigest()])
def test_a_sync_needs_the_key(server, key):
    assert sync(server, key=key) == 401 and Browser(server).login("Ana").post("/sync", {})[0] == 401


EMPTY = {"team": [], "ideas": [], "countries": [], "got": [], "back": [], "refused": []}


@pytest.mark.parametrize("said", [{}, {"team": 1}, EMPTY | {"team": [[1, 2]]}, EMPTY | {"ideas": [["x"]]}, EMPTY | {"refused": None},
                                  {k: v for k, v in EMPTY.items() if k != "refused"}])
def test_a_sync_of_another_version_changes_nothing(server, said):
    assert Browser(server).post("/sync", said, **{"X-Key": KEY})[0] == 422
    assert Browser(server).login("Ana").get("/me")[1]["is"] == "team"
    assert Browser(server).post("/sync", EMPTY, **{"X-Key": KEY})[0] == 200, "so it was the one thing that is wrong there"


def test_a_country_that_takes_no_ideas(server):
    assert Browser(server).login("Ben").post("/send", {"idea": IDEA | {"country": "KP"}}) == (422, {"error": "This country takes no ideas."})


def test_names_and_old_things_go_after_a_time(server):
    ben, ana = Browser(server).login("Ben"), Browser(server).login("Ana")
    ana.post("/send", {"idea": IDEA})
    (idea,) = sync(server)["ideas"]
    known = [[idea["id"], "GE", "Cave town"]]
    ben.post("/send", {"idea": IDEA | {"name": "Nobody looked"}})
    server.clock[0] = receive.NAMES + 9
    sync(server, ideas=known)
    assert server.read("SELECT name, person, since FROM sent WHERE state='yes'") == [("Ana", None, None)] and len(waiting(server)["rows"]) == 1
    server.clock[0] = receive.FORGOTTEN + 9
    sync(server, ideas=known)
    assert waiting(server)["rows"] == [] and shown(server) == {"Cave town": 0}


def test_it_is_all_there_after_a_restart(tmp_path, discord):
    s = start(tmp_path / "data", discord)
    sync(s)
    ben = Browser(s).login("Ben")
    ben.post("/send", {"idea": IDEA})
    s.shutdown(), s.server_close()
    s = start(tmp_path / "data", discord)
    ben.s = s
    assert ben.get("/me")[1] == {}, "the key of the cookies is a new one"
    assert ben.login("Ben").get("/me")[1]["waiting"] == [IDEA] and len(waiting(s)["rows"]) == 1
    s.shutdown(), s.server_close()


# --- the login -----------------------------------------------------------------------------------

def test_a_login_counts_in_the_browser_that_began_it(server, discord):
    stolen, victim = Browser(server), Browser(server)
    link = stolen.yes(stolen.begin(), "Ana")
    assert Browser(server).get(link)[0] == 302 and "__Host-me" not in (b := Browser(server)).cookies
    b.get(link)
    assert b.to == SITE + "index.html?login=again" and "__Host-me" not in b.cookies, "a link that was sent to somebody"
    victim.begin()
    victim.get(link)
    assert "__Host-me" not in victim.cookies, "somebody's link in a login that another one began"
    state = re.search("state=([^&]*)", victim.begin())[1]
    asked = len(discord.asked)
    victim.get(re.sub("state=[^&]*", "state=wrong", link))
    assert len(discord.asked) == asked, "refused before Discord is asked"
    victim.begin()
    victim.get(re.sub("state=[^&]*", f"state={state}", link))
    assert "__Host-me" not in victim.cookies


def test_a_stolen_code_with_the_state_of_the_thief(server):
    other, thief = Browser(server), Browser(server)
    link, state = other.yes(other.begin(), "Ana"), re.search("state=([^&]*)", thief.begin())[1]
    thief.get(re.sub("state=[^&]*", f"state={state}", link))
    assert "__Host-me" not in thief.cookies and "login=again" in thief.to, "the code belongs to another proof"


def test_a_link_works_once_and_ten_minutes(server):
    b = Browser(server)
    link = b.yes(b.begin(), "Ben")
    before = dict(b.cookies)
    b.get(link)
    again = Browser(server, before)
    again.get(link)
    assert "__Host-me" in b.cookies and "__Host-me" not in again.cookies
    late = Browser(server)
    link = late.yes(late.begin(), "Ben")
    server.clock[0] = receive.LOGIN + 1
    late.get(link)
    assert "__Host-me" not in late.cookies


@pytest.mark.parametrize("to", ["https://evil.example/", "//evil.example/", "/\\evil.example", "a.html\r\nSet-Cookie: x=y", "javascript:alert(1)", "../x.html", "a.html?x=//evil", "a.html#x", ".html"])
def test_a_login_ends_on_a_page_of_the_site(server, to):
    assert Browser(server).login("Ben", to).to == SITE + "index.html"


def test_the_key_of_discord_is_given_back(server, discord):
    Browser(server).login("Ben"), Browser(server).login("not here")
    assert discord.tokens == {} and discord.asked.count("/api/oauth2/token/revoke") == 2
    assert discord.agents == {"DiscordBot (https://site.example, 1)"}


def test_a_name_is_one_short_line(server):
    assert Browser(server).login("odd name").get("/me")[1]["name"] == "<b>Gus</b>" + "x" * 50


@pytest.mark.parametrize("mood", ["down", "too many", "endless", "slow", "odd", "elsewhere"])
def test_when_discord_fails_nobody_else_waits(server, discord, monkeypatch, mood):
    monkeypatch.setattr(receive, "WAIT", 0.5)
    b, beside = Browser(server), Browser(server).login("Bob")
    link = b.yes(b.begin(), "Ben")
    discord.mood, asked = mood, discord.asked.count("/oauth2/authorize")
    with ThreadPoolExecutor(1) as pool:
        login = pool.submit(b.get, link)
        began = time.monotonic()
        assert beside.get("/me")[0] == 200 and time.monotonic() - began < 0.4
        login.result()
    assert re.search("login=(discord|again)$", b.to) and "__Host-me" not in b.cookies
    assert discord.asked.count("/oauth2/authorize") == asked, "the secret of the application follows no way to somewhere else"


# --- the cookie ----------------------------------------------------------------------------------

def test_the_cookie_is_not_for_scripts_and_not_for_other_sites(server):
    b = Browser(server).login("Ben")
    (line,) = [x for x in b.set if x.startswith("__Host-me")]
    assert all(x in line for x in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/;")) and "Domain" not in line
    b.post("/out", {})
    assert "__Host-me" not in b.cookies and b.get("/me")[1] == {}


def test_a_cookie_that_was_made_up(server, tmp_path, discord):
    b = Browser(server).login("Ben")
    body, _, mark = b.cookies["__Host-me"].partition(".")
    ana = {"number": PEOPLE["Ana"]["id"], "name": "x", "is": "member", "since": "", "cookie": "person", "until": 9e9}
    other = start(tmp_path / "other", discord)
    raised = receive.b64(json.dumps(ana).encode())
    for cookie in (f"{raised}.{mark}", f"{raised}.", raised, ".", "", f"{body}x.{mark}", other.sign("person", ana, 99)):
        assert Browser(server, {"__Host-me": cookie}).get("/waiting")[0] == 401
    other.shutdown(), other.server_close()
    b.begin()
    assert Browser(server, {"__Host-me": b.cookies["__Host-going"]}).get("/me")[1] == {}, "a cookie of another kind"
    server.clock[0] = receive.SESSION + 1
    assert b.get("/me")[1] == {}


# --- what is sent --------------------------------------------------------------------------------

def test_from_another_site_or_from_nowhere(server):
    b = Browser(server).login("Ana")
    for path, body in (("/send", {"idea": IDEA}), ("/want", {}), ("/report", {}), ("/answer", {}), ("/ignore", {}), ("/out", {})):
        for origin in ("https://evil.example", "null", "", "https://site.example.evil.example", "http://site.example"):
            assert b.post(path, body, Origin=origin)[0] == 403
    assert shown(server) == {}


def raw(server, text, whole=False):
    with socket.create_connection(("127.0.0.1", server.server_port), timeout=3) as s:
        s.sendall(text.encode("latin-1"))
        got = s.recv(4096).decode()
        return got if whole else got.split("\r\n")[0]


def test_a_body_without_an_end(server):
    b = Browser(server).login("Ben")
    head = f"POST /send HTTP/1.1\r\nCookie: __Host-me={b.cookies['__Host-me']}\r\nOrigin: https://site.example\r\nHost: x\r\n"
    assert " 413 " in raw(server, f"{head}Content-Length: 999999999\r\n\r\n")
    for more in ("Content-Length: 9999999999", "Content-Length: -5", "Content-Length: \xb2", "Transfer-Encoding: chunked\r\nContent-Length: 5", "X: y"):
        assert " 411 " in raw(server, f"{head}{more}\r\n\r\n")
    assert b.post("/want", b" " * (receive.SMALL + 1))[0] == 413


@pytest.mark.parametrize("sent", [
    b"x", b"\xff\xfe", b"[" * 100_000, b"[]", b"7", b"{}", {"idea": IDEA, "file": "x"}, {"idea": 7}, {"idea": IDEA | {"admin": True}}, {"idea": IDEA | {"name": ""}},
    {"idea": IDEA | {"name": "x" * 81}}, {"idea": IDEA | {"what": "a\u202eb"}}, {"idea": IDEA | {"what": "\ud800"}}, {"idea": IDEA | {"country": "ge"}}, {"idea": IDEA | {"country": ["GE"]}},
    {"idea": IDEA | {"links": ["http://example.org"]}}, {"idea": IDEA | {"links": ["javascript:alert(1)"]}}, {"idea": IDEA | {"links": ["https://x\x22 onclick=1"]}},
    {"idea": IDEA | {"links": ["https://example.org"] * 6}}, {"file": 7}, {"file": "x"}, {"file": a_file(MOMENT | {"video": "../../etc/x"})}, {"file": a_file(MOMENT | {"t": 1e9})}])
def test_what_is_no_idea_and_no_change_is_refused(server, sent):
    b = Browser(server).login("Ben")
    assert b.post("/send", sent)[0] == 422 and server.read("SELECT COUNT(*) FROM sent") == [(0,)]


def test_so_many_in_a_day(server):
    ben, new, ana = Browser(server).login("Ben"), Browser(server).login("new here"), Browser(server).login("Ana")
    send = lambda b: b.post("/send", {"idea": IDEA})[0]  # noqa: E731
    assert [send(ben) for _ in range(21)] == [200] * 20 + [429] and [send(new) for _ in range(4)] == [200] * 3 + [429]
    for r in ana.get("/waiting")[1]["rows"]:
        ana.post("/answer", {"id": r["id"], "yes": False})
    assert send(ben) == 429, "an answer of the team gives no press back"
    server.clock[0] = 86_400 + 9
    assert send(ben.login("Ben")) == 200


def test_the_heap_has_an_end(server, monkeypatch):
    monkeypatch.setattr(receive, "WAITS_NEW", 1), monkeypatch.setattr(receive, "WAITS", 3)
    send = lambda n: Browser(server).login(n).post("/send", {"idea": IDEA})[0]  # noqa: E731
    assert [send("new here"), send("new account"), send("Ben"), send("Bob"), send("Ben"), send("Ana")] == [200, 503, 200, 200, 503, 200], "new people leave room for the others"


def test_many_at_once(server):
    people = [Browser(server).login(n) for n in ("Ben", "Bob", "Ana", "odd name")]
    sync(server, ideas=[["0123456789ab", "GE", "x"]])
    with ThreadPoolExecutor(24) as pool:
        got = list(pool.map(lambda i: people[i % 4].post("/want", {"id": "0123456789ab", "on": True})[0], range(200)))
    assert set(got) == {200} and Browser(server).get("/ideas")[1]["wants"] == {"0123456789ab": 4}


def test_connections_that_say_nothing_hold_nobody_up(server, monkeypatch):
    monkeypatch.setattr(receive.Answer, "timeout", 1.0)
    b = Browser(server).login("Ben")
    head = f"POST /send HTTP/1.1\r\nCookie: __Host-me={b.cookies['__Host-me']}\r\nOrigin: https://site.example\r\nContent-Length: 500\r\n\r\nx"
    lazy = [socket.create_connection(("127.0.0.1", server.server_port)) for _ in range(2 * receive.AT_ONCE)]
    for s in lazy:
        s.sendall(head.encode())
    began = time.monotonic()
    assert b.get("/me")[0] == 200 and time.monotonic() - began < 0.5
    lazy[0].settimeout(9)
    while lazy[0].recv(999):
        pass                                     # they are closed after a second
    for s in lazy:
        s.close()


# --- what is left behind -------------------------------------------------------------------------

def test_what_is_known_about_a_person(server, tmp_path, capfd):
    ben = Browser(server).login("Ben")
    Browser(server).login("Bob").get("/me")
    ben.post("/send", {"idea": IDEA}), ben.post("/send", {"file": a_file()})
    server.read("PRAGMA wal_checkpoint(TRUNCATE)")
    text = b"".join(p.read_bytes() for p in (tmp_path / "data").iterdir()).decode("latin-1")
    assert "Ben" in text and "Bob" not in text, "who only logs in leaves nothing"
    salt = tmp_path / "data/salt"
    assert salt.stat().st_mode & 0o77 == 0 and salt.read_text() not in b"".join(p.read_bytes() for p in (tmp_path / "data").glob("receive.db*")).decode("latin-1"), "who has the database can not try numbers"
    assert PEOPLE["Ben"]["id"] not in text and not re.search("127.0.0.1|Bearer|access_token", text)
    out, err = capfd.readouterr()
    assert "code" not in out + err and "Ben" not in out + err


def test_an_error_of_its_own_says_nothing_of_what_was_sent(server, capfd, monkeypatch):
    monkeypatch.setattr(receive.Receiver, "send", lambda *a: 1 / 0)
    assert Browser(server).login("Ben").post("/send", {"idea": IDEA})[0] == 500
    err = capfd.readouterr().err
    assert "ZeroDivisionError" in err and "Cave" not in err and "Traceback" not in err


@pytest.mark.parametrize("path", ["/", "/data/meta.json", "/../../etc/passwd", "//x", "/ideas/x", "http://[", "/in?" + "a=1&" * 30])
def test_there_is_nothing_else(server, path):
    assert raw(server, f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n").split()[1] in ("400", "404") and Browser(server).ask("PUT", "/ideas", "x")[0] == 501


# --- its settings, and the one file that goes to the server --------------------------------------

GOOD = {"site": SITE, "key": "0" * 64, "client": CLIENT, "server": SERVER}


def written(tmp_path, monkeypatch, secret="s" * 32, **other):
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False), monkeypatch.delenv("STATE_DIRECTORY", raising=False)
    path = tmp_path / "receive.toml"
    path.write_text("".join(f"{k} = {json.dumps(v)}\n" for k, v in (GOOD | other).items() if v is not None))
    if secret is not None:
        (tmp_path / "discord-secret").write_text(secret + "\n")
    return path


def test_the_settings_file(tmp_path, monkeypatch):
    path = written(tmp_path, monkeypatch)
    assert receive.settings(path) == GOOD | {"secret": "s" * 32, "port": 8437, "data": str(tmp_path / "data")}
    monkeypatch.setenv("STATE_DIRECTORY", "/var/lib/x"), monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    assert receive.settings(path)["data"] == "/var/lib/x"


@pytest.mark.parametrize("other, says", [
    ({"site": "http://site.example/"}, "https://"), ({"site": "https://site.example/streams"}, "ends with /"), ({"site": 7}, "address"), ({"key": KEY}, "key"), ({"client": 7}, "client"),
    ({"server": "my server"}, "server"), ({"server": None}, "server"), ({"port": 80}, "port"), ({"secret": None}, "secret"), ({"secret": "put it here"}, "secret")])
def test_a_settings_file_that_is_wrong_says_where(tmp_path, monkeypatch, other, says):
    with pytest.raises(SystemExit, match=says):
        receive.settings(written(tmp_path, monkeypatch, **other))

