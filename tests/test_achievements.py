"""achievements.py - every unlock names the visit that completed it (T-044, D-051, D-102)."""

import json

import pytest

from tests.helpers import A, B, C, seed_archive, tick_all
from tests.test_geo import write
from vodlore import achievements, db, export, places


@pytest.fixture
def arch(tmp_path):
    """C 2023: Norway. A 1 March 2024: Sweden and Norway, a layover in Denmark. B 5 March
    2024: Iceland."""
    root, cfg, conn = seed_archive(tmp_path)
    cfg.site = {"place_delay_days": 0}
    for code, yid, kind in (("NO", C, "stream"), ("SE", A, "stream"), ("NO", A, "stream"),
                            ("DK", A, "transit"), ("IS", B, "stream")):
        places.add(conn, root, code, [yid], kind=kind)
    write(root / achievements.FILE,
          '[[achievement]]\nname = "Three of the north"\ncountries = ["DK", "FI", "IS", "NO", "SE"]\ncount = 3\n'
          '[[achievement]]\nname = "The north"\ncountries = ["DK", "FI", "IS", "NO", "SE"]\n'
          '[[achievement]]\nname = "First one"\nof = "countries"\ncount = 1\n')
    tick_all(conn, root)
    yield root, cfg, conn
    conn.close()


def by_name(found):
    return {e["name"]: e for e in found}


def test_each_unlock_names_the_visit_that_completed_it(arch):
    root, cfg, conn = arch
    found = achievements.build(conn, root)
    assert [e["name"] for e in found if "v" in e] == ["First one", "Three of the north"], "in their order"
    got = by_name(found)
    assert got["First one"] == {"name": "First one", "have": 1, "of": 1, "v": 3}
    assert got["Three of the north"]["v"] == 2, "Iceland was the third; the layover is no visit"
    assert got["The north"] == {"name": "The north", "have": 3, "of": 5}
    assert (got["10 countries"]["have"], got["Every UN member"]["of"]) == (3, 193)
    assert got["A stream on every continent"] == {"name": "A stream on every continent", "have": 1, "of": 7}
    assert got["Every country of Europe"]["have"] == 3
    assert found[2]["name"] == "The north", "the nearest to its goal comes first"


def test_an_earlier_visit_found_later_moves_the_unlock(arch):
    root, cfg, conn = arch
    places.add(conn, root, "FI", [C])
    assert "v" not in by_name(achievements.build(conn, root))["Three of the north"], "its tick said Norway alone"
    tick_all(conn, root)
    assert by_name(achievements.build(conn, root))["Three of the north"]["v"] == 1
    conn.execute("UPDATE videos SET stream_date=NULL WHERE id=3")
    assert by_name(achievements.build(conn, root))["Three of the north"]["v"] == 2, "undated counts last"


def test_only_what_the_site_shows_counts(arch):
    root, cfg, conn = arch
    assert by_name(achievements.build(conn, root, waiting={2}))["The north"]["have"] == 2
    conn.execute("UPDATE videos SET hidden=1 WHERE id=2")
    db.apply_visibility(conn, cfg)
    assert by_name(achievements.build(conn, root))["The north"]["have"] == 2
    export.export(conn, cfg, root)
    out = root / "site/data/achievements.json"
    assert by_name(json.loads(out.read_text()))["The north"]["have"] == 2
    write(root / places.FILE, "")
    places.apply(conn, root)
    export.export(conn, cfg, root)
    assert not out.exists() and "achievements" not in json.loads((root / "site/data/meta.json").read_text())


@pytest.mark.parametrize("text,says", [
    ('[[achievement]]\nof = "un"\n', "give it a name"),
    ('[[achievement]]\nname = "x"\n', "one of `of` and `countries`"),
    ('[[achievement]]\nname = "x"\nof = "the moon"\n', '"continents"'),
    ('[[achievement]]\nname = "x"\ncountries = ["Norway"]\n', "countries look like"),
    ('[[achievement]]\nname = "x"\nof = "Europe"\ncount = 52\n', "from 1 to 51"),
    ('[[achievment]]\nname = "x"\n', "unknown section")])
def test_a_broken_own_file_leaves_the_packaged_ones(arch, capsys, text, says):
    root, cfg, conn = arch
    write(root / achievements.FILE, text)
    names = [name for name, _, _ in achievements.rules(root)]
    assert "10 countries" in names and "x" not in names and says in capsys.readouterr().err


def test_the_packaged_rules_are_those_of_the_decision():
    got = {name: count for name, _, count in achievements.rules("/nonexistent")}
    assert [got[f"{n} countries"] for n in (10, 25, 50, 100)] == [10, 25, 50, 100]
    assert got["Every UN member"] == 193 and got["A stream on every continent"] == 7
    assert sum(got[f"Every country of {c}"] for c in (
        "Asia", "Europe", "Africa", "North America", "South America", "Oceania")) == 237
