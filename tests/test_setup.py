"""`vodlore setup` without a browser: what it writes, what it refuses, who gets an answer (D-111)."""

import http.client
import http.server
import json
import re
import socket
import subprocess
import sys
import threading
import tomllib
import urllib.parse
from pathlib import Path

import pytest

from tests.helpers import A, seed_archive
from vodlore import archive, door as door_mod, overrides, setup, takeout, theme

COOKIES = 'cookies = "very-secret.txt"   # nobody sees this line'
OWN = f"""# my notes, with an "=" in them
[channel]     # the channel
urls = [
  "https://www.youtube.com/@one/streams",   # the first
  "https://www.youtube.com/@two/streams",
]

[ytdlp]
{COOKIES}
extra_args = [ '--x',   "y" ]

[site]
title = 'Old   name'

[[translate.into]]
lang = "en"
collections = ["trip1"]   # only this one
"""


@pytest.fixture
def arch(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch")
    conn.execute("UPDATE videos SET discovered_at=1")
    conn.commit()
    conn.close()
    (root / "vodlore.toml").write_text(OWN, encoding="utf-8")
    return root


def config(root):
    return (root / "vodlore.toml").read_bytes().decode()


def save(root, step, sure=False, settings=None, **given):
    s = settings or setup.Settings(root)
    s.save(step, given, setup.revision(root), sure)
    return s


def differing(old, new):
    a, b = old.splitlines(True), new.splitlines(True)
    return [x for x in a if x not in b], [x for x in b if x not in a]


# ---------- what it writes ------------------------------------------------------------------

def test_only_the_changed_setting_is_written(arch):
    save(arch, "looks", title="Trail Archive", footer="", accent="#4ea1ff")
    gone, new = differing(OWN, config(arch))
    assert gone == ["title = 'Old   name'\n"] and len(new) == 1
    assert archive.load_config(arch / "vodlore.toml").site == {"title": "Trail Archive"}
    assert (arch / "vodlore.toml.before-setup").read_text(encoding="utf-8") == OWN


def test_the_same_answers_write_nothing(arch):
    for step, given in setup.answers(arch).items():
        save(arch, step, **given)
    assert config(arch) == OWN
    assert not (arch / "vodlore.toml.before-setup").exists() and not (arch / overrides.FILE).exists()


def test_every_answer_lands_where_every_command_reads_it(tmp_path):
    root = archive.init_archive(tmp_path / "new")
    before = config(root)
    s = setup.Settings(root)
    new = {
        "channel": {"urls": ["https://www.youtube.com/@a/streams"], "title_date": False},
        "private": {"place_delay_days": 30, "hide_nights": True, "hold_minutes": True, "hold_days": 20, "hold_returns": False, "keep_removed": True,
                    "blocked_words": ["Jane Doe", "Elm Street"]},
        "looks": {"title": "Trail \"Archive\"", "streamer": "Mara", "streamer_page": "https://example.org/mara", "footer": "\u00e9t\u00e9 # not a comment", "accent": "#e0a030"},
        "visitors": {"play_here": False, "random": True, "never_random": ["storm"], "suggest": False, "on_page": True,
                     "my_list": False, "suggest_changes": True},
        "trips": {"count_failed": False},
        "translation": {"languages": [{"lang": "en", "trips": None}, {"lang": "ko", "trips": None}]},
    }
    for step, given in new.items():
        save(root, step, settings=s, **given)
    assert setup.answers(root) == new
    cfg = archive.load_config(root / "vodlore.toml")
    assert cfg.urls == new["channel"]["urls"] and cfg.title_date is False and cfg.clips_on_page is True
    assert cfg.site["place_delay_days"] == 30 and cfg.site["keep_removed"] is True
    assert cfg.features == {"play_here": False, "my_list": False, "suggest": False, "suggest_changes": True, "count_failed": False}
    assert cfg.translate_into == [{"lang": "en"}, {"lang": "ko"}]
    assert takeout.never_random(cfg) == [("storm",)]
    assert overrides._parse(root / overrides.FILE)[1] == ["Jane Doe", "Elm Street"]
    assert (root / "vodlore.toml.before-setup").read_text(encoding="utf-8") == before, "one copy, from before the first change"
    # the comments of the template are all still there
    kept = [line for line in before.splitlines() if line.lstrip().startswith("#")]
    assert [line for line in config(root).splitlines() if line in kept] == kept


def test_a_list_keeps_the_comments_of_what_stays(arch):
    save(arch, "channel", sure=True, urls=["https://www.youtube.com/@one/streams", "https://www.youtube.com/@three/streams"])
    text = config(arch)
    assert '"https://www.youtube.com/@one/streams",   # the first\n' in text and "@two" not in text
    assert archive.load_config(arch / "vodlore.toml").urls[1].endswith("@three/streams")
    save(arch, "translation", languages=[{"lang": "en", "trips": ["trip1"]}, {"lang": "ja", "trips": None}])
    assert 'collections = ["trip1"]   # only this one\n' in config(arch)
    save(arch, "translation", languages=[{"lang": "ja", "trips": None}])
    assert archive.load_config(arch / "vodlore.toml").translate_into == [{"lang": "ja"}]
    save(arch, "translation", languages=[])
    assert archive.load_config(arch / "vodlore.toml").translate_into == []


def test_windows_line_ends_stay(arch):
    (arch / "vodlore.toml").write_bytes(OWN.replace("\n", "\r\n").encode())
    save(arch, "private", place_delay_days=3)
    lines = config(arch).splitlines(True)
    old = [x for x in lines if not x.startswith("place_delay_days")]
    assert all(x.endswith("\r\n") for x in lines) and "".join(old) == OWN.replace("\n", "\r\n")


def test_words_go_above_the_tables_of_the_overrides(arch):
    text = f'# corrections\n[videos.{A}]\nhidden = true   # asked for\n'
    (arch / overrides.FILE).write_text(text, encoding="utf-8")
    save(arch, "private", blocked_words=["Jane Doe"])
    entries, blocked = overrides._parse(arch / overrides.FILE)
    assert blocked == ["Jane Doe"] and entries == {A: {"hidden": True}}
    assert "hidden = true   # asked for\n" in (arch / overrides.FILE).read_text(encoding="utf-8")
    assert config(arch) == OWN and not (arch / "vodlore.toml.before-setup").exists()


def test_a_link_to_the_settings_and_their_mode_stay(arch, tmp_path):
    real = tmp_path / "real.toml"
    (arch / "vodlore.toml").rename(real)
    real.chmod(0o600)
    (arch / "vodlore.toml").symlink_to(real)
    save(arch, "looks", title="New")
    assert (arch / "vodlore.toml").is_symlink() and "New" in real.read_text(encoding="utf-8")
    assert real.stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in tmp_path.iterdir()) == ["arch", "real.toml"], "nothing left beside it"


