"""When an export takes the pictures of the page for the team away (D-198): after everything that was taken out,
and never for what is only new. The site here has one of each thing that somebody can take out."""

import datetime
import json
import re

import pytest

from tests.helpers import A, B, script
from tests.test_browser import _served, browser, page  # noqa: F401  (fixtures)
from tests.test_country import seeded
from vodlore import export, goal, guess, ideas, indexer, moments, recap, settle, shots, wishes

MOMENT = f'[[moment]]\nvideo = "{A}"\nt = "0:03:20"\ntitle = "The fish market"\ntags = ["with Alex"]\n'
WISH = f'[[wish]]\ncountry = "GL"\nwhat = "See a bear"\nvideo = "{A}"\nt = "0:00:20"\n'
IDEA = '[[idea]]\ncountry = "GE"\nname = "Cave town"\nwhat = "600 rooms in a cliff"\nby = "Mika"\n'
CHALLENGE = f'[[challenge]]\ntrip = "trip1"\ntitle = "Swim in a lake"\nstatus = "done"\nnote = "with a friend"\nvideo = "{A}"\nt = "0:30:20"\n'
OWN = '[[own]]\ncountries = 12\nday = "2024-03-01"\n'
PICTURE = f'[[picture]]\nvideo = "{A}"\nt = "0:03:20"\noff = "site"\n'
DOOR = {"title": "My guide", "href": "extra/guide.html", "picture": "extra/guide.jpg", "text": "all about the bike"}

# What the five pages read, in two lists. `_shown` counts the first one. The second one says nothing that could be taken
# out by itself: a size, a colour, a shape, a day, or what follows from something that is counted.
COUNTED = """
    chapters/*/* geo/markers.json geo/routes.geojson moments.json collections.json/*/title country/ideas country/ideas/by country/ideas/links country/ideas/local country/ideas/name country/ideas/what country/places country/places/name
    country/places/v country/towns country/wishes country/wishes/what country/best/at geo/markers.json/lat geo/markers.json/lng geo/markers.json/name meta.json/doors/picture meta.json/doors/text
    meta.json/doors/title meta.json/site/* moments.json/at moments.json/tags moments.json/title moments.json/v moments.json/t places.json/countries places.json/own places.json/towns travel.json/spots travel.json/plane travel.json/train travel.json/bus travel.json/car travel.json/scooter travel.json/bike travel.json/boat country/far country/far/name
    recap.json/*/challenges recap.json/*/challenges/note recap.json/*/challenges/title titles.json trips.json/trips/*/fan videos.json/* videos.json/*/pic videos.json/*/title
    years.json/*/challenges years.json/*/challenges/note years.json/*/challenges/title"""
QUIET = """
    country/far/box country/far/shape country/seen marker.json/all marker.json/km marker.json/marks marker.json/marks/* marker.json/seen marker.json/seen/* recap.json/*/away
    collections.json/* collections.json/*/bbox collections.json/*/color collections.json/*/geo_rev collections.json/*/has_geo collections.json/*/has_tiles collections.json/*/kind
    collections.json/*/n collections.json/*/slug collections.json/*/sort collections.json/*/tiles countries.geojson countries.geojson/c countries.geojson/n country/around country/best country/best/t country/best/title country/best/v country/box
    country/ideas/done country/ideas/id country/ideas/want country/near country/places/at country/places/kind country/places/town country/shape country/states country/about country/towns/about country/towns/at
    country/towns/name country/towns/t country/towns/v country/wishes/t country/wishes/v geo/markers.json/m geo/markers.json/town geo/routes.geojson/day guide/land guide/land/article guide/land/capital guide/land/eat
    guide/land/hello guide/land/language guide/land/languages guide/land/money guide/land/polite guide/land/thanks guide/land/what guide/towns guide/towns/article guide/towns/at guide/towns/eat guide/towns/name
    guide/towns/people guide/towns/sights guide/towns/what meta.json/achievements meta.json/chapters
    meta.json/counters meta.json/countries meta.json/ctx_pad meta.json/diary_rev meta.json/doors meta.json/doors/href meta.json/feed meta.json/features meta.json/features/* meta.json/guess
    meta.json/index meta.json/index/* meta.json/large_pictures meta.json/moments meta.json/page_occ meta.json/pictures meta.json/recap meta.json/satellite_tiles meta.json/site meta.json/stopwords
    meta.json/tokenizer_rev meta.json/ask_trips meta.json/travel meta.json/travel/* meta.json/tr meta.json/tr_rev meta.json/world_tiles meta.json/years moments.json/clip moments.json/len moments.json/start places.json/lon places.json/lon/* places.json/goal places.json/next
    places.json/next/c places.json/next/ideas places.json/next/said places.json/of places.json/pages places.json/sure places.json/told recap.json/* recap.json/*/challenges/have
    recap.json/*/challenges/of recap.json/*/challenges/status recap.json/*/challenges/t recap.json/*/challenges/unit recap.json/*/challenges/v recap.json/*/countries recap.json/*/days
    recap.json/*/different recap.json/*/hours recap.json/*/later recap.json/*/said recap.json/*/streams recap.json/*/words stats.json/different stats.json/first stats.json/hours stats.json/last stats.json/life stats.json/life/days stats.json/life/months
    stats.json/life/of stats.json/life/pause stats.json/life/row stats.json/life/talk
    stats.json/longest stats.json/months stats.json/months/* stats.json/silent stats.json/streams stats.json/videos stats.json/weeks stats.json/words stats.json/years timeline.json/*
    timeline.json/*/hours timeline.json/*/ids timeline.json/*/n trips.json/land trips.json/trips trips.json/trips/* trips.json/trips/*/cut trips.json/trips/*/days trips.json/trips/*/days/*
    trips.json/trips/*/guess trips.json/trips/*/drawn trips.json/trips/*/drawn/* trips.json/trips/*/places trips.json/trips/*/ways trips.json/trips/*/ways/* trips.json/trips/*/km trips.json/trips/*/land trips.json/trips/*/videos trips.json/trips/*/videos/* trips.json/trips/*/videos/*/a trips.json/trips/*/videos/*/by
    trips.json/trips/*/videos/*/day trips.json/trips/*/videos/*/part videos.json/*/cols videos.json/*/date videos.json/*/dur videos.json/*/heard videos.json/*/lang videos.json/*/rm videos.json/*/tr
    videos.json/*/yt words/top.json/different words/top.json/most words/top.json/try words/top.json/try/in words/top.json/try/n words/top.json/try/q words/top.json/try/t words/top.json/try/text
    words/top.json/try/v words/top.json/words years.json/* years.json/*/challenges/c years.json/*/challenges/have years.json/*/challenges/of years.json/*/challenges/status years.json/*/challenges/t
    years.json/*/challenges/unit years.json/*/challenges/v years.json/*/countries years.json/*/days years.json/*/different years.json/*/first years.json/*/hours years.json/*/last years.json/*/later
    years.json/*/longest years.json/*/months years.json/*/runs years.json/*/said years.json/*/silent years.json/*/streams years.json/*/videos years.json/*/week years.json/*/words"""
