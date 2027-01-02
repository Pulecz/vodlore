"""places.py - countries visited: what titles and routes suggest, what the file says, what the
site gets (T-038, D-050 to D-052, D-107)."""

import json
from datetime import date

import pytest

from tests.helpers import A, B, C, seed_archive
from tests.test_geo import write
from vodlore import cli, collections, db, export, geo, places

KR, JP, TK, UM = ("\U0001F1F0\U0001F1F7", "\U0001F1EF\U0001F1F5", "\U0001F1F9\U0001F1F0",
                  "\U0001F1FA\U0001F1F2")


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = {"place_delay_days": 0}
    yield root, cfg, conn
    conn.close()


def titles(conn, a, b, c):
    for yid, t in ((A, a), (B, b), (C, c)):
        conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", (t, yid))
    conn.commit()


def diary(root, text):
    write(root / places.FILE, text)


def visits(conn):
    return conn.execute("SELECT video_id, country, kind FROM visits").fetchall()


def on_site(root):
    """{code: (video ids, layover ids)} of the exported file."""
    p = root / "site" / "data" / "places.json"
    if not p.exists():
        return {}
    return {c[0]: (c[4], c[5]) for c in json.loads(p.read_text())["countries"] if c[4] or c[5]}


# --- the list --------------------------------------------------------------------------

def test_the_list_has_238_countries_and_every_un_member():
    assert len(places.world()) == 238 and len(places.UN) == 193
    assert places.UN <= set(places.world())
    assert places.world()["AU"] == ("Australia", "Oceania") and "TW" in places.world()
    assert places.world()["MV"] == ("Maldives", "Asia")
    assert {c for _, c in places.world().values()} == {
        "Asia", "Europe", "Africa", "North America", "South America", "Oceania", "Antarctica"}
    shapes = places.outlines()["features"]
    assert len(shapes) == 243 and {f["properties"]["c"] for f in shapes} == {"", *places.world()}


def test_a_country_inside_another_is_a_hole_in_it():
    za = next(f for f in places.outlines()["features"] if f["properties"]["c"] == "ZA")
    assert max(len(p) for p in za["geometry"]["coordinates"]) == 2       # Lesotho


def test_country_at_a_point_and_just_off_the_coast():
    assert places.country_at(126.98, 37.57) == "KR" and places.country_at(28.2, -29.5) == "LS"
    assert places.country_at(12.45, 42.6) == "IT" and places.country_at(-30, 0) is None
    assert places.country_at(121.63, 24.0) == "TW"          # a harbour wall, off the outline


# --- what titles say ---------------------------------------------------------------------

def test_flags_and_names_in_titles():
    assert places.flags(f"Day 3 {KR}") == ["KR"] and places.flags(f"{KR}{JP} trip") == ["KR", "JP"]
    assert places.flags(f"road trip {UM}") == ["US"], "the outlying islands fly the same flag"
    assert places.flags("\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F") == ["GB"]
    assert places.named("Leaving SOUTH KOREA for C\u00f4te d'Ivoire") == ["KR", "CI"]
    assert places.named("Omani tea in Oman") == ["OM"], "a name inside a word is none"


def test_confirm_writes_single_flags_once_and_nothing_else(arch, capsys):
    root, cfg, conn = arch
    titles(conn, f"Market {KR}", f"From {KR} to {JP}", "Walking in Japan")
    assert places.confirm_flags(conn, root, dry=True) == 1 and not (root / places.FILE).exists()
    assert places.confirm_flags(conn, root) == 1
    assert visits(conn) == [(1, "KR", "stream")]
    text = (root / places.FILE).read_text(encoding="utf-8")
    assert f'"{A}",  # 2024-03-01 Market {KR}' in text, "readable by eye"
    capsys.readouterr()
    assert places.confirm_flags(conn, root) == 0
    assert (root / places.FILE).read_text(encoding="utf-8") == text
    assert places.suggest(conn, root) == 3              # KR and JP of B, JP of C