# ---------- colours -------------------------------------------------------------------------

@pytest.mark.parametrize("accent", ["#e0a030", "#ffff00", "#102040", "#000000", "#ffffff", "#f0f"])
def test_text_in_the_accent_reads_in_both_themes(arch, accent):
    save(arch, "looks", accent=accent)
    cfg = archive.load_config(arch / "vodlore.toml")
    colours = cfg.site["colors"]
    assert colours["accent"] == accent
    full = accent if len(accent) == 7 else "#ff00ff"
    for name, surface in (("dark", "panel"), ("light", "field")):
        tone = colours.get(name, {}).get("accent", full)
        assert setup.contrast(tone, setup.themes()[name][surface]) >= 4.5
        assert (tone == full) == (setup.contrast(full, setup.themes()[name][surface]) >= 4.5), "changed only when it must"
    assert "--accent" in theme.theme_css(cfg.site, {"accent"})


def test_the_site_s_own_blue_takes_the_lines_away_again(arch):
    save(arch, "looks", accent="#ffff00")
    assert "accent" in config(arch)
    save(arch, "looks", accent="#4ea1ff")
    assert "accent" not in config(arch) and setup.answers(arch)["looks"]["accent"] == "#4ea1ff"
    own = setup._tones()[0]
    assert setup.tones("#4EA1FF") == own


# ---------- what it refuses -----------------------------------------------------------------

