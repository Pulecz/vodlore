"""What somebody new stumbles over (T-101): a way to the years from every page, who made the site,
and four places where one thing lay over another."""

import json

import pytest

from tests.helpers import seed_archive
from tests.test_browser import assert_clean, browser, goto, page, told_site  # noqa: F401  (fixtures)
from tests.test_year_page import opened, year_site  # noqa: F401
from vodlore import archive, export, report

PAGES = ("index.html", "words.html", "map.html", "stats.html", "year.html", "trip.html", "moments.html", "guess.html")
LINE = {"en": "Unofficial, made by a fan. Should something go? Tell Sam.",
        "ko": "\ube44\uacf5\uc2dd \ud32c \uc0ac\uc774\ud2b8\uc785\ub2c8\ub2e4. \uc9c0\uc6cc\uc57c \ud560 \uac83\uc774 \uc788\uc73c\uba74 Sam\uc5d0\uac8c \uc54c\ub824 \uc8fc\uc138\uc694."}
OVER = """([one, other]) => { const [a, b] = [one, other].map((q) => document.querySelector(q).getBoundingClientRect());
  return [Math.round(b.left - a.right), a.width > 0 && b.width > 0]; }"""


def speak(page, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem(\"language\", \"{lang}\")")


def meta_with(page, site, **more):  # noqa: F811
    """The pages of `site` as if its settings held `more`."""
    meta = json.loads((site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
    page.route("**/data/meta.json", lambda r: r.fulfill(json=meta | {"site": meta["site"] | more}))


@pytest.mark.parametrize("name", [7, "", " Sam", "a\nb", "x" * 61])
def test_a_name_that_is_none_stops_the_export(tmp_path, name, capsys):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    cfg.site = cfg.site | {"made_by": name}
    if name == "":
        export.export(conn, cfg, root)
        return
    with pytest.raises(SystemExit, match="made_by"):
        export.export(conn, cfg, root)
    assert not (root / "site/data/meta.json").exists()
    report.check(root, cfg)
    assert "site.made_by" in capsys.readouterr().out


def test_the_example_of_the_settings_is_a_name():
    line = next(x for x in archive.CONFIG_TEMPLATE.splitlines() if x.startswith("# made_by"))
    assert "\"Sam\"" in line and LINE["en"] in line


@pytest.mark.browser
def test_every_page_leads_to_the_years(page, told_site):  # noqa: F811
    for path in PAGES:
        goto(page, told_site, path)
        tab = page.locator("nav").get_by_role("link", name="Years", exact=True)
        tab.wait_for()
        assert (tab.get_attribute("aria-current") == "page") == (path == "year.html"), path
    goto(page, told_site, "words.html")
    page.locator("nav").get_by_role("link", name="Years").click()
    page.locator("#year-title").get_by_text("2025").wait_for()
    assert_clean(page)


@pytest.mark.browser
def test_an_archive_without_a_year_has_no_such_tab(page, told_site):  # noqa: F811
    meta = json.loads((told_site["root"] / "site/data/meta.json").read_text(encoding="utf-8"))
    del meta["years"]
    page.route("**/data/meta.json", lambda r: r.fulfill(json=meta))
    goto(page, told_site, "stats.html")
    page.locator(".stat-tile").first.wait_for()
    assert page.locator("#nav-years").is_hidden()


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
def test_nobody_is_named_without_the_setting(page, told_site):  # noqa: F811
    for path in PAGES:
        goto(page, told_site, path)
        page.wait_for_load_state("networkidle")
        assert page.locator("#site-footer").is_hidden(), path


@pytest.mark.browser
@pytest.mark.parametrize("lang", ["en", "ko"])
@pytest.mark.parametrize("width", [390, 1000, 1280, 1500])
def test_the_year_picker_of_stats_stands_apart_from_its_link(page, told_site, lang, width):  # noqa: F811
    speak(page, lang)
    page.set_viewport_size({"width": width, "height": 800})
    goto(page, told_site, "stats.html")
    page.locator("#month-year").wait_for()
    apart, seen = page.evaluate(OVER, [".beside-pick a", "#month-year"])
    assert seen and 6 <= apart <= 20, apart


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
    """The pressed day says its hours in its own panel; among narrow bars only the highest has a number."""
    recaps = json.loads((told_site["root"] / "site/data/recap.json").read_text(encoding="utf-8"))
    recaps["2"]["days"] = [[f"2025-04-{n + 1:02}", 9 + n % 7, 1] for n in range(20)]
    page.route("**/data/recap.json", lambda r: r.fulfill(json=recaps))
    for day in ("2025-04-01", "2025-04-20"):
        goto(page, told_site, f"trip.html?c=loop&d={day}")
        page.locator(".dense [aria-pressed=true]").wait_for()
        found = page.evaluate("""() => { const all = [...document.querySelectorAll(".dense .plot > *")], range = document.createRange();
          const bars = all.map((e) => e.querySelector(".bar")?.getBoundingClientRect()).filter(Boolean);
          return all.filter((e) => e.innerText.trim()).map((e) => { range.selectNodeContents(e.firstChild); const t = range.getBoundingClientRect();
            return [e.innerText.trim(), bars.filter((b) => b.left < t.right - 1 && b.right > t.left + 1 && b.top < t.bottom - 1).length]; }); }""")
        assert found and {text for text, _ in found} == {"15"} and not any(n for _, n in found), found


@pytest.mark.browser
@pytest.mark.parametrize("many, rows", [(2, 1), (3, 1), (4, 2)])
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

