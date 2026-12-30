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


SPELLED = ["James", "James\x27s", "James\x27", "\x27James\x27", "\x27James\x27s", "James\u2019s", "James\u2019", "\u2018James\u2019", "\u201cJames\u201d", "James\u02bcs", "\u02bcJames\u02bc", "J\u00e1mes\x27", "JAMES\x27"]


def test_a_blocked_word_goes_in_every_spelling(arch):
    root, cfg, conn = arch
    write_srt(root / "data" / "subs" / f"{B}.en.srt", [(5 * i, f"near {s} house") for i, s in enumerate(SPELLED)] + [(90, "jameson and st jamesian")])
    for i, s in enumerate(SPELLED):
        conn.execute("INSERT INTO chapters VALUES (2, ?, ?, ?)", (i, 5.0 * i, f"At {s} door"))
    conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", (" ".join(SPELLED) + " visits", B))
    conn.commit()
    indexer.index(conn, cfg, root)
    before = tree(root)
    for word in ("james", "\x27James\x27"):
        write(root, f"blocked_words = [\"{word}\"]\n")
        overrides.apply(conn, root)
        assert takeout.pending(conn) == {2}, "the export asks for the index"
        settle(conn, cfg, root)
        found = {p: text for p, text in tree(root).items() if "james" in (p + text).lower().replace("\u00e1", "a")}
        assert all("jameson" in p + text for p, text in found.items()) and "videos.json" not in found, "another name stays"
        assert not [w for (w,) in conn.execute("SELECT word FROM words JOIN postings ON word_id=id") if w.strip("\x27\u02bc").startswith("james") and "ia" not in w and "on" not in w]
        assert json.loads(tree(root)["videos.json"])["2"]["title"] == "visits"
        write(root, "")
        settle(conn, cfg, root)
    assert before != tree(root)


def test_words_taken_out_by_the_old_rule_are_looked_for_once_more(arch):
    root, cfg, conn = arch
    write(root, "blocked_words = [\"bear\"]\n")
    settle(conn, cfg, root)
    old = {vid: json.loads(t) for vid, t in conn.execute("SELECT id, taken_out FROM videos WHERE taken_out IS NOT NULL")}
    assert {t.pop("rule") for t in old.values()} == {takeout.RULE} and takeout.pending(conn) == set()
    words = tokens.decode(conn.execute("SELECT blob FROM tokens WHERE video_id=2").fetchone()[0]) + [(50, "\x27bear\x27")]
    with conn:                                                       # as an archive from before looks
        conn.executemany("UPDATE videos SET taken_out=? WHERE id=?", ((json.dumps(t), vid) for vid, t in old.items()))
        conn.execute("UPDATE tokens SET blob=? WHERE video_id=2", (tokens.encode(words),))
        conn.execute("INSERT INTO words (word, slug) VALUES (\"\x27bear\x27\", \"x-bear\")")
        conn.execute("INSERT INTO postings SELECT id, 2, 1 FROM words WHERE slug=\"x-bear\"")
    assert takeout.pending(conn) == {2}, "and no stream that is clean already"


def test_a_mistake_in_the_file_stops_the_export_and_nothing_else(arch):
    root, cfg, conn = arch
    before = tree(root)
    write(root, f"[videos.{A}]\ncut = [\"0:04-0:20\n")
    overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    with pytest.raises(SystemExit, match=r"overrides.toml: invalid TOML .* \(nothing written\)"):
        export.export(conn, cfg, root)
    assert tree(root) == before
    write(root, f"[videos.{A}]\ncut = [\"0:04-0:20\"]\n")
    settle(conn, cfg, root)
    assert not [p for p, text in tree(root).items() if "again" in text]


@pytest.mark.parametrize("broken", [b"\xff\xfe\x00", b"[" * 100_000, b"[1, 2]", b"{\"events\": [{\"segs\": [{\"utf8\": 5}]}]}",
                                    b"{\"events\": [{\"tStartMs\": 1e999, \"segs\": [{\"utf8\": \"hi\"}]}]}", None, "folder", "large"])
def test_one_broken_caption_file_does_not_stop_the_others(arch, capsys, monkeypatch, broken):
    root, cfg, conn = arch
    bad, good = root / f"data/subs/{A}.en.srt", root / f"data/subs/{B}.en.srt"
    conn.execute("UPDATE videos SET subs_path=? WHERE id=1", (f"data/subs/{A}.en.json3",))
    conn.commit()
    bad.rename(bad.with_suffix(".json3"))
    bad = bad.with_suffix(".json3")
    bad.unlink()
    monkeypatch.setattr("vodlore.indexer._repick_pass", lambda conn, root: 0)
    if broken == "folder":
        bad.mkdir()
    elif broken == "large":
        bad.write_text(json.dumps({"events": [{"tStartMs": 1000 * i, "segs": [{"utf8": "hello again"}]} for i in range(40)]}), encoding="utf-8")
        monkeypatch.setattr("vodlore.subs.MAX_BYTES", 1000)
    elif broken is not None:
        bad.write_bytes(broken)
    write_srt(good, [(2, "a new word")])
    write(root, f"blocked_words = [\"hello\"]\n[videos.{A}]\ncut = \"0:09-0:20\"\n")
    settle(conn, cfg, root)                                          # the export goes through
    said = " ".join(capsys.readouterr().out.split())
    assert A in said and "keeping its existing index" in said
    files = tree(root)
    assert not [p for p, text in files.items() if "hello" in p + text or "again" in text], "what is taken out goes, from the words that are there"
    assert [p for p in files if p.startswith("words/new")]
    assert conn.execute("SELECT index_dirty FROM videos WHERE id=1").fetchone() == (1,), "it is asked again"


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


def test_between_two_seconds_is_the_same_as_each_of_them():
    cuts, held = "[[10,20],[30.5,31.2],[40,40]]", '{"rev":"x","spans":[[60,61]]}'
    for first in range(5, 65):
        for last in range(first, 66):
            for c, h in ((cuts, held), (cuts, None), (None, held), (None, None)):
                assert takeout.shut_between(first, last, c, h) == any(takeout.shut(x, c, h) for x in range(first, last + 1)), (first, last, c, h)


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
