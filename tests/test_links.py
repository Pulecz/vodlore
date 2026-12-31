"""`[[site.links]]` (D-147, D-206): the operator's own links, at the bottom of every page or as a card on the first one."""

import json
import tomllib
from pathlib import Path

import pytest

from tests.helpers import seed_archive
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from vodlore import archive, export, preview, report

GUIDE = {"title": "Making <b>games</b> & more", "href": "extra/guide/index.html"}
AWAY = {"title": "Shop", "href": "https://shop.example/a?b=1&c=2"}
DOOR = {"title": "Ride along", "href": "extra/ride/index.html", "picture": "extra/ride/card.jpg", "text": "watch and pedal"}


@pytest.fixture
def seeded(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch", collection=True)
    yield root, cfg, conn
    conn.close()


def pages(root):
    return {p.name: p.read_text(encoding="utf-8") for p in sorted((root / "site").glob("*.html"))}


def test_every_page_has_them_in_order_and_none_without_the_setting(seeded, capsys):
    root, cfg, conn = seeded
    export.export(conn, cfg, root)
    before, meta = pages(root), (root / "site/data/meta.json").read_bytes()
    assert len(before) >= 7
    cfg.site = cfg.site | {"links": [GUIDE, AWAY]}
    export.export(conn, cfg, root)
    assert "export: the link of 'Making <b>games</b> & more' is extra/guide/index.html, which is not in site/ yet" in capsys.readouterr().out
    added = ('<footer id="site-footer"><nav id="elsewhere" aria-label="elsewhere"><a href="extra/guide/index.html">Making &lt;b&gt;games&lt;/b&gt; &amp; more</a>'
             ' <a href="https://shop.example/a?b=1&amp;c=2" target="_blank" rel="noopener noreferrer">Shop</a></nav></footer>')
    assert {n: t.replace(added, preview.FOOTER) for n, t in pages(root).items()} == before and [n for n, t in pages(root).items() if added not in t] == ["map.html"], "the map has no footer"
    assert (root / "site/data/meta.json").read_bytes() == meta, "they stand in the pages and nowhere else"
    (root / "site/extra/guide").mkdir(parents=True)
    (root / "site/extra/guide/index.html").write_text("<p>guide</p>", encoding="utf-8")
    export.export(conn, cfg, root)
    assert "not in site/ yet" not in capsys.readouterr().out and (root / "site/extra/guide/index.html").exists()
    cfg.site = {k: v for k, v in cfg.site.items() if k != "links"}
    export.export(conn, cfg, root)
    assert pages(root) == before


def test_one_with_a_picture_is_a_card_of_the_first_page_and_nowhere_else(seeded, capsys):
    root, cfg, conn = seeded
    cfg.site = cfg.site | {"links": [DOOR, GUIDE]}
    export.export(conn, cfg, root)
    out = capsys.readouterr().out
    assert "the picture of 'Ride along' is extra/ride/card.jpg, which is not in site/ yet" in out and "the link of 'Ride along'" in out
    assert json.loads((root / "site/data/meta.json").read_text())["doors"] == [DOOR]
    assert all(("Making" in t) == (n != "map.html") and "Ride along" not in t for n, t in pages(root).items())
    assert preview.doors({"links": [{k: v for k, v in DOOR.items() if k != "text"}]})[0]["text"] == ""


@pytest.mark.parametrize("more, says", [({"picture": "https://x.example/a.jpg"}, "inside the site"), ({"picture": "../a.jpg"}, "inside the site"), ({"picture": "extra/a.svg"}, r"\.jpg"), ({"picture": 5}, "picture = 5"),
                                        ({"text": " "}, "text is the line"), ({"text": "a\nb"}, "text is the line"), ({"picture": None}, "needs a picture")])
def test_what_is_wrong_with_a_card_is_said(more, says):
    with pytest.raises(SystemExit, match=says):
        preview.doors({"links": [{k: v for k, v in (DOOR | more).items() if v is not None}]})


@pytest.mark.parametrize("href", ["/etc/passwd", "../other/", "extra/../../x", "extra/.git/config", "http://plain.example", "https://", "https:///x", "javascript:alert(1)",
                                  "//evil.example/x", "extra\\x", "", "a b", "data:text/html,x", "https://x.example/\"onload=", "?q=1", "#top", ".", 5, None])
def test_an_address_that_leads_nowhere_sure_stops_the_export(seeded, href):
    root, cfg, conn = seeded
    cfg.site = cfg.site | {"links": [{"title": "Guide", "href": href}]}
    with pytest.raises(SystemExit, match="number 1: href"):
        export.export(conn, cfg, root)
    assert not list((root / "site").glob("*.html")), "before a page is written"


@pytest.mark.parametrize("links, says", [
    ({"title": "x", "href": "y"}, "two brackets"), (["x"], "two brackets"), ([GUIDE, {"href": "x"}], "number 2: title"), ([{"title": " ", "href": "x"}], "title"),
    ([{"title": "a\nb", "href": "x"}], "title"), ([GUIDE | {"icon": "x"}], "'icon'")])
def test_what_is_wrong_with_a_link_is_said(links, says):
    with pytest.raises(SystemExit, match=says):
        preview.links({"links": links})


@pytest.mark.parametrize("href", ["extra/guide/", "extra/guide/index.html?a=1#b", "map.html?c=x", "https://example.org", "https://example.org:8443/a", "extra/\uac00.html"])
def test_these_are_addresses(href):
    assert preview.links({"links": [{"title": "Guide", "href": href}]}) == [("Guide", href)]


def test_the_check_reports_a_wrong_one(seeded, capsys):
    root, cfg, conn = seeded
    cfg.site = cfg.site | {"links": [{"title": "Guide", "href": "/x"}]}
    report.check(root, cfg)
    assert "site.links, number 1" in capsys.readouterr().out


def test_the_block_may_stand_at_the_end_of_the_file(tmp_path):
    text = archive.CONFIG_TEMPLATE
    data = tomllib.loads(text + "\n[[site.links]]\ntitle = \"Guide\"\nhref = \"extra/guide/index.html\"\n")
    assert preview.links(data["site"]) == [("Guide", "extra/guide/index.html")]


@pytest.mark.browser
@pytest.mark.parametrize("width", [390, 700, 900, 1280])
def test_the_bottom_of_every_page_leads_there(page, seeded, width):  # noqa: F811
    root, cfg, conn = seeded
    cfg.site = cfg.site | {"footer": "Hello", "links": [{"title": "Baking bread", "href": "extra/guide/index.html"}, DOOR]}
    (root / "site/extra/guide").mkdir(parents=True)
    (root / "site/extra/ride").mkdir(parents=True)
    (root / "site/extra/ride/card.jpg").write_bytes((Path(__file__).parents[1] / "site/globe.jpg").read_bytes())
    (root / "site/extra/guide/index.html").write_text("<!doctype html><title>Guide</title><h1>The guide</h1>", encoding="utf-8")
    export.export(conn, cfg, root)
    page.set_viewport_size({"width": width, "height": 800})
    with _served(root, conn, cfg) as site:
        for name in ("index.html", "words.html", "stats.html", "trip.html", "moments.html"):
            goto(page, site, name)
            link = page.get_by_role("navigation", name="all pages").get_by_role("link", name="Baking bread")
            link.wait_for()
            assert page.evaluate("document.documentElement.scrollWidth") <= width, name
            box = link.bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["height"] < 40, name
            top = page.locator("#theme-toggle").bounding_box()
            assert box["y"] > top["y"] + 60 and "Hello" in page.locator("#site-footer").inner_text(), "below the page"
        assert_clean(page)
        goto(page, site, "index.html")
        door = page.locator(".door", has_text="Ride along")
        door.wait_for()
        assert door.locator("img").get_attribute("src") == DOOR["picture"] and door.locator(".side-meta").inner_text() == DOOR["text"]
        assert door.locator("a").get_attribute("href") == DOOR["href"] and door.locator("a").get_attribute("target") is None
        goto(page, site, "moments.html")
        link = page.get_by_role("link", name="Baking bread")
        link.click()
        page.get_by_role("heading", name="The guide").wait_for()