def test_a_rejected_title_never_comes_back(arch):
    root, cfg, conn = arch
    titles(conn, f"One day I go to {KR}", "x", "y")
    places.add(conn, root, "KR", [A], section="reject")
    assert places.confirm_flags(conn, root) == 0 and places.suggest(conn, root) == 0
    with pytest.raises(SystemExit, match="rejected for KR before"):
        places.add(conn, root, "KR", [A])
    diary(root, f'[[visit]]\ncountry = "KR"\nvideos = ["{A}"]\n[[reject]]\ncountry = "KR"\nvideos = ["{A}"]\n')
    places.apply(conn, root)
    assert visits(conn) == [], "a reject also takes back what was confirmed"


def test_a_flag_alone_in_time_is_named(arch, capsys):
    root, cfg, conn = arch
    titles(conn, f"a {KR}", f"b {KR}", f"c {KR}")           # 1 and 5 March 2024, June 2023
    assert places.suggest(conn, root, alone=True) == 1
    assert C in capsys.readouterr().out


def test_a_flag_that_is_not_in_the_list_is_reported(arch, capsys):
    root, cfg, conn = arch
    titles(conn, f"The rock {TK}", "x", "y")
    assert places.confirm_flags(conn, root) == 0
    assert "the flag TK is not in the list of countries" in capsys.readouterr().out
    places.suggest(conn, root)
    assert "NOT IN THE LIST" in capsys.readouterr().out


# --- the file ------------------------------------------------------------------------------

@pytest.mark.parametrize("text,says", [
    ('[[visit]]\ncountry = "Korea"\nvideos = []\n', "not a two-letter code"),
    ('[[visit]]\ncountry = "South Korea"\nvideos = []\n', 'did you mean "KR"'),
    ('[[visit]]\ncountry = "KR"\nvideo = []\n', "did you mean 'videos'"),
    ('[[visit]]\ncountry = "KR"\nvideos = ["short"]\n', "11-letter youtube ids"),
    ('[[visit]]\ncountry = "KR"\nvideos = []\nkind = "layover"\n', "stream"),
    ('[visit]\ncountry = "KR"\n', "two brackets"), ("[[visit]\n", "invalid TOML"),
])
def test_a_broken_file_changes_nothing_and_says_why(arch, capsys, text, says):
    root, cfg, conn = arch
    places.add(conn, root, "KR", [A])
    diary(root, text)
    assert places.apply(conn, root) is False
    assert says in capsys.readouterr().err and visits(conn) == [(1, "KR", "stream")]
    with pytest.raises(SystemExit, match="fix the file first"):
        places.confirm_flags(conn, root)


def test_an_unknown_video_waits_and_a_layover_is_kept_apart(arch, capsys):
    root, cfg, conn = arch
    diary(root, f'[[visit]]\ncountry = "KR"\nvideos = ["{A}", "ZZZZZZZZZZZ"]\n'
                f'[[visit]]\ncountry = "JP"\nvideos = ["{A}"]\nkind = "transit"\n')
    places.apply(conn, root)
    assert "1 video(s) not in the archive" in capsys.readouterr().err
    assert visits(conn) == [(1, "JP", "transit"), (1, "KR", "stream")]
    places.add(conn, root, "JP", [A])                     # later it was a real visit
    assert (1, "JP", "stream") in visits(conn)
    places.add(conn, root, "DE", [], trip="trip1")
    assert [v for v, c, _ in visits(conn) if c == "DE"] == [1, 3]


# --- the routes -----------------------------------------------------------------------------

BORDER = """<gpx version="1.1"><trk><name>Day 1</name><trkseg>
  <trkpt lat="48.1" lon="16.6"></trkpt><trkpt lat="48.1" lon="17.4"></trkpt></trkseg></trk>
  <trk><name>Day 2</name><trkseg><trkpt lat="48.1" lon="17.4"></trkpt>
  <trkpt lat="48.1" lon="17.5"></trkpt></trkseg></trk></gpx>"""