@pytest.mark.parametrize("step, given, field", [
    ("channel", {"urls": ["not a link"]}, "urls"),
    ("channel", {"urls": ["https://youtu.be/dQw4w9WgXcQ"]}, "urls"),
    ("channel", {"urls": ["https://www.youtube.com/watch?v=dQw4w9WgXcQ"]}, "urls"),
    ("channel", {"urls": "https://www.youtube.com/@a"}, "urls"),
    ("private", {"place_delay_days": -1}, "place_delay_days"),
    ("private", {"place_delay_days": True}, "place_delay_days"),
    ("private", {"place_delay_days": None}, "place_delay_days"),
    ("private", {"hold_days": 0}, "hold_days"), ("private", {"hold_days": None}, "hold_days"),
    ("private", {"blocked_words": ["..."]}, "blocked_words"),
    ("looks", {"title": "two\nlines"}, "title"),
    ("looks", {"accent": "blue"}, "accent"),
    ("looks", {"streamer": "x" * 61}, "streamer"), ("looks", {"streamer": "", "streamer_page": "https://example.org"}, "streamer"),
    ("looks", {"streamer": "Mara", "streamer_page": "example.org"}, "streamer_page"),
    ("looks", {"accent": "#4ea1ff\n"}, "accent"),
    ("visitors", {"random": "yes"}, "random"),
    ("translation", {"languages": [{"lang": "English", "trips": None}]}, "languages"),
    ("translation", {"languages": ["ko"]}, "languages"),
    ("translation", {"languages": [{"lang": "ko", "trips": []}]}, "trips-ko"),
    ("translation", {"languages": [{"lang": "ko", "trips": ["nowhere"]}]}, "trips-ko"),
    ("ytdlp", {"cookies": "x"}, None),
    ("looks", {"cookies": "x"}, None),
])
def test_a_bad_answer_changes_nothing(arch, step, given, field):
    with pytest.raises(setup.Refused) as no:
        save(arch, step, **given)
    assert no.value.field == field and no.value.status in (400, 422)
    assert config(arch) == OWN and not (arch / "vodlore.toml.before-setup").exists()


@pytest.mark.parametrize("typed, kept", [
    ("@name", "https://www.youtube.com/@name/streams"),
    ("youtube.com/@name", "https://youtube.com/@name/streams"),
    ("https://www.youtube.com/@name/", "https://www.youtube.com/@name/streams"),
    ("https://www.youtube.com/@name/videos", "https://www.youtube.com/@name/videos"),
    ("https://www.youtube.com/channel/UCabc", "https://www.youtube.com/channel/UCabc/streams"),
    ("https://www.youtube.com/playlist?list=PLabc", "https://www.youtube.com/playlist?list=PLabc"),
])
def test_a_channel_link_becomes_the_one_discover_needs(typed, kept):
    assert setup.checked("channel", {"urls": [typed, "", typed]}) == {"urls": [kept]}


def test_a_link_taken_away_is_asked_about_once_more(arch):
    one = ["https://www.youtube.com/@one/streams"]
    with pytest.raises(setup.Refused, match="up to 3") as no:
        save(arch, "channel", urls=one)
    assert no.value.ask and config(arch) == OWN
    save(arch, "channel", sure=True, urls=one)
    assert archive.load_config(arch / "vodlore.toml").urls == one
    save(arch, "private", keep_removed=True)
    save(arch, "channel", urls=["https://www.youtube.com/@three/streams"])      # then nothing leaves


def test_a_file_changed_meanwhile_is_not_overwritten(arch):
    s = setup.Settings(arch)
    rev = s.state()["rev"]
    changed = OWN.replace("Old   name", "Somebody else's")
    (arch / "vodlore.toml").write_text(changed, encoding="utf-8")
    with pytest.raises(setup.Refused, match="changed on the disk"):
        s.save("looks", {"title": "Mine"}, rev)
    assert config(arch) == changed
    (arch / "vodlore.toml").write_text("[site\n", encoding="utf-8")
    with pytest.raises(setup.Refused, match="can not be read any more"):
        s.state()


def test_a_file_it_can_not_change_safely_stays(arch, monkeypatch):
    real = setup.edited
    monkeypatch.setattr(setup, "edited", lambda text, changes: real(text, changes).replace("very-secret", "lost"))
    with pytest.raises(setup.Refused, match="can not change safely"):
        save(arch, "looks", title="New")
    assert config(arch) == OWN and [p.name for p in arch.glob(".vodlore.toml*")] == []


