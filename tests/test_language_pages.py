
"""T-085 in a real browser: every page in a made-up language whose words are the English ones in
brackets, so a text without brackets is one that nobody can translate; and every page in Korean."""

import json
import re

import pytest

from tests.test_browser import assert_clean, browser, goto, page, told_site, trip_site  # noqa: F401  (fixtures)
from tests.test_every_page import AXE, PAGES, RULES, quiet
from tests.test_language import SITE, every_text

pytestmark = pytest.mark.browser
KO = json.loads((SITE / "lang/ko.json").read_text(encoding="utf-8"))
# What stands on the pages in every language: the button that names the next one, and the
# line that the map's licence prescribes.
SAME = {"English", "map data \u00a9", "OpenStreetMap", "contributors -", "Protomaps"}
TEXTS = """() => {
  const out = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const e = walk.currentNode.parentElement;
    if (!e.closest("noscript, script, style, .maplibregl-map")) out.push(walk.currentNode.data);
  }
  for (const e of document.body.querySelectorAll("[aria-label], [title], [placeholder]")) {
    if (!e.closest("noscript, .maplibregl-map")) out.push(...["aria-label", "title", "placeholder"].map((a) => e.getAttribute(a) || ""));
  }
  return [...new Set(out.map((t) => t.trim().replace(/\\s+/g, " ")))];
}"""


def speaks(page, site, words):  # noqa: F811
    """The next pages are in the second language; `words`: what its file says."""
    page.route("**/lang/ko.json", lambda r: r.fulfill(json=words))
    page.add_init_script("localStorage.setItem('language', 'ko')")