def test_a_route_over_a_border_gives_both_countries(arch, capsys):
    root, cfg, conn = arch
    write(root / "data" / "collections" / "trip1.toml",
          f'title = "T"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n'
          f'[[videos]]\nyoutube_id = "{C}"\nday = 2\n[[videos]]\nyoutube_id = "{B}"\n')
    collections.import_all(conn, root)
    write(root / geo.DIR / "trip1" / "route.gpx", BORDER)
    geo.import_all(conn, root)
    places.confirm_trips(conn, root)
    assert visits(conn) == [(1, "AT", "stream"), (1, "SK", "stream"), (3, "SK", "stream")]
    assert "1 without a place on it" in capsys.readouterr().out
    assert places.confirm_trips(conn, root) == 0


# --- the site -------------------------------------------------------------------------------

def test_only_confirmed_places_reach_the_site(arch):
    root, cfg, conn = arch
    titles(conn, f"a {KR}", f"b {JP}", "c")
    export.export(conn, cfg, root)
    assert on_site(root) == {} and not (root / "site/data/countries.geojson").exists()
    assert "countries" not in json.loads((root / "site/data/meta.json").read_text())
    places.add(conn, root, "KR", [A])
    assert export.diary_pending(conn, root / "site", None)
    export.export(conn, cfg, root)
    assert on_site(root) == {"KR": ([1], [])} and not export.diary_pending(conn, root / "site", None)
    assert json.loads((root / "site/data/meta.json").read_text())["countries"] == 1
    assert export.export(conn, cfg, root, dry=True) == []
    conn.execute("UPDATE videos SET hidden=1 WHERE id=1")
    db.apply_visibility(conn, cfg)
    export.export(conn, cfg, root)
    assert on_site(root) == {}, "a hidden stream takes its place along"
    assert not (root / "site/data/countries.geojson").exists()


def test_a_place_waits_fourteen_days(arch):
    root, cfg, conn = arch
    cfg.site = {}
    places.add(conn, root, "KR", [A])                       # streamed on 2024-03-01
    export.export(conn, cfg, root, today=date(2024, 3, 14))
    assert on_site(root) == {}
    assert not export.diary_pending(conn, root / "site", geo.place_limit(cfg, date(2024, 3, 14)))
    assert export.diary_pending(conn, root / "site", geo.place_limit(cfg, date(2024, 3, 15)))
    export.export(conn, cfg, root, today=date(2024, 3, 15))
    assert on_site(root) == {"KR": ([1], [])}


def test_the_command_line(arch, capsys):
    root, cfg, conn = arch
    titles(conn, f"a {KR}", "b", "c")
    for argv in (["suggest"], ["suggest", "KR"], ["confirm", "--single-flag"],
                 ["add", "JP", B, "--transit"], ["reject", "US", C]):
        cli.main(["-C", str(root), "places", *argv])
    assert visits(conn) == [(1, "KR", "stream"), (2, "JP", "transit")]
    with pytest.raises(SystemExit, match="name one of"):
        cli.main(["-C", str(root), "places", "confirm"])


@pytest.mark.parametrize("title, meant", [("Last day in Osaka, tmr Tokyo", False), ("See you in Tokyo", False), ("Chilling before Tokyo", False), ("Tokyo, tomorrow Osaka", True), ("After the rain Tokyo", True), ("Short stream in Tokyo", True)])
def test_a_town_that_comes_tomorrow_is_not_where_the_streamer_is(title, meant):
    from vodlore import towns
    assert towns._other_day(("tokyo",), title) is not meant


def test_a_road_with_the_name_of_a_town_lies_in_another_one():
    from vodlore import towns
    assert towns._street(("lisbon",), "Exploring Lisbon Rd") and not towns._street(("taipei",), "Taipei Zoo")
