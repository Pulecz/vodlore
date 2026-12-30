"""Whether the channel is live now (T-177, D-218): the program on the server, its files, and what the pages say."""

import json
import re
import subprocess
import sys
import time
import tomllib
import zipfile
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from tests.made_up_live import CLIENT, NAME, SECRETS, Both, text
from tests.test_browser import altered, assert_clean, browser, goto, page, talk_site  # noqa: F401  (fixtures)
from tests.test_year_page import year_site  # noqa: F401
from vodlore import archive, cli, export, live, live_setup


@pytest.fixture
def both(monkeypatch):
    b = Both()
    for place in live.PLACES.values():
        monkeypatch.setattr(place, "login", f"{b.url}/{place.key}/login")
        monkeypatch.setattr(place, "address", f"{b.url}/{place.key}/ask?" + place.address.split("?")[1])
    yield b
    b.go.set()
    b.shutdown()
    b.server_close()


def place(key, **more):
    return live.PLACES[key](**{"name": NAME, "client": CLIENT, "secret": SECRETS[key]} | more)


@pytest.fixture(params=sorted(live.PLACES))
def key(request):
    return request.param


def test_the_real_addresses():
    """Theirs, by https, and nothing else."""
    assert {(p.login, p.address) for p in live.PLACES.values()} == {
        ("https://id.twitch.tv/oauth2/token", "https://api.twitch.tv/helix/streams?user_login="), ("https://id.kick.com/oauth/token", "https://api.kick.com/public/v1/channels?slug=")}


def test_live_and_not_live(both, key):
    now, p = time.time(), place(key)
    assert live.ask(p, now) == ({"at": int(now), "since": None}, None)
    both.since[key] = int(now) - 4800
    assert live.ask(p, now) == ({"at": int(now), "since": int(now) - 4800}, None) and p.next == now + live.EVERY
    assert both.asked.count(f"/{key}/login") == 1, "one login for many questions"


def test_a_login_is_made_anew(both, key):
    p = place(key)
    p.since(time.time())
    both.tokens.clear()                                  # they do not know it any more
    assert p.since(time.time()) is None and both.asked.count(f"/{key}/login") == 2
    p.until = 0                                          # it is about to end
    assert p.since(time.time()) is None and both.asked.count(f"/{key}/login") == 3


def test_a_login_that_is_never_taken_ends(both, key, monkeypatch):
    monkeypatch.setattr(both, "tokens", type("None", (dict,), {"__setitem__": lambda *_: None})())
    assert live.ask(place(key), 0)[1] == "it answered 401" and len(both.asked) == 2


@pytest.mark.parametrize("mood", ["down", "too many", "endless", "slow", "elsewhere", "a list", "no JSON", "deep", "no data", "odd data"])
@pytest.mark.parametrize("when", ["at the login", "after it"])
def test_whatever_they_say_changes_nothing(both, key, mood, when, monkeypatch, capsys, tmp_path):
    """What is known stays as it is and grows old; the next question comes later each time."""
    monkeypatch.setattr(live, "WAIT", 0.4)
    p, path, known = place(key), tmp_path / "live.json", {}
    now = int(time.time())
    if when == "after it":
        p.since(now)
    both.mood, began = mood, time.monotonic()
    live.rounds([p], path, known, now)
    assert time.monotonic() - began < 2 and not known and not path.exists() and "/thief" not in both.asked
    waits = [round(p.next - now, -1)]
    for _ in range(12):
        p.next = 0
        live.rounds([p], path, known, now)
        waits.append(round(p.next - now, -1))
        both.go.set()
    assert waits == sorted(waits) and waits[-1] == live.LONGEST and (waits[0] == live.EVERY or mood == "too many" and waits[0] == 400)
    said = capsys.readouterr()
    assert said.err == "" and len(said.out.splitlines()) == 2 and SECRETS[key] not in said.out
    both.mood, p.next = "", 0
    live.rounds([p], path, known, now)
    assert json.loads(path.read_text()) == {key: {"at": now, "since": None}} and p.failed == 0


@pytest.mark.parametrize("change", [{"user_login": "someone"}, {"type": ""}, {"started_at": "soon"}, {"started_at": None}, {"started_at": "2020-01-01T00:00:00"},
                                    {"started_at": text(time.time() + 9000)}, {"started_at": text(time.time() - 20 * 86400)}, {"started_at": "9999-12-31T23:59:59-23:59"}])
