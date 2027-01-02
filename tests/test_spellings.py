"""How the captions write a name (T-251, D-275): the file, what the site gets of it, and the button below a search."""

import json

import pytest

from tests.helpers import A, B, seed_archive
from tests.test_browser import _served, assert_clean, browser, page, searched  # noqa: F401  (fixtures)
from vodlore import archive, export, spellings, takeout
from vodlore.diary import Broken

WAYS = "[[name]]\nname = \"Hello\"\nalso = [\"Bear\", \"Hallow\"]\n"


def write(root, text):
    path = root / spellings.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_name_and_how_it_is_written():
    assert spellings.parse(WAYS) == [["hello", "bear", "hallow"]] and spellings.parse("") == []
    assert spellings.parse("[[name]]\nname = \"Zo\\u00eb\"\nalso = [\"ZOE\", \"Soe\"]\n") == [["zoe", "soe"]], "as the search folds them"


@pytest.mark.parametrize("text, says", [
    ("[[name]]\nname = \"Mara\"\n", "1 to 20 spellings"), ("[[name]]\nname = \"Mara\"\nalso = \"Marah\"\n", "1 to 20 spellings"),
    ("[[name]]\nname = \"Mara\"\nalso = [\"my Mara\"]\n", "not one word"), ("[[name]]\nalso = [\"Marah\"]\n", "not one word"),
    ("[[name]]\nname = \"Mara\"\nalso = [7]\n", "not one word"), (WAYS + "[[name]]\nname = \"Mara\"\nalso = [\"bear\"]\n", "is name 1 already"),
    ("[[name]]\nname = \"Mara\"\nas = [\"Marah\"]\n", "unknown key"), ("[[names]]\n", "unknown section")])
def test_what_it_does_not_take(text, says):
    with pytest.raises(Broken, match=says):
        spellings.parse(text)


def test_the_site_gets_what_was_said_and_nothing_that_was_taken_out(tmp_path, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    assert spellings.build(conn, root) is None
    write(root, WAYS)
    assert spellings.build(conn, root) == [{"said": ["hello", "bear"], "not": ["hallow"]}], "nobody said the third one"
    export.export(conn, cfg, root)
    assert json.loads((root / "site" / spellings.NAME).read_text(encoding="utf-8")) == [{"said": ["hello", "bear"], "not": ["hallow"]}]
    assert not export.diary_pending(conn, root / "site", None, cfg)
    write(root, WAYS.replace("Bear", "World"))
    assert export.diary_pending(conn, root / "site", None, cfg), "`update` writes the site again when only this file changed"
    conn.execute("INSERT INTO blocked_words (word) VALUES (?)", ("world",))
    assert takeout.blocked_of(conn) and spellings.build(conn, root) == [{"said": ["hello"], "not": ["hallow"]}]
    write(root, "[[name]]\nname = 7\n")
    assert spellings.build(conn, root) is None and "file SKIPPED" in capsys.readouterr().err
    (root / spellings.FILE).unlink()
    conn.execute("DELETE FROM blocked_words")
    export.export(conn, cfg, root)
    assert not (root / "site" / spellings.NAME).exists()


@pytest.mark.browser
def test_a_search_for_one_offers_all(page, tmp_path):  # noqa: F811
    root, cfg, conn = seed_archive(tmp_path / "arch")
    write(root, WAYS)
    export.export(conn, cfg, root)
    with _served(root, conn, archive.Config()) as site:
        line = page.locator("#spelled")
        page.goto(site["url"] + "/words.html?q=world")
        searched(page)
        assert line.is_hidden(), "no name was asked for"
        for asked, other, found in (("Bear", "hello", "hello|bear"), ("hello", "bear", "hello|bear"), ("hello world", "bear", "hello world|bear world")):
            page.fill("#q", asked)
            page.keyboard.press("Enter")
            line.get_by_text(f"The captions also write {other}.").wait_for()
            line.get_by_role("button", name="Search for all").click()
            line.wait_for(state="hidden")
            searched(page)
            assert sorted(page.input_value("#q").split("|")) == sorted(found.split("|")) and "q=" in page.url
        page.fill("#q", "hello|bear")
        page.keyboard.press("Enter")
        page.locator("#spelled").wait_for(state="hidden")
        searched(page)
        everywhere = page.inner_text("#summary")
        for asked, says, lines in (("Hallow", "No caption writes hallow. These are the places with hello, bear.", None),
                                   ("hallow world", "No caption writes hallow. These are the places with hello, bear.", 2)):
            page.fill("#q", asked)
            page.keyboard.press("Enter")
            line.get_by_text(says).wait_for()
            searched(page)
            assert line.locator("button").count() == 0 and page.input_value("#q") == asked and f"q={asked.replace(' ', '+')}" in page.url, "what was typed stays"
            assert page.locator("#results mark").count() >= 2, "and what was found is marked"
            assert lines is None or page.locator("#results > li").count() == lines
        page.fill("#q", "hallow")
        page.keyboard.press("Enter")
        page.wait_for_function("(all) => document.querySelector('#summary').textContent === all", arg=everywhere)
        ways = page.evaluate("document.querySelector('#q').value = 'hallow hallow hallow hallow hallow hallow hallow'")
        page.keyboard.press("Enter")
        searched(page)
        assert ways and line.is_visible(), "a phrase full of them does not become thousands"
        page.fill("#q", "bear")
        page.keyboard.press("Enter")
        line.get_by_role("button", name="Search for all").click()
        line.wait_for(state="hidden")
        searched(page)
        for yid in (A, B):
            page.locator(f"#results a[href*='{yid}']").first.wait_for()
        assert_clean(page)
