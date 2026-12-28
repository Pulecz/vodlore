"""What must not be on the site: removed videos, cuts, blocked words, fresh places
(D-104, D-106, D-107). Every check greps the whole exported tree, not one file."""

import datetime
import json

import pytest

from tests.helpers import A, B, C, FakeYtdlp, seed_archive, write_srt
from vodlore import archive, cli, collections, db, export, fetch, geo, indexer, overrides
from vodlore import report, takeout, tokens
from vodlore.search import slugify


def tree(root):
    """{path under site/data: its text} of every exported data file."""
    d = root / "site" / "data"
    return {str(p.relative_to(d)): p.read_text(encoding="utf-8")
            for p in d.rglob("*") if p.is_file()}


def settle(conn, cfg, root):
    overrides.apply(conn, root)
    db.apply_visibility(conn, cfg)
    indexer.index(conn, cfg, root)
    return export.export(conn, cfg, root)


def write(root, text):
    (root / "data" / "overrides.toml").write_text(text, encoding="utf-8")


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    export.export(conn, cfg, root)
    yield root, cfg, conn
    conn.close()


# --- removed from YouTube (D-104) ------------------------------------------------------

def test_a_removed_video_is_in_no_exported_file_and_comes_back(arch):
    root, cfg, conn = arch
    assert A in tree(root)["videos.json"] and "tokens/1.json" in tree(root)
    conn.execute("UPDATE videos SET yt_removed_at=5 WHERE youtube_id=?", (A,))
    conn.commit()
    settle(conn, cfg, root)
    files = tree(root)
    assert not [p for p, text in files.items() if A in text]
    assert "tokens/1.json" not in files and "hello" not in json.dumps(files)   # only A said it
    assert json.loads(files["collections.json"])["1"]["n"] == 1
    assert "1" not in json.loads(files["trips.json"])["trips"]["1"]["videos"]
    assert conn.execute("SELECT count(*) FROM tokens").fetchone() == (3,)      # the archive keeps it
    conn.execute("UPDATE videos SET yt_removed_at=NULL")
    conn.commit()
    settle(conn, cfg, root)
    assert A in tree(root)["videos.json"] and f"words/{slugify('hello')}.json" in tree(root)
    assert export.export(conn, cfg, root, dry=True) == []


def test_keep_removed_brings_it_back_marked(arch):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET yt_removed_at=5 WHERE youtube_id=?", (A,))
    conn.commit()
    settle(conn, cfg, root)
    cfg.site = {"title": "x", "keep_removed": True}
    settle(conn, cfg, root)
    assert json.loads(tree(root)["videos.json"])["1"]["rm"] == 1
    assert json.loads(tree(root)["meta.json"])["site"] == {"title": "x"}


def test_discover_then_update_takes_a_lost_video_off_the_site(arch, tmp_path, capsys):
    root, cfg, conn = arch
    yt = FakeYtdlp(tmp_path)
    conn.execute("UPDATE videos SET discovered_at=1")
    conn.commit()
    cfg.urls = ["https://example.test/@s/videos"]
    yt.expect(stdout="\n".join(json.dumps({"id": y, "title": "t"}) for y in (B, C)))
    fetch.discover(conn, cfg, ytdlp=str(yt.bin))
    assert "leaves the site at the next export" in capsys.readouterr().out
    assert db.apply_visibility(conn, cfg) == 1
    assert conn.execute("SELECT export_dirty FROM videos WHERE youtube_id=?", (A,)).fetchone() == (1,)


# --- cuts and blocked words (D-106) ------------------------------------------------------

def test_a_cut_minute_is_nowhere_and_is_back_when_the_entry_goes(arch, capsys):
    root, cfg, conn = arch
    before = tree(root)
    write(root, f'[videos.{A}]\ncut = ["0:04-0:20"]\n')      # the chapter at 5 s, "hello again" at 10 s
    overrides.apply(conn, root)
    with pytest.raises(SystemExit, match="run `vodlore index` first"):
        export.export(conn, cfg, root)
    settle(conn, cfg, root)
    files = tree(root)
    assert not [p for p, text in files.items() if "again" in text or "intro" in text]
    assert json.loads(files[f"words/{slugify('hello')}.json"])["n"] == 1
    capsys.readouterr()
    report.search(conn, cfg, "again")
    assert capsys.readouterr().out == ""
    assert (root / "data" / "subs" / f"{A}.en.srt").read_text().count("again") == 1
    write(root, "")
    settle(conn, cfg, root)
    assert tree(root) == before


def test_a_blocked_word_is_nowhere_and_only_its_videos_are_indexed_again(arch, capsys):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET title='Old Bear visits' WHERE youtube_id=?", (C,))
    conn.execute("INSERT INTO chapters VALUES (3, 0, 1.0, 'the old bear'), (3, 1, 2.0, 'Bear')")
    conn.commit()
    export.export(conn, cfg, root, full=True)
    before = tree(root)
    write(root, 'blocked_words = ["BEAR"]\n')
    overrides.apply(conn, root)
    assert takeout.pending(conn) == {2, 3}
    settle(conn, cfg, root)
    assert not [p for p, text in tree(root).items() if "bear" in (p + text).lower()]
    assert json.loads(tree(root)["videos.json"])["3"]["title"] == "Old visits"
    assert json.loads(tree(root)["titles.json"])[-1] == [3, [[1, "the old"]]]
    assert takeout.pending(conn) == set() and export.export(conn, cfg, root, dry=True) == []
    write(root, "")
    overrides.apply(conn, root)
    assert takeout.pending(conn) == {2, 3}
    settle(conn, cfg, root)
    assert tree(root) == before


