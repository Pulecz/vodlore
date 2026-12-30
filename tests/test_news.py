"""The page "What's new" (T-194): data/diary/news.toml, the desk that writes it, and what a visitor sees."""

import json
import threading
import tomllib

import pytest

from tests.helpers import go
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_feedback_page import ALONE, front, write  # noqa: F401  (fixture)
from tests.test_send_page import people  # noqa: F401  (fixture)
from tests.test_way import arch  # noqa: F401  (fixture)
from vodlore import admin, export, news
from vodlore.door import Refused

CHANGE = '[[change]]\nday = "2026-02-0{}"\ntitle = "{}"\ntext = "It is there."\n'
ANSWER = '[[answer]]\nday = "2026-02-03"\nasked = "Could it be longer?\\nI like it."\ntext = "It is now."\nlink = "year.html?y=2024"\nname = "The year"\n'


def put(root, text):
    (root / news.FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / news.FILE).write_text(text, encoding="utf-8")


def shown(arch):  # noqa: F811
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    f = root / "site/data/news.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None, json.loads((root / "site/data/meta.json").read_text(encoding="utf-8")).get("news")


@pytest.mark.parametrize("text, wrong", [
    ('[[change]]\ntitle = "x"\n', "day is a date"), ('[[change]]\nday = 2026-02-01\ntitle = "x"\n', "day is a date"), ('[[change]]\nday = "20260201"\ntitle = "x"\n', "day is a date"),
    ('[[change]]\nday = "2026-02-01"\n', "title is missing"), ('[[answer]]\nday = "2026-02-01"\nasked = "x"\n', "text is missing"),
    ('[[change]]\nday = "2026-02-01"\ntitle = "a\\nb"\n', "one line"), (f'[[change]]\nday = "2026-02-01"\ntitle = "{"x" * 121}"\n', "at most 120"),
    ('[[change]]\nday = "2026-02-01"\ntitle = "x"\nlink = "https://example.org/"\n', "a page of this site"), ('[[change]]\nday = "2026-02-01"\ntitle = "x"\nlink = "javascript:alert(1)"\n', "a page of this site"),
    ('[[change]]\nday = "2026-02-01"\ntitle = "x"\nrobot = "yes"\n', "true or false"), ('[[change]]\nday = "2026-02-01"\ntitle = "x"\nwho = "Ben"\n', "unknown key"), ('[[change]]\nday = "2026-02-01"\ntitle = 5\n', "one line")])
def test_what_is_wrong_in_the_file_is_said(text, wrong):
    with pytest.raises(news.Broken, match=wrong):
        news.parse(text)


def test_the_newest_day_is_first_and_a_word_that_never_appears_keeps_an_entry_off(arch, capsys):  # noqa: F811
    root, _, conn = arch
    assert shown(arch) == (None, None)
    put(root, CHANGE.format(1, "First") + CHANGE.format(2, "Second") + "robot = true\n" + CHANGE.format(2, "Third") + ANSWER)
    said, n = shown(arch)
    assert [r["title"] for r in said["changes"]] == ["Second", "Third", "First"] and [r.get("robot") for r in said["changes"]] == [True, None, None] and n == 4
    assert said["answers"] == [{"day": "2026-02-03", "asked": "Could it be longer?\nI like it.", "text": "It is now.", "link": "year.html?y=2024", "name": "The year"}]
    conn.execute("INSERT INTO blocked_words (word) VALUES ('longer')")
    said, n = shown(arch)
    assert said["answers"] == [] and n == 3 and "never appears on the site" in capsys.readouterr().err
    put(root, "[[change")
    assert shown(arch) == (None, None) and "SKIPPED" in capsys.readouterr().err


