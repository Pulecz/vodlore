"""Sights out of the travel guide (T-130, D-184) and the states of the US (T-131, D-185): what the two packaged
lists hold, what of them reaches the page of a country, and what never does. The sights here are made up."""

import bz2
import importlib.util
import json
from pathlib import Path

import pytest

from tests.helpers import A, B, C, tick_all
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_country import BERGEN, OSLO, page_of, seeded
from vodlore import admin, country, export, guide, indexer, places, towns
from vodlore.door import Refused

HERE = [("Harbor Castle", 60.40, 5.32, 8, "A castle by the water.", "Bergen"), ("Stone Castle Museum", 60.39, 5.33, 7, "Old stones.", "Bergen"),
        ("Fossa Falls", 60.39, 5.30, 6, "Water comes down.", "Bergen"), ("Tower of Kveld", 60.38, 5.31, 5, "One can see far.", "Bergen/West"),
        ("Little Pier", 60.39, 5.32, 4, "A pier.", "Bergen"), ("Fish Hall", 60.39, 5.32, 3, "Fish.", "Bergen"), ("Far Peak", 60.60, 5.32, 8, "Too far.", "Voss"),
        ("Ekeberg Garden", 59.91, 10.76, 8, "Green.", "Oslo"), ("House of <b>Glass</b>", 59.92, 10.75, 2, "Glass \u0026 more.", "Oslo")]


