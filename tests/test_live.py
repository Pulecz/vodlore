"""Whether the channel is live now (T-177, T-211, D-218, D-246): the program on the server, its files, and what the pages say."""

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
from tests.made_up_live import NAME, PAGES, Both, text
from tests.test_browser import altered, assert_clean, browser, goto, page, talk_site  # noqa: F401  (fixtures)
from tests.test_year_page import year_site  # noqa: F401
from vodlore import archive, cli, export, live, live_setup


@pytest.fixture
def both(monkeypatch):
    b = Both()
    for key, place in live.PLACES.items():
        monkeypatch.setattr(place, "address", f"{b.url}/{key}/{{}}")
    yield b
    b.go.set()
    b.shutdown()
    b.server_close()


@pytest.fixture(params=sorted(live.PLACES))
def key(request):
    return request.param


def place(key, name=NAME):
    return live.PLACES[key](name)


def test_the_real_addresses():
    """Theirs, by https, and what everybody can open."""
    assert {k: p.address for k, p in live.PLACES.items()} == {"twitch": "https://www.twitch.tv/{}", "kick": "https://kick.com/api/v2/channels/{}", "youtube": "https://www.youtube.com/@{}/live?ucbcb=1"}


def test_live_and_not_live(both, key):
    now, p = time.time(), place(key)
    assert live.ask(p, now) == ({"at": int(now), "since": None}, None)
    both.since[key] = int(now) - 4800
    assert live.ask(p, now) == ({"at": int(now), "since": int(now) - 4800}, None) and p.next == now + live.EVERY
    assert both.asked == [f"/{key}/{NAME}"] * 2, "one page each time, and nothing else"


@pytest.mark.parametrize("mood", ["down", "gone", "too many", "endless", "slow", "elsewhere", "a list", "another page", "deep", "nothing", "no gzip", "half", "a bomb"])
def test_whatever_they_say_changes_nothing(both, key, mood, monkeypatch, capsys, tmp_path):
    """What is known stays as it is and grows old; the next question comes later each time."""
    monkeypatch.setattr(live, "WAIT", 0.4)
    p, path, known, now = place(key), tmp_path / "live.json", {}, int(time.time())
    both.mood, began = mood, time.monotonic()
    live.rounds([p], path, known, now)
    assert time.monotonic() - began < 2 and not known and not path.exists() and "/thief" not in both.asked
    waits = [round(p.next - now, -1)]
    for _ in range(12):
        p.next = 0
        live.rounds([p], path, known, now)
        waits.append(round(p.next - now, -1))
        both.go.set()
    assert waits == sorted(waits) and waits[-1] == live.LONGEST and waits[0] == (400 if mood == "too many" else live.EVERY)
    said = capsys.readouterr()
    assert said.err == "" and len(said.out.splitlines()) == 2
    assert all(x.startswith(f"live: {key}: ") and len(x) > len(f"live: {key}: ") for x in said.out.splitlines()), "the script of the server waits for a line of each place"
    both.mood, p.next = "", 0
    live.rounds([p], path, known, now)
    assert capsys.readouterr().out == f"live: {key}: not live\n"
    assert json.loads(path.read_text()) == {key: {"at": now, "since": None}} and p.failed == 0


START = {"twitch": "startDate", "kick": "start_time", "youtube": "startTimestamp"}


@pytest.mark.parametrize("start", ["soon", None, 5, "2020-01-01T00:00:00", pytest.param(text(time.time() + 9000), id="ahead"), pytest.param(text(time.time() - 20 * 86400), id="old"),      # fixed names: each worker has another second
                                   "9999-12-31T23:59:59-23:59"])
def test_a_start_that_can_not_be_right_is_none(key, start):
    with pytest.raises(live.Silent, match="a time that can not be right"):
        place(key).read(PAGES[key](time.time() - 60, **{START[key]: start}), time.time())


def test_the_page_of_somebody_else_is_none(key):
    for since in (None, time.time() - 60):
        with pytest.raises(live.Silent):
            place(key).read(PAGES[key](since, name="someone"), time.time())


@pytest.mark.parametrize("key, more", [("twitch", {"isLiveBroadcast": False}), ("twitch", {"isLiveBroadcast": "true"}), ("kick", {"is_live": False}), ("youtube", {"isLiveNow": False, "startTimestamp": text(time.time() + 9000)})])
def test_a_stream_that_does_not_run_is_not_live(key, more):
    """Over, or announced for tonight."""
    assert place(key).read(PAGES[key](time.time() - 60, **more), time.time()) is None


def test_a_kick_that_says_nothing_about_a_stream_is_none():
    for said in ({"slug": NAME}, {"slug": NAME, "livestream": []}, {"slug": NAME, "livestream": {"is_live": "true"}}):
        with pytest.raises(live.Silent):
            place("kick").read(json.dumps(said), time.time())


