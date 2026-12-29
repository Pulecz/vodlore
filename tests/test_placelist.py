"""The desk's page "Places" (T-125, D-173): a place that the chapters name goes into another list, or is none."""

import re
import threading

import pytest

from tests.helpers import A
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_country import arch, page_of  # noqa: F401  (fixture)
from vodlore import admin, sights
from vodlore.door import Refused


@pytest.fixture
def desk(arch):  # noqa: F811
    d = admin.Desk(arch[0])
    yield d
    d.close()


def kinds(said):
    return {p["name"]: (p["says"], p["kind"], p["n"]) for p in said["places"] if "Waterfall" not in p["name"]}


def test_the_desk_lists_them_with_the_moment_to_look_at(desk):
    said = desk.placelist.list()
    assert [(c["code"], c["n"]) for c in said["countries"]] == [("NO", 17), ("SE", 1)] and "places" not in said
    assert said["kinds"] == ["fun", "food", "sights", "nature", "none"]
    said = desk.placelist.list({"country": "NO"})
    assert kinds(said) == {"Ekeberg Sculpture Park": ("nature", "nature", 1), "Old Fish Market": ("food", "food", 1), "Stone Castle Museum": ("sights", "sights", 2)}
    by = {p["name"]: p["pic"] for p in said["places"]}
    assert (by["Ekeberg Sculpture Park"], by["Old Fish Market"]) == (f"at/{A}_200.jpg", f"{A}.jpg"), "without a frame it is that of the stream"
    with pytest.raises(Refused, match="no such country"):
        desk.placelist.list({"country": "XX"})


def test_an_answer_is_one_block_and_reaches_the_page(desk, arch):  # noqa: F811
    root = arch[0]
    before = files(root)
    moved = desk.placelist.sort({"name": "Ekeberg Sculpture Park", "kind": "sights", "page": "NO"})
    assert kinds(moved)["Ekeberg Sculpture Park"] == ("nature", "sights", 1)
    assert (root / sights.FILE).read_text(encoding="utf-8") == sights.FIRST + '\n\n[[sight]]\nname = "Ekeberg Sculpture Park"\nkind = "sights"\n'
    away = desk.placelist.sort({"name": "Stone Castle Museum", "kind": "none", "page": "NO"})
    assert desk.edits.today()[0]["what"] == "No place: Stone Castle Museum"
    shown = {p["name"]: p["kind"] for p in page_of(arch, "NO")["places"]}
    assert shown["Ekeberg Sculpture Park"] == "sights" and "Stone Castle Museum" not in shown
    assert desk.placelist.sort({"name": "Stone Castle Museum", "kind": "none"})["saved"] is None, "said already"
    back = desk.placelist.sort({"name": "Ekeberg Sculpture Park", "kind": "nature"})
    assert "Ekeberg" not in (root / sights.FILE).read_text(encoding="utf-8"), "what the name says needs no block"
    for saved in (back, away, moved):
        desk.undo({"ids": [saved["saved"]]})
    assert {k: v for k, v in files(root).items() if "/site/" not in str(k)} == {k: v for k, v in before.items() if "/site/" not in str(k)}
    assert "Stone Castle Museum" in str(page_of(arch, "NO")["places"])


@pytest.mark.parametrize("bad, why", [({"kind": "beach"}, "no such kind"), ({"kind": None}, "no such kind"), ({"name": "Lunch"}, "no chapter"), ({"name": 3}, "no chapter"),
                                      ({"name": "x" * 300 + " Park"}, "no chapter")])
def test_what_is_refused(desk, arch, bad, why):  # noqa: F811
    before = files(arch[0])
    with pytest.raises(Refused, match=why):
        desk.placelist.sort({"name": "Old Fish Market", "kind": "sights"} | bad)
    assert files(arch[0]) == before


GOOD = '[[sight]]\nname = "Old Fish Market"\nkind = "none"\n'


@pytest.mark.parametrize("text, why", [(GOOD.replace('"none"', '"beach"'), "kind is one of"), (GOOD.replace('"Old Fish Market"', '"!"'), "name is the name"),
                                       (GOOD + "day = 3\n", "day"), (GOOD + "[", "TOML")])
def test_a_broken_file_is_said_and_not_written_over(desk, arch, capsys, text, why):  # noqa: F811
    path = arch[0] / sights.FILE
    path.write_text(text, encoding="utf-8")
    with pytest.raises(Refused, match="Correct it by hand first") as e:
        desk.placelist.sort({"name": "Old Fish Market", "kind": "sights"})
    assert why in str(e.value) and path.read_text(encoding="utf-8") == text
    assert [name for name, _ in admin.broken_files(arch[0])] == [str(sights.FILE)]
    assert "Old Fish Market" in str(page_of(arch, "NO")["places"]) and "SKIPPED" in "".join(capsys.readouterr())


@pytest.mark.browser
def test_the_page_of_the_desk(page, arch):  # noqa: F811
    root = arch[0]
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address + "#places")
    page.get_by_role("link", name=re.compile("^Norway")).click()
    rows = page.locator("#places-list > li")
    rows.first.wait_for()
    assert rows.count() == 17
    page.get_by_label("Find a place").fill("museum")
    assert rows.count() == 1 and rows.locator("img").count() == 1
    page.get_by_label("Kind of Stone Castle Museum").select_option("none")
    page.locator("#said").get_by_text("It is on no page any more.").wait_for()
    assert (root / sights.FILE).exists()
    assert page.evaluate("document.activeElement.ariaLabel") == "Kind of Stone Castle Museum", "the keyboard stays where it was"
    page.get_by_role("button", name="Undo").first.click()
    page.wait_for_function("() => document.querySelector('#places-list select').value === 'sights'")
    assert not (root / sights.FILE).exists(), "the file is as it was"
    assert_clean(page)
    server.shutdown()
    server.server_close()
    server.desk.close()
