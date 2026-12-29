"""The computer of the owner and the program on the server (sending.py, T-118): what goes, what comes, and what a
server that somebody took over can not do."""

import json
import os
import subprocess
import sys
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.front import KEY, Front
from tests.helpers import A, seed_archive
from tests.made_up_discord import CLIENT, PEOPLE, SERVER
from tests.test_receive import IDEA, MOMENT, Browser, a_file
from vodlore import admin, archive, cli, edits, export, ideas, sending, suggestions, team


@pytest.fixture
def front(tmp_path):
    f = Front(tmp_path, tmp_path / "server")
    yield f
    f.close()


@pytest.fixture
def arch(tmp_path, front):
    root, _, conn = seed_archive(tmp_path / "arch")
    (root / team.DIR).mkdir(parents=True)
    (root / sending.KEYS).write_text(f"site = \"{front.site}\"\nkey = \"{KEY}\"\n")
    people(root, "Ana")
    sending.sync(conn, root)
    yield root, conn
    conn.close()


def people(root, *names):
    (root / team.TEAM).write_text("".join(f"[[person]]\nname = \"{n}\"\nnumber = \"{PEOPLE[n]['id']}\"\n" for n in names))


class Visitor(Browser):
    def __init__(self, front, person):
        super().__init__(front.receiver)
        self.site = front.site
        self.login(person)

    def ask(self, method, path, body=None, headers=()):
        return super().ask(method, path, body, {"Origin": "/".join(self.s.site.split("/")[:3])} | dict(headers))

    def yes(self, link, person):
        import http.client
        from urllib.parse import urlencode, urlsplit
        at = urlsplit(link)
        c = http.client.HTTPConnection(at.hostname, at.port, timeout=20)
        c.request("GET", f"{at.path}?{at.query}&{urlencode({'as': person})}")
        return "/" + c.getresponse().headers["Location"].removeprefix(self.s.site + "send/")


def names(root):
    return [i["name"] for i in ideas.read(root)]


def yes(front, says=True):
    ana = Visitor(front, "Ana")
    for r in ana.get("/waiting")[1]["rows"]:
        ana.post("/answer", {"id": r["id"], "yes": says})
    return ana


def test_an_idea_from_a_person_to_the_archive_and_back(front, arch):
    root, conn = arch
    ben = Visitor(front, "Ben")
    ben.post("/send", {"idea": IDEA})
    assert sending.sync(conn, root) == {"ideas": 0, "changes": 0, "gone": 0, "waiting": 1} and names(root) == [], "nothing without a yes"
    yes(front)
    assert sending.sync(conn, root) == {"ideas": 1, "changes": 0, "gone": 0, "waiting": 0}
    (idea,) = ideas.read(root)
    assert (idea["name"], idea["what"], idea["links"], idea["by"], idea["country"]) == (IDEA["name"], IDEA["what"], IDEA["links"], "Ben", "GE")
    assert ben.post("/want", {"id": idea["id"], "on": True})[0] == 200
    assert sending.sync(conn, root)["ideas"] == 0 and names(root) == ["Cave town"], "once"
    assert ideas.shown(conn, root)["GE"][0]["want"] == 1 and ideas.shown(conn, root)["GE"][0]["id"] == idea["id"]
    edits.Edits(root).undo([edits.Edits(root).log()[-1]["id"]])
    assert names(root) == [] and sending.sync(conn, root)["ideas"] == 0 and names(root) == [], "Undo on the desk stays"
    assert Visitor(front, "Bob").get("/ideas")[1] == {"ideas": {}, "wants": {}, "gone": []}


def test_an_undo_before_the_server_heard_of_it(front, arch):
    root, conn = arch
    Visitor(front, "Ana").post("/send", {"idea": IDEA})
    sending.sync(conn, root)
    edits.Edits(root).undo([edits.Edits(root).log()[-1]["id"]])
    assert sending.sync(conn, root)["ideas"] == 0 == sending.sync(conn, root)["ideas"] and names(root) == []