def test_the_desk_writes_changes_and_takes_back(arch):  # noqa: F811
    root = arch[0]
    put(root, CHANGE.format(1, "First") + "robot = true\n")
    before = (root / news.FILE).read_text(encoding="utf-8")
    desk = admin.Desk(root)
    try:
        do = desk.newslist.put
        said = do({"kind": "answer", "asked": " Could it\u202e be longer? \r\n\r\n\r\nThanks ", "text": "It is now.", "link": "", "name": ""})
        [row] = [r["ref"] for r in said["news"] if r["kind"] == "answer"]
        assert row == {"day": row["day"], "asked": "Could it be longer?\n\nThanks", "text": "It is now."} and "robot" not in row
        desk.edits.undo([said["saved"]])
        assert (root / news.FILE).read_text(encoding="utf-8") == before
        [old] = tomllib.loads(before)["change"]
        assert do({"kind": "change", "ref": old, "title": "First", "text": "It is there."})["saved"] is None, "nothing was changed, so the robot stays"
        [new] = [r["ref"] for r in do({"kind": "change", "ref": old, "title": "First", "text": "It is here."})["news"]]
        assert new == {"day": "2026-02-01", "title": "First", "text": "It is here."}, "a person wrote it now"
        assert do({"kind": "change", "ref": new, "away": True})["news"] == []
        for asked, wrong in (({"kind": "change", "title": " "}, "What changed"), ({"kind": "answer", "asked": "x", "text": ""}, "Write an answer"), ({"kind": "answer", "asked": 5, "text": "x"}, "What did they ask"),
                             ({"kind": "change", "title": "x", "link": "https://example.org"}, "A page of this site"), ({"kind": "change", "title": "x" * 121}, "At most 120"),
                             ({"kind": "change", "ref": old, "title": "x"}, "changed meanwhile"), ({"kind": "stream"}, "no such thing"), ({"kind": "change", "away": True}, "no such entry")):
            with pytest.raises(Refused, match=wrong):
                do(asked)
    finally:
        desk.close()


@pytest.mark.browser
@ALONE
def test_from_a_text_to_its_answer_on_the_page(page, people, front, arch):  # noqa: F811
    root, cfg, conn = arch
    put(root, CHANGE.format(1, "A page for every year") + 'robot = true\nlink = "year.html"\n')
    ben = people("Ben")
    ben.goto(front.site + "words.html")
    write(ben, "Could the list be longer?\nThanks!")
    assert ben.locator("#feedback-box a", has_text="Answers stand on").get_attribute("href") == "news.html"
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    try:
        page.goto(server.address)
        go(page, "feedback")
        row = page.locator("#feedback-list > li")
        row.get_by_role("button", name="Answer").click()
        assert page.locator("#news-asked").input_value() == "Could the list be longer?\nThanks!" and page.locator("#news-link").input_value() == "words.html"
        assert page.evaluate("document.activeElement.id") == "news-text"
        row.locator(".news-form button.go").click()
        page.locator("#said", has_text="Write an answer.").wait_for()
        page.log["console"].clear(), page.log["failed"].clear()             # that refusal was asked for
        page.fill("#news-text", "It is now.")
        row.locator(".news-form button.go").click()
        page.locator("#said", has_text="Answered.").wait_for()
        assert page.locator("#feedback-none").is_visible()
        page.locator("#said button").click()
        row.get_by_role("button", name="Answer").wait_for()
        go(page, "news")
        page.locator("#news-list > li").first.wait_for()
        assert page.locator("#news-list > li").count() == 1, "Undo brings the text back, and the answer goes"
        go(page, "feedback")
        row.get_by_role("button", name="Answer").click()
        page.fill("#news-text", "It is now.")
        row.locator(".news-form button.go").click()
        page.locator("#said", has_text="Answered.").wait_for()
        go(page, "news")
        page.locator("#news-list > li").nth(1).wait_for()
        assert_clean(page)
    finally:
        server.shutdown()
        server.server_close()
        server.desk.close()
    export.export(conn, cfg, root)
    ben.goto(front.site + "index.html")
    ben.locator("#site-footer").get_by_role("link", name="What's new").click()
    answer = ben.locator("#answers li")
    answer.wait_for()
    assert "Could the list be longer?\nThanks!" in answer.inner_text() and "It is now." in answer.inner_text() and answer.locator(".robot").count() == 0
    assert ben.locator(".news-days .robot").count() == 1 and ben.locator(".news-days a").inner_text() == "Open it"
    ben.set_viewport_size({"width": 390, "height": 800})
    assert ben.evaluate("document.documentElement.scrollWidth") == 390
    assert_clean(ben)