def test_two_files_are_written_together_or_not_at_all(arch):
    (arch / overrides.FILE).write_text('[video.x]\n', encoding="utf-8")       # no command takes this file
    with pytest.raises(setup.Refused, match="Nothing was changed: .*did you mean"):
        save(arch, "private", place_delay_days=3, blocked_words=["Jane"])
    assert config(arch) == OWN and [p for p in arch.rglob(".*setup-*")] == []


# ---------- what it tells -------------------------------------------------------------------

def test_the_page_never_learns_of_the_cookies(arch):
    said = json.dumps(setup.Settings(arch).state())
    assert "secret" not in said and "cookies" not in said and "ytdlp" not in said


def test_the_next_commands_bring_the_answers_to_the_site(arch, tmp_path):
    s = setup.Settings(arch, "vodlore -C there")
    assert s.state()["next"] == []
    save(arch, "looks", settings=s, title="New")
    assert s.state()["next"] == ["vodlore -C there export"]
    save(arch, "private", settings=s, blocked_words=["Jane"])
    save(arch, "translation", settings=s, languages=[{"lang": "en", "trips": ["trip1"]}, {"lang": "ko", "trips": None}])
    assert [c.split()[-1] for c in s.state()["next"]] == ["translate", "index", "export"]
    fresh = setup.Settings(archive.init_archive(tmp_path / "new"))
    assert fresh.state()["next"] == []
    save(fresh.root, "channel", settings=fresh, urls=["@a"])
    assert fresh.state()["next"] == ["vodlore discover", "vodlore update"]


def test_translating_everything_is_asked_about_when_it_takes_days(tmp_path):
    root, _, conn = seed_archive(tmp_path / "arch", collection=True)
    conn.execute("UPDATE videos SET duration=iif(subs_path LIKE '%.ko%', 60, 3600*800), indexed_at=1")
    (n,) = conn.execute("SELECT count(*) FROM videos WHERE subs_path NOT LIKE '%.ko%'").fetchone()
    (trip,) = conn.execute("SELECT count(*) FROM video_collections JOIN videos v ON v.id=video_id "
                           "WHERE subs_path NOT LIKE '%.ko%'").fetchone()
    conn.commit()
    conn.close()
    assert n == 2 and trip
    save(root, "channel", urls=["@a"])
    w = setup.work(root, "ko")
    assert w["all"] == {"streams": n, "time": "about 3 days", "long": True}
    assert [(t["slug"], t["streams"]) for t in w["trips"]] == [("trip1", trip)]
    before = config(root)
    with pytest.raises(setup.Refused, match="about 3 days of a graphics card") as no:
        save(root, "translation", languages=[{"lang": "ko", "trips": None}])
    assert no.value.ask == "Save it for every stream" and config(root) == before
    s = save(root, "translation", languages=[{"lang": "ko", "trips": ["trip1"]}])
    assert archive.load_config(root / "vodlore.toml").translate_into == [{"lang": "ko", "collections": ["trip1"]}]
    assert s.state()["wait"] == w["trips"][0]["time"]
    assert s.state()["next"] == [f"vodlore {c}" for c in ("translate", "index", "export")], "the index reads what was translated"
    with pytest.raises(setup.Refused):
        save(root, "translation", languages=[{"lang": "ko", "trips": None}])         # from one trip to every stream
    s = save(root, "translation", sure=True, languages=[{"lang": "ko", "trips": None}])
    assert archive.load_config(root / "vodlore.toml").translate_into == [{"lang": "ko"}]
    assert s.state()["wait"] == "about 3 days"
    save(root, "translation", languages=[{"lang": "ko", "trips": None}, {"lang": "en", "trips": None}])   # asked once
    done = root / "data" / "translated"
    done.mkdir(parents=True, exist_ok=True)
    (done / f"{A}.ko.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nx\n", encoding="utf-8")
    assert setup.work(root, "ko")["all"]["streams"] == n - 1, "what is there already takes no time"