def test_a_name_of_two_words_goes_only_as_a_pair_and_is_not_asked_twice(arch):
    root, cfg, conn = arch
    write_srt(root / "data" / "subs" / f"{B}.en.srt", [(2, "jane doe's bear"), (9, "doe met jane")])
    indexer.index(conn, cfg, root)
    write_srt(root / "data" / "subs" / f"{C}.ko.srt", [(3, "doe and jane")])
    indexer.index(conn, cfg, root)
    write(root, 'blocked_words = ["Jane Doe"]\n')
    overrides.apply(conn, root)
    assert takeout.pending(conn) == {2, 3}                  # both hold both words
    indexer.index(conn, cfg, root)
    def said(vid):
        (blob,) = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
        return [raw.strip() for _, raw in tokens.decode(blob)]
    assert said(2) == ["bear", "doe met jane"] and said(3) == ["doe and jane"]
    assert takeout.pending(conn) == set()


def test_a_line_that_reaches_into_a_cut_goes_as_a_whole():
    words = [(0, "one two"), (10, "three four"), (20, "five"), (21, "six"), (30, "seven eight")]
    left, _ = takeout.apply(words, [[12, 21]], [])
    assert left == [(0, "one two"), (21, "six"), (30, "seven eight")]
    left, _ = takeout.apply(words, [[10, 11]], [])
    assert left == [(0, "one two"), (20, "five"), (21, "six"), (30, "seven eight")]


@pytest.mark.parametrize("text, says", [
    ('[videos.x]\ncut = ["5:00"]', "a cut looks like"),
    ('[videos.x]\ncut = ["5:00-4:00"]', "ends before it starts"),
    ('[videos.x]\ncut = [5]', "a cut looks like"),
    ('blocked_words = "Jane"', "must be a list of words"),
    ('blocked_words = ["..."]', "holds no word"),
])
def test_a_wrong_entry_skips_the_file_and_keeps_what_was_taken_out(arch, capsys, text, says):
    root, cfg, conn = arch
    write(root, f'blocked_words = ["bear"]\n[videos.{A}]\ncut = "0:04-0:20"\n')
    settle(conn, cfg, root)
    write(root, text)
    assert overrides.apply(conn, root) is False
    assert says in capsys.readouterr().err
    assert takeout.blocked_of(conn) == [("bear",)] and takeout.pending(conn) == set()


def test_suggest_prints_a_line_that_works(arch, capsys):
    root, cfg, conn = arch
    write_srt(root / "data" / "subs" / f"{A}.en.srt", [(1, "hello"), (3700, "please don't clip that")])
    indexer.index(conn, cfg, root)
    conn.close()
    capsys.readouterr()
    cli.main(["-C", str(root), "takeout", "suggest"])
    out = capsys.readouterr().out
    assert f"https://youtu.be/{A}?t=3670" in out and "1 place(s)" in out
    line = next(ln.strip() for ln in out.splitlines() if "cut = " in ln)
    write(root, f"[videos.{A}]\n{line}\n")
    conn = db.connect(root / "archive.db")
    settle(conn, cfg, root)
    assert takeout.suggest(conn) == 0
    conn.close()


# --- places wait (D-107) -------------------------------------------------------------------

DAY = ('{"type":"FeatureCollection","features":[%s]}')
LINE = ('{"type":"Feature","properties":{"name":"Day %d"},"geometry":{"type":"LineString",'
        '"coordinates":[[%f,48.0],[%f,48.0]]}}')
TODAY = datetime.date(2024, 3, 20)


@pytest.fixture
def trip(tmp_path):
    """Day 1 streamed on March 1st, day 2 on March 5th, days 3 and 4 only planned."""
    root, cfg, conn = seed_archive(tmp_path)
    f = tmp_path / "way.geojson"
    f.write_text(DAY % ",".join(LINE % (d, 10 + d, 11 + d) for d in (1, 2, 3, 4)))
    places = tmp_path / "places.geojson"
    places.write_text(DAY % ",".join(
        '{"type":"Feature","properties":{"name":"Spot%d"},"geometry":{"type":"Point",'
        '"coordinates":[%f,48.0]}}' % (d, 10.5 + d) for d in (1, 2, 3, 4)))
    (root / "data" / "collections").mkdir(exist_ok=True)
    (root / "data" / "collections" / "trip.toml").write_text(
        f'title = "Trip"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n'
        f'[[videos]]\nyoutube_id = "{B}"\nday = 2\n')
    geo.import_files(root, "trip", [str(f), str(places)])
    collections.import_all(conn, root)
    geo.import_all(conn, root)
    yield root, cfg, conn
    conn.close()


