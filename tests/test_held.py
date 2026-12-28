"""takeout.Held: what a new stream says about hotels waits as long as its places (D-123)."""

import datetime
import json
import random

import pytest

from tests.helpers import A, seed_archive, write_srt
from vodlore import archive, export, geo, indexer, report, takeout, translated

DAY = datetime.date(2024, 3, 1)                # the stream of A


def stamp(day):
    return datetime.datetime.combine(day, datetime.time(12), datetime.timezone.utc).timestamp()


@pytest.fixture
def arch(tmp_path):
    """Video A, an hour long: one word every ten seconds, "hotel" after 30 minutes and "check
    in" a minute later; a chapter names the lobby, another one lies in a waiting minute."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    said = [(t, f"word{t}") for t in range(0, 3600, 10)]
    said[180] = (1800, "the Hotel")
    said[186:188] = [(1860, "check"), (1870, "in now")]
    write_srt(root / "data/subs" / f"{A}.en.srt", said)
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (1,?,?,?)",
                     [(1, 600.0, "Long lobby talk"), (2, 1810.0, "Arrived"), (3, 3500.0, "Late walk")])
    conn.commit()
    yield root, cfg, conn
    conn.close()


def run(arch, today):
    root, cfg, conn = arch
    indexer.index(conn, cfg, root, now=stamp(today))
    export.export(conn, cfg, root, today=today)
    return {str(p.relative_to(root / "site")): p.read_text(encoding="utf-8")
            for p in sorted((root / "site/data").rglob("*.json"))}


def held(conn, vid=1):
    (row,) = conn.execute("SELECT held FROM videos WHERE id=?", (vid,)).fetchone()
    return json.loads(row)["spans"] if row else None


def words(files):
    return {w for name, text in files.items() if "/index-" in name for w in json.loads(text)}


def test_hotel_is_in_no_file_until_the_places_may_show(arch):
    root, cfg, conn = arch
    files = run(arch, DAY + datetime.timedelta(days=3))
    spans = held(conn)
    assert any(a <= 1740 and b >= 1931 for a, b in spans)               # both hits are one stretch
    assert len(spans) == 3 and {b - a for a, b in spans} == {191}       # and two random ones as long as it
    assert not any("hotel" in t.lower() or "lobby" in t or "Arrived" in t for t in files.values())
    assert "word1790" not in words(files) and {"word3590", "word600"} - words(files) <= {
        f"word{t}" for a, b in spans for t in range(a, b)}
    assert "Late walk" in files["data/titles.json"] or any(a <= 3500 < b for a, b in spans)
    files = run(arch, DAY + datetime.timedelta(days=14))
    assert held(conn) is None and {"hotel", "word1790", "check"} <= words(files)
    assert "Long lobby talk" in files["data/titles.json"] and "Arrived" in files["data/titles.json"]


def test_the_same_minutes_wait_at_every_run(arch):
    root, cfg, conn = arch
    first = run(arch, DAY + datetime.timedelta(days=1))
    spans = held(conn)
    assert run(arch, DAY + datetime.timedelta(days=9)) == first and held(conn) == spans
    conn.execute("UPDATE videos SET index_dirty=1")                    # read again, for whatever reason
    conn.commit()
    assert run(arch, DAY + datetime.timedelta(days=9)) == first and held(conn) == spans
    cfg.site["hold_words"] = [f"word{t}" for t in range(100, 3600, 500)]    # more words: the old ones stay as they are
    run(arch, DAY + datetime.timedelta(days=9))
    assert [s for s in spans if s in held(conn)] == spans and len(held(conn)) >= len(spans)
    assert all(any(a <= t < b for a, b in held(conn)) for t in range(100, 3600, 500))


def test_nothing_in_the_archive_says_which_minutes_are_the_real_ones(arch):
    root, cfg, conn = arch
    run(arch, DAY)
    (row,) = conn.execute("SELECT held FROM videos WHERE id=1").fetchone()
    assert set(json.loads(row)) == {"rev", "spans"} and json.loads(row)["spans"] == sorted(json.loads(row)["spans"])


def test_random_minutes_are_everywhere_and_never_on_a_real_one():
    said, seen = [(t, "hotel" if t == 1800 else "word") for t in range(0, 7200, 10)], []
    hold = takeout.Held(archive.Config(), {1}, rng=random.Random(3))
    for _ in range(300):
        spans = json.loads(hold.make(1, said, 7200))["spans"]
        assert len(spans) == 3 and [1740, 1861] in spans
        assert all(b < c for (_, b), (c, _) in zip(spans, spans[1:]))
        seen += [a for a, _ in spans if a != 1740]
    assert min(seen) < 200 and max(seen) > 6800
    assert sum(a < 3600 for a in seen) / len(seen) == pytest.approx(0.5, abs=0.06)
    short = json.loads(hold.make(1, [(10, "hotel")], 60))["spans"]      # no room for another one
    assert short == [[0, 71]]


def test_an_export_before_the_index_refuses(arch):
    root, cfg, conn = arch
    run(arch, DAY + datetime.timedelta(days=20))
    cfg.site["place_delay_days"] = 60                                   # longer than when it was indexed
    today = DAY + datetime.timedelta(days=20)
    with pytest.raises(SystemExit, match="still show what is said about hotels - run `vodlore index` first"):
        export.export(conn, cfg, root, today=today)
    assert "hotel" not in words(run(arch, today))


def test_a_stay_keeps_its_first_day_quiet_as_well(arch, monkeypatch):
    root, cfg, conn = arch
    monkeypatch.setattr(geo, "fresh", lambda *a: {1})                   # its bed is still slept in
    assert "hotel" not in words(run(arch, DAY + datetime.timedelta(days=30)))


def test_a_translation_keeps_the_same_minutes(arch):
    root, cfg, conn = arch
    (root / translated.DIR).mkdir(parents=True, exist_ok=True)
    write_srt(root / translated.DIR / f"{A}.ko.srt", [(1800, "das hotel hier"), (1810, "gasthof")])
    files = run(arch, DAY + datetime.timedelta(days=3))
    assert not any("gasthof" in t for t in files.values())
    assert any("gasthof" in t for t in run(arch, DAY + datetime.timedelta(days=15)).values())


def test_the_switch_and_what_it_says(arch, capsys):
    root, cfg, conn = arch
    cfg.site["hold_minutes"] = False
    capsys.readouterr()
    assert "hotel" in words(run(arch, DAY)) and held(conn) is None
    assert "finds what was said about tonight's hotel" in capsys.readouterr().err
    cfg.site = {"hold_minutes": "no"}
    with pytest.raises(SystemExit, match="hold_minutes must be true or false"):
        indexer.index(conn, cfg, root)


@pytest.mark.parametrize("site, says", [
    ({}, []), ({"place_delay_days": 30}, []), ({"hide_nights": False}, ["hide_nights"]), ({"place_delay_days": 0}, ["place_delay_days"]),
    ({"place_delay_days": 3}, ["place_delay_days"]), ({"hold_minutes": False}, ["hold_minutes"]),
    ({"hide_nights": False, "place_delay_days": 0, "hold_minutes": False}, ["hide_nights", "place_delay_days"])])
def test_every_switch_has_its_sentence_in_the_export_and_in_status(arch, capsys, site, says):
    root, cfg, conn = arch
    cfg.site = site
    indexer.index(conn, cfg, root)
    capsys.readouterr()
    export.export(conn, cfg, root)
    told = capsys.readouterr().err
    report.status(conn, root, cfg)
    out = capsys.readouterr()
    assert not set(json.loads((root / "site/data/meta.json").read_text())["site"]) & set(site)    # nobody else needs to know
    for text in (told, out.err):
        assert [line.split()[2] for line in text.splitlines() if line.startswith("warning: [site]")] == says
    assert "safety: 0 nights and 0 private places hidden; places of 0 streams wait" in out.out


def test_status_counts_what_waits(arch, capsys):
    root, cfg, conn = arch
    cfg.site["place_delay_days"] = 3650
    indexer.index(conn, cfg, root)
    capsys.readouterr()
    report.status(conn, root, cfg)
    assert "places of 3 streams wait, 1 of them keep minutes back" in capsys.readouterr().out