def test_undo_puts_both_files_back(arch):
    over = arch / "data" / "overrides.toml"
    assert not over.exists()
    before = (arch / "vodlore.toml").read_bytes()
    s = save(arch, "looks", title="Mine")
    save(arch, "private", settings=s, blocked_words=["Jane Doe"])
    save(arch, "looks", settings=s, title="Mine again")
    assert over.exists() and s.changed == {"looks", "private"}
    assert s.state()["archive"] == {"name": arch.name, "path": str(arch.resolve())}
    with pytest.raises(setup.Refused):
        s.undo("another revision")
    s.undo(setup.revision(arch))
    assert (arch / "vodlore.toml").read_bytes() == before and not over.exists()
    assert s.state()["changed"] == [] and s.state()["next"] == []
    assert not list(arch.rglob("*.part"))

    over.write_text('# mine\nblocked_words = ["Oak"]\n', encoding="utf-8")       # a file that was there comes back
    save(arch, "private", settings=s, blocked_words=["Oak", "Elm"])
    s.undo(setup.revision(arch))
    assert over.read_text(encoding="utf-8") == '# mine\nblocked_words = ["Oak"]\n'


def test_undo_keeps_what_the_desk_wrote_in_between(arch):
    from vodlore import edits
    over, conf = arch / "data" / "overrides.toml", arch / "vodlore.toml"
    s = save(arch, "private", blocked_words=["Jane Doe"])
    edits.Edits(arch).make("A minute out", [("cut", "data/overrides.toml", [], [{"video": A, "cut": "0:10-0:20"}])])
    save(arch, "private", settings=s, blocked_words=["Jane Doe", "Elm"])             # the wizard wrote after it, too
    s.undo(setup.revision(arch))
    held = tomllib.loads(over.read_text(encoding="utf-8"))
    assert held["videos"][A]["cut"] == ["0:10-0:20"] and not held.get("blocked_words")
    assert s.state()["changed"] == []

    before = conf.read_text(encoding="utf-8")
    save(arch, "looks", settings=s, title="Mine")
    save(arch, "translation", settings=s, sure=True, languages=[{"lang": "ko", "trips": None}])
    conf.write_text(conf.read_text(encoding="utf-8").replace("[ytdlp]\n", "[ytdlp]\nsleep_max = 3   # by hand\n"), encoding="utf-8")
    s.undo(setup.revision(arch))
    now = conf.read_text(encoding="utf-8")
    want = before.replace("[ytdlp]\n", "[ytdlp]\nsleep_max = 3   # by hand\n")
    assert tomllib.loads(now) == tomllib.loads(want) and now.split("[[translate")[0] == want.split("[[translate")[0]

    save(arch, "private", settings=s, blocked_words=["Oak"])
    over.write_text(over.read_text(encoding="utf-8").replace("Oak", "Ash"), encoding="utf-8")
    with pytest.raises(setup.Refused, match="in the same lines"):
        s.undo(setup.revision(arch))
    assert "Ash" in over.read_text(encoding="utf-8") and not list(arch.rglob("*.part")) and not list(arch.rglob(".*setup-*"))


def test_undo_never_takes_a_hand_edit_away(arch):
    s = save(arch, "looks", title="Mine")
    rev = setup.revision(arch)
    path = arch / "vodlore.toml"
    path.write_text(path.read_text(encoding="utf-8") + "\n# by hand\n", encoding="utf-8")
    with pytest.raises(setup.Refused, match="changed on the disk"):
        s.undo(rev)
    assert "# by hand" in path.read_text(encoding="utf-8")


def test_a_new_table_stands_apart_from_the_one_above():
    text = '[site]\ntitle = "x"\n\n[[translate.into]]\nlang = "en"\n'
    new = setup.edited(text, {("clips", "on_page"): True})
    assert new == text + "\n[clips]\non_page = true\n"
    crlf = setup.edited(text.replace("\n", "\r\n"), {("clips", "on_page"): True})
    assert "\r\n\r\n[clips]" in crlf