def test_the_title_goes_nowhere(both, tmp_path, capsys):
    """It can name the hotel of tonight, and what is written in it decides nothing."""
    live.rounds([place(k) for k in live.PLACES], tmp_path / "live.json", {}, time.time())
    assert all(x["since"] is None for x in json.loads((tmp_path / "live.json").read_text()).values())
    both.since = dict.fromkeys(live.PLACES, time.time() - 60)
    live.rounds([place(k) for k in live.PLACES], tmp_path / "live.json", {}, time.time())
    assert live.once([place(k) for k in live.PLACES]) == 0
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
    settings(root, "[live]\nkick = \"Mara\"\ntwitch = \"mara\"\nyoutube = \"@Mara\"\n")
    ask = ["-C", str(root), "live", "setup", "--site", "https://example.org/archive/"]
    cli.main(ask)
    out = root / "data/sending/for-the-server"
    assert "live.pyz" in capsys.readouterr().out
    first = (out / "live.pyz").read_bytes()
    with zipfile.ZipFile(out / "live.pyz") as z:
        assert z.namelist() == ["__main__.py", "live.py"]
    toml = out / "live.toml"
    assert tomllib.loads(toml.read_text()) == {"kick": "mara", "twitch": "mara", "youtube": "mara"}
    cli.main(ask)
    assert (out / "live.pyz").read_bytes() == first
    unit = (out / "live.service").read_text()
    assert "Credential" not in unit and "RuntimeDirectory=vodlore-live\n" in unit and "UMask=0022\n" in unit and "{" not in unit and "ProtectSystem=strict\n" in unit
    line = (out / "live-nginx.conf").read_text()
    assert "location = /archive/live.json {" in line and "alias /run/vodlore-live/live.json;" in line

    assert [(p.key, p.name) for p in live.settings(toml)] == [("twitch", "mara"), ("kick", "mara"), ("youtube", "mara")]
    assert "live.pyz live.toml [--once]" in subprocess.run([sys.executable, "-I", str(out / "live.pyz")], capture_output=True, text=True, timeout=20).stderr


def test_the_program_writes_until_it_is_ended(both, tmp_path):
    """The one file, as systemd starts it: with a folder for what it writes."""
    live_setup.program(tmp_path / "live.pyz")
    (tmp_path / "live.toml").write_text(f"twitch = \"{NAME}\"\n")
    (tmp_path / "run").mkdir()
    both.since["twitch"] = int(time.time()) - 60
    start = f"import sys; sys.path.insert(0, {str(tmp_path / 'live.pyz')!r}); import live; live.Twitch.address = {both.url + '/twitch/{}'!r}; live.main()"
    p = subprocess.Popen([sys.executable, "-I", "-c", start, str(tmp_path / "live.toml")], stdout=subprocess.PIPE, text=True, env={"RUNTIME_DIRECTORY": str(tmp_path / "run")})
    try:
        assert p.stdout.readline().startswith("live: asks twitch every 120 seconds")
        assert p.stdout.readline() == "live: twitch: live\n"
        end = time.monotonic() + 10
        while not (tmp_path / "run/live.json").exists() and time.monotonic() < end:
            time.sleep(0.01)
        assert json.loads((tmp_path / "run/live.json").read_text())["twitch"]["since"] == both.since["twitch"]
    finally:
        p.kill()
        p.wait()
        p.stdout.close()


@pytest.mark.parametrize("text, says", [("", "it has a line for twitch, kick, youtube"), ("elsewhere = \"x\"\n", "and not 'elsewhere'"), ("twitch = 1\n", "twitch is the name"), ("youtube = \"@mara\"\n", "youtube is the name"),
                                        ("[twitch]\nname = \"mara\"\n", "twitch is the name"), ("twitch = \"https://www.twitch.tv/mara\"\n", "twitch is the name"), ("twitch = \"a/../b\"\n", "twitch is the name"), ("[twitch\n", "live.toml")])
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
    assert set(re.findall(r'\["(\w+)", "\w+", "https://', script)) == set(live.PLACES) == archive.KNOWN_KEYS["live"]


# --- the pages ------------------------------------------------------------------------------------

NOW = 1_767_000_000                          # the clock of the server; the visitor's stands somewhere else


def on_air(page, site, said, names=None, body=None, date=True, status=200):  # noqa: F811
    """A site whose operator named the channels, on a server that has this live.json. Returns what was asked for it."""
    asked = []

    def answer(route):
        asked.append(route.request.url)
        route.fulfill(status=status, body=json.dumps(said) if body is None else body,
                      headers={"Content-Type": "application/json"} | ({"Date": time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(NOW))} if date else {}))
    altered(page, site, "meta", lambda m: m | {"live": names or {"twitch": "mara", "kick": "mara", "youtube": "mara_"}})
    page.route("**/live.json", answer)
    return asked


def the_line(page):  # noqa: F811
    return " ".join(page.inner_text("#live-line").split())


def at(since, old=20):
    return {"at": NOW - old, "since": since}