def of_the_archive(site):
    """Every text in the site's data files: titles, names, words. Nobody translates those."""
    out = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                out.add(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            out.add(" ".join(x.split()))
    for f in (site["root"] / "site/data").rglob("*.json"):
        walk(json.loads(f.read_text(encoding="utf-8")))
    for f in (site["root"] / "data/subs").glob("*.srt"):         # the page shows which two words were said together
        said = [x for x in f.read_text(encoding="utf-8").split() if re.fullmatch(r"[a-z]+", x)]
        out |= {f"{x} {y}" for x, y in zip(said, said[1:])}
    return out


def untranslated(page, known):  # noqa: F811
    """A language with its code comes from the browser ("\uc601\uc5b4 (en)"), a line with dots at an end from the captions."""
    left = []
    for text in page.evaluate(TEXTS):
        if re.fullmatch(r"[\uac00-\ud7a3]+ \([a-z]{2}\)", text) or text.startswith("...") or text.endswith("..."):
            continue
        bare = re.sub(r"\u00ab[^\u00ab\u00bb]*\u00bb", "", re.sub(r"\u00ab[^\u00ab\u00bb]*\u00bb", "", text))    # one may stand in another
        parts = [p for p in re.split(r" - |, |: | \u2014 ", bare) if re.search("[A-Za-z]{2}", p)]
        left += [text for p in parts if p.strip() not in known and not re.fullmatch(r"[\d.,]+ km|[\d:]+", p.strip())]
    return sorted(set(left))


@pytest.mark.parametrize("path", PAGES)
def test_every_text_of_a_page_can_be_translated(page, told_site, path):  # noqa: F811
    known = of_the_archive(told_site) | SAME | {t.split(" [")[0] for t in of_the_archive(told_site)}
    speaks(page, told_site, {t: f"\u00ab{t}\u00bb" for t in every_text()})
    page.goto(f"{told_site['url']}/{path}")
    quiet(page)
    assert "\u00ab" in page.locator("header").inner_text()
    assert untranslated(page, known) == []
    # what a press brings: the random moment, the player, a longer list, the words of a place
    page.locator("#random-moment").click()
    page.locator(".player").wait_for()
    assert untranslated(page, known) == []
    page.locator(".player :is(.play, button.best-one)").first.click()
    page.locator(".player iframe").wait_for()
    assert untranslated(page, known) == []


def test_the_browser_chooses_the_language_and_the_button_another(browser, told_site):  # noqa: F811
    ctx = browser.new_context(locale="ko-KR")
    pg = ctx.new_page()
    held = []
    pg.route("**/lang/ko.json", lambda r: held.append(r))
    with pg.expect_request("**/lang/ko.json"):
        pg.goto(told_site["url"] + "/index.html", wait_until="domcontentloaded")
    seen = "() => getComputedStyle(document.querySelector(\"label:has(#f-year)\")).visibility"
    assert pg.evaluate(seen) == "hidden", "nobody sees the English first"
    held[0].continue_()
    pg.locator("#videos > li").first.wait_for()
    assert pg.evaluate(seen) == "visible" and pg.locator("html").get_attribute("lang") == "ko"
    assert pg.locator("nav a").first.inner_text() == KO["Streams"]
    button = pg.locator("#language")
    assert button.inner_text() == "English" and button.get_attribute("lang") == "en"
    button.click()
    pg.wait_for_function("document.documentElement.lang === 'en' && document.querySelector('#language')")
    pg.locator("#videos > li").first.wait_for()
    assert pg.locator("nav a").first.inner_text() == "Streams"
    pg.goto(told_site["url"] + "/year.html")
    pg.locator(".strip > div").first.wait_for()
    assert pg.locator("html").get_attribute("lang") == "en", "the choice stays"
    ctx.close()


def test_without_its_file_the_page_is_english_and_says_so(page, told_site):  # noqa: F811
    page.route("**/lang/ko.json", lambda r: r.fulfill(status=404))
    page.add_init_script("localStorage.setItem('language', 'ko')")
    page.goto(told_site["url"] + "/index.html")
    page.locator("#videos > li").first.wait_for()
    assert page.locator("nav a").first.inner_text() == "Streams" and page.locator("nav a").first.is_visible()
    assert "lang/ko.json: 404" in page.get_by_role("alert").inner_text()


@pytest.mark.parametrize("path", PAGES)
def test_every_page_in_korean(page, told_site, path):  # noqa: F811
    page.add_init_script("localStorage.setItem('language', 'ko')")
    for width in (1440, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(f"{told_site['url']}/{path}")
        quiet(page)
        assert page.evaluate("document.documentElement.scrollWidth") <= width, width
        assert page.locator("nav a").first.inner_text() == KO["Streams"]
        assert not re.search(r"\{\w+\}", page.locator("body").inner_text())
    page.add_script_tag(path=str(AXE))
    found = page.evaluate("(rules) => axe.run(document, { runOnly: rules })", RULES)["violations"]
    # axe compares whole words; Korean writes "4 h" as one, so "4" is in its label and not a word of it
    found = [v for v in found if v["id"] != "label-content-name-mismatch"]
    assert not [(v["id"], v["nodes"][0]["html"][:150]) for v in found]
    assert_clean(page)


def test_numbers_and_days_in_korean(page, told_site):  # noqa: F811
    page.add_init_script("localStorage.setItem('language', 'ko')")
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".box-day").wait_for()
    assert page.locator("#trip-when").inner_text().startswith("2025\ub144 4\uc6d4 18\uc77c")
    assert page.locator(".box-day h2").inner_text() == KO["Day {n}"].replace("{n}", "1")
    assert page.locator("#trip-sums a").inner_text() == KO["All trips"]


@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_top_bar_is_one_line_and_the_search_box_has_room(page, told_site, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.goto(f"{told_site['url']}/words.html?q=ferry")
    quiet(page)
    for width in range(860, 1500, 40):
        page.set_viewport_size({"width": width, "height": 800})
        assert page.locator("header").bounding_box()["height"] < 60, width
        assert page.locator("#q").bounding_box()["width"] > 250, width
        assert page.evaluate("document.documentElement.scrollWidth") == width
