"""The picture of a year to post, and "Copy" on a moment (T-107, D-154). Both leave the site, so the
saved file itself is opened again: its size, its colours, and every text that was written on it."""

import base64
import json
import struct
import zlib
from pathlib import Path

import pytest

from tests.test_browser import altered, assert_clean, browser, goto, moment_site, page  # noqa: F401  (fixtures)
from tests.test_year_page import opened, to_card, year_site  # noqa: F401

pytestmark = pytest.mark.browser
KO = json.loads(Path("site/lang/ko.json").read_text(encoding="utf-8"))
COLOURS = [(250, 10, 10), (10, 250, 10), (10, 10, 250), (250, 250, 10), (250, 10, 250), (10, 250, 250), (250, 130, 10), (130, 10, 250), (120, 120, 120)]
SPIED = """(() => {
  window.written = [];
  const write = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (text, x, y) { window.written.push(text); return write.call(this, text, x, y); };
})()"""


def png(colour, w=16, h=9):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + bytes(colour) * w) * h)) + chunk(b"IEND", b""))


def painted(page, but=()):  # noqa: F811
    """Each stream has a picture of one colour of its own; those of `but` do not come."""
    def answer(route):
        vid = int(route.request.url.rsplit("/", 1)[1].split(".")[0])
        if vid in but:
            return route.abort()
        return route.fulfill(body=png(COLOURS[vid - 1]), content_type="image/png")
    page.route("**/data/pictures/**", answer)


def saved(page, tmp_path, press="#save-picture"):  # noqa: F811
    with page.expect_download() as d:
        page.locator(press).click()
    file = tmp_path / d.value.suggested_filename
    d.value.save_as(file)
    data = file.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == (1600, 900)
    return file


def seen(page, file, spots):  # noqa: F811
    """The colours at `spots` of the file, as a program that shows it has them."""
    return [tuple(c) for c in page.evaluate("""async ([data, spots]) => {
      const img = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
      const c = new OffscreenCanvas(img.width, img.height).getContext("2d");
      c.drawImage(img, 0, 0);
      return spots.map(([x, y]) => [...c.getImageData(x, y, 1, 1).data].slice(0, 3));
    }""", [base64.b64encode(file.read_bytes()).decode(), spots])]


ROW = [[64 + 117 + i * 247, 782] for i in range(6)]        # the middle of each photo at the bottom


def shown(page, file, spots=ROW):  # noqa: F811
    """The streams whose photos are in the file, in its order."""
    near = [[i + 1 for i, c in enumerate(COLOURS) if all(abs(a - b) < 6 for a, b in zip(c, at))] for at in seen(page, file, spots)]
    return [vid[0] for vid in near if vid]


def ids(page):  # noqa: F811
    """{youtube id: number} of the streams of the archive."""
    return page.evaluate("fetch('data/videos.json').then((r) => r.json()).then((all) => Object.fromEntries(Object.entries(all).map(([id, v]) => [v.yt, Number(id)])))")


def test_the_saved_file(page, year_site, tmp_path):  # noqa: F811
    """Numbers and photos of the year, the countries in their colours; no title of a stream on it."""
    page.add_init_script(SPIED)
    painted(page)
    opened(page, year_site, "year.html?y=2025")
    file = saved(page, tmp_path)
    assert file.name == "the-slow-road-2025.png" and page.inner_text("#save-picture") == "Saved as the-slow-road-2025.png"
    assert page.evaluate("written") == ["2025", "so far, until 24 December", "The Slow Road", "5", "days live", "55", "hours",
                                        "3", "countries, 2 for the first time", "18", "words said"]
    of = ids(page)
    assert shown(page, file) == [of["march000001"], of["march000002"], of["march000003"], of["may00000002"]], "every picture of the year, the oldest first"
    dark, corner = seen(page, file, [[20, 20], [552, 640]])
    assert max(dark) < 20 and max(corner) < 60, "dark, whatever the page is"
    lit = page.evaluate("""async (data) => {
      const img = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob()), c = new OffscreenCanvas(1600, 900).getContext("2d");
      c.drawImage(img, 0, 0);
      const all = c.getImageData(550, 206, 986, 452).data, n = { fresh: 0, been: 0 };
      for (let i = 0; i < all.length; i += 4) {
        if (all[i] > 240 && all[i + 2] < 80) n.fresh++;
        if (all[i + 2] > 240 && all[i] < 90) n.been++;
      }
      return n; }""", base64.b64encode(file.read_bytes()).decode())
    assert lit["fresh"] > 300 and lit["been"] > 300, f"new ones and known ones on the map: {lit}"
    assert page.locator("#year-picture").count() == 0
    page.locator("#year-row").get_by_role("link", name="2023").click()
    assert page.inner_text("#save-picture") == "Save as a picture"
    assert_clean(page)


def test_a_stream_that_still_waits_gives_no_photo(page, year_site, tmp_path):  # noqa: F811
    """`later` names the streams whose places wait; one that went from YouTube gives none either."""
    painted(page)
    opened(page, year_site, "year.html?y=2025")
    of = ids(page)
    altered(page, year_site, "years", lambda y: y | {"2025": y["2025"] | {"later": [of["may00000002"], of["december001"]]}})
    altered(page, year_site, "videos", lambda v: v | {str(of["march000001"]): v[str(of["march000001"])] | {"rm": 1}})
    opened(page, year_site, "year.html?y=2025")
    assert shown(page, saved(page, tmp_path)) == [of["march000002"], of["march000003"]]