def test_an_answer_that_can_not_be_right_is_none(change):
    said = {"data": [{"user_login": NAME, "type": "live", "started_at": text(time.time() - 60)} | change]}
    with pytest.raises(live.Silent):
        place("twitch").read(said, time.time())


@pytest.mark.parametrize("said", [[], [{"slug": "someone", "stream": {"is_live": False}}], [{"slug": NAME}], [{"slug": NAME, "stream": {"is_live": "true", "start_time": text(time.time())}}]])
def test_an_answer_of_kick_that_can_not_be_right_is_none(said):
    with pytest.raises(live.Silent):
        place("kick").read({"data": said}, time.time())


def test_the_title_goes_nowhere(both, tmp_path, capsys):
    """It can name the hotel of tonight."""
    both.since = {"twitch": time.time() - 60, "kick": time.time() - 60}
    live.rounds([place("twitch"), place("kick")], tmp_path / "live.json", {}, time.time())
    assert live.once([place("twitch"), place("kick")]) == 0
    assert "Harbour" not in (tmp_path / "live.json").read_text() + capsys.readouterr().out
    assert [p.name for p in tmp_path.iterdir()] == ["live.json"]


# --- the files for the server --------------------------------------------------------------------

@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


def settings(root, more):
    (root / "vodlore.toml").write_text(more + "\n" + (root / "vodlore.toml").read_text(encoding="utf-8"), encoding="utf-8")
    return archive.load_config(root / "vodlore.toml")


def test_the_files_for_the_server(arch, tmp_path, capsys, both):
    root, _, conn = arch
    conn.close()
    settings(root, "[live]\nkick = \"Mara\"\ntwitch = \"mara\"\n")
    ask = ["-C", str(root), "live", "setup", "--site", "https://example.org/archive/"]
    cli.main(ask)
    out = root / "data/sending/for-the-server"
    assert "live.pyz" in capsys.readouterr().out
    first = (out / "live.pyz").read_bytes()
    with zipfile.ZipFile(out / "live.pyz") as z:
        assert z.namelist() == ["__main__.py", "live.py"]
    toml = out / "live.toml"
    assert list(tomllib.loads(toml.read_text())) == ["kick", "twitch"] and "secret of" not in toml.read_text()
    toml.write_text(toml.read_text().replace('client = ""', f'client = "{CLIENT}"', 1))
    cli.main(ask)
    assert tomllib.loads(toml.read_text()) == {"kick": {"name": "mara", "client": CLIENT}, "twitch": {"name": "mara", "client": ""}}, "what was filled in stays"
    assert (out / "live.pyz").read_bytes() == first
    unit = (out / "live.service").read_text()
    assert unit.count("LoadCredential=") == 2 and "RuntimeDirectory=vodlore-live\n" in unit and "UMask=0022\n" in unit and "{" not in unit and "ProtectSystem=strict\n" in unit
    line = (out / "live-nginx.conf").read_text()
    assert "location = /archive/live.json {" in line and "alias /run/vodlore-live/live.json;" in line

    def run(*words):
        return subprocess.run([sys.executable, "-I", str(out / "live.pyz"), str(toml), *words], capture_output=True, text=True, cwd=tmp_path, timeout=20)
    assert "client in [twitch] is the Client ID" in run().stderr
    toml.write_text(toml.read_text().replace('client = ""', f'client = "{CLIENT}"'))
    assert "the secret of the application for twitch is missing" in run().stderr
    (out / "twitch-secret").write_text("x y\n")
    said = run().stderr
    assert "does not hold the secret" in said and "x y" not in said
    (out / "twitch-secret").write_text(SECRETS["twitch"] + "\n")
    (out / "kick-secret").write_text(SECRETS["kick"] + "\n")
    assert [p.key for p in live.settings(toml)] == ["twitch", "kick"]
    assert "live.pyz live.toml [--once]" in subprocess.run([sys.executable, "-I", str(out / "live.pyz")], capture_output=True, text=True, timeout=20).stderr