@pytest.mark.browser
@pytest.mark.parametrize("lang, badge, line", [("en", "Live now", "Live now for 1 hour 20 minutes: Twitch Kick YouTube"), ("ko", "\uc9c0\uae08 \ubc29\uc1a1 \uc911", "1\uc2dc\uac04 20\ubd84\uc9f8 \ubc29\uc1a1 \uc911: Twitch Kick YouTube")])
def test_the_pages_say_it(page, year_site, lang, badge, line):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.clock.set_fixed_time("2031-01-01T00:00:00Z")              # a clock that is wrong by years changes nothing
    asked = on_air(page, year_site, {"twitch": at(NOW - 4830), "kick": at(NOW - 60), "youtube": at(NOW - 50)})
    goto(page, year_site, "index.html")
    page.locator("#live-line").wait_for()
    assert the_line(page) == line and page.locator("#live-now").count() == 0, "one of the two is enough"
    links = "(all) => all.filter((a) => a.offsetWidth).map((a) => [a.href, a.target, a.rel])"
    three = [[f"https://{x}", "_blank", "noopener noreferrer"] for x in ("www.twitch.tv/mara", "kick.com/mara", "www.youtube.com/@mara_/live")]
    assert page.eval_on_selector_all("#live-line a", links) == three
    for name in ("words", "year"):
        goto(page, year_site, f"{name}.html")
        page.locator("#live-now").wait_for()
        assert page.locator("#live-line").count() == 0 and page.inner_text("#live-now").strip() == badge and page.eval_on_selector_all("#live-now a", links) == three
        assert page.locator("#live-now a svg").count() == 3
    assert len(asked) == 3 and "/data/" not in asked[0]
    assert_clean(page)


@pytest.mark.browser
def test_only_a_place_that_is_live_has_its_sign(page, year_site):  # noqa: F811
    on_air(page, year_site, {"twitch": at(None), "kick": at(NOW - 60)})
    goto(page, year_site, "words.html")
    page.get_by_role("link", name="Live now: Kick").wait_for()
    assert page.locator("#live-now a").count() == 2 and page.locator("#live-now .short").is_hidden()
    page.set_viewport_size({"width": 390, "height": 800})
    page.get_by_role("link", name="Live", exact=True).click()                 # a phone: to the line with all of them
    page.wait_for_url("**/index.html")
    page.locator("#live-line").wait_for()
    assert the_line(page) == "Live now for 1 minute: Kick"
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("said, places", [
    ({"kick": at(NOW - 60), "youtube": at(NOW - 65, old=2400)}, "Kick YouTube"),                    # the same stream still runs at Kick
    ({"twitch": at(NOW - 60, old=900), "kick": at(NOW - 60), "youtube": at(NOW - 65, old=2400)}, "Twitch Kick YouTube"),
    ({"kick": at(NOW - 60), "youtube": at(NOW - 5000, old=2400)}, "Kick"),                           # another one, and it may be over
    ({"kick": at(NOW - 60), "youtube": at(None, old=2400)}, "Kick"),
    ({"kick": at(NOW - 60), "youtube": at(NOW - 65, old=-4000)}, "Kick")])
def test_a_place_that_gives_no_answer_stays_while_the_same_stream_runs(page, talk_site, said, places):  # noqa: F811
    on_air(page, talk_site, said)
    goto(page, talk_site, "index.html")
    page.locator("#live-line").wait_for()
    assert the_line(page).endswith(f": {places}")
    assert page.locator("#live-line svg").count() == len(places.split()) and page.locator("#live-line svg").first.bounding_box()["height"] >= 20
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("said", [{"twitch": at(None), "kick": at(None)}, {"twitch": at(NOW - 60, old=301)}, {"twitch": at(NOW - 60, old=-400)}, {}, [], None, "live", {"twitch": 5}, {"twitch": {"at": "x", "since": 1}},
                                  {"elsewhere": at(NOW - 60)}, {"twitch": {"at": NOW, "since": "<b>"}}])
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
@pytest.mark.parametrize("width, lang", [(1366, "en"), (1200, "en"), (1024, "en"), (900, "ko"), (800, "en"), (390, "en"), (360, "en"), (360, "ko")])
def test_there_is_room_for_it(page, year_site, width, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.set_viewport_size({"width": width, "height": 800})
    on_air(page, year_site, {"twitch": at(NOW - 4830), "kick": at(NOW - 60), "youtube": at(NOW - 50)})
    for name in ("moments", "words"):
        goto(page, year_site, f"{name}.html")
        page.locator("#live-now").wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        name_box, badge, theme = (page.locator(x).bounding_box() for x in ("#site-title", "#live-now", "#theme-toggle"))
        assert badge["x"] >= name_box["x"] + name_box["width"] and abs(badge["y"] + badge["height"] / 2 - theme["y"] - theme["height"] / 2) < 6, "in one line with the name and the buttons"
    assert_clean(page)