@pytest.fixture
def sights(monkeypatch):
    rows = [guide.Sight("NO", lat, lon, w, name, what, article) for name, lat, lon, w, what, article in HERE]
    monkeypatch.setattr(guide, "_all", lambda: {"NO": rows})
    return rows


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seeded(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


def test_the_list_holds_what_it_promises():
    guide._all.cache_clear()
    every = [s for some in guide._all().values() for s in some]
    assert 50_000 < len(every) < 90_000 and guide.LIST.stat().st_size < 5_000_000
    assert "CC BY-SA 4.0" in guide.stamp() and "Wikivoyage" in guide.stamp()
    assert set(guide._all()) <= set(places.world())
    for s in every:
        text = f"{s.name}{s.what}{s.article}"
        assert text.isprintable() and not set("<>{}[]|") & set(s.name + s.what) and 3 <= len(s.name) <= 70 and 20 <= len(s.what) <= 170 and s.article, s


def test_a_town_shows_the_best_few_that_nobody_saw_yet(sights):
    two = [{"name": "Bergen", "at": BERGEN}, {"name": "Oslo", "at": OSLO}]

    def names(seen=(), blocked=()):
        return [[s.name for s in some] for some in guide.of_towns("NO", two, seen, blocked)]
    assert names() == [["Harbor Castle", "Stone Castle Museum", "Fossa Falls"], ["Ekeberg Garden", "House of <b>Glass</b>"]]
    assert names(["Stone Castle Museum", "Kveld"])[0] == ["Harbor Castle", "Fossa Falls", "Little Pier"], "the tower has that name, too"
    assert names(["The old castle"])[0][0] == "Harbor Castle", "a castle is not that castle"
    assert names(blocked=[("water",)])[0] == ["Stone Castle Museum", "Tower of Kveld", "Little Pier"], "a word that never appears, in the sentence as well"
    assert guide.of_towns("NO", [], []) == [] and guide.of_towns("XX", two[:1], []) == [[]]
    assert guide.link(sights[3]) == "https://en.wikivoyage.org/wiki/Bergen/West"


def test_the_page_of_a_country_has_them_apart_from_its_places(arch, sights):
    page = page_of(arch, "NO")  # noqa: F811
    assert [[g[0] for g in t.get("guide", ())] for t in page["towns"]] == [["House of <b>Glass</b>"], ["Harbor Castle", "Tower of Kveld", "Little Pier"]], "without what was seen"
    assert page["towns"][1]["guide"][1] == ["Tower of Kveld", "One can see far.", "Bergen/West"]
    assert not {p["name"] for p in page["places"]} & {"Harbor Castle", "Little Pier"}


def test_a_visit_that_waits_shows_no_sight(arch, sights):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET stream_date=date('now') WHERE youtube_id IN (?, ?)", (A, B))
    conn.commit()
    cfg.site["place_delay_days"] = 14
    indexer.index(conn, cfg, root)
    assert "guide" not in json.dumps(page_of(arch, "NO"))


def test_another_month_of_the_guide_is_exported(arch, monkeypatch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    monkeypatch.setattr(guide, "stamp", lambda: "another month")
    assert export.diary_pending(conn, root / "site", None, cfg)


def test_the_script_reads_a_dump(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location("make_guide", Path(__file__).parents[1] / "scripts/guide.py")
    make = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make)

    def see(name, what, more="| wikidata=Q1", at="| lat=48.2 | long=16.37", kind="see"):
        return f"* {{{{{kind}\n| name={name} | alt= {at}\n{more} | content={what}\n}}}}\n"
    text = "".join((see("Old [[Hall|Town Hall]]", "It was built by St. Anna in 1200, and ''much'' later&lt;ref&gt;no&lt;/ref&gt; {{km|3}} it burned. A second sentence."),
                    see("Nowhere", "It has no place on the map at all.", at=""), see("Short", "Too short."), see("North", "This is far too far to be anywhere.", at="| lat=148.2 | long=16.37"),
                    see("Long", "word " * 80), see("Bed", "This one is a place to sleep in.", kind="sleep"), *(see(f"Small {n}", "Nobody knows this one, but it is here.", more="") for n in range(6)),
                    "{{see\n| name=Open | lat=48.2 | long=16.37 | content=It never ends and never ends\n"))
    dump = tmp_path / "enwikivoyage-20260102-pages-articles.xml.bz2"
    pages = "".join(f"<page>\n<title>{t}</title>\n<ns>{ns}</ns>\n<text xml:space=\"preserve\">{x}</text>\n</page>\n" for t, ns, x in (("Vienna &amp; more", 0, text), ("User:X", 2, text), ("Empty", 0, "")))
    dump.write_bytes(bz2.compress(pages.encode()))
    make.main(dump, tmp_path / "out.gz")
    assert "sights in 1 countries" in capsys.readouterr().out
    guide._all.cache_clear()
    old, guide.LIST = guide.LIST, tmp_path / "out.gz"
    try:
        got = guide._all()["AT"]
    finally:
        guide.LIST = old
        guide._all.cache_clear()
    assert [s.name for s in got] == ["Long", "Old Town Hall", "Small 0", "Small 1"], "two that are known, so two of the others"
    assert got[1].what == "It was built by St. Anna in 1200, and much later it burned." and got[1].article == "Vienna & more"
    assert got[0].what.endswith("word...") and len(got[0].what) <= make.SENTENCE
    with pytest.raises(SystemExit, match="its date"):
        make.main(tmp_path / "other.bz2", tmp_path / "x.gz")


# --- the states ----------------------------------------------------------------------------

@pytest.mark.parametrize("lat, lon, code", [(39.74, -104.99, "US-CO"), (38.90, -77.04, "US-DC"), (38.88, -77.1, "US-VA"), (21.31, -157.86, "US-HI"), (61.2, -149.9, "US-AK"),
                                            (40.71, -74.01, "US-NY"), (25.79, -80.13, "US-FL"), (51.5, -0.1, None)])
def test_a_town_is_in_its_state(lat, lon, code):
    assert places.state_at(lon, lat) == code


def test_the_states_are_counted_from_the_towns_and_a_layover_is_none():
    out = country.states([{"name": "Denver", "at": [39.74, -104.99], "v": [1, 2]}, {"name": "Boulder", "at": [40.01, -105.27], "v": [2]},
                          {"name": "Miami", "at": [25.77, -80.19], "v": [9]}], {1, 2})
    assert {name: on for _, name, _, on, _ in out if on} == {"Colorado": [1, 2]}, "the stream 9 only passed through"
    assert len(out) == 51 and sum(s for _, _, s, _, _ in out) == 50 and [n for _, n, s, _, _ in out if not s] == ["Washington DC"]
    assert all(path.startswith("M") and path.endswith("Z") for *_, path in out)
    assert country.states([], {1}) is None and country.states([{"name": "Miami", "at": [25.77, -80.19], "v": [9]}], {1}) is None


# --- the desk and the page -----------------------------------------------------------------

def test_the_desk_looks_through_the_guide(arch, sights):
    root = arch[0]
    d = admin.Desk(root)
    try:
        said = d.idealist.guide({"q": "castle bergen"})
        assert [s["name"] for s in said["sights"]] == ["Harbor Castle", "Stone Castle Museum"] and said["sights"][0]["land"] == "Norway"
        assert d.idealist.guide({"q": "far"})["sights"][0]["name"] == "Far Peak" and d.idealist.guide({"q": ""})["sights"] == []
        assert len(d.idealist.guide({"q": "", "c": "NO"})["sights"]) == len(HERE)
        with pytest.raises(Refused, match="name of a country"):
            d.idealist.guide({"q": "x", "c": "Norway"})
    finally:
        d.close()


@pytest.mark.browser
def test_guide_and_states_on_the_page_of_a_country(arch, sights, page):  # noqa: F811
    root, cfg, conn = arch
    places.add(conn, root, "US", [C])
    text = (root / towns.FILE).read_text(encoding="utf-8")
    (root / towns.FILE).write_text(text + "\n".join(towns.block("Denver", "US", (39.74, -104.99), [(C, "")], "x")) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    tick_all(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as s:
        goto(page, s, "country.html?c=NO")
        box = page.locator("#town-1 .from-guide")
        box.wait_for()
        assert box.locator("p").inner_text().startswith("From the travel guide, not from the streams") and box.locator("li").count() == 3
        assert [(a.inner_text(), a.get_attribute("href")) for a in box.locator("a").all()] == [
            ("Bergen", "https://en.wikivoyage.org/wiki/Bergen"), ("Bergen/West", "https://en.wikivoyage.org/wiki/Bergen/West"), ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")]
        assert page.locator("#town-0 .from-guide li").inner_text().startswith("House of <b>Glass</b>") and page.locator(".suggest-this").first.is_hidden(), "nothing takes an idea here"
        assert page.locator(".states").count() == 0
        page.locator(".pill[data-kind=nature]").click()
        assert page.locator(".from-guide").count() == 0, "a chosen kind is of the streams"
        goto(page, s, "country.html?c=US")
        states = page.locator(".states")
        states.wait_for()
        assert states.locator("h2").inner_text() == "1 of 50 states" and states.locator("path.been").get_attribute("data-state") == "US-CO"
        assert states.locator("li a").inner_text() == "Colorado" and "still to go" not in states.inner_text().lower()
        states.locator("path[data-state=US-TX]").hover()
        page.locator(".states .map-tip:not([hidden])", has_text="Texas").wait_for()
        assert_clean(page)