def test_the_program_writes_until_it_is_ended(both, tmp_path):
    """The one file, as systemd starts it: with folders for the secrets and for what it writes."""
    live_setup.program(tmp_path / "live.pyz")
    (tmp_path / "live.toml").write_text(f"[twitch]\nname = \"{NAME}\"\nclient = \"{CLIENT}\"\n")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "run").mkdir()
    (tmp_path / "secrets/twitch-secret").write_text(SECRETS["twitch"])
    both.since["twitch"] = int(time.time()) - 60
    start = f"import sys; sys.path.insert(0, {str(tmp_path / 'live.pyz')!r}); import live; live.Twitch.login = {both.url + '/twitch/login'!r}; live.Twitch.address = {both.url + '/twitch/ask?user_login='!r}; live.main()"
    p = subprocess.Popen([sys.executable, "-I", "-c", start, str(tmp_path / "live.toml")], stdout=subprocess.PIPE, text=True, env={"CREDENTIALS_DIRECTORY": str(tmp_path / "secrets"), "RUNTIME_DIRECTORY": str(tmp_path / "run")})
    try:
        assert p.stdout.readline().startswith("live: asks twitch every 60 seconds")
        assert p.stdout.readline() == "live: twitch: live\n"
        end = time.monotonic() + 10
        while not (tmp_path / "run/live.json").exists() and time.monotonic() < end:
            time.sleep(0.01)
        assert json.loads((tmp_path / "run/live.json").read_text())["twitch"]["since"] == both.since["twitch"]
    finally:
        p.kill()
        p.wait()
        p.stdout.close()


@pytest.mark.parametrize("text, says", [("", "it has the parts"), ("[youtube]\nname = \"x\"\n", "it has the parts"), ("twitch = 1\n", "name in \\[twitch\\]"),
                                        ("[twitch]\nname = \"https://www.twitch.tv/mara\"\n", "name in \\[twitch\\]"), ("[twitch]\nname = \"mara\"\nclient = 5\n", "client in \\[twitch\\]"), ("[twitch\n", "live.toml")])
def test_settings_that_are_wrong_say_what(tmp_path, text, says):
    (tmp_path / "live.toml").write_text(text)
    with pytest.raises(SystemExit, match=says):
        live.settings(tmp_path / "live.toml")


@pytest.mark.parametrize("value", ['"https://www.twitch.tv/mara"', "5", '""', '["mara"]', '"ma ra"'])
def test_a_channel_is_a_name(arch, value):
    root, _, _ = arch
    with pytest.raises(SystemExit, match="live.twitch = .*the name of the channel"):
        settings(root, f"[live]\ntwitch = {value}\n")


def test_no_channel_no_files_and_nothing_on_the_pages(arch, capsys):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    assert "live" not in json.loads((root / "site/data/meta.json").read_text())
    with pytest.raises(SystemExit, match="names no channel yet"):
        live_setup.setup(root, {}, "https://example.org/")
    with pytest.raises(SystemExit, match="--site is the address"):
        live_setup.setup(root, {"twitch": "mara"}, "http://example.org")
    export.export(conn, settings(root, "[live]\nkick = \"mara\"\ntwitch = \"Mara\"\n"), root)
    assert list(json.loads((root / "site/data/meta.json").read_text())["live"].items()) == [("kick", "mara"), ("twitch", "mara")]


def test_the_page_and_the_program_agree_on_the_places():
    script = (Path(__file__).parents[1] / "site/live.js").read_text(encoding="utf-8")
    assert set(re.findall(r'\["(\w+)", "\w+", "https://', script)) == set(live.PLACES) == archive.KNOWN_KEYS["live"] == set(live_setup.APPS)


# --- the pages ------------------------------------------------------------------------------------

NOW = 1_767_000_000                          # the clock of the server; the visitor's stands somewhere else


def on_air(page, site, said, names=None, body=None, date=True, status=200):  # noqa: F811
    """A site whose operator named the channels, on a server that has this live.json. Returns what was asked for it."""
    asked = []

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(status=status, body=json.dumps(said) if body is None else body,
                      headers={"Content-Type": "application/json"} | ({"Date": time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(NOW))} if date else {}))
    altered(page, site, "meta", lambda m: m | {"live": names or {"twitch": "mara", "kick": "mara"}})
    page.route("**/live.json", answer)
    return asked


def at(since, old=20):
    return {"at": NOW - old, "since": since}