def shown(root):
    """(route days, place names) that the exported tree holds anywhere."""
    t = tree(root)
    routes = [v for k, v in t.items() if k.endswith("routes.geojson")]
    marks = [v for k, v in t.items() if k.endswith("markers.json")]
    days = [f["properties"]["day"] for r in routes for f in json.loads(r)["features"]]
    return days, [m["name"] for r in marks for m in json.loads(r)]


def test_days_and_places_appear_when_they_are_old_enough(trip):
    root, cfg, conn = trip
    site = root / "site"

    def on(day):
        export.export(conn, cfg, root, today=datetime.date.fromisoformat(day))
        return shown(root)
    assert on("2024-03-17") == ([], [])                  # day 1 ends where day 2 begins on March 5th:
    assert '"has_geo"' not in tree(root)["collections.json"]
    assert on("2024-03-18") == ([1], ["Spot1"])          # the last night there was the 4th
    cols = json.loads(tree(root)["collections.json"])["1"]
    assert cols["bbox"][2] < 12.1 and "days" in tree(root)["trips.json"]
    assert set(json.loads(tree(root)["trips.json"])["trips"]["1"]["days"]) == {"1"}
    limit = geo.place_limit(cfg, datetime.date(2024, 3, 18))
    assert not geo.export_pending(conn, site, limit)
    limit = geo.place_limit(cfg, datetime.date(2024, 3, 19))         # March 5th plus 14 days
    assert geo.export_pending(conn, site, limit)
    assert on("2024-03-19") == ([1, 2], ["Spot1", "Spot2"])
    assert on("2024-03-21") == ([1, 2, 3, 4], ["Spot1", "Spot2", "Spot3", "Spot4"])


def test_no_delay_shows_a_planned_trip_and_a_bad_number_is_named(trip):
    root, cfg, conn = trip
    conn.execute("DELETE FROM video_collections")
    conn.commit()
    export.export(conn, cfg, root, today=TODAY)
    assert shown(root) == ([], [])                       # no stream yet: nothing to date it by
    cfg.site = {"place_delay_days": 0}
    export.export(conn, cfg, root, today=TODAY)
    assert shown(root)[0] == [1, 2, 3, 4]
    cfg.site = {"place_delay_days": "two"}
    with pytest.raises(SystemExit, match="whole number of days"):
        export.export(conn, cfg, root, today=TODAY)


def test_a_moment_inside_a_cut_links_from_no_place(trip):
    root, cfg, conn = trip
    conn.execute("UPDATE chapters SET title='spot1 market'")               # A, 5 s
    conn.commit()
    export.export(conn, cfg, root)
    marks = json.loads(tree(root)["geo/trip/markers.json"])
    assert marks[0]["m"] == [[1, 5.0]]
    write(root, f'[videos.{A}]\ncut = "0:04-0:06"\n')
    settle(conn, cfg, root)
    assert json.loads(tree(root)["geo/trip/markers.json"])[0]["m"] == []


def test_the_config_template_names_the_switches():
    assert all(k in archive.CONFIG_TEMPLATE for k in (
        "keep_removed", "place_delay_days", "not_said_most", "hide_nights", "hold_minutes", "hold_words"))


def test_chapters_that_never_come_up_by_chance_are_marked_and_stay(arch):
    root, cfg, conn = arch
    conn.execute("DELETE FROM chapters")
    conn.execute("UPDATE videos SET title='Creepy night' WHERE youtube_id=?", (C,))
    conn.executemany("INSERT INTO chapters VALUES (?,?,?,?)", [
        (2, 0, 1.0, "The STALKER's back"), (2, 1, 2.0, "They tried to break in!"), (2, 2, 3.0, "Break, in the park"),
        (2, 3, 4.0, "Breakfast"), (3, 0, 1.0, "Tea")])
    conn.commit()

    def shown(words=None):
        cfg.site.pop("never_random", None)
        if words is not None:
            cfg.site["never_random"] = words
        export.export(conn, cfg, root)
        return json.loads(tree(root)["titles.json"]), json.loads(tree(root)["meta.json"])

    titles, meta = shown()
    # "Break, in the park" has the same two words: a list hits harmless ones too
    assert titles == [[2, [[1, "The STALKER's back", 1], [2, "They tried to break in!", 1],
                           [3, "Break, in the park", 1], [4, "Breakfast"]]], [3, [[1, "Tea", 1]]]]
    assert meta["chapters"] == 1 and "never_random" not in meta["site"]
    titles, meta = shown(["tea"])
    assert titles[1] == [3, [[1, "Tea", 1]]] and all(len(c) == 2 for c in titles[0][1])
    titles, meta = shown([])
    assert all(len(c) == 2 for _, chapters in titles for c in chapters) and meta["chapters"] == 2
    titles, meta = shown(["breakfast", "break", "stalker", "tea"])
    assert "chapters" not in meta, "nothing to draw: no button"
    for wrong in ("stalker", [1]):
        with pytest.raises(SystemExit, match="never_random must be a list of words"):
            shown(wrong)
