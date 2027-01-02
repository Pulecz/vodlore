"""Sights out of the travel guide (T-130, D-184), what it says about towns and countries and the photos of them (T-222, D-259) and the states of the US (T-131, D-185): what the two packaged
lists hold, what of them reaches the page of a country, and what never does. The sights here are made up."""

import bz2
import gzip
import importlib.util
import json
import re
from pathlib import Path

import pytest

from tests.helpers import A, B, C, tick_all
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401  (fixtures)
from tests.test_country import BERGEN, OSLO, page_of, seeded
from vodlore import admin, country, export, guide, indexer, photos, places, takeout, towns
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


def test_a_town_shows_where_somebody_was_and_the_best_few_of_the_others(sights):
    two = [{"name": "Bergen", "at": BERGEN}, {"name": "Oslo", "at": OSLO}]

    def names(seen=(), blocked=(), thought=()):
        spots = [{"name": n, "town": 0, "v": [[7, 90, 1], [8, 5]]} for n in seen]
        return [[s.name if v is None else (s.name, v[:2]) for s, v in some] for some in guide.sights_of("NO", two, spots, blocked, thought)]
    assert names() == [["Harbor Castle", "Stone Castle Museum", "Fossa Falls"], ["Ekeberg Garden", "House of <b>Glass</b>"]]
    assert names(["The Stone Castle Museum", "Kveld"])[0] == [("Stone Castle Museum", [7, 90]), "Harbor Castle", "Fossa Falls", "Little Pier"], "the tower has that name, too: it may be the same"
    assert names(["The old castle"])[0][0] == "Harbor Castle", "a castle is not that castle"
    assert names(thought=["Harbor Castle"])[0][0] == "Stone Castle Museum", "an idea already"
    assert names(blocked=[("water",)])[0] == ["Stone Castle Museum", "Tower of Kveld", "Little Pier"], "a word that never appears, in the sentence as well"
    assert guide.sights_of("NO", [], []) == [] and guide.sights_of("XX", two[:1], []) == [[]]
    assert guide.link(sights[3]) == "https://en.wikivoyage.org/wiki/Bergen/West"


