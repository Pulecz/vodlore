"""The team on the desk (T-204, D-240): trusted or new, what each one changed, and all of it taken back."""

import threading

import pytest

from tests.helpers import B
from tests.test_admin import arch, desk  # noqa: F401  (fixtures)
from tests.test_browser import browser, page  # noqa: F401  (fixtures)
from tests.test_corrections import crew, sent
from tests.test_trusted import ANA, BEN, EVE, SUBTITLE, WHERE, connected, said
from vodlore import admin, team

pytestmark = pytest.mark.browser


@pytest.fixture
def shown(desk, page):  # noqa: F811
    """Ana changed four things, and Ben one of them again; Eve is new, and two of hers wait."""
    root = desk.root
    connected(root)
    crew(root, ANA, BEN, EVE)
    sent(desk, SUBTITLE, WHERE, WHERE | {"video": B, "parts": [[0, "KR"]]}, SUBTITLE | {"t": 10.0, "was": "hello again", "now": "hello once more"})
    desk.inbox.take()
    sent(desk, SUBTITLE | {"was": "hello Koblenz", "now": "hello Trier"}, number=BEN[1], name="Ben", stem="sent-bb")
    desk.inbox.take()
    sent(desk, SUBTITLE | {"was": "hello Trier", "now": "hello Bonn"}, number=EVE[1], name="Eve", stem="sent-cc")
    assert desk.inbox.take() == 0
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#team")
    page.locator("#team li").first.wait_for()
    yield root, page
    assert page.log["errors"] == [] and page.log["failed"] == []
    server.shutdown(), server.server_close()
    server.desk.close()


def member(page, name):  # noqa: F811
    return page.locator("#team > li", has=page.locator("b", has_text=name).first)


def test_trusted_is_one_press_with_an_undo(shown):
    root, page = shown  # noqa: F811
    boxes = page.get_by_role("checkbox")
    assert [b.is_checked() for b in boxes.all()] == [True, True, False]
    page.get_by_role("checkbox", name="Trusted: Eve").check()
    page.locator("#said", has_text="What Eve says counts at once from now on.").wait_for()
    assert [p["trusted"] for p in team.team(root)] == [True, True, True]
    page.locator("#said").get_by_role("button", name="Undo").click()
    page.wait_for_function("() => [...document.querySelectorAll('#team input')].filter((b) => b.checked).length === 2")
    assert [p["trusted"] for p in team.team(root)] == [True, True, False]
    page.goto(page.url.replace("#team", "#start"))
    page.get_by_text("Eve of your team said yes; you did not mark them as trusted, so it waits for you").wait_for()


def test_everything_of_one_person_is_taken_back(shown):
    root, page = shown  # noqa: F811
    page.get_by_role("button", name="4 changes of Ana").click()
    lines = page.locator("#team .changes li")
    lines.first.wait_for()
    assert lines.count() == 4 and page.get_by_role("button", name="4 changes of Ana").get_attribute("aria-expanded") == "true"
    lines.filter(has_text="once more").get_by_role("button", name="Undo").click()
    page.locator("#said", has_text="Taken back: 1 change of Ana.").wait_for()
    assert lines.count() == 3 and said(root) == {("world", "Trier")}
    page.get_by_role("button", name="Take back everything of Ana").click()
    page.get_by_text("Take back 3 changes of Ana?").wait_for()
    page.get_by_role("button", name="No", exact=True).click()
    page.get_by_role("button", name="Take back everything of Ana").click()
    page.get_by_role("button", name="Yes, take back 3").click()
    page.locator("#said", has_text="Taken back: 2 changes of Ana. One stays, because something newer stands there: Subtitle").wait_for()
    assert lines.count() == 1 and said(root) == {("world", "Trier")}, "what Ben said later is there"


def test_off_the_list_asks_about_the_changes(shown):
    root, page = shown  # noqa: F811
    page.get_by_role("button", name="Take off the list: Ben").click()
    page.get_by_text("Should the changes of Ben go, too?").wait_for()
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Take off the list: Ben").click()
    page.get_by_role("button", name="Keep them").click()
    member(page, "Ben").get_by_text("not on the list any more").wait_for()
    assert [p["name"] for p in team.team(root)] == ["Ana", "Eve"] and said(root) == {("world", "Trier"), ("again", "once more")}
    page.get_by_role("button", name="1 change of Ben").click()
    page.get_by_role("button", name="Take back everything of Ben").click()
    page.get_by_role("button", name="Yes, take back 1").click()
    page.locator("#said", has_text="Taken back: 1 change of Ben.").wait_for()
    assert member(page, "Ben").count() == 0 and ("world", "Koblenz") in said(root)
    page.get_by_role("button", name="Take off the list: Ana").click()
    page.get_by_role("button", name="Take back all 4, too").click()
    page.locator("#said", has_text="Ana is off the team").wait_for()
    assert page.locator("#team > li").count() == 1 and said(root) == set()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
