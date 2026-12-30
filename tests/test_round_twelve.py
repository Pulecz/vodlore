"""The small things of the panel's round twelve (T-166), each in the page that has it."""

import json

import pytest

from tests.test_browser import altered, assert_clean, browser, goto, page, searched, told_site  # noqa: F401  (fixtures)
from tests.test_kept import kept_site, titles  # noqa: F401
from tests.test_year_page import year_site  # noqa: F401

pytestmark = pytest.mark.browser
RIGHT = "(e) => Math.round(e.getBoundingClientRect().right)"


def test_a_line_that_was_kept_is_named_by_what_was_said(page, kept_site):  # noqa: F811
    """Ten lines of one word had the names of ten chapters, three times the same one."""
    goto(page, kept_site, "words.html?q=hello")
    searched(page)
    line = page.locator("#results > li").first
    text = line.locator(".said").inner_text()
    line.get_by_role("checkbox").check()
    page.get_by_role("button", name="Keep these").click()
    page.keyboard.press("Enter")
    page.wait_for_url("**/moments.html")
    row = page.locator("#my-list li")
    row.wait_for()
    assert titles(page) == [text] and "hello" in text and row.locator(".list-text .side-meta").inner_text() == "intro, Trip One, day 1"
    with page.expect_download() as got:
        page.get_by_role("button", name="Save as a file").click()
    assert [m["title"] for m in json.loads(got.value.path().read_text(encoding="utf-8"))["moments"]] == [text]
    page.evaluate("""() => { const k = Object.keys(localStorage).find((x) => x.startsWith('list ')), l = JSON.parse(localStorage.getItem(k));
      l.items[0].n = '<b>  ' + 'x'.repeat(200); l.items.push({ ...l.items[0], t: 900, n: { a: 1 } }); localStorage.setItem(k, JSON.stringify(l)); }""")
    page.reload()
    row.nth(1).wait_for()
    first, second = titles(page)
    assert first.startswith("<b> x") and len(first) == 80 and "object" not in second, "what lies in the browser is only text"
    assert_clean(page)


def test_a_line_of_doors_or_years_has_no_hole(page, year_site):  # noqa: F811
    page.set_viewport_size({"width": 1615, "height": 1000})       # 1600 and a bar to scroll with
    altered(page, year_site, "meta", lambda m: m | {"doors": [{"title": "Shop", "href": "https://shop.example/", "picture": "globe.jpg", "text": "far away"}]})
    goto(page, year_site, "index.html")
    page.locator(".door").nth(2).wait_for()
    assert abs(page.locator(".door").last.evaluate(RIGHT) - page.locator("#newest").evaluate(RIGHT)) <= 1
    goto(page, year_site, "year.html")
    page.locator(".year-card").nth(2).wait_for()
    for n in (5, 6, 8, 9, 10, 12):
        got = page.evaluate("""(n) => { const box = document.getElementById('year-cards'), all = [...box.children];
          while (box.children.length > n) box.lastChild.remove();
          while (box.children.length < n) box.append(all[0].cloneNode(true));
          const r = (e) => e.getBoundingClientRect(), last = r(box.lastChild), whole = r(box);
          return [whole.right - last.right, whole.bottom - last.bottom, r(box.children[0]).width / last.width].map(Math.round); }""", n)
        assert got == [0, 0, 2 if n % 4 in (1, 2) else 1], n
    charts = page.locator(".two-charts > .stat-box")
    charts.first.wait_for()
    assert [c.locator("h2").inner_text() for c in charts.all()] == ["Hours live per year", "Words per hour"]


@pytest.mark.parametrize("width, columns, shown", [(1600, 2, 16), (390, 1, 8)])
def test_a_day_without_a_route_stands_in_two_columns(page, year_site, width, columns, shown):  # noqa: F811
    page.set_viewport_size({"width": width, "height": 844})
    altered(page, year_site, "meta", lambda m: m | {"features": m["features"] | {"suggest_changes": True}})        # a box "None so far."
    page.route("**/data/chapters/*.json", lambda r: r.fulfill(json={str(i): [[60 * n, f"Chapter {n}"] for n in range(20)] for i in range(1, 30)}))
    altered(page, year_site, "recap", lambda trips: {c: {k: v for k, v in t.items() if k not in ("said", "challenges")} for c, t in trips.items()})
    page.goto(year_site["url"] + "/trip.html?c=loop")
    page.locator(".day-chapters li").nth(7).wait_for()
    assert len(set(page.locator(".day-chapters li").evaluate_all("(all) => all.map((e) => Math.round(e.getBoundingClientRect().left))"))) == columns
    assert page.locator(".day-chapters li").count() == shown
    page.get_by_role("button", name=f"Show {20 - shown} more").click()
    assert page.locator(".day-chapters li").count() == 20
    title, steps, way = (page.locator(s).bounding_box() for s in (".box-day h2", ".box-day .steps", ".trip-head .to-all"))
    assert abs(title["y"] + title["height"] / 2 - steps["y"] - steps["height"] / 2) < 8, "the arrows stand beside the day"
    assert page.locator("#trip-told").inner_text().endswith("None so far.")
    if width == 390:
        text = page.locator("#trip-sums").evaluate("(p) => { const r = document.createRange(); r.selectNode(p.firstChild); return r.getBoundingClientRect().bottom; }")
        assert way["y"] >= text - 1, "the way back has a line of its own"


def test_a_day_beside_its_route_stays_in_one_column(page, told_site):  # noqa: F811
    page.set_viewport_size({"width": 1600, "height": 1000})
    page.route("**/data/chapters/*.json", lambda r: r.fulfill(json={str(i): [[60 * n, f"Chapter {n}"] for n in range(20)] for i in range(1, 30)}))
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".day-chapters li").nth(7).wait_for()
    assert page.locator(".day-chapters").first.locator("li").count() == 8
    assert len(set(page.locator(".day-chapters li").evaluate_all("(all) => all.map((e) => Math.round(e.getBoundingClientRect().left))"))) == 1
