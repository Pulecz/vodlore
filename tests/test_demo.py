"""scripts/demo.py: the streamer who does not exist (T-087), and what every site owes to others (T-086)."""

import datetime
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

from vodlore import nights

ROOT = Path(__file__).resolve().parent.parent
TODAY = datetime.date(2026, 6, 1)


@pytest.fixture(scope="module")
def demo():
    spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts/demo.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(demo, tmp_path_factory):
    root = tmp_path_factory.mktemp("demo") / "arch"
    demo.build(root, TODAY, lines=40, weeks=40)
    return root


def data(root, name):
    return json.loads((root / "site/data" / name).read_text(encoding="utf-8"))


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted((root / "site").rglob("*")) if p.is_file()}


def test_it_has_what_a_page_can_go_wrong_with(built):
    videos, trips = data(built, "videos.json"), data(built, "trips.json")["trips"]
    assert len(videos) > 60 and {v.get("lang") for v in videos.values()} == {"en", "de", None}
    assert any("Part 2" in v["title"] and v["title"].endswith("2024 09 01") for v in videos.values())
    assert any(v.get("tr") == ["en"] for v in videos.values())
    kept = {t["title"]: t for t in data(built, "collections.json").values()}
    assert set(kept) == {"Rivers by bicycle", "Around Shikoku", "Fjords in winter", "In the kitchen"}
    assert len(trips) == 3 and data(built, "moments.json") and data(built, "recap.json") and data(built, "places.json")
    goats, soup = data(built, "counters.json")
    assert goats["n"] > 9 and len(goats["trips"]) > 1 and soup["every"] and soup["n"] > 9
    assert list((built / "site/data/pictures/large").glob("*.jpg")), "the show has something to show large"


def test_five_nights_in_one_hotel_are_on_no_page(built, demo):
    conn = sqlite3.connect(built / "archive.db")
    bed = next(t for t in demo.TRIPS[0][3] if t[0] == "Koblenz")[1:]
    touching = [e for (e,) in conn.execute("SELECT ends FROM geo_routes WHERE collection_id=(SELECT id FROM collections "
                                           "WHERE slug='rivers')") if nights.same(json.loads(e)[1], bed)]
    assert len(touching) == 5
    conn.close()
    for slug, *_ in demo.TRIPS:
        text = (built / f"site/data/geo/{slug}/routes.geojson").read_text()
        points = [p for f in json.loads(text)["features"] for line in f["geometry"]["coordinates"] for p in line]
        assert min(nights.gap_km(p, bed) for p in points) > 0.5
        assert "Hotel" not in (built / f"site/data/geo/{slug}/markers.json").read_text()


def test_the_trip_that_goes_on_shows_only_its_older_days(built, demo):
    days = data(built, "trips.json")["trips"]["1"]["days"]          # fjords, by the order of the files
    assert [int(d) for d in days] == [1, 2, 3, 4, 5, 6]             # it began 19 days ago, on May 13th


def test_the_same_day_makes_the_same_archive_again(built, demo, tmp_path):
    first = files(built)                                            # the zones are chance, so it is compared with itself
    assert demo.build(built, TODAY, lines=40, weeks=40) == len(data(built, "videos.json")) and files(built) == first
    other = tmp_path / "mine"
    other.mkdir()
    (other / "diary.txt").write_text("not a demo")
    with pytest.raises(SystemExit, match="holds something else"):
        demo.build(other, TODAY)
    assert [p.name for p in other.iterdir()] == ["diary.txt"]


def test_every_site_carries_the_notices_of_others(built):
    text = (built / "site/vendor/LICENSES.txt").read_text(encoding="utf-8")
    listed = (ROOT / "site/vendor/README.txt").read_text()
    for name in ("MapLibre GL JS 5.24.0", "PMTiles 4.4.1", "Protomaps basemaps 5.7.2", "Noto Sans"):
        assert name in text and name in listed, name
    for part in ("Redistributions in binary form must reproduce", "SIL OPEN FONT LICENSE Version 1.1", "The MIT License"):
        assert part in text, part
    shipped = {p.name for p in (ROOT / "site/vendor").iterdir()} - {"README.txt", "LICENSES.txt"}
    assert all(name in text for name in shipped), "each file or folder is named in the notices"
    assert "vodlore" not in text