def test_ideas_that_were_typed_on_the_desk_can_be_wanted_and_taken_away(front, arch):
    root, conn = arch
    (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text("[[idea]]\ncountry = \"IS\"\nname = \"Hot river\"\n\n[[idea]]\ncountry = \"GE\"\nname = \"Cable car\"\n")
    sending.sync(conn, root)
    ben, i = Visitor(front, "Ben"), ideas.id_of("IS", "Hot river")
    assert ben.post("/want", {"id": i, "on": True}) == (200, {"want": 1})
    Visitor(front, "Ana").post("/answer", {"id": i, "yes": False})
    assert sending.sync(conn, root)["gone"] == 1 and names(root) == ["Cable car"]
    edits.Edits(root).undo([edits.Edits(root).log()[-1]["id"]])
    assert sending.sync(conn, root)["gone"] == 0 and names(root) == ["Hot river", "Cable car"], "the owner put it back"
    assert ben.get("/ideas")[1]["gone"] == []


def test_changes_wait_on_the_desk_like_a_file_of_a_helper(front, arch):
    root, conn = arch
    Visitor(front, "Ben").post("/send", {"file": a_file(MOMENT | {"video": A})})
    yes(front)
    assert sending.sync(conn, root)["changes"] == 1 and sending.sync(conn, root)["changes"] == 0
    (path,) = (root / suggestions.DIR).glob("sent-*.json")
    box = json.loads(path.read_text())
    assert suggestions.parse(box["text"])["from"] == "Ben" and suggestions.parse(box["text"])["changes"] == [MOMENT | {"video": A, "note": ""}]


def test_a_hidden_word_and_a_country_of_no_return(front, arch):
    root, conn = arch
    ana = Visitor(front, "Ana")
    ana.post("/send", {"idea": IDEA})
    conn.execute("INSERT INTO blocked_words (word) VALUES ('cave')") if "word" in {r[1] for r in conn.execute("PRAGMA table_info(blocked_words)")} else None
    sending.sync(conn, root)
    assert ideas.shown(conn, root) == {}
    sending.sync(conn, root)
    assert ana.get("/ideas")[1]["ideas"] == {}, "the server does not know the word; the archive tells it to let go"
    assert front.receiver.read("SELECT COUNT(*) FROM known") == [(0,)], "and nobody can want it"
    ana.post("/send", {"idea": IDEA | {"name": "Old bath"}})
    (root / "data/diary/goal.toml").write_text("[[never]]\ncountry = \"GE\"\n")
    assert sending.sync(conn, root)["ideas"] == 0 and "Old bath" not in names(root)
    assert ana.post("/send", {"idea": IDEA})[0] == 422


def test_what_the_owner_put_back_stays(front, arch, monkeypatch):
    root, conn = arch
    (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text("[[idea]]\ncountry = \"IS\"\nname = \"Hot river\"\n")
    monkeypatch.setattr(front.receiver, "sync", lambda asked: GOOD | {"gone": [ideas.id_of("IS", "Hot river")]})
    assert sending.sync(conn, root)["gone"] == 1 and names(root) == []
    edits.Edits(root).undo([edits.Edits(root).log()[-1]["id"]])
    assert sending.sync(conn, root)["gone"] == 0 and names(root) == ["Hot river"], "a server that says it for ever takes it once"


def test_a_file_that_can_not_be_read_asks_nobody(front, arch):
    root, conn = arch
    (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text("[[idea]\n")
    with pytest.raises(sending.Broken):
        sending.sync(conn, root)
    assert Visitor(front, "Ana").get("/me")[1]["is"] == "team"


def test_an_update_goes_on_without_the_server(front, arch, capsys):
    root, conn = arch
    front.down()
    assert not sending.tell(conn, root) and "the program does not run" in capsys.readouterr().err
    front.up()
    (root / sending.KEYS).write_text(f"site = \"{front.site}\"\nkey = \"{'x' * 43}\"\n")
    assert not sending.tell(conn, root) and "does not know the key" in capsys.readouterr().err


GOOD = {"ideas": [], "changes": [], "wants": {}, "gone": [], "waiting": 0}


@pytest.mark.parametrize("said", [
    None, [], {}, GOOD | {"ideas": {}}, GOOD | {"waiting": "x"}])
def test_an_answer_that_is_none(arch, monkeypatch, said, front):
    root, conn = arch
    monkeypatch.setattr(front.receiver, "sync", lambda asked: said)
    with pytest.raises(sending.Silent):
        sending.sync(conn, root)


def test_a_server_that_was_taken_over(arch, monkeypatch, front):
    """It can put words on the list of ideas, which a person can take back, and nothing else."""
    root, conn = arch
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and "sending" not in p.parts and p.suffix != ".db" and "db-" not in p.name}
    good = IDEA | {"id": "0123456789ab", "by": "Ben"}
    bad = [good | {"id": "../../x"}, good | {"id": 7}, good | {"by": "a\nb"}, good | {"admin": 1}, good | {"links": ["javascript:x"]}, good | {"country": "XX"}, good | {"name": "x\n[[never]]"}, "x", None, {}]
    change = {"id": "0123456789ab", "from": "x", "day": "2026-12-29", "changes": [MOMENT]}
    monkeypatch.setattr(front.receiver, "sync", lambda asked: GOOD | {"ideas": bad, "gone": [7, "x", None, "../x"], "wants": {"0123456789ab": True, "x": 1, "ffffffffffff": 1e300},
        "changes": [change | {"id": "../../../diary/moments"}, change | {"changes": [MOMENT | {"video": "../x"}]}, change | {"from": "a\u202e"}, 7, change | {"day": "x"}]})
    assert sending.sync(conn, root) == {"ideas": 0, "changes": 0, "gone": 0, "waiting": 0}
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file() and "sending" not in p.parts and p.suffix != ".db" and "db-" not in p.name} == before
    assert team.state(root)["wants"] == {}


def test_the_key_goes_to_one_address(arch, monkeypatch, front):
    root, conn = arch
    front.discord.mood = "elsewhere"
    (root / sending.KEYS).write_text(f"site = \"{front.discord.url}/\"\nkey = \"{KEY}\"\n")
    with pytest.raises(sending.Silent):
        sending.sync(conn, root)
    assert "/oauth2/authorize" not in front.discord.asked


def test_the_files_for_the_server(tmp_path, monkeypatch, capsys):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    cli.main(["-C", str(root), "receive", "setup", "--site", "https://site.example/streams/"])
    out = root / sending.DIR / sending.FILES
    assert "receive.pyz" in capsys.readouterr().out and {p.name for p in out.iterdir()} == {"receive.pyz", "receive.toml", "receive.service", "nginx.conf"}
    key = tomllib.loads((root / sending.KEYS).read_text())["key"]
    assert not any(key.encode() in p.read_bytes() for p in out.iterdir()), "the key stays here"
    assert "location ^~ /streams/send/ {" in (out / "nginx.conf").read_text()
    text = (out / "receive.toml").read_text().replace("client = \"\"", f"client = \"{CLIENT}\"").replace("server = \"\"", f"server = \"{SERVER}\"")
    (out / "receive.toml").write_text(text)
    first = (out / "receive.pyz").read_bytes()
    cli.main(["-C", str(root), "receive", "setup", "--site", "https://site.example/streams/"])
    assert (out / "receive.toml").read_text() == text and (out / "receive.pyz").read_bytes() == first and tomllib.loads((root / sending.KEYS).read_text())["key"] == key
    assert set(zipfile.ZipFile(out / "receive.pyz").namelist()) == {"__main__.py", *(f"vodlore/{n}" for n in sending.PARTS)}
    assert "data/sending/" in archive.PRIVATE and (root / sending.KEYS).stat().st_mode & 0o77 == 0


def test_the_one_file_runs_without_anything_else(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    out = sending.setup(root, "https://site.example/streams/")
    (out / "discord-secret").write_text("s" * 32)
    path = out / "receive.toml"
    path.write_text(path.read_text().replace("client = \"\"", f"client = \"{CLIENT}\"").replace("server = \"\"", f"server = \"{SERVER}\"").replace("port = 8437", "port = 18437"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    with subprocess.Popen([sys.executable, "-I", "-S", str(out / "receive.pyz"), str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd="/", env=env) as p:
        try:
            assert p.stdout.readline() == "receive: ready on 127.0.0.1:18437 for https://site.example/streams/\n"
        finally:
            p.terminate()
    assert (out / "data/receive.db").stat().st_mode & 0o77 == 0


@pytest.mark.parametrize("site", ["http://site.example/", "https://site.example", "https://site.example/a b/", "https://site.example/;x/", "x"])
def test_an_address_that_is_none(tmp_path, site):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    with pytest.raises(SystemExit, match="https://"):
        sending.setup(root, site)
    assert not (root / sending.KEYS).exists()


@pytest.mark.parametrize("text, says", [
    ("[[person]]\nname = \"Ana\"\nnumber = 123456789012345678\n", "digits in quotes"), ("[[person]]\nname = \"\"\nnumber = \"123456789012345678\"\n", "name"),
    ("[[person]]\nname = \"Ana\"\nnumber = \"ana#1234\"\n", "digits"), ("[[person]]\nname = \"A\"\nnumber = \"123456789012345678\"\n" * 2, "twice"), ("[[people]]\n", "unknown section")])
def test_the_file_of_the_team(text, says):
    with pytest.raises(team.Broken, match=says):
        team.parse_team(text)


def test_an_idea_keeps_its_presses_under_another_name(tmp_path):
    from vodlore import idealist
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    (root / "data/diary").mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text("[[idea]]\ncountry = \"IS\"\nname = \"Hot river\"\n")

    class Desk:
        edits = edits.Edits(root)
        def db(self):
            import contextlib
            from vodlore import db
            return contextlib.closing(db.connect(root / "archive.db"))
    Desk.root = root
    page = idealist.IdeaList(Desk())
    page.idea({"ref": page.list()["ideas"][0]["ref"], "country": "IS", "name": "Warm river"})
    assert ideas.read(root)[0]["id"] == ideas.id_of("IS", "Hot river")



def test_the_export_says_when_nothing_takes_what_is_sent(tmp_path, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    for on, ready, warns in ((False, False, False), (True, False, True), (True, True, False)):
        cfg.features["send"] = on
        if ready:
            sending.setup(root, "https://site.example/")
        capsys.readouterr()
        export.export(conn, cfg, root)
        assert ("receive setup" in capsys.readouterr().err) == warns
    conn.close()


def test_the_desk_asks_the_server_before_it_writes_the_site_and_goes_on_without_it(tmp_path, monkeypatch):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    ran = []

    def run(command, **how):
        ran.append(command[command.index(str(root)) + 1:])
        return subprocess.CompletedProcess(command, 1 if "sync" in command else 0, b"no answer")
    monkeypatch.setattr(admin.subprocess, "run", run)
    for ready in (False, True):
        if ready:
            sending.setup(root, "https://site.example/")
        job = admin.Job(root)
        job.start()
        job.thread.join()
        assert job.failed is None
    assert ran == [["index"], ["export"], ["receive", "sync"], ["index"], ["export"]]


def test_two_that_write_at_once_lose_nothing(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.close()
    make = lambda i: edits.Edits(root).make(f"idea {i}", [("idea", str(ideas.FILE), [], [{"country": "GE", "name": f"n{i}"}])])  # noqa: E731
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(make, range(40)))
    assert len(names(root)) == 40 == len({i["id"] for i in edits.Edits(root).log()})

