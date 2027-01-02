"""The manual on the site (D-268): nothing that the site can do is missing in it, and each example leads somewhere."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from tests.front import Front
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_every_page import quiet, told
from vodlore import archive, db, export, ideas

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
CODE = (SITE / "features.js").read_text(encoding="utf-8")
FEATURES = dict(re.findall(r"^  \{ id: \"(\w+)\", in: \"\w+\",(.*?)(?=^  \{ id: |^\];)", CODE, re.M | re.S))
# What a switch of [features] is explained by. A new switch needs a line here and, if a visitor sees it, a feature or a part of a room.
SWITCHES = {"play_here": "stream", "player": "random", "random": "random", "my_list": "list", "guess": "game", "guide": "country", "satellite": "map",
            "on_this_day": "calendar", "send": "idea", "suggest_changes": "change", "suggest": "moments", "feedback": "feedback", "count_failed": "numbers", "ideas": None}
# Pages that no feature opens: the manual and the list themselves, what a room of the manual is about, and what "Feedback" leads to.
OTHERS = {"help.html", "ideas.html", "team.html", "index.html"}


def test_every_switch_of_the_pages_is_in_the_manual():
    used = {m for f in SITE.glob("*.js") for m in re.findall(r"\bfeatures\.(\w+)(?!\w*\()", re.sub(r"//.*", "", f.read_text(encoding="utf-8")))} - {"find"}
    assert used == SWITCHES.keys(), "say in SWITCHES which feature of site/features.js explains it"
    assert {f for f in SWITCHES.values() if f} <= FEATURES.keys()


def test_every_page_is_in_the_manual():
    pages = {f.name for f in SITE.glob("*.html")}
    opened = {m for text in FEATURES.values() for m in re.findall(r"(\w+\.html)", text)}
    assert opened <= pages
    assert pages - opened <= OTHERS, "a page that no feature of site/features.js opens"


def test_its_pictures_are_there_and_small():
    named = set(re.findall(r"\"(manual-\w+\.jpg)\"", CODE))
    assert named == {f.name for f in SITE.glob("manual-*")}
    assert named and all((SITE / n).stat().st_size < 120_000 for n in named)


def test_it_does_not_say_how_the_nights_are_hidden():
    said = re.sub(r"[^a-z]+", " ", CODE.lower())
    assert not [w for w in ("hotel", "night", "sleep", "lobby", "hidden") if f" {w}" in said]


@pytest.fixture(scope="module")
def full_site(tmp_path_factory):
    """The made-up streamer with everything switched on, and the program that takes what people send."""
    spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts/demo.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    root = tmp_path_factory.mktemp("full") / "arch"
    demo.build(root, demo.datetime.date(2026, 6, 15), lines=40, weeks=40)
    toml = root / archive.CONFIG_NAME
    toml.write_text(toml.read_text(encoding="utf-8").replace("[features]", "[features]\nsend = true\nideas = true\nfeedback = true\nsuggest_changes = true", 1), encoding="utf-8")
    (root / ideas.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / ideas.FILE).write_text("[[idea]]\ncountry = \"XX\"\nname = \"Then and now\"\nwhat = \"Two pictures.\"\nsize = \"l\"\nrobot = true\n", encoding="utf-8")
    title = json.loads((root / "site/data/videos.json").read_text(encoding="utf-8"))["1"]["title"]
    (root / "data/diary/people.toml").write_text(f"[[guest]]\nname = \"Ida\"\nlink = \"https://example.org/ida\"\ntitles = [{json.dumps(title)}]\n", encoding="utf-8")
    conn = db.connect(root / "archive.db")
    export.export(conn, archive.load_config(toml), root)
    conn.close()
    front = Front(root / "site", tmp_path_factory.mktemp("server"))
    yield front.site
    front.close()


@pytest.mark.browser
def test_each_example_leads_to_a_page_with_something_on_it(page, full_site):  # noqa: F811
    page.goto(full_site + "help.html")
    quiet(page)
    links = {}
    for reader in page.locator("#readers button").all():
        reader.click()
        assert reader.get_attribute("aria-pressed") == "true"
        links |= dict(page.locator(".to-press a").evaluate_all("(all) => all.map((a) => [a.href, a.textContent])"))
    assert page.locator("#readers button").count() == 5
    assert len(links) > 20
    for href, text in links.items():
        assert href.startswith(full_site), href
        answer = page.request.get(href)
        assert answer.ok, (href, text)
        if ".html" not in href:
            continue
        page.goto(href)
        quiet(page)
        said = page.evaluate("[...document.querySelectorAll(\"main\")].map((m) => m.innerText).join(\" \")")
        assert len(said) > 40, (href, said)
        for empty in ("did not load", "No streams here yet", "No words yet", "No stream fits", "No moments chosen", "No stream here has a day", "There is no game", "No country is noted", "Choose a stream from the list", "Nothing is written here"):
            assert empty not in said, (href, text)
        at = page.evaluate("decodeURIComponent(location.hash.slice(1))")
        assert not at or not re.fullmatch(r"[a-z-]+", at) or page.locator(f"[id=\"{at}\"]").count(), (href, "leads to no place of the page")
    assert_clean(page)


@pytest.mark.browser
def test_an_address_opens_its_room_and_every_feature_has_its_part(page, full_site):  # noqa: F811
    page.goto(full_site + "ideas.html")
    quiet(page)
    ways = page.locator("#today a[href*=\"help.html#\"]").evaluate_all("(all) => all.map((a) => a.getAttribute(\"href\"))")
    assert len(ways) > 15
    page.goto(full_site + "help.html")
    quiet(page)
    assert [w for w in ways if not page.locator(f"[id=\"{w.split(chr(35))[1]}\"]").count()] == []
    first = page.locator("#manual .manual-part").first
    assert first.get_attribute("id") == "how-search" and first.locator("ol li").count() > 8, "how to search comes before everything else"
    assert any("who=" in h and "&p=" in h for h in first.locator("a").evaluate_all("(all) => all.map((a) => a.getAttribute(\"href\"))"))
    page.goto(full_site + "help.html#cutters-3")
    quiet(page)
    assert page.locator("#readers [aria-pressed=true]").inner_text() == "For whoever cuts videos"
    assert page.locator("#cutters-3").is_visible()
    page.locator(".manual-contents a").first.click()
    page.wait_for_function("() => location.hash === \"#cutters-1\"")
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("at", ["help.html", "help.html#moderators", "help.html#operators", "ideas.html"])
def test_the_manual_and_the_ideas_fit_and_can_be_read_to_somebody(page, full_site, at):  # noqa: F811
    found = {}
    for language in ("en", "ko"):
        for width in (1366, 412):
            page.set_viewport_size({"width": width, "height": 860})
            page.goto(full_site + at)
            page.evaluate("(l) => localStorage.setItem(\"language\", l)", language)
            page.goto("about:blank")
            page.goto(full_site + at)
            quiet(page)
            assert page.evaluate("document.documentElement.lang") == language
            assert page.evaluate("document.documentElement.scrollWidth") <= width, (at, language, width)
        told(page, found, language)
    assert not found, found
    assert_clean(page)