def test_the_next_commands_are_called_the_way_setup_was(monkeypatch):
    monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    assert door_mod.started_as(None) == "vodlore" and door_mod.started_as("my archive") == "vodlore -C 'my archive'"
    said = subprocess.run(["uv", "run", "--no-project", "--python", sys.executable, "python", "-c",
                           "import os; print(os.environ.get('UV_RUN_RECURSION_DEPTH'))"], capture_output=True, text=True)
    assert said.returncode == 0 and said.stdout.strip() != "None", "uv marks what it starts"
    monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", said.stdout.strip())
    assert door_mod.started_as("practice") == "uv run vodlore -C practice"


def test_the_model_is_looked_for_where_the_settings_say(arch):
    class Ollama(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"models": [{"name": "mine:latest"}]}).encode()
            self.send_response(200 if self.path == "/api/tags" else 404)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ollama) as fake:
        threading.Thread(target=fake.serve_forever, args=(0.02,), daemon=True).start()
        url = f"http://127.0.0.1:{fake.server_port}"
        for name, found in (("mine", True), ("other", False)):
            (arch / "vodlore.toml").write_text(f'[translate]\nmodel = "{name}"\nurl = "{url}"\n', encoding="utf-8")
            assert setup.model(arch) == {"name": name, "found": found}
        fake.shutdown()
    assert setup.model(arch) == {"name": "other", "found": False}, "nobody answers there now"


# ---------- the door ------------------------------------------------------------------------

