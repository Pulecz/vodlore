"""What somebody new stumbles over (T-101): a way to the years from every page, who made the site,
and four places where one thing lay over another."""

import json
import re
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from tests.test_browser import altered, assert_clean, browser, goto, page, told_site  # noqa: F401  (fixtures)
from tests.test_year_page import opened, year_site  # noqa: F401
from vodlore import archive, export, preview, report

PAGES = ("index.html", "words.html", "year.html", "trip.html", "moments.html", "guess.html", "help.html", "ideas.html", "news.html")
LINE = {"en": "Unofficial, made by a fan. Should something go away? Tell Sam.",
        "ko": "\ube44\uacf5\uc2dd \ud32c \uc0ac\uc774\ud2b8\uc785\ub2c8\ub2e4. \uc9c0\uc6cc\uc57c \ud560 \uac83\uc774 \uc788\uc73c\uba74 Sam\uc5d0\uac8c \uc54c\ub824 \uc8fc\uc138\uc694."}
OVER = """([one, other]) => { const [a, b] = [one, other].map((q) => document.querySelector(q).getBoundingClientRect());
  return [Math.round(b.left - a.right), a.width > 0 && b.width > 0]; }"""


def speak(page, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem(\"language\", \"{lang}\")")


def meta_with(page, site, **more):  # noqa: F811
    """The pages of `site` as if its settings held `more`."""
    meta = json.loads((site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
    page.route("**/data/meta.json", lambda r: r.fulfill(json=meta | {"site": meta["site"] | more}))


@pytest.mark.parametrize("key", ["made_by", "streamer"])
@pytest.mark.parametrize("name", [7, "", " Sam", "a\nb", "x" * 61])
def test_a_name_that_is_none_stops_the_export(tmp_path, name, key, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.site = cfg.site | {key: name}
    if name == "":
        export.export(conn, cfg, root)
        return
    with pytest.raises(SystemExit, match=key):
        export.export(conn, cfg, root)
    assert not (root / "site/data/meta.json").exists()
    report.check(root, cfg)
    assert f"site.{key}" in capsys.readouterr().out


@pytest.mark.parametrize("more, says", [
    ({"streamer_page": "http://example.org"}, "begins with https://"), ({"streamer_page": "javascript:alert(1)"}, "begins with https://"),
    ({"streamer_page": 7}, "begins with https://"), ({"streamer": "", "streamer_page": "https://example.org/mara"}, "needs site.streamer")])
def test_a_page_of_the_streamer_is_an_address_with_a_name(more, says):
    with pytest.raises(SystemExit, match=says):
        preview.names({"streamer": "Mara"} | more)
    preview.names({"streamer": "Mara", "streamer_page": "https://example.org/mara"})


@pytest.mark.parametrize("wrong, says", [
    ("a program", "a part of its own"), ({}, "one name"), ({"name": " x"}, "one name"), ({"name": "x", "gitlab": "https://example.org"}, "knows name, github and zabagit"),
    ({"name": "x", "github": "http://example.org"}, "begins with https://"), ({"name": "x", "zabagit": "javascript:alert(1)"}, "begins with https://")])
def test_what_the_site_is_made_with_is_a_name_and_addresses(wrong, says):
    with pytest.raises(SystemExit, match=says):
        preview.names({"made_with": wrong})
    preview.names({"made_with": {"name": "a program", "github": "https://github.com/example/program"}})
    signs = Path("site/icons.js").read_text(encoding="utf-8").split("const PLACE_SIGNS = {")[1]
    assert all(re.search(rf"^  {place}: '", signs, re.M) for place in preview.CODE_AT)


def test_the_example_of_the_settings_is_a_name():
    line = next(x for x in archive.CONFIG_TEMPLATE.splitlines() if x.startswith("# made_by"))
    assert "\"Sam\"" in line and LINE["en"] in line


def test_who_has_no_javascript_is_told_whose_site_it_is():
    """D-276: and a link to the site says it, too, where somebody sends one."""
    site = {"title": "Mara <3", "streamer": "Mara & Co", "made_by": "Sam"}
    for name in preview.ABOUT:
        shell = (Path("site") / name).read_text(encoding="utf-8")
        text = preview.head(name, shell, site, 1234, "2017", said=True)
        without = text.split("<noscript>")[1].split("</noscript>")[0]
        assert "Unofficial, made by a fan. Should something go away? Tell Sam." in without and "needs JavaScript" in without, name
        assert "Mara <3" not in text and "Mara & Co" not in text, name
        assert "Unofficial" not in preview.head(name, shell, {}, 1234, None), name
    shell = Path("site/index.html").read_text(encoding="utf-8")
    text, bare = preview.head("index.html", shell, site, 1234, "2017", said=True), preview.head("index.html", shell, {}, 1234, None)
    assert "<h2>Every stream of Mara &amp; Co, and what was said in them</h2><p>Mara &lt;3 is an archive with a search, from 2017 until today.</p>" in text
    assert text.count('content="Every stream of Mara &amp; Co since 2017, and what was said in them. Unofficial, made by a fan."') == 2
    for name in preview.ABOUT:
        shell = (Path("site") / name).read_text(encoding="utf-8")
        assert '<h1><a id="site-title" href="index.html">Mara &lt;3</a></h1>' in preview.head(name, shell, site, 1, None), name
        assert '<h1><a id="site-title" href="index.html">Archive</a></h1>' in preview.head(name, shell, {}, 1, None), name
    assert "<h2>Every stream</h2><p>Archive is an archive with a search.</p>" in bare and 'content="1,234 videos, by day and by title."' in bare


@pytest.mark.browser
def test_every_page_leads_to_the_years(page, told_site):  # noqa: F811
    for path in PAGES:
        goto(page, told_site, path)
        tab = page.locator("header nav").get_by_role("link", name="Years", exact=True)
        tab.wait_for()
        assert (tab.get_attribute("aria-current") == "page") == (path == "year.html"), path
    goto(page, told_site, "words.html")
    page.locator("header nav").get_by_role("link", name="Years").click()
    page.locator("#years-title").get_by_text("3 years").wait_for()
    assert_clean(page)


@pytest.mark.browser
def test_an_archive_without_a_year_has_no_such_tab(page, told_site):  # noqa: F811
    meta = json.loads((told_site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
    del meta["years"]
    page.route("**/data/meta.json", lambda r: r.fulfill(json=meta))
    goto(page, told_site, "stats.html")
    page.locator(".strip > div").first.wait_for()
    assert page.locator("#nav-years").is_hidden() and page.locator("#nav-stats").is_visible() and page.url.endswith("/stats.html")


@pytest.mark.browser
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_every_page_says_whom_to_tell(page, told_site, lang):  # noqa: F811
    speak(page, lang)
    meta_with(page, told_site, made_by="Sam", footer="My <b>archive</b>")
    for path in PAGES:
        goto(page, told_site, path)
        foot = page.locator("#site-footer")
        foot.get_by_text(LINE[lang]).wait_for(state="visible")
        assert foot.locator("p").all_inner_texts() == ["My <b>archive</b>", LINE[lang]], path


@pytest.mark.browser
@pytest.mark.parametrize("lang, line, names", [("en", "Made with a program", ["a program on GitHub", "a program on code.example.org"]), ("ko", "a program(\uc73c)\ub85c \ub9cc\ub4e4\uc5c8\uc2b5\ub2c8\ub2e4", ["GitHub\uc758 a program", "code.example.org\uc758 a program"])])
def test_what_it_is_made_with_has_a_sign_for_each_place(page, told_site, lang, line, names):  # noqa: F811
    """GitHub stands first, where people report faults, however the file sorts them; each sign says its place to a mouse and to a screen reader."""
    speak(page, lang)
    at = {"zabagit": "https://code.example.org/program/", "github": "https://github.com/example/program"}
    meta_with(page, told_site, made_by="Sam", made_with={"name": "a program"} | at)
    for path in PAGES:
        goto(page, told_site, path)
        page.locator("#made-with").wait_for()
        assert page.inner_text("#made-with").strip() == line and page.locator("#site-footer > p").last.get_attribute("id") == "made-with", path
        links = page.locator("#made-with a").evaluate_all("(all) => all.map((a) => [a.href, a.title, a.getAttribute('aria-label'), a.rel, a.querySelectorAll('svg').length, a.getBoundingClientRect().height >= 28])")
        assert links == [[href, name, name, "noopener noreferrer", 1, True] for href, name in zip([at["github"], at["zabagit"]], names, strict=True)], path


@pytest.mark.browser
def test_nobody_is_named_without_the_setting(page, told_site):  # noqa: F811
    for path in PAGES:
        goto(page, told_site, path)
        page.wait_for_load_state("networkidle")
        assert page.locator("#site-footer p").count() == 0, path


@pytest.mark.browser
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("size", [(390, 844), (320, 568), (844, 390), (900, 880), (1280, 720)])
@pytest.mark.parametrize("words", [11_158_611, 940_300_000])
def test_a_long_number_of_the_show_is_one_line(page, year_site, lang, size, words):  # noqa: F811
    years = json.loads((year_site["root"] / "site/data/years.json").read_text(encoding="utf-8"))
    years["2025"]["words"] = words
    page.route("**/data/years.json", lambda r: r.fulfill(json=years))
    speak(page, lang)
    page.set_viewport_size({"width": size[0], "height": size[1]})
    opened(page, year_site, "year.html?y=2025&show=1")
    big = page.locator("#show .scene b")
    for _ in range(40):
        if big.count() and page.locator("#show .scene p").first.inner_text() in ("Words said", "\ub9d0\ud55c \ub2e8\uc5b4"):
            break
        page.keyboard.press("ArrowRight")
    box, line = big.bounding_box(), big.evaluate("(b) => [parseFloat(getComputedStyle(b).fontSize), b.scrollWidth - b.clientWidth]")
    assert box["height"] < 1.3 * line[0] and line[1] <= 1, (box, line)
    assert box["x"] >= 0 and box["x"] + box["width"] <= size[0], box
    assert line[0] >= 40, "too small to be read from a sofa"


@pytest.mark.browser
def test_no_number_of_a_long_trip_covers_a_bar(page, told_site):  # noqa: F811
    """Among the narrow bars of something counted on each of its days only the highest has a number."""
    recaps = json.loads((told_site["root"] / "site/data/recap.json").read_text(encoding="utf-8"))
    recaps["2"]["days"] = [[f"2025-04-{n + 1:02}", 9, 1] for n in range(20)]
    page.route("**/data/recap.json", lambda r: r.fulfill(json=recaps))
    altered(page, told_site, "meta", lambda m: m | {"counters": 1})
    page.route("**/data/counters.json", lambda r: r.fulfill(json=[{"name": "Cats petted", "n": 99, "years": [], "trips": {
        "2": [99, [[f"2025-04-{n + 1:02}", 9 + n % 7] for n in range(20)]]}}]))
    goto(page, told_site, "trip.html?c=loop")
    page.locator(".dense").wait_for()
    found = page.evaluate("""() => { const all = [...document.querySelectorAll(".dense .plot > *")], range = document.createRange();
      const bars = all.map((e) => e.querySelector(".bar")?.getBoundingClientRect()).filter(Boolean);
      return all.filter((e) => e.innerText.trim()).map((e) => { range.selectNodeContents(e.firstChild); const t = range.getBoundingClientRect();
        return [e.innerText.trim(), bars.filter((b) => b.left < t.right - 1 && b.right > t.left + 1 && b.top < t.bottom - 1).length]; }); }""")
    assert found and {text for text, _ in found} == {"15"} and not any(n for _, n in found), found
    page.locator(".dense button").nth(6).click()
    assert page.locator(".box-day h2").inner_text() == "7 April 2025", "a bar opens its day"


@pytest.mark.browser
@pytest.mark.parametrize("many, rows", [(2, 1), (3, 1), (5, 2)])
def test_three_moments_to_start_with_fill_a_line(page, told_site, many, rows):  # noqa: F811
    every = json.loads((told_site["root"] / "site/data/moments.json").read_text(encoding="utf-8"))
    some = [m | {"start": 1} for m in (every * 2)[:many]]
    page.route("**/data/moments.json", lambda r: r.fulfill(json=some))
    page.set_viewport_size({"width": 1280, "height": 800})
    goto(page, told_site, "moments.html")
    cards = page.locator("#start-cards .card")
    cards.nth(many - 1).wait_for()
    boxes = [c.bounding_box() for c in cards.all()]
    assert len({round(b["y"]) for b in boxes}) == rows
    if many == 3:
        assert boxes[-1]["x"] + boxes[-1]["width"] > 1230
    assert page.evaluate("document.documentElement.scrollWidth") == 1280
