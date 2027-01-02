"""What the page of a country is made of (T-125, D-173): its map, its towns and places, and what may not be there."""

import json

import pytest

from tests.helpers import A, B, C, give_pictures, seed_archive, tick_all
from vodlore import country, export, geo, indexer, overrides, places, proposals, sights, towns, wishes

FALLS = ["Alda", "Brok", "Dala", "Eika", "Fossa", "Gimle", "Hella", "Isdal", "Jora", "Kvern", "Lauv", "Mork", "Nesla", "Odda"]
OSLO, BERGEN = (59.91, 10.75), (60.39, 5.32)
FIRST = [(100, "Arriving in Oslo"), (200, "Ekeberg Sculpture Park"), (300, "Old Fish Market"), (4000, "Now in Bergen"),
         (4200, "Stone Castle Museum"), (4300, "Talking about Harbor Museum"), (4500, "The goat eats my hat")]
SECOND = [(10, "Good morning"), *((100 * n, f"{name} Waterfall") for n, name in enumerate(FALLS, 1)), (1900, "Stone Castle Museum again")]


def seeded(root_dir):
    """Two days in Norway, with two towns on the first; and a day in Sweden without any."""
    root, cfg, conn = seed_archive(root_dir, collection=True)
    conn.execute("UPDATE videos SET duration=20000")
    conn.execute("DELETE FROM chapters")
    for vid, rows in ((1, FIRST), (2, SECOND), (3, [(50, "Harbor Museum"), (900, "Harbor Museum")])):
        conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(vid, i, t, x) for i, (t, x) in enumerate(rows)])
    conn.commit()
    places.add(conn, root, "NO", [A, B])
    places.add(conn, root, "SE", [C])
    lines = [*towns.block("Oslo", "NO", OSLO, [(A, "")], "x"), *towns.block("Bergen", "NO", BERGEN, [(A, ""), (B, "")], "x")]
    (root / towns.FILE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    tick_all(conn, root)
    give_pictures(root, A, B)
    (root / "data/pictures/at").mkdir()
    for name in (f"{A}_200", f"{B}_100"):
        (root / f"data/pictures/at/{name}.jpg").write_bytes((root / f"data/pictures/{A}.jpg").read_bytes())
    (root / f"data/pictures/at/{A}_300.jpg").touch()                 # asked for, and there is none
    return root, cfg, conn


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seeded(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


def page_of(arch, code):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    return json.loads((root / f"site/data/country/{code}.json").read_text(encoding="utf-8"))


def names(page, town=None):
    return [p["name"] for p in page.get("places", []) if p.get("town") == town]


def test_its_places_stand_under_the_town_that_was_named_before_them(arch, monkeypatch):
    monkeypatch.setattr(proposals, "rare", lambda names: dict.fromkeys(names, 1) | {"The goat eats my hat": 5})
    page = page_of(arch, "NO")
    assert [(t["name"], t["at"], t["v"], t["t"]) for t in page["towns"]] == [
        ("Oslo", list(OSLO), [1], [[1, 100]]), ("Bergen", list(BERGEN), [1, 2], [[1, 4000]])], "in the order of the visits"
    assert names(page, 0) == ["Ekeberg Sculpture Park", "Old Fish Market"]
    assert sorted(names(page, 1)) == sorted([*(f"{n} Waterfall" for n in FALLS), "Stone Castle Museum"]), "the only town of its day"
    by = {p["name"]: p for p in page["places"]}
    assert by["Ekeberg Sculpture Park"]["v"] == [[1, 200, 1]] and by["Old Fish Market"]["v"] == [[1, 300]], "an empty file is no picture"
    assert by["Stone Castle Museum"]["v"] == [[1, 4200], [2, 1900]], "one card for both visits"
    assert {p["kind"] for p in page["places"]} == {"nature", "food", "sights"}
    assert page["best"][0] == {"v": 1, "t": 4500, "title": "The goat eats my hat"}
    assert not {m["title"] for m in page["best"]} & {"Stone Castle Museum", "Talking about Harbor Museum"}, "neither a place nor talk"
    sweden = page_of(arch, "SE")
    assert "towns" not in sweden and names(sweden) == ["Harbor Museum"] and sweden["places"][0]["v"] == [[3, 50]]


def test_every_country_has_a_map(arch):
    root = arch[0]
    page_of(arch, "NO")
    files = {f.stem: json.loads(f.read_text()) for f in (root / "site/data/country").glob("*.json")}
    assert set(files) == set(places.world())
    for code, page in files.items():
        w, s, e, n = page["box"]
        assert w < e and s < n and page["shape"], code
        assert all(len(ring) >= 3 for ring in page["shape"] + page["around"]), code
        assert any(w <= x <= e and s <= y <= n for ring in page["shape"] for x, y in ring), code
    assert max(f.stat().st_size for f in (root / "site/data/country").glob("*.json")) < 200_000
    w, s, e, n = files["FR"]["box"]
    assert w > -10 and s > 40, "an island on the other side of the world does not shrink it"
    w, s, e, n = files["NZ"]["box"]
    assert e - w < 40, "nor the line where the day changes"
    assert s < -46 and n > -35, "both of its islands"
    assert files["GL"].keys() == {"box", "shape", "around", "near", "about"}, "nobody was there"
    assert files["FI"]["near"] == [["NO", 0], ["SE", 0]], "both share a border with it"
    assert "near" not in files["NO"]


@pytest.mark.parametrize("code, been, near", [
    ("GE", ["TR", "RO", "GR", "HU", "JP", "NO"], [["TR", 0], ["RO", 1000], ["GR", 1100], ["HU", 1500]]), ("PT", ["FR", "ES"], [["ES", 0], ["FR", 350]]),
    ("BR", ["FR"], [["FR", 6300]]), ("IS", ["GB", "NO"], [["GB", 800], ["NO", 1000]]), ("NZ", ["AU", "CL"], [["AU", 1500], ["CL", 7600]]), ("VA", ["IT"], [["IT", 0]]), ("CU", [], [])])
def test_the_nearest_countries(code, been, near):
    """Between the edges of the land, not the middles; France without Guiana. From an atlas, give or take 200 km."""
    got = country.nearest(code, been)
    assert [c for c, _ in got] == [c for c, _ in near] and all(abs(a - b) <= 200 and (a == 0) == (b == 0) for (_, a), (_, b) in zip(got, near)), got


def test_a_place_far_from_the_land_is_on_the_map(arch):
    root, cfg, conn = arch
    (root / towns.FILE).write_text("\n".join(towns.block("Longyearbyen", "NO", (78.22, 15.65), [(A, "")], "x")) + "\n", encoding="utf-8")
    assert towns.apply(conn, root)
    assert page_of(arch, "NO")["box"][3] > 78


def test_two_countries_on_one_day(arch):
    root, _, conn = arch
    places.add(conn, root, "SE", [A])
    assert "Ekeberg Sculpture Park" not in str(page_of(arch, "NO")["places"]) and "Ekeberg" not in str(page_of(arch, "SE")["places"]), "nothing says in which of the two"


def test_a_place_has_a_pin_where_a_route_shows_one_by_its_name(arch):
    marks = [{"name": "Ekeberg", "lat": 59.9, "lng": 10.76, "m": [[1, 200]]}, {"name": "Lunch", "lat": 59.8, "lng": 10.7, "m": [[1, 300]]}]
    root, _, conn = arch
    visited = places.build(conn)
    by = {p["name"]: p for p in country.build(conn, root, visited, {1: {"markers": marks}})["NO"]["places"]}
    assert by["Ekeberg Sculpture Park"]["at"] == [59.9, 10.76] and "at" not in by["Old Fish Market"], "another name is another spot"


@pytest.mark.parametrize("what", ["hidden", "cut", "word", "held"])
def test_what_may_not_show_is_not_there(arch, what, monkeypatch):
    root, cfg, conn = arch
    (root / wishes.FILE).write_text(f"""[[wish]]
country = "NO"
what = "Sleep at the Ekeberg"
video = "{A}"
t = "0:03:25"
""", encoding="utf-8")
    assert "Sleep at the Ekeberg" in str(page_of(arch, "NO")["wishes"])
    if what == "hidden":
        (root / "data/overrides.toml").write_text(f"[videos.{A}]\nhidden = true\n", encoding="utf-8")
    elif what == "cut":
        (root / "data/overrides.toml").write_text(f"[videos.{A}]\ncut = \"0:03:00-0:04:00\"\n", encoding="utf-8")
    elif what == "word":
        (root / "data/overrides.toml").write_text("blocked_words = [\"ekeberg\"]\n", encoding="utf-8")
    else:
        monkeypatch.setattr(geo, "fresh", lambda *_: {1})
    overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    text = json.dumps(page_of(arch, "NO"))
    assert "Ekeberg" not in text and "ekeberg" not in text
    assert ("Stone Castle Museum" in text) and ("[1, 4200]" in text) == (what in ("cut", "word")), "the rest stays"


def test_a_change_is_on_the_page_after_the_next_export(arch):
    root, cfg, conn = arch
    page_of(arch, "NO")
    f = root / "site/data/country/NO.json"
    pending = lambda: export.diary_pending(conn, root / "site", None, cfg)  # noqa: E731
    assert "wishes" not in json.loads(f.read_text()) and not pending()
    (root / "data/pictures/at" / f"{A}_4200.jpg").write_bytes(b"\xff\xd8\xff\xe0")
    assert pending(), "`update` runs the export"
    assert {p["name"]: p for p in page_of(arch, "NO")["places"]}["Stone Castle Museum"]["v"][0] == [1, 4200, 1], "a new picture"
    (root / wishes.FILE).write_text(f"[[wish]]\ncountry = \"NO\"\nwhat = \"Go back\"\nvideo = \"{B}\"\nt = \"0:00:20\"\n", encoding="utf-8")
    assert not (root / sights.FILE).exists() and pending()
    assert page_of(arch, "NO")["wishes"] == [{"what": "Go back", "v": 2, "t": 20}]
    (root / sights.FILE).write_text("[[sight]]\nname = \"Old Fish Market\"\nkind = \"none\"\n", encoding="utf-8")
    assert pending() and "Old Fish Market" not in str(page_of(arch, "NO")) and not pending()
    conn.execute("DELETE FROM visits")
    conn.commit()
    (root / places.FILE).unlink()
    export.export(conn, cfg, root)
    assert not list((root / "site/data").glob("country/*")) or "places" not in json.loads(f.read_text()), "no countries, no pages"