# Rows without names for what is in them: how many things one has at most.
ROWS = {"chapters/*/*[]": 2, "country/places/v[]": 3, "country/towns/t[]": 3, "country/near[]": 2, "country/states[]": 5, "guide/towns/sights[]": 4, "meta.json/counters[]": 3,
        "geo/markers.json/m[]": 2, "places.json/countries[]": 6, "places.json/towns[]": 5, "places.json/own[]": 4, "recap.json/*/countries[]": 3, "recap.json/*/days[]": 3, "recap.json/*/said[]": 3,
        "titles.json[]": 2, "titles.json[][][]": 3, "words/top.json/most[]": 2, "years.json/*/countries[]": 9, "years.json/*/said[]": 3, "stats.json/longest[]": 3, "stats.json/years[]": 5}
SHAPES = {"world.json"}            # the outlines of the countries


def of_page(rel):
    """What a data file is called in the lists above; None for one that holds words and numbers of words, or a map."""
    if rel in SHAPES or re.match(r"(words/(?!top)|tokens/|tr/|tiles/|pictures/)", rel):
        return None
    return "country" if rel.startswith("country/") else "guide" if rel.startswith("guide/") else "chapters/*" if rel.startswith("chapters/") else "streams/*" if rel.startswith("streams/") else f"geo/{rel.split('/')[-1]}" if rel.startswith("geo/") else rel


def keys(x, at, rows):
    """Every key below `x`, as a path. A key that is a number, a day, a code or a folder is a star."""
    if isinstance(x, dict):
        for k, v in x.items():
            star = at in ("meta.json/index", "meta.json/site", "meta.json/features") or re.fullmatch(r"\d+|[A-Z]{2}|\d{4}-\d\d-\d\d|undated", k)
            yield (here := f"{at}/{'*' if star else k}")
            yield from keys(v, here, rows)
    elif isinstance(x, list):
        if any(not isinstance(i, (dict, list)) for i in x):
            rows[at] = max(rows.get(at, 0), len(x))
        for i in x:
            yield from keys(i, at + "[]", rows)


def read(site):
    """({path of a key}, {path of a row: its length}) of all data files that such a page reads."""
    found, rows = set(), {}
    for p in sorted((site / "data").rglob("*json")):
        name = of_page(p.relative_to(site / "data").as_posix())
        if name is None or name in NOT_READ:
            continue
        x = json.loads(p.read_text(encoding="utf-8"))
        if p.suffix == ".geojson":
            x = [f["properties"] for f in x["features"]]
        found |= {k.replace("[]", "") for k in keys(x, name, rows)} | ({name} if isinstance(x, list) else set())
    return found, rows


NOT_READ = {"achievements.json", "counters.json", "guess.json", "geo/track.json", "streams/*"}