@pytest.fixture
def door(arch):
    server = setup.Server(arch)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def knock(server, method, name, body=None, key=None, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    headers = {k.replace("_", "-"): v for k, v in headers.items()}
    if body is not None:
        headers.setdefault("Content-Type", "application/json")
        body = body if isinstance(body, bytes) else json.dumps(body).encode()
    conn.request(method, f"/{server.key if key is None else key}/{name}", body, headers)
    r = conn.getresponse()
    said = r.status, r.read(), r.headers
    conn.close()
    return said


def test_the_door_opens_for_its_own_page_only(door, arch):
    assert door.server_address[0] == "127.0.0.1"
    status, body, headers = knock(door, "GET", "")
    assert status == 200 and b"setup.js" in body and headers["Cache-Control"] == "no-store"
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    own = f"127.0.0.1:{door.server_port}"
    good = {"step": "looks", "answers": {"title": "Good"}, "rev": setup.revision(arch)}
    refused = [
        (404, "GET", "state", None, {"key": "x" * 32}), (404, "GET", "state", None, {"key": ""}),
        (404, "GET", "", None, {"key": "%C3%A9"}),
        (404, "GET", "../vodlore.toml", None, {}), (404, "GET", "vodlore.toml", None, {}),
        (421, "GET", "state", None, {"Host": f"evil.example:{door.server_port}"}), (421, "GET", "state", None, {"Host": "[::1"}),
        (403, "POST", "save", good, {"Origin": "http://[::1"}),
        (421, "POST", "save", good, {"Host": "evil.example"}),
        (404, "POST", "save", good, {"key": "wrong"}),
        (403, "POST", "save", good, {"Sec_Fetch_Site": "cross-site"}),
        (403, "POST", "save", good, {"Sec_Fetch_Site": "same-site"}),
        (403, "POST", "save", good, {"Origin": "http://evil.example"}), (403, "POST", "save", good, {"Origin": "null"}),
        (403, "POST", "close", {}, {"Origin": f"http://127.0.0.1:{door.server_port + 1}"}),
        (400, "POST", "save", good, {"Content_Type": "text/plain"}),
        (400, "POST", "save", b"[" * 5000, {}), (400, "POST", "save", b"[]", {}),
        (400, "POST", "save", b"x" * (door_mod.MAX_BODY + 1), {}), (404, "POST", "nothing", {}, {}),
    ]
    for want, method, name, body, more in refused:
        status, said, _ = knock(door, method, name, body, **more)
        assert status == want, (method, name, more)
        assert b"secret" not in said and door.key.encode() not in said
    assert config(arch) == OWN and not door.closed.is_set()
    # its own page, also through `ssh -L` with another port in front
    for more in ({"Sec_Fetch_Site": "same-origin", "Origin": f"http://{own}"}, {"Origin": "http://localhost:9000", "Host": "localhost:9000"}):
        good["answers"]["title"] += "!"
        good["rev"] = setup.revision(arch)
        status, said, _ = knock(door, "POST", "save", good, **more)
        assert status == 200 and json.loads(said)["answers"]["looks"]["title"] == good["answers"]["title"]
    assert knock(door, "POST", "close", {})[0] == 200 and door.closed.wait(5)


def test_a_refused_answer_names_its_field(door, arch):
    status, said, _ = knock(door, "POST", "save", {"step": "looks", "answers": {"accent": "red"}, "rev": setup.revision(arch)})
    assert status == 422 and json.loads(said) == {"error": "A colour looks like #4ea1ff.", "field": "accent", "ask": False}
    assert json.loads(knock(door, "GET", "tones/ffff00")[1])["dark"] == "#ffff00"
    assert knock(door, "GET", "tones/zz")[0] == 422
    for page in ("setup.js", "setup.css", "app.css"):
        assert knock(door, "GET", page)[0] == 200


def test_the_command_ends_when_the_page_closes_it(arch):
    p = subprocess.Popen([sys.executable, "-m", "vodlore.cli", "-C", str(arch), "setup", "--no-browser"],
                         stdout=subprocess.PIPE, text=True)
    try:
        address = p.stdout.readline().split()[-1]
        port, key = address.removeprefix("http://127.0.0.1:").rstrip("/").split("/")
        conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
        conn.request("GET", f"/{key}/state")
        state = json.loads(conn.getresponse().read())
        assert state["answers"]["looks"]["title"] == "Old   name"
        conn.request("POST", f"/{key}/close", b"{}", {"Content-Type": "application/json"})
        assert conn.getresponse().status == 200
        rest, _ = p.communicate(timeout=20)
        assert p.returncode == 0 and rest.endswith("Setup closed. Nothing was changed.\n")
    finally:
        p.kill()


def test_it_ends_by_itself_and_says_a_broken_file_first(arch, capsys):
    setup.run(arch, browser=False, idle=0.2)
    assert "nobody pressed anything" in capsys.readouterr().out
    (arch / "vodlore.toml").write_text("[site\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="invalid TOML"):
        setup.run(arch, browser=False)


def test_the_browser_opens_only_where_there_is_a_screen(arch, monkeypatch, capsys):
    opened, held = [], []

    def browser(url):                                       # what other users of the computer can read
        page = Path(urllib.parse.unquote(url.removeprefix("file://")))
        opened.append(url)
        held.append((page.read_text(encoding="utf-8"), page.stat().st_mode & 0o777, page))
    monkeypatch.setattr(door_mod.webbrowser, "open", browser)
    monkeypatch.setenv("DISPLAY", ":9")
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    setup.run(arch, idle=0.1)
    address = re.search("http://[^ \n]*/[^ \n]*/", capsys.readouterr().out)[0]
    (page, mode, path), key = held[0], address.split("/")[3]
    assert len(opened) == 1 and len(key) > 20 and key not in opened[0]
    assert f"url={address}\"" in page and mode == 0o600 and not path.exists()
    monkeypatch.setenv("SSH_CONNECTION", "a b c d")
    setup.run(arch, idle=0.1)
    assert len(opened) == 1 and "ssh -L" in capsys.readouterr().out


def test_nobody_else_answers_where_a_browser_may_ask_first(arch):
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as other:
        try:
            other.bind(("::1", 0))
        except OSError:
            pytest.skip("no ::1 on this computer")
        other.listen()
        with pytest.raises(SystemExit, match="can not be used"):
            setup.run(arch, port=other.getsockname()[1], browser=False, idle=0.1)
    server = setup.Server(arch)
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as other, pytest.raises(OSError):
            other.bind(("::1", server.server_port))
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as asks, pytest.raises(ConnectionRefusedError):
            asks.connect(("::1", server.server_port))
    finally:
        server.server_close()
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as other:
        other.bind(("::1", server.server_port))              # it is given back


def test_the_spike_s_promise_holds_for_the_template():
    text = archive.CONFIG_TEMPLATE
    new = setup.edited(text, {("site", "place_delay_days"): 30, ("site", "colors", "accent"): "#e0a030"})
    gone, _ = differing(text, new)
    assert gone == [] and tomllib.loads(new)["site"]["colors"] == {"accent": "#e0a030"}
