"""docs/MANUAL.md: what a team has to know stands in it, and goes on standing in it (T-175)."""

import re
from pathlib import Path

import pytest

from vodlore import archive, geo, takeout

MANUAL = (Path(__file__).parents[1] / "docs/MANUAL.md").read_text(encoding="utf-8")
NAME = "Hotels: what is hidden, and why"


def chapter(name):
    return re.search(rf"(?ms)^## {re.escape(name)}\n(.*?)(?=^## )", MANUAL)[1]


def cell(row, column=1):
    """What a table of the chapter says in the row that begins with `row`."""
    (line,) = [x for x in chapter(NAME).splitlines() if x.startswith(f"| {row} |")]
    return line.strip("| ").split(" | ")[column]


@pytest.mark.parametrize("section, key", sorted((s, k) for s, keys in archive.KNOWN_KEYS.items() for k in keys))
def test_every_setting_is_in_the_manual(section, key):
    written = rf"`(?:\[{section}\] )?{key}(?: = [^`]*)?`|^ *(?:# )?{key} +=|^\[\[?{section}\.{key}[\].]"
    assert re.search(written, MANUAL, re.M), f"[{section}] {key}: nobody learns of it"


def test_the_chapter_about_hotels_names_every_word_and_number():
    """The team decides by it what is hidden, so it has to say what the program does."""
    words = re.search(r"\*\*The words that are built in:\*\* (.*?)\. `hold_words`", " ".join(chapter(NAME).split()))[1]
    assert words.split(", ") == list(takeout.HOLD)
    assert cell("Hidden before and after such a word") == f"{takeout.HOLD_S} seconds"
    assert cell("Random gaps for each real one") == str(takeout.DECOYS)
    assert cell("One town") == f"{geo.TOWN_KM} km" and cell("So long away, and the next stream is another visit") == f"{geo.AWAY_DAYS} days"
    assert cell("`hold_days`") == f"`{geo.HOLD_DAYS}`" and cell("`hold_minutes`") == cell("`hold_returns`") == "`true`" and cell("`hold_words`") == "none"
    assert {k for k in archive.SITE_PRIVATE if k.startswith("hold_")} == set(re.findall(r"(?m)^\| `(hold_\w+)` \|", chapter(NAME)))


@pytest.mark.parametrize("file", ["admin_page/desk.js", "admin_page/countries.js"])
def test_the_desk_names_the_chapter_as_it_is_called(file):
    assert NAME in (Path(__file__).parents[1] / file).read_text(encoding="utf-8")