def test_a_photo_less_is_not_a_picture_less(page, year_site, tmp_path):  # noqa: F811
    opened(page, year_site, "year.html?y=2025")
    of = ids(page)
    painted(page, but=[of["march000002"]])
    opened(page, year_site, "year.html?y=2025")
    assert shown(page, saved(page, tmp_path)) == [of["march000001"], of["march000003"], of["may00000002"]]


def test_which_photos(page, year_site):  # noqa: F811
    """One of each month from the first to the last, a chosen moment before a new country before the longest."""
    opened(page, year_site, "year.html?y=2025")
    got = page.evaluate("""() => {
      const videos = {}, months = [];
      for (let m = 1; m <= 12; m++) {
        const ids = [1, 2, 3].map((n) => String(m * 10 + n));
        ids.forEach((id, n) => { videos[id] = { pic: 1, dur: 100 - n, date: `2025-${String(m).padStart(2, "0")}-0${n + 1}` }; });
        months.push({ ids, moments: m === 1 ? [{ v: 12 }, { v: 13, start: 1 }] : [] });
      }
      const y = { videos, months, countries: [{ v: 123, fresh: true }, { v: 32, fresh: false }], o: {} };
      return [photosOf(y), photosOf({ ...y, months: months.slice(0, 2) }), photosOf({ ...y, months: [] })];
    }""")
    assert got[0] == ["13", "31", "51", "81", "101", "123"]
    assert got[1] == ["11", "12", "13", "21", "22", "23"] and got[2] == []


def test_a_year_without_countries_shows_larger_photos(page, year_site, tmp_path):  # noqa: F811
    painted(page)
    page.add_init_script(SPIED)
    altered(page, year_site, "years", lambda y: y | {"2025": {k: v for k, v in y["2025"].items() if k != "countries"}})
    opened(page, year_site, "year.html?y=2025")
    file = saved(page, tmp_path)
    assert len(shown(page, file, [[793, 384], [1293, 384], [793, 670], [1293, 670]])) == 4
    assert page.evaluate("written").count("streams") == 1, "the fourth number in the place of the countries"


def test_from_the_end_of_the_show_and_in_korean(browser, year_site, tmp_path):  # noqa: F811
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, locale="ko-KR", accept_downloads=True)
    pg = ctx.new_page()
    pg.add_init_script(SPIED)
    pg.clock.set_fixed_time("2026-02-01T12:00:00Z")
    pg.goto(year_site["url"] + "/year.html?y=2025&show=1")
    pg.locator("#show").wait_for()
    while pg.locator(".last").count() == 0:
        pg.keyboard.press("ArrowRight")
    button = pg.locator(".end-row button", has_text=KO["Save as a picture"])
    box = button.bounding_box()
    assert box["y"] + box["height"] < 844 and box["x"] >= 0
    assert saved(pg, tmp_path, ".end-row button:nth-child(2)").name == "the-slow-road-2025.png"
    told = pg.evaluate("written")
    assert KO["days live"] in told and KO["countries, {n} for the first time"].replace("{n}", "2") in told
    assert pg.locator("#show").count() == 1, "the show goes on"
    ctx.close()


def test_a_long_name_stays_on_the_sheet(page, year_site, tmp_path):  # noqa: F811
    page.add_init_script(SPIED)
    altered(page, year_site, "meta", lambda m: m | {"site": m["site"] | {"title": "The very long name of a site that somebody liked too much to make it shorter"}})
    opened(page, year_site, "year.html?y=2025")
    saved(page, tmp_path)
    name = page.evaluate("written")[2]
    assert name.startswith("The very long") and name.endswith("\u2026")


# --- Copy ------------------------------------------------------------------------------------------

def test_copy_takes_the_title_and_the_second(browser, moment_site):  # noqa: F811
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    pg.goto(moment_site["url"] + "/moments.html")
    first, second = pg.locator("#start-cards .copy").first, pg.locator("#cards .copy").first
    first.wait_for()
    assert first.inner_text() == "" and first.get_attribute("aria-label").startswith("Copy: Fish market, ")
    first.click()
    pg.wait_for_function("document.querySelector('#start-cards .copy').textContent === 'Copied'")
    line = pg.evaluate("navigator.clipboard.readText()")
    assert line.startswith("Fish market https://youtu.be/") and line.endswith("?t=65")
    second.click()
    pg.wait_for_function("document.querySelector('#cards .copy').textContent === 'Copied'")
    assert first.inner_text() == "" and first.get_attribute("aria-label"), "only what is in the clipboard says so"
    pg.locator("#start-cards .play-pic").first.click()
    inside = pg.locator(".player .copy")
    assert inside.inner_text() == "Copy"
    inside.click()
    pg.wait_for_function("document.querySelector('.player .copy').textContent === 'Copied'")
    assert pg.evaluate("navigator.clipboard.readText()") == line
    ctx.close()


def test_copy_without_a_clipboard_shows_the_line(page, moment_site):  # noqa: F811
    page.add_init_script("Object.defineProperty(navigator, 'clipboard', { value: undefined });")
    goto(page, moment_site, "moments.html")
    page.locator("#start-cards .copy").first.click()
    field = page.locator("#start-cards input")
    assert field.input_value().startswith("Fish market https://youtu.be/")
    assert field.evaluate("(e) => e === document.activeElement && e.selectionEnd === e.value.length")
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    vid = page.evaluate("fetch('data/moments.json').then((r) => r.json()).then((l) => l.find((m) => m.start).v)")
    altered(page, moment_site, "videos", lambda v: v | {str(vid): v[str(vid)] | {"rm": 1}})
    goto(page, moment_site, "moments.html")
    page.locator(".card").first.wait_for()
    assert page.locator(".card", has_text="Fish market").locator(".copy").count() == 0, "nothing to open any more"
    assert_clean(page)
