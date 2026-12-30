"""What anybody writes about a page (feedback.py, T-185, D-225): the calculation, the heap without a login, who reads it,
and what the owner's computer takes from a server that somebody took over."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.front import KEY as FRONT_KEY, Front
from tests.helpers import seed_archive
from tests.made_up_discord import Discord
from tests.test_receive import KEY, Browser, discord, server, start, sync, written  # noqa: F401  (fixtures)
from vodlore import archive, export, feedback, receive, sending, team
from vodlore.door import Refused
from vodlore.teamlist import TeamList

HOUR = 3600


def solved(body, hour, bits=feedback.BITS):
    """The first proof that has at least so many bits."""
    return next(f"{n:x}" for n in range(1 << 24) if feedback.zeros(hour, body, f"{n:x}") >= bits)


def write(s, text, page="map.html?v=countries", who=None, hour=None, proof=None, **more):
    b, body = who or Browser(s), json.dumps({"text": text, "page": page} | more, ensure_ascii=False).encode()          # as a browser writes it
    if proof is None and not who:
        proof = solved(body, int(s.now() // HOUR) if hour is None else hour)
    return b.post("/feedback", body, **({"X-Proof": proof} if proof else {}))


def desk(s, **asked):
    return Browser(s).post("/sync", {"heard": asked}, **{"X-Key": KEY})[1]


def texts(s):
    return [r["text"] for r in desk(s)["rows"]]


@pytest.fixture
def heard(server):  # noqa: F811
    sync(server, feedback=True)
    return server


# --- the door ---------------------------------------------------------------------------------------

def test_from_a_visitor_to_the_desk(heard):
    assert write(heard, "The map is slow.\nAnd I miss the towns.") == (200, {"sent": 1})
    said = desk(heard)
    (row,) = said["rows"]
    assert (row["text"], row["page"], said["left"], said["without"]) == ("The map is slow.\nAnd I miss the towns.", "map.html?v=countries", 0, 1)
    assert set(row) == {"id", "at", "text", "page"}, "nothing about who it was"
    assert "map is slow" not in json.dumps(Browser(heard).get("/ideas")[1]), "never on the site"
    assert sync(heard, feedback=True)["feedback"] == 1 and sync(heard, feedback=True)["waiting"] == 0


def test_it_takes_nothing_before_the_site_has_the_button(server):  # noqa: F811
    assert write(server, "Hello")[0] == 404 and Browser(server).get("/proof")[0] == 404
    sync(server, feedback=True)
    assert Browser(server).get("/proof") == (200, {"hour": int(server.now() // HOUR), "bits": feedback.BITS}) and write(server, "Hello")[0] == 200
    sync(server)
    assert write(server, "Hello again")[0] == 404 and texts(server) == ["Hello"], "what came is still there to read"


def test_each_text_costs_a_calculation(heard):
    now, body = int(heard.now() // HOUR), json.dumps({"text": "Hello", "page": ""}).encode()
    for proof in ("", "zz", "0" * 17, solved(b"another text", now), next(f"{n:x}" for n in range(1 << 20) if feedback.zeros(now, body, f"{n:x}") == feedback.BITS - 1 > feedback.zeros(now - 1, body, f"{n:x}"))):
        assert Browser(heard).post("/feedback", body, **{"X-Proof": proof})[0] == 403, proof
    assert write(heard, "too old", hour=now - 2)[0] == write(heard, "too early", hour=now + 1)[0] == 403
    assert texts(heard) == [] and write(heard, "the hour just ended", hour=now - 1)[0] == 200


def test_one_calculation_is_good_for_one_text(heard):
    body = json.dumps({"text": "Hello", "page": ""}).encode()
    proof = {"X-Proof": solved(body, int(heard.now() // HOUR))}
    assert [Browser(heard).post("/feedback", body, **proof) for _ in range(3)] == [(200, {"sent": 1})] * 3
    (row,) = desk(heard)["rows"]
    desk(heard, id=row["id"], away=True)
    assert Browser(heard).post("/feedback", body, **proof)[0] == 200 and texts(heard) == [], "it does not come back after somebody read it"


def test_who_fills_in_the_hidden_field_is_told_nothing(heard):
    assert write(heard, "Buy watches", website="https://watches.example") == (200, {"sent": 1}) and texts(heard) == []


def test_only_from_the_site(heard):
    body = json.dumps({"text": "Hello", "page": ""}).encode()
    proof = solved(body, int(heard.now() // HOUR))
    for origin in ("https://evil.example", "null", ""):
        assert Browser(heard).post("/feedback", body, Origin=origin, **{"X-Proof": proof})[0] == 403


@pytest.mark.parametrize("sent", [{}, {"text": "x"}, {"text": 7, "page": ""}, {"text": "x", "page": None}, {"text": "x" * 1001, "page": ""}, {"text": " \n\u202e\u200b ", "page": ""}, {"text": "x", "page": "", "website": []}, [], "x", None])
def test_what_is_no_feedback(heard, sent):
    body = json.dumps(sent).encode()
    assert Browser(heard).post("/feedback", body, **{"X-Proof": solved(body, int(heard.now() // HOUR))})[0] == 422 and texts(heard) == []


def test_a_text_that_is_too_large_is_not_read(heard):
    assert Browser(heard).post("/feedback", b"x" * (feedback.BODY + 1))[0] == 413
    assert write(heard, "\U0001f410" * feedback.TEXT)[0] == 200, "the longest one, four bytes a letter"


def test_a_text_keeps_its_lines_and_loses_what_nobody_sees(heard):
    write(heard, "one\t two\r\n\r\n\r\n\r\nthree \u202eevil\u0007 \U0001f469\u200d\U0001f467")
    write(heard, "\n".join("x" * 60))
    assert texts(heard) == ["one two\n\nthree evil \U0001f469\u200d\U0001f467", " ".join("x" * 60)]


@pytest.mark.parametrize("page", ["https://evil.example/", "//evil.example", "javascript:alert(1)", "../x.html", "a.html?q=<b>", "a.html?" + "x" * 300, "words.html?q=a b", "extra/", "extra/../in/", "extra/a/b.html", "extra//x/", "extra/ride", "extra/ride/?q=<b>"])
def test_an_address_that_is_no_page_of_the_site(heard, page):
    assert write(heard, "Hello", page=page)[0] == 200 and desk(heard)["rows"][0]["page"] == ""


# --- a flood ----------------------------------------------------------------------------------------

def test_a_flood_keeps_nobody_with_a_login_out(heard, monkeypatch):
    monkeypatch.setattr(feedback, "WITHOUT", 2)
    assert [write(heard, f"spam {n}")[0] for n in range(4)] == [200, 200, 503, 503]
    assert "Log in with Discord" in write(heard, "a person")[1]["error"]
    assert write(heard, "Ben writes", who=Browser(heard).login("Ben"))[0] == 200
    said = desk(heard)
    assert [r["text"] for r in said["rows"]] == ["Ben writes", "spam 0", "spam 1"] and said["without"] == 2
    assert desk(heard, without=said["now"])["rows"][0]["name"] == "Ben" and texts(heard) == ["Ben writes"]
    assert write(heard, "a person")[0] == 200, "there is room again"


def test_what_came_after_the_list_was_read_stays(heard):
    write(heard, "read"), write(heard, "Ben writes", who=Browser(heard).login("Ben"))
    now = desk(heard)["now"]
    heard.clock[0] += 1
    write(heard, "not read yet")
    desk(heard, without=now)
    assert texts(heard) == ["Ben writes", "not read yet"]


def test_a_text_with_an_address_stands_last_and_the_list_stops(heard, monkeypatch):
    monkeypatch.setattr(feedback, "SHOWN", 3)
    for text in ("see https://watches.example", "WWW.watches.example", "slow map", "no towns"):
        write(heard, text)
    said = desk(heard)
    assert [r["text"] for r in said["rows"]] == ["slow map", "no towns", "see https://watches.example"] and said["left"] == 1


def test_many_at_once(heard):
    with ThreadPoolExecutor(40) as pool:
        came = list(pool.map(lambda n: write(heard, f"text {n}")[0], range(80)))
    assert set(came) <= {200, 503} and came.count(200) == heard.read("SELECT COUNT(*) FROM feedback")[0][0] >= 32


# --- with a login -----------------------------------------------------------------------------------

def test_a_login_needs_no_calculation_and_has_a_name(heard):
    ben, cleo = Browser(heard).login("Ben"), Browser(heard).login("new here")
    assert write(heard, "Hello", who=ben)[0] == write(heard, "Hello", who=cleo)[0] == 200
    assert [(r["name"], r["is"], len(r["person"])) for r in desk(heard)["rows"]] == [("Ben", "member", 32), ("Cleo", "new", 32)]
    assert [write(heard, f"{n}", who=cleo)[0] for n in range(3)] == [200, 200, 429] and [write(heard, f"{n}", who=ben)[0] for n in range(10)].count(200) == 9


def test_who_is_ignored_is_not_told(heard):
    ben = Browser(heard).login("Ben")
    write(heard, "first", who=ben)
    assert desk(heard, person=desk(heard)["rows"][0]["person"], on=True)["rows"] == [], "somebody who sent nothing else, from the desk"
    assert write(heard, "second", who=ben) == (200, {"sent": 1}) and texts(heard) == []


def test_only_the_team_and_the_desk_read(heard):
    write(heard, "Hello")
    for who, status in ((Browser(heard), 401), (Browser(heard).login("Ben"), 403)):
        assert who.get("/read")[0] == who.post("/read", {"without": heard.now()})[0] == status
    assert Browser(heard).post("/sync", {"heard": {}}, **{"X-Key": "x"})[0] == 401
    ana = Browser(heard).login("Ana")
    (row,) = ana.get("/read")[1]["rows"]
    assert ana.post("/read", {"id": row["id"], "away": True})[0] == 200 and texts(heard) == []


# --- put away, and forgotten ------------------------------------------------------------------------

def test_put_away_can_come_back_for_a_day(heard):
    write(heard, "Hello")
    i = desk(heard)["rows"][0]["id"]
    assert desk(heard, id=i, away=True)["rows"] == [] and len(desk(heard, id=i, away=False)["rows"]) == 1
    desk(heard, id=i, away=True)
    heard.clock[0] += feedback.DAY + 1
    assert desk(heard, id=i, away=False) == {"error": "It is not there any more."}
    sync(heard, feedback=True)
    assert heard.read("SELECT COUNT(*) FROM feedback") == [(0,)]


def test_what_nobody_reads_goes_after_half_a_year(heard):
    write(heard, "Hello")
    heard.clock[0] += receive.FORGOTTEN - 60
    sync(heard, feedback=True)
    assert texts(heard) == ["Hello"]
    heard.clock[0] += 120
    sync(heard, feedback=True)
    assert texts(heard) == []


@pytest.mark.parametrize("asked", [{"id": 7, "away": True}, {"id": "x"}, {"without": True}, {"without": "all"}, {"away": True}, {"person": 7, "on": True}, {"person": "x"}, {"id": "0" * 12, "away": True}, [], "x", None])
def test_a_press_that_is_none(heard, asked):
    write(heard, "Hello")
    assert Browser(heard).post("/sync", {"heard": asked}, **{"X-Key": KEY})[0] in (404, 422) and texts(heard) == ["Hello"]


# --- without Discord --------------------------------------------------------------------------------

def test_without_discord_there_is_feedback_and_no_login(tmp_path, monkeypatch):
    conf = receive.settings(written(tmp_path, monkeypatch, secret=None, client="", server=""))
    assert (conf["client"], conf["server"]) == ("", "")
    d = Discord()
    s = start(tmp_path / "data", d)
    try:
        s.conf |= {"client": "", "server": "", "secret": conf["secret"]}
        sync(s, feedback=True)
        assert Browser(s).get("/in?to=team.html") == (404, {"error": "This site has no login."}) and Browser(s).get("/me") == (200, {})
        assert write(s, "Hello")[0] == 200 and texts(s) == ["Hello"] and d.asked == []
    finally:
        for x in (s, d):
            x.shutdown(), x.server_close()


@pytest.mark.parametrize("other, says", [({"client": ""}, "client"), ({"server": ""}, "server"), ({"secret": "none"}, "discord-secret")])
def test_half_of_discord_is_an_error(tmp_path, monkeypatch, other, says):
    with pytest.raises(SystemExit, match=says):
        receive.settings(written(tmp_path, monkeypatch, **other))


def test_the_one_file_runs_as_it_was_written(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    out = sending.setup(root, "https://site.example/streams/")
    unit, nginx = ((out / n).read_text() for n in ("receive.service", "nginx.conf"))
    assert "\nSetCredential=discord-secret:none\n" in unit, "systemd starts nothing whose secret is missing and has no other value"
    assert "location = /streams/send/feedback {" in nginx and "zone=feedback:1m rate=6r/m" in nginx
    (out / "receive.toml").write_text((out / "receive.toml").read_text().replace("port = 8437", "port = 18438"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    with subprocess.Popen([sys.executable, "-I", "-S", str(out / "receive.pyz"), str(out / "receive.toml")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd="/", env=env) as p:
        try:
            assert p.stdout.readline() == "receive: ready on 127.0.0.1:18438 for https://site.example/streams/, for feedback alone: client and server are empty\n"
        finally:
            p.terminate()


# --- the computer of the owner ----------------------------------------------------------------------

@pytest.fixture
def home(tmp_path):
    f = Front(tmp_path, tmp_path / "server", login=False)
    root, cfg, conn = seed_archive(tmp_path / "arch")
    (root / team.DIR).mkdir(parents=True)
    (root / sending.KEYS).write_text(f"site = \"{f.site}\"\nkey = \"{FRONT_KEY}\"\n")
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("\n[features]", "\n[features]\nfeedback = true\n#", 1), encoding="utf-8")
    yield f, root, conn
    conn.close()
    f.close()


class Desk:
    def __init__(self, root):
        self.root = root

    def cfg(self):
        return archive.load_config(self.root / archive.CONFIG_NAME)


def visitor(f, text):
    b = Browser(f.receiver)
    body = json.dumps({"text": text, "page": "index.html"}).encode()
    return b.ask("POST", "/feedback", body, {"Origin": f.receiver.origin, "X-Proof": solved(body, int(f.receiver.now() // HOUR))})


def test_the_desk_reads_and_the_sync_counts(home, capsys):
    f, root, conn = home
    assert visitor(f, "too early")[0] == 404
    assert sending.tell(conn, root) and "feedback" not in capsys.readouterr().out
    assert visitor(f, "Hello")[0] == 200 and sending.tell(conn, root) and "1 text(s) of feedback" in capsys.readouterr().out and team.state(root)["feedback"] == 1
    page = TeamList(Desk(root))
    said = page.feedback()
    assert said["ready"] and said["site"] == f.site and [(r["text"], r["page"], r["day"]) for r in said["rows"]] == [("Hello", "index.html", time.strftime("%Y-%m-%d"))]
    assert page.feedback({"id": said["rows"][0]["id"], "away": True})["rows"] == []
    f.down()
    with pytest.raises(Refused, match="the program does not run"):
        page.feedback()
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text().replace("feedback = true", ""))
    assert page.feedback() == {"ready": False}


@pytest.mark.parametrize("page", ["extra/a-ride/", "extra/a-ride/?seed=4711"])
def test_a_page_beside_the_site_can_ask_too(heard, page):
    """A game below extra/ sends to the same program (T-186): the team reads where it was. A login never leads there."""
    assert write(heard, "The goat is too fast.", page=page)[0] == 200 and desk(heard)["rows"][0]["page"] == page
    assert sending._heard(GOOD | {"page": page})["page"] == page and not receive.PAGE.fullmatch(page)


GOOD = {"id": "0" * 12, "at": 1767000000, "text": "Hello", "page": "index.html"}


@pytest.mark.parametrize("row, shown", [
    (GOOD, True), (GOOD | {"person": "a" * 32, "name": "Ben\u202e\n", "is": "new"}, True), (GOOD | {"text": "x" * 9999}, True), (GOOD | {"page": "javascript:alert(1)"}, True),
    (GOOD | {"id": "../x"}, False), (GOOD | {"at": 1e300}, False), (GOOD | {"at": "x"}, False), (GOOD | {"text": 7}, False), (GOOD | {"text": "\u202e"}, False), (GOOD | {"person": "x"}, False),
    (GOOD | {"person": "a" * 32}, False), ({}, False), (7, False), (None, False)])
def test_a_server_that_was_taken_over(home, monkeypatch, row, shown):
    root = home[1]
    monkeypatch.setattr(sending, "_ask", lambda *_: {"rows": [row], "left": 0, "without": 1, "now": 1.0})
    rows = sending.heard(root, {})["rows"]
    assert len(rows) == shown and all(len(r["text"]) <= feedback.TEXT and r["page"] in ("", "index.html") and "\u202e" not in r.get("name", "") for r in rows)


@pytest.mark.parametrize("said", [{}, {"rows": 7, "left": 0, "without": 0, "now": 1}, {"rows": [], "left": "x", "without": 0, "now": 1}])
def test_an_answer_that_is_none(home, monkeypatch, said):
    monkeypatch.setattr(home[0].receiver.feedback, "desk", lambda _: said)
    with pytest.raises(sending.Silent):
        sending.heard(home[1], {})


def test_the_export_says_when_nothing_takes_it(tmp_path, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    for on, ready, warns in ((False, False, False), (True, False, True), (True, True, False)):
        cfg.features["feedback"] = on
        if ready:
            sending.setup(root, "https://site.example/")
        capsys.readouterr()
        export.export(conn, cfg, root)
        assert ("feedback is on, and" in capsys.readouterr().err) == warns
    conn.close()