SHOT = {"file": "0123456789abcdef.jpg", "w": 500, "h": 300, "by": "Ana", "licence": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/", "page": "https://commons.wikimedia.org/wiki/File:Bergen_harbor.jpg"}
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def told(monkeypatch):
    lands = {"NO": guide.About("NO", None, None, "Norway", "Fjord.jpg", "A long country.", "Fish <b>soup</b>.", "Take the shoes off.", "Norwegian", "Hei (hay)", "Takk (tahk)", "Oslo", "krone", "Norwegian")}
    rows = {"NO": [guide.About("NO", 60.391, 5.322, "Bergen (province)", "", "All around.", ""), guide.About("NO", 60.40, 5.33, "Bergen", "Bergen harbor.jpg", "It rains here.", "Fish at the market.")]}
    monkeypatch.setattr(guide, "_told", lambda: (lands, rows))


def with_photo(root, photo=SHOT):
    (root / photos.DIR).mkdir(parents=True, exist_ok=True)
    (root / photos.DIR / photo["file"]).write_bytes(JPG)
    (root / photos.FILE).write_text(json.dumps({"Bergen harbor.jpg": photo, "Fjord.jpg": None}), encoding="utf-8")


def test_the_article_of_a_town_is_found_by_its_name_and_its_place(monkeypatch):
    rows = [guide.About("DE", 50.94, 6.96, "Cologne", "", "Cologne (German: K\u00f6ln) is large.", ""), guide.About("DE", 50.93, 6.95, "Deutz", "", "Over the river.", ""),
            guide.About("DE", 48.1, 8.0, "Springfield", "", "Far away.", ""), guide.About("DE", 50.94, 6.97, "Rhineland", "", "A region with towns. " * 5 + "K\u00f6ln", "")]
    monkeypatch.setattr(guide, "_told", lambda: ({}, {"DE": rows}))
    of = lambda name, at=(50.94, 6.95): getattr(guide.about_town("DE", name, at), "article", None)  # noqa: E731
    assert of("K\u00f6ln") == "Cologne" and of("Deutz") == "Deutz" and of("Springfield") is None, "the same name far away is another town"
    assert of("Rhine") is None and guide.about_town("XX", "Cologne", (50.94, 6.95)) is None


def test_the_second_list_holds_what_it_promises():
    guide._told.cache_clear()
    lands, towns_ = guide._told()
    every = [*lands.values(), *(a for some in towns_.values() for a in some)]
    assert 200 < len(lands) and 20_000 < len(every) < 40_000 and guide.TOLD.stat().st_size < 5_000_000
    assert set(lands) | set(towns_) <= set(places.world()) and all(a.what or a.article for a in every)
    assert not [a.article for a in every if not "".join((a.what, a.eat, a.polite, a.hello, a.thanks)).isprintable() or set("{}[]|<>") & set(a.what + a.eat + a.polite)]
    assert not [a.article for a in every if re.search(r"__|https?:|:Help:|\w#[A-Z]|\.jpe?g|\.png", a.what + a.eat + a.polite, re.IGNORECASE)], "pieces of the wiki"
    assert max(len(a.what) for a in every) <= 430 and lands["JP"].capital == "Tokyo" and lands["NL"].money == "euro" and "euro" in lands["FR"].money


def test_the_export_writes_a_file_for_each_country_and_brings_its_photos(arch, sights, told):
    root, cfg, conn = arch
    with_photo(root)
    page = page_of(arch, "NO")  # noqa: F811
    assert "guide" not in json.dumps(page) and page["about"] == 1 and [t.get("about") for t in page["towns"]] == [1, 1]
    export.export(conn, cfg, root)
    data = root / "site/data"
    found = json.loads((data / "guide/NO.json").read_text(encoding="utf-8"))
    assert found["land"] == {"article": "Norway", "what": "A long country.", "eat": "Fish <b>soup</b>.", "polite": "Take the shoes off.", "language": "Norwegian", "hello": "Hei (hay)", "thanks": "Takk (tahk)",
                             "capital": "Oslo", "money": "krone", "languages": "Norwegian"}
    oslo, bergen = found["towns"]
    assert "article" not in oslo and bergen["article"] == "Bergen" and bergen["photo"] == SHOT and bergen["what"] == "It rains here."
    assert [(s[0], len(s)) for s in bergen["sights"]] == [("Stone Castle Museum", 4), ("Harbor Castle", 3), ("Tower of Kveld", 3), ("Little Pier", 3)], "the first with the second of its visit"
    assert (data / "guide" / SHOT["file"]).read_bytes() == JPG
    rows = json.loads((data / "places.json").read_text(encoding="utf-8"))["towns"]
    assert {rows[i][1] for f in (data / "streams").glob("*.json") for i in json.loads(f.read_text(encoding="utf-8")).get("about", ())} == {"Oslo", "Bergen"}
    conn.execute("INSERT INTO blocked_words (word) VALUES ('rains')")
    assert "what" not in country.about("NO", page_of(arch, "NO"), takeout.blocked_of(conn), {})["towns"][1], "a word that never appears"
    cfg.features["guide"] = False
    export.export(conn, cfg, root)
    assert not list((data / "guide").glob("*")) and "about" not in json.loads((data / "country/NO.json").read_text(encoding="utf-8")), "switched off, all of it is gone"


def test_a_photo_needs_a_name_and_a_free_licence():
    def said(licence="CC BY-SA 3.0 de", by="<a href='x'>User: Ana &amp; Bo</a>", **more):
        info = {"mime": "image/jpeg", "thumburl": "https://thumb.wikimedia.org/a/500px-x.jpg?utm=1", "thumbwidth": 500, "thumbheight": 300, "descriptionurl": "https://commons.wikimedia.org/wiki/File:X.jpg",
                "extmetadata": {"LicenseShortName": {"value": licence}, "Artist": {"value": by}}} | more
        return photos._checked(info)
    assert said() == {"from": "https://thumb.wikimedia.org/a/500px-x.jpg", "w": 500, "h": 300, "by": "Ana & Bo", "licence": "CC BY-SA 3.0 de", "url": "https://creativecommons.org/licenses/by-sa/3.0/de/",
                      "page": "https://commons.wikimedia.org/wiki/File:X.jpg"}
    assert said("CC0", "")["url"] == "https://creativecommons.org/publicdomain/zero/1.0/"
    assert not any((said("Public domain"), said("CC BY-NC 4.0"), said("GFDL"), said(by=""), said(mime="image/svg+xml"), said(thumburl="https://example.org/x.jpg"), said(descriptionurl="javascript:alert(1)")))


def test_photos_are_fetched_once_and_a_refusal_loses_nothing(tmp_path, monkeypatch, capsys):
    asked, down = [], []
    monkeypatch.setattr(photos, "PAUSE", 0)
    monkeypatch.setattr(photos, "AT_ONCE", 2)
    monkeypatch.setattr(photos, "_ask", lambda names: asked.append(names) or {n: None if n == "Grave.jpg" else {"from": f"https://thumb.wikimedia.org/{n}"} | {k: v for k, v in SHOT.items() if k != "file"} for n in names})

    def get(address):
        if down:
            raise OSError("429")
        return b"<html>" if "Page" in address else JPG
    monkeypatch.setattr(photos, "_get", get)
    names = ["A.jpg", "Grave.jpg", "Page.jpg", "B.jpg", "A.jpg", "", "C.jpg"]
    assert photos.fetch(tmp_path, names, limit=3) and asked == [["A.jpg", "Grave.jpg"], ["Page.jpg"]]
    assert "1 new, 2 that may not be shown, 2 for the next run" in capsys.readouterr().out
    down.append(1)
    assert photos.fetch(tmp_path, names) is False and "429" in capsys.readouterr().err
    down.clear()
    assert photos.fetch(tmp_path, names) and asked[-1] == ["B.jpg", "C.jpg"]
    have = photos.known(tmp_path)
    assert {k for k, v in have.items() if v} == {"A.jpg", "B.jpg", "C.jpg"} and (tmp_path / photos.DIR / have["A.jpg"]["file"]).read_bytes() == JPG
    asked.clear()
    assert photos.fetch(tmp_path, names) and not asked, "nothing is asked for twice"
    (tmp_path / "far.jpg").write_bytes(JPG)
    said = (tmp_path / photos.FILE).read_text(encoding="utf-8")
    (tmp_path / photos.FILE).write_text(json.dumps({"Far.jpg": SHOT | {"file": "../../far.jpg"}}), encoding="utf-8")
    assert photos.known(tmp_path) == {}, "no way out of the folder"
    (tmp_path / photos.FILE).write_text(said, encoding="utf-8")
    (tmp_path / photos.DIR / have["A.jpg"]["file"]).rename(tmp_path / "aside.jpg")
    assert photos.fetch(tmp_path, names) and asked == [["A.jpg"]], "a file that is gone comes again"


def test_a_visit_that_waits_shows_no_sight(arch, sights):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET stream_date=date('now') WHERE youtube_id IN (?, ?)", (A, B))
    conn.commit()
    cfg.site["place_delay_days"] = 14
    indexer.index(conn, cfg, root)
    page = page_of(arch, "NO")  # noqa: F811
    assert not page.get("towns") and "sights" not in json.dumps(country.about("NO", page) or {})


def test_another_month_of_the_guide_is_exported(arch, monkeypatch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    assert not export.diary_pending(conn, root / "site", None, cfg)
    with_photo(root)
    assert export.diary_pending(conn, root / "site", None, cfg), "a new photo"
    export.export(conn, cfg, root)
    monkeypatch.setattr(guide, "stamp", lambda: "another month")
    assert export.diary_pending(conn, root / "site", None, cfg)


TELLS = "It is a place with many hills, two rivers and an old bridge, where the coffee is strong and the winter is long. People come for the music, and they stay for the cake."


def test_the_script_reads_a_dump(tmp_path, capsys, monkeypatch):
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
    pages = "".join(f"<page>\n<title>{t}</title>\n<ns>{ns}</ns>\n<text xml:space=\"preserve\">{x}</text>\n</page>\n" for t, ns, x in (
        ("Vienna &amp; more", 0, f"{{{{pagebanner|x.jpg}}}}\n[[File:Grave.jpg|thumb|A grave]]\n'''Vienna''' is {TELLS[6:]} The naked strip club is famous.\n==Eat==\nCake is eaten at any hour of the day, and nobody counts.\n* a list\n==See==\n{text}{{{{geo|48.2|16.37}}}}"),
        ("Austria", 0, f"[[File:Map of Austria.jpg|thumb|x]]\n[[File:Alps.jpg|thumb|x]]\n'''Austria''' is {TELLS[6:]}\n==Respect==\nSay hello to everybody in the lift, and to nobody in the street.\n"),
        ("Vienna &amp; more/Center", 0, f"The center is {TELLS[6:]} {{{{geo|48.2|16.37}}}}"), ("German phrasebook", 0, "; Hello. : Hallo. (''HAH-loh'')\n; Thank you. : Danke. (''DAHN-keh'')\n"),
        ("User:X", 2, text), ("Empty", 0, "")))
    dump.write_bytes(bz2.compress(pages.encode()))
    monkeypatch.setattr(make, "chosen", lambda: {"Vienna & more": "Roofs.jpg"})
    monkeypatch.setattr(make, "facts", lambda: {"AT": {"capital": ["Vienna"], "money": ["euro"], "languages": ["German"]}})
    make.main(dump, tmp_path / "out.gz")
    out = capsys.readouterr().out
    assert "sights in 1 countries" in out and "2 towns and countries" in out
    head, land, town = gzip.open(tmp_path / make.TOLD, "rt", encoding="utf-8").read().splitlines()
    assert "CC BY-SA 4.0" in head and "2026-01-02" in head
    assert land.split("\t") == ["AT", "", "", "Austria", "Alps.jpg", "Austria" + TELLS[2:], "", "Say hello to everybody in the lift, and to nobody in the street.", "German", "Hallo (HAH-loh)", "Danke (DAHN-keh)", "Vienna", "euro", "German"]
    assert town.split("\t") == ["AT", "48.2000", "16.3700", "Vienna & more", "Roofs.jpg", "Vienna" + TELLS[2:], "Cake is eaten at any hour of the day, and nobody counts."]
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
def test_about_a_town_and_the_states_on_the_page_of_a_country(arch, sights, told, page):  # noqa: F811
    root, cfg, conn = arch
    places.add(conn, root, "US", [C])
    text = (root / towns.FILE).read_text(encoding="utf-8")
    (root / towns.FILE).write_text(text + "\n".join(towns.block("Denver", "US", (39.74, -104.99), [(C, "")], "x")) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    tick_all(conn, root)
    with_photo(root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    asked = []
    page.on("request", lambda r: asked.append(r.url.rsplit("/", 1)[1]))
    with _served(root, conn, cfg) as s:
        goto(page, s, "country.html?c=NO")
        fold = page.locator("#town-1 .about-place")
        fold.wait_for()
        page.locator(".about-place", has_text="About Norway").wait_for()
        assert page.locator(".about-place[open]").count() == 0 and not {"about.js", "NO.json", SHOT["file"]} & {x for x in asked if "country/" not in x} - {"NO.json"}, "closed, and nothing of it is asked for"
        fold.locator("summary").click()
        fold.locator("figure img").wait_for()
        assert [h.inner_text() for h in fold.locator("h4").all()] == ["Sights", "From the travel guide", "Go on from here"]
        assert [x.split(" ")[0] for x in fold.locator("li").all_inner_texts()] == ["Stone", "Harbor", "Tower", "Little"] and fold.locator("li.been").count() == 1 and page.locator(".suggest-this").first.is_hidden(), "nothing takes an idea here"
        assert fold.locator(".about-text p").all_inner_texts() == ["It rains here.", "Eating there Fish at the market."] and fold.locator(".about-text [lang=en]").count() == 2
        assert fold.locator("figcaption").inner_text() == "Photo: Ana, CC BY 4.0" and fold.locator(".credit").inner_text() == "Out of the free travel guide, not from the streams: Wikivoyage, Bergen, CC BY-SA 4.0"
        assert [a.get_attribute("href") for a in fold.locator(".credit a, figcaption a").all()] == [SHOT["page"], SHOT["url"], "https://en.wikivoyage.org/wiki/Bergen", "https://creativecommons.org/licenses/by-sa/4.0/"]
        land = page.locator(".about-place", has_text="About Norway")
        land.locator("summary").click()
        land.locator(".about-text").wait_for()
        assert "Eating there Fish <b>soup</b>." in land.inner_text() and land.locator("dd").all_inner_texts() == ["Hei (hay)", "Takk (tahk)", "Norwegian", "Oslo", "krone"]
        assert_clean(page)
        assert page.locator(".states").count() == 0
        page.locator(".pill[data-kind=nature]").click()
        assert page.locator(".town .about-place").count() == 0, "a chosen kind is of the streams"
        goto(page, s, f"stream.html?v={A}")                          # the same on the page of a stream, and never the stream itself
        page.set_viewport_size({"width": 390, "height": 800})
        page.locator("#stream-tabs button[data-tab=about]").click()
        there = page.locator(".about-place").first
        there.locator("summary").click()
        there.locator(".pills a").first.wait_for()
        assert there.locator(".pills a").first.get_attribute("href").startswith("country.html?c=NO#town-") and page.locator(".about-tiles .best-one", has_text="no such").count() == 0
        assert_clean(page)
        page.set_viewport_size({"width": 1280, "height": 720})
        goto(page, s, "country.html?c=US")
        states = page.locator(".states")
        states.wait_for()
        assert states.locator("h2").inner_text() == "1 of 50 states" and states.locator("path.been").get_attribute("data-state") == "US-CO"
        assert states.locator("li a").inner_text() == "Colorado" and "still to go" not in states.inner_text().lower()
        states.locator("path[data-state=US-TX]").hover()
        page.locator(".states .map-tip:not([hidden])", has_text="Texas").wait_for()
        assert_clean(page)