def diary(root, **files):
    for of, text in files.items():
        path = root / {"moment": moments.FILE, "wish": wishes.FILE, "idea": ideas.FILE, "challenge": recap.FILE, "own": goal.FILE, "picture": guess.FILE}[of]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def full(tmp_path):
    """An archive with one of everything, and pictures for the team that were just made:
    (root, cfg, conn, what is left of them after the next export)."""
    root, cfg, conn = seeded(tmp_path / "arch")
    cfg.site |= {"streamer": "Mara", "links": [DOOR]}
    (root / "site/extra").mkdir(parents=True)
    diary(root, moment=MOMENT, wish=WISH, idea=IDEA, challenge=CHALLENGE, own=OWN)

    def again():
        settle.corrections(conn, cfg, root)
        settle.files(conn, root)
        indexer.index(conn, cfg, root)
        export.export(conn, cfg, root)
        return picture.exists()
    picture = root / shots.TEAM / "country-en.png"
    again()
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"png")
    shots.noted(conn, root)
    yield root, cfg, conn, again
    conn.close()


def test_what_is_there_is_shown_at_all(full):
    root, _, _, again = full
    text = {n: (root / f"site/data/{n}.json").read_text(encoding="utf-8") for n in ("moments", "country/GL", "country/GE", "country/NO", "recap", "places", "meta")}
    assert "with Alex" in text["moments"] and "See a bear" in text["country/GL"] and "Cave town" in text["country/GE"] and "with a friend" in text["recap"]
    assert "[1,200,1]" in text["country/NO"].replace(" ", "") and json.loads(text["places"])["own"] == [[12, "2024-03-01"]] and "My guide" in text["meta"]
    assert (root / "site/data/pictures/at/1_200.jpg").exists() and again() and again(), "nothing was taken out"


@pytest.mark.parametrize("what", [
    {"picture": PICTURE}, {"wish": ""}, {"wish": WISH.replace("a bear", "the ice")}, {"idea": ""}, {"idea": IDEA.replace("Mika", "")}, {"idea": IDEA.replace("cliff", "wall")},
    {"moment": ""}, {"moment": MOMENT.replace("with Alex", "with a friend")}, {"challenge": CHALLENGE.replace("with a friend", "alone")}, {"own": ""}])
def test_what_somebody_takes_out_takes_the_pictures_with_it(full, what):
    root, _, _, again = full
    diary(root, **what)
    assert not again()


@pytest.mark.parametrize("change", [{"streamer": "M."}, {"links": []}, {"links": [DOOR | {"text": "about it"}]}])
def test_a_name_that_leaves_the_settings(full, change):
    _, cfg, _, again = full
    cfg.site |= change
    assert not again()


def test_more_of_everything_leaves_them_alone(full):
    root, cfg, _, again = full
    diary(root, wish=WISH + WISH.replace("a bear", "the ice"), idea=IDEA + IDEA.replace("Cave town", "Old baths"), own=OWN + '[[own]]\ncountries = 13\nday = "2024-04-01"\n',
          moment=MOMENT.replace('["with Alex"]', '["with Alex", "fish"]') + MOMENT.replace("0:03:20", "0:05:00").replace("The fish", "Another"))
    (root / f"data/pictures/at/{B}_200.jpg").write_bytes(b"\xff\xd8\xff\xe0")
    cfg.site |= {"made_by": "Sam"}
    assert again()


def test_one_that_was_noted_by_an_older_program_goes(full):
    """It did not write down all of what the picture shows."""
    _, _, conn, again = full
    conn.execute("DELETE FROM team_pictures WHERE number=?", (shots._number("rule", shots.RULE),))
    conn.commit()
    assert not again()


def test_every_key_that_such_a_page_reads_is_on_one_of_two_lists(full, tmp_path):
    script("demo").build(tmp_path / "demo", datetime.date(2026, 6, 1), lines=40, weeks=40)
    counted, quiet, found, rows = set(COUNTED.split()), set(QUIET.split()), set(), {}
    for root in (full[0], tmp_path / "demo"):
        more, long = read(root / "site")
        found |= more
        for k, n in long.items():
            rows[k] = max(rows.get(k, 0), n)
    assert not counted & quiet
    assert found - counted - quiet == set(), "new in a data file: does `shots._shown` have to count it, or can nobody take it out?"
    assert {k: n for k, n in rows.items() if k in ROWS and n > ROWS[k]} == {}, "one more thing in a row: the same question"


@pytest.mark.browser
def test_the_five_pages_read_no_file_that_the_lists_do_not_know(browser, full):  # noqa: F811
    root, cfg, conn, _ = full
    asked = set()
    of = script("team_page").SHOTS
    with _served(root, conn, cfg) as s:
        for _, path in of:
            tab = browser.new_page(viewport={"width": 1280, "height": 800})
            tab.on("request", lambda r: asked.add(r.url.split("/data/")[1].split("?")[0]) if "/data/" in r.url else None)
            tab.goto(f"{s['url']}/" + path.format(word="hello", trip="trip1", country="NO"))
            tab.wait_for_load_state("networkidle")
            tab.close()
    assert {"country/NO.json", "places.json", "recap.json", "moments.json"} <= asked
    assert not {of_page(x) for x in asked} & NOT_READ, "it is on a picture, so the lists have to hold its keys"
