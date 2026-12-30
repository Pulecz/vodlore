"""How much of all time was live (T-179, D-220): what the export counts, the box on the page of the years, its picture."""

import datetime
import json
import random
import re
from pathlib import Path

import pytest

from tests.test_browser import altered, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_year_page import year_site  # noqa: F401
from tests.test_year_picture import SPIED, saved
from vodlore import stats

HOUR = 3600
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))


def day(n):
    return (datetime.date(2024, 1, 30) + datetime.timedelta(n)).isoformat()


# --- the numbers ----------------------------------------------------------------------------------

def test_the_days_of_a_long_stream_are_all_live():
    told = stats.life_of({day(0): 60 * HOUR, day(4): HOUR, day(120): 2 * HOUR})
    assert (told["of"], told["days"]) == (121, 5), "60 hours fill three days"
    assert told["row"] == [3, day(0), day(2)] and told["pause"] == [115, day(5), day(119)]
    assert told["months"] == [["2024-01", 48.0, 48], ["2024-02", 13.0, 696], ["2024-03", 0.0, 744], ["2024-04", 0.0, 720], ["2024-05", 2.0, 29 * 24]]


@pytest.mark.parametrize("days", [{}, {day(0): HOUR}, {day(0): HOUR, day(88): HOUR}, {day(0): 0, day(300): 0}])
def test_a_short_while_is_no_life(days):
    assert stats.life_of(days) is None and stats.life_of({day(0): HOUR, day(89): HOUR})["of"] == 90


def test_without_a_pause_there_is_none():
    told = stats.life_of({day(n): HOUR for n in range(100)})
    assert told["pause"] is None and told["row"] == [100, day(0), day(99)] and told["days"] == told["of"] == 100


def test_any_days_against_counting_them_one_by_one():
    dice = random.Random(5)
    for _ in range(300):
        days = {day(n): dice.choice([1, 5, 12, 30, 80]) * HOUR for n in sorted({0, 95, *(dice.randrange(95) for _ in range(dice.randrange(60)))})}
        told, live = stats.life_of(days), stats.spread(days)
        text = "".join("x" if live.get(day(n)) else "." for n in range(told["of"]))
        assert told["days"] == text.count("x") and told["row"][0] == max(map(len, re.findall("x+", text))), text
        assert (told["pause"] or [0])[0] == max(map(len, re.findall(r"[.]+", text)), default=0)
        for what in filter(None, (told["row"], told["pause"])):
            n, a, b = what
            assert (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days + 1 == n
        assert abs(sum(h for _, h, _ in told["months"]) - sum(days.values()) / HOUR) < 1 and sum(h for _, _, h in told["months"]) == told["of"] * 24
        assert all(h <= all_of_it for _, h, all_of_it in told["months"])


# --- the page -------------------------------------------------------------------------------------

@pytest.mark.browser
def test_the_box_says_how_much_was_live(page, year_site):  # noqa: F811
    goto(page, year_site, "year.html")
    page.locator(".life").wait_for()
    told = page.evaluate("fetch('data/stats.json').then((r) => r.json())")
    life, live = told["life"], sum(h for _, h, _ in told["life"]["months"])
    share = live / life["of"] / 24 * 100
    assert page.inner_text(".life-share") == (f"{round(share)} %" if share >= 1 else f"{round(share, 1):g} %")
    assert page.inner_text(".life-head").startswith("of all the hours since ") and page.inner_text(".life .side-meta").startswith(f"{round(live)} hours in this archive.")
    facts = page.eval_on_selector_all(".life-facts > div", "(all) => all.map((x) => x.innerText.split('\\n'))")
    assert [f"{life['row'][0]} days", f"in a row without a day off, until {page.evaluate('(d) => longDay(d)', life['row'][2])}"] in facts
    assert ["words on a day with a stream"] in [f[1:] for f in facts] and not [f for f in facts if "novels" in f[1]], "too few words for a novel"
    bars = page.eval_on_selector_all(".life-months a", "(all) => all.map((a) => [a.search, a.title, a.tabIndex, a.firstChild.getBoundingClientRect().height / a.getBoundingClientRect().height])")
    assert [b[0] for b in bars] == [f"?y={m}" for m, _, _ in life["months"]] and {b[2] for b in bars} == {-1}
    assert all(abs(b[3] - h / most) < .01 for b, (_, h, most) in zip(bars, life["months"])), "a full column would be a month live day and night"
    assert "March 2025: 31 h live, 4 % of the month" in [b[1] for b in bars]
    assert page.eval_on_selector_all(".life-years a", "(all) => all.map((a) => a.textContent)") == sorted({m[:4] for m, _, _ in life["months"]})
    assert page.inner_text(".life-talk") == f"The most words in one stream: {life['talk'][1]}, {page.inner_text('.life-talk a')}"
    page.locator(".life-months a[href$='2025-03']").click()
    page.locator("#videos > li").first.wait_for()
    assert page.locator("#videos > li").count() == 3
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_the_box_as_a_picture(page, year_site, tmp_path, lang):  # noqa: F811
    page.add_init_script(SPIED + f";localStorage.setItem('language', '{lang}')")
    goto(page, year_site, "year.html")
    page.locator(".life").wait_for()
    file = saved(page, tmp_path, ".life button")
    size = page.evaluate("async (b) => { const i = await createImageBitmap(new Blob([new Uint8Array(b)])); return [i.width, i.height]; }", list(file.read_bytes()))
    written = page.evaluate("written")
    assert size == [1600, 900] and written[0] == page.inner_text(".life-share") and written[1] == page.inner_text(".life-head") and "The Slow Road" in written
    assert all(x in written for x in page.eval_on_selector_all(".life-facts dt", "(all) => all.map((e) => e.textContent)"))
    assert file.name == ("the-slow-road-a-life-on-stream.png" if lang == "en" else f"the-slow-road-{KO['A life on stream'].replace(' ', '-')}.png")
    assert page.locator("#year-picture").count() == 0
    assert_clean(page)


@pytest.mark.browser
@pytest.mark.parametrize("width, lang", [(1366, "en"), (390, "en"), (360, "ko")])
def test_the_box_fits(page, year_site, width, lang):  # noqa: F811
    page.add_init_script(f"localStorage.setItem('language', '{lang}')")
    page.set_viewport_size({"width": width, "height": 800})
    goto(page, year_site, "year.html")
    page.locator(".life").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") == width
    names = page.eval_on_selector_all(".life-years a", "(all) => all.filter((a) => getComputedStyle(a).visibility === 'visible').map((a) => [a.scrollWidth, a.clientWidth])")
    assert names and all(a <= b for a, b in names), "no year is cut or lies over the next"


@pytest.mark.browser
def test_an_archive_of_a_few_weeks_has_no_box(page, year_site):  # noqa: F811
    altered(page, year_site, "stats", lambda s: {k: v for k, v in s.items() if k != "life"})
    goto(page, year_site, "year.html")
    page.locator("#years-numbers > section").first.wait_for()
    assert page.locator(".life").count() == 0 and page.locator("#years-life").is_hidden()
    assert_clean(page)
