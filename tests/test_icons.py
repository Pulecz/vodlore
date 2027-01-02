"""The icons beside the words of buttons and links (D-250), and that the scripts of a page do not take each other's names."""

import re
from pathlib import Path

import pytest

from vodlore import ways
from tests.test_browser import assert_clean, browser, goto, map_ready, page, world_trip_site  # noqa: F401  (fixtures)

SITE = Path("site")
CODE = {p.name: p.read_text(encoding="utf-8") for p in SITE.glob("*.js")}
PAGES = {p.name: p.read_text(encoding="utf-8") for p in SITE.glob("*.html")}


def test_every_drawing_is_used_and_every_name_has_one():
    drawn = set(re.findall(r"^  (\w+): '<", CODE["icons.js"].split("\n};")[0], re.M))
    asked = {n for t in PAGES.values() for n in re.findall(r'data-icon="(\w+)"', t)} | set(re.findall(r', icon: "(\w+)"', CODE["features.js"])) | set(re.findall(r'\["\w+", word\("\w+"\), "(\w+)"\]', CODE["find.js"]))
    for file, text in CODE.items():
        if file != "icons.js":
            for line in text.splitlines():
                if "iconed(" in line and not re.search(r"iconed\(\w+, [\w.]+\)|, f\.icon\)|, icon\);|, iconOf\(e\.kind\)\);|, kind\)[;.]", line):          # a name out of the page itself
                    asked |= {n for n in re.findall(r'"(\w+)"\)', line) if n in drawn} or {f"no drawing: {file}: {line.strip()}"}
    assert drawn == asked | set(ways.KINDS)                     # how somebody travels, out of trips.json


def test_a_link_to_the_map_says_map():
    """One page, one word (D-255): "globe" is the ball on it, which somebody turns or taps."""
    links = [(f, line) for f, text in CODE.items() for line in text.splitlines() if "map.html" in line or '"go"' in line]
    said = [(f, words) for f, line in links for words in re.findall(r'say\("([^"]*)"', line)]
    assert len(said) > 15 and [x for x in said if "globe" in x[1].lower()] == []


def test_an_icon_stands_beside_a_word_and_never_alone():
    for name, text in PAGES.items():
        for tag, inside in re.findall(r'<(a|button|summary|label)[^>]* data-icon="\w+"[^>]*>(.*?)</\1>', text):
            assert re.sub(r"<[^>]*>", "", inside).strip(), (name, tag)


def names_of(text):
    """What a script declares for all others: functions, classes and the names of `const` and `let` at the start of a line."""
    out = set(re.findall(r"^(?:async )?(?:function|class) (\w+)", text, re.M))
    for several, rest in re.findall(r"^(?:const|let) (?:\{([^}]*)\}|(.*))", text, re.M):
        out |= set(re.findall(r"(\w+)\s*(?:,|$)", several))
        depth, piece = 0, ""
        for ch in re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`|/(?:\\.|[^/\n])+/[a-z]*", "0", rest.split("//")[0]) + ",":
            depth += (ch in "([{") - (ch in ")]}")
            if ch == "," and depth == 0:
                out |= set(re.findall(r"^\s*(\w+)\s*=(?!=)", piece))
                piece = ""
            else:
                piece += ch
    return out


@pytest.mark.parametrize("name", sorted(PAGES))
def test_no_two_scripts_of_a_page_declare_the_same_name(name):
    """The second one does not run at all then, and half of the page is missing."""
    files = [s for s in re.findall(r'<script[^>]* src="([\w-]+\.js)"', PAGES[name])]
    for file in files:                                        # and those that come with a press
        files += [f for f in dict.fromkeys(re.findall(r'"([\w-]+\.js)"', CODE[file])) if f in CODE and f not in files]
    seen = {}
    for file in files:
        for one in names_of(CODE[file]):
            assert one not in seen, (one, seen[one], file)
            seen[one] = file
    assert {"elem": "common.js", "iconed": "icons.js"}.items() <= seen.items()


@pytest.mark.browser
def test_every_link_to_the_map_has_the_globe(page, world_trip_site):  # noqa: F811
    """One had it and the next one did not."""
    found = []
    for path in ("index.html", "trip.html", "trip.html?c=trip1", "stats.html", "year.html?y=2023"):
        goto(page, world_trip_site, path)
        links = page.locator(":is(a[href^='map.html']:not(#the-way), #the-way .go):not(header a, footer a)").filter(has_text=re.compile("map|globe"))
        links.first.wait_for()
        for one in links.all():
            if one.is_visible():
                assert one.locator("svg.icon").count() == 1, (path, one.inner_text())
                found.append(path)
    assert len(found) >= 5
    assert_clean(page)