@pytest.mark.browser
@pytest.mark.parametrize("lang, badge, line", [("en", "Live now", "Live now for 1 hour 20 minutes: Twitch, Kick"), ("ko", "\uc9c0\uae08 \ubc29\uc1a1 \uc911", "1\uc2dc\uac04 20\ubd84\uc9f8 \ubc29\uc1a1 \uc911: Twitch, Kick")])
def test_the_pages_say_it(page, year_site, lang, badge, line):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.clock.set_fixed_time("2031-01-01T00:00:00Z")              # a clock that is wrong by years changes nothing
    asked = on_air(page, year_site, {"twitch": at(NOW - 4830), "kick": at(NOW - 60)})
    goto(page, year_site, "index.html")
    page.locator("#live-now").wait_for()
    assert page.inner_text("#live-now") == badge and page.inner_text("#live-line") == line
    links = page.eval_on_selector_all("#live-now, #live-line a", "(all) => all.map((a) => [a.href, a.target, a.rel])")
    assert links == [[f"https://{x}/mara", "_blank", "noopener noreferrer"] for x in ("www.twitch.tv", "www.twitch.tv", "kick.com")]
    for name in ("words", "year"):
        goto(page, year_site, f"{name}.html")
        page.locator("#live-now").wait_for()
        assert page.locator("#live-line").count() == 0
    assert len(asked) == 3 and "/data/" not in asked[0]
    assert_clean(page)


@pytest.mark.browser
def test_the_first_one_that_is_live_gets_the_badge(page, year_site):  # noqa: F811
    on_air(page, year_site, {"twitch": at(None), "kick": at(NOW - 60)})
    goto(page, year_site, "index.html")
    page.locator("#live-now").wait_for()
    assert page.get_attribute("#live-now", "href") == "https://kick.com/mara" and page.get_attribute("#live-now", "aria-label") == "Live now: Kick"
    assert page.inner_text("#live-line") == "Live now for 1 minute: Kick"
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("said", [{"twitch": at(None), "kick": at(None)}, {"twitch": at(NOW - 60, old=181)}, {"twitch": at(NOW - 60, old=-400)}, {}, [], None, "live", {"twitch": 5}, {"twitch": {"at": "x", "since": 1}},
                                  {"youtube": at(NOW - 60)}, {"twitch": {"at": NOW, "since": "<b>"}}])
def test_nothing_known_is_nothing_said(page, talk_site, said):  # noqa: F811
    on_air(page, talk_site, said)
    with page.expect_response("**/live.json"):
        goto(page, talk_site, "index.html")
    page.evaluate("() => new Promise((done) => setTimeout(done, 0))")
    assert page.locator("#live-now, #live-line, #failure").count() == 0
    assert_clean(page)


@pytest.mark.browser
def test_no_file_or_a_broken_one_is_nothing_said(page, talk_site):  # noqa: F811
    for more in ({"status": 404}, {"body": "{\"twitch\": {"}, {"body": "<html>"}):
        page.unroute_all()
        on_air(page, talk_site, {"twitch": at(NOW - 60)}, **more)
        with page.expect_response("**/live.json"):
            goto(page, talk_site, "index.html")
        page.evaluate("() => new Promise((done) => setTimeout(done, 0))")
        assert page.locator("#live-now, #live-line, #failure").count() == 0 and page.log["errors"] == []


@pytest.mark.browser
def test_it_asks_again_and_takes_it_away(page, talk_site):  # noqa: F811
    page.clock.install(time=NOW)
    said = {"twitch": at(NOW - 60)}
    asked = on_air(page, talk_site, said)
    goto(page, talk_site, "index.html")
    page.locator("#live-line a").focus()
    with page.expect_response("**/live.json"):
        page.clock.run_for(121_000)
    page.wait_for_function("document.activeElement.textContent === 'Twitch'")
    said["twitch"] = at(None)
    with page.expect_response("**/live.json"):
        page.clock.run_for(121_000)
    page.wait_for_function("!document.getElementById('live-now') && !document.getElementById('live-line')")
    assert len(asked) == 3
    assert_clean(page)


@pytest.mark.browser
def test_a_site_without_a_channel_asks_nobody(page, talk_site):  # noqa: F811
    goto(page, talk_site, "index.html")
    assert not [u for u in page.log["requests"] if "live" in u.rsplit("/", 1)[1]]
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("width, lang", [(1366, "en"), (390, "en"), (360, "en"), (360, "ko")])
def test_there_is_room_for_it(page, year_site, width, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.set_viewport_size({"width": width, "height": 800})
    on_air(page, year_site, {"twitch": at(NOW - 4830), "kick": at(NOW - 60)})
    for name in ("index", "words"):
        goto(page, year_site, f"{name}.html")
        page.locator("#live-now").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        name_box, badge, theme = (page.locator(x).bounding_box() for x in ("#site-title", "#live-now", "#theme-toggle"))
        assert badge["x"] >= name_box["x"] + name_box["width"] and abs(badge["y"] + badge["height"] / 2 - theme["y"] - theme["height"] / 2) < 6, "in one line with the name and the buttons"
    assert_clean(page)
