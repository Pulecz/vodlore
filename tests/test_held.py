"""takeout.Held: what a new stream says about hotels waits as long as its places (D-123)."""

import datetime
import json
import random

import pytest

from tests.helpers import A, B, C, in_towns, seed_archive, write_srt
from vodlore import archive, export, geo, indexer, places, report, settle, takeout, translated

DAY = datetime.date(2024, 3, 1)                # the stream of A


def stamp(day):
    return datetime.datetime.combine(day, datetime.time(12), datetime.timezone.utc).timestamp()


@pytest.fixture
def arch(tmp_path):
    """Video A, an hour long: one word every ten seconds, "hotel" after 30 minutes and "check
    in" a minute later; a chapter names the lobby, another one lies in a waiting minute. Each
    stream is in a town of its own, seen once."""
    root, cfg, conn = seed_archive(tmp_path / "arch")
    said = [(t, f"word{t}") for t in range(0, 3600, 10)]
    said[180] = (1800, "the Hotel")
    said[186:188] = [(1860, "check"), (1870, "in now")]
    write_srt(root / "data/subs" / f"{A}.en.srt", said)
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (1,?,?,?)",
                     [(1, 600.0, "Long lobby talk"), (2, 1810.0, "Arrived"), (3, 3500.0, "Late walk")])
    conn.commit()
    in_towns(root, ("Oslo", 59.9, 10.7, A), ("Bergen", 60.4, 5.3, B), ("Alta", 70.0, 23.3, C))
    settle.corrections(conn, cfg, root)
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


def test_places_at_once_and_hotels_later(arch):
    """D-162: with no delay for places, tonight's hotel still waits, and so does what a person wrote about it."""
    root, cfg, conn = arch
    cfg.site["place_delay_days"] = 0
    places.add(conn, root, "NO", [A])
    (root / "data/diary/moments.toml").write_text("".join(f'[[moment]]\nvideo = "{A}"\nt = {t}\ntitle = "{title}"\n' for t, title in (
        (1810, "Good night"), (3590, "Our lobby from inside"), (3580, "The fish market"))), encoding="utf-8")
    (root / "data/diary/trips.toml").write_text(f'[[challenge]]\ntrip = "walk"\ntitle = "Find a bed"\nstatus = "done"\nvideo = "{A}"\nt = "0:30:20"\n', encoding="utf-8")
    (root / "data/collections").mkdir(parents=True, exist_ok=True)
    (root / "data/collections/walk.toml").write_text(f'title = "Walk"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\n', encoding="utf-8")
    settle.corrections(conn, cfg, root)
    settle.files(conn, root)
    cfg.site["hold_words"] = ["quay"]
    files = run(arch, DAY + datetime.timedelta(days=1))
    assert [c[0] for c in json.loads(files["data/places.json"])["countries"] if c[4]] == ["NO"], "the country shows at once"
    assert not {"hotel", "check"} & words(files)
    spans = held(conn)
    shown = [m["title"] for m in json.loads(files.get("data/moments.json", "[]"))]
    assert "Good night" not in shown and "Our lobby from inside" not in shown
    assert "The fish market" in shown and not any(a <= 3580 < b for a, b in spans), "no random minute lies on a moment"
    assert "Find a bed" not in "".join(files.values())
    files = run(arch, DAY + datetime.timedelta(days=14))
    assert {"hotel", "check"} <= words(files) and len(json.loads(files["data/moments.json"])) == 3 and "Find a bed" in files["data/recap.json"]


def test_a_new_stream_without_captions_is_new_too(arch):
    """D-182: its chapters, moments and challenges about a hotel wait like those of the others, and what comes
    later, its captions too."""
    root, cfg, conn = arch
    cfg.site["place_delay_days"] = 0
    subs = root / "data/subs" / f"{A}.en.srt"
    text = subs.read_text(encoding="utf-8")
    subs.unlink()
    conn.execute("UPDATE videos SET subs_status='none', subs_path=NULL, indexed_at=NULL, held=NULL WHERE id=1")
    conn.commit()
    (root / "data/diary").mkdir(exist_ok=True)
    (root / "data/diary/moments.toml").write_text(f"[[moment]]\nvideo = \"{A}\"\nt = 1810\ntitle = \"Our hotel lobby\"\n", encoding="utf-8")
    settle.corrections(conn, cfg, root)
    with pytest.raises(SystemExit, match="1 video.s. still show"):
        export.export(conn, cfg, root, today=DAY)
    files = run(arch, DAY + datetime.timedelta(days=1))
    assert held(conn) == [] and not any("lobby" in t for t in files.values())
    run(arch, DAY + datetime.timedelta(days=2))
    assert conn.execute("SELECT held FROM videos WHERE id=1").fetchone() == (takeout.NOT_LOOKED,), "nobody read its words"
    subs.write_text(text, encoding="utf-8")
    conn.execute("UPDATE videos SET subs_status='fetched', subs_path=?, index_dirty=1 WHERE id=1", (f"data/subs/{A}.en.srt",))
    conn.commit()
    files = run(arch, DAY + datetime.timedelta(days=3))
    assert len(held(conn)) == 3 and not {"hotel", "check"} & words(files)
    conn.execute("UPDATE videos SET subs_status='none', subs_path=NULL, indexed_at=NULL WHERE id=1")
    conn.commit()
    files = run(arch, DAY + datetime.timedelta(days=14))
    assert held(conn) is None and "Our hotel lobby" in files["data/moments.json"] and "Long lobby talk" in files["data/titles.json"]


def test_the_longer_wait_holds(arch):
    cfg = arch[1]
    today = datetime.date(2024, 3, 31)
    for site, days in (({}, 14), ({"place_delay_days": 0}, 14), ({"place_delay_days": 30}, 30), ({"hold_days": 5, "place_delay_days": 0}, 5), ({"hold_days": 5}, 14)):
        cfg.site = site
        assert geo.hold_limit(cfg, today) == (today - datetime.timedelta(days=days)).isoformat()
    for bad in (0, -1, True, "5"):
        cfg.site = {"hold_days": bad}
        with pytest.raises(SystemExit, match="hold_days"):
            geo.hold_limit(cfg)


def test_the_same_minutes_wait_at_every_run(arch):
    root, cfg, conn = arch
    first = run(arch, DAY + datetime.timedelta(days=1))
    spans = held(conn)
    assert run(arch, DAY + datetime.timedelta(days=9)) == first and held(conn) == spans
    conn.execute("UPDATE videos SET index_dirty=1")                    # read again, for whatever reason
    conn.commit()
    assert run(arch, DAY + datetime.timedelta(days=9)) == first and held(conn) == spans
    cfg.site["hold_words"] = [f"word{t}" for t in range(100, 3600, 500)]    # more words: what was hidden stays hidden
    run(arch, DAY + datetime.timedelta(days=9))
    assert all(any(c <= a and b <= d for c, d in held(conn)) for a, b in spans)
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


@pytest.mark.parametrize("length", [0, 20])
def test_a_random_minute_comes_as_close_to_a_moment_as_a_real_one(length):
    """A gap that is nearer to a moment than random ones ever are would be known for a real one."""
    said = [(t, "hotel" if t in (100, 700) else "word") for t in range(0, 1200, 10)]
    hold = takeout.Held(archive.Config(), {1}, picked={1: [(400, 400 + length)]}, rng=random.Random(7))
    before, after = set(), set()
    for _ in range(3000):
        for a, b in json.loads(hold.make(1, said, 1200))["spans"]:
            assert not takeout.in_cut(400, [[a, b]]) and (b <= 400 or a >= 400 + length), "and never on it"
            (before if b <= 400 else after).add(400 - b if b <= 400 else a - 400 - length)
    assert min(before) == 0 and min(after) == (0 if length else 1) and {*range(2, 60)} <= before & after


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
    ({}, []), ({"place_delay_days": 30}, []), ({"hide_nights": False}, ["hide_nights"]), ({"place_delay_days": 0}, []),
    ({"hold_minutes": False}, ["hold_minutes"]), ({"hold_returns": False}, ["hold_returns"]), ({"hold_minutes": False, "hold_returns": False}, ["hold_minutes"]),
    ({"hide_nights": False, "place_delay_days": 0, "hold_minutes": False}, ["hide_nights", "hold_minutes"]),
    ({"hold_days": 5}, []), ({"hold_days": 5, "place_delay_days": 2}, ["hold_days"])])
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
    assert "places of 3 streams wait; what is said about hotels waits in 1 and stays hidden in 0" in capsys.readouterr().out



def test_a_gap_that_grows_is_not_the_longest_one():
    """What a later run adds beside an older gap makes one gap of both; then two random ones have its length."""
    hold = takeout.Held(archive.Config(), {1}, rng=random.Random(5))
    first = hold.make(1, [(0, "word"), (1800, "hotel"), (7200, "word")], 7200)
    later = json.loads(hold.make(1, [(0, "word"), (1800, "hotel"), (1890, "lobby"), (7200, "word")], 7200, first))["spans"]
    longest = max(b - a for a, b in later)
    assert [1740, 1951] in later and sum(b - a == longest for a, b in later) == 1 + takeout.DECOYS
    assert all(b < c for (_, b), (c, _) in zip(later, later[1:])), "and none touches another"
    assert json.loads(hold.make(1, [(1800, "\x27hotel\x27"), (7200, "word")], 7200))["spans"] != [], "in quotes, too"


# --- a town that somebody comes back to (D-196) ----------------------------------------------

LATER = DAY + datetime.timedelta(days=300)


def dated(arch, days, *rows):
    """The streams A, B, C so many days after DAY, and the towns they are in."""
    root, cfg, conn = arch
    conn.executemany("UPDATE videos SET stream_date=? WHERE youtube_id=?", [((DAY + datetime.timedelta(days=n)).isoformat(), y) for y, n in zip((A, B, C), days)])
    conn.commit()
    in_towns(root, *rows)
    settle.corrections(conn, cfg, root)


@pytest.mark.parametrize("days, rows, hidden", [
    ((0, 29, 60), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], False),
    ((0, 30, 60), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], False),
    ((0, 31, 60), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], True),
    ((90, 0, 60), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], True),            # the earlier visit, and the later one
    ((0, 31, 60), [("Oslo", 59.9, 10.7, A), ("Ski", 59.82, 10.7, B), ("Alta", 70.0, 23.3, C)], True),      # 9 km south
    ((0, 31, 60), [("Oslo", 59.9, 10.7, A), ("Ski", 59.79, 10.7, B), ("Alta", 70.0, 23.3, C)], False),     # 12 km
    ((0, 31, 60), [("Oslo", 59.9, 10.7, A), ("Ski", 59.9, 10.86, B), ("Alta", 70.0, 23.3, C)], True),      # 9 km east
    ((0, 20, 40), [("Oslo", 59.9, 10.7, A, B, C)], False),                                  # one long stay
    ((0, 31, 60), [("Oslo", 59.9, 10.7, B, C), ("Alta", 70.0, 23.3, A)], False),
    ((0, 31, 90), [("Oslo", 59.9, 10.7, B, C), ("Alta", 70.0, 23.3, A), ("Moss", 59.9, 10.7, A)], True),    # one of its two towns
    ((0, 31, 60), [("Oslo", 59.9, 10.7, B), ("Alta", 70.0, 23.3, C)], True),                # nobody wrote down where A was
    ((0, 2, 1), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], True),               # D-217: elsewhere for one day, and back
    ((2, 0, 1), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], True),
    ((0, 2, 2), [("Oslo", 59.9, 10.7, A, B), ("Alta", 70.0, 23.3, C)], False),              # on a day in Oslo is not between
    ((0, 2, 1), [("Oslo", 59.9, 10.7, A, B), ("Ski", 59.82, 10.7, C)], False),              # 9 km is the same town
    ((0, 2, 1), [("Oslo", 59.9, 10.7, A, B, C), ("Alta", 70.0, 23.3, C)], False),           # from Oslo to Alta and back, in one stream
    ((0, 2, 1), [("Oslo", 59.9, 10.7, A, B)], False)])                                      # nobody knows where C was
def test_a_hotel_stays_hidden_where_somebody_comes_back(arch, days, rows, hidden):
    dated(arch, days, *rows)
    files = run(arch, LATER)
    assert ("hotel" not in words(files)) == hidden and (held(arch[2]) is not None) == hidden
    assert ("Long lobby talk" not in files["data/titles.json"]) == hidden and ("Late walk" in files["data/titles.json"] or hidden)


def test_a_day_in_another_country_is_elsewhere_without_a_town(arch):
    root, _, conn = arch
    places.add(conn, root, "NO", [A, B])
    places.add(conn, root, "SE", [C])
    dated(arch, (0, 2, 1), ("Oslo", 59.9, 10.7, A, B))
    assert geo.returns(conn) == {1, 2, 3}
    places.add(conn, root, "NO", [C])
    assert geo.returns(conn) == {3}, "it was in both, so nobody can say that it was elsewhere"


def test_a_town_written_down_later_opens_a_stream_or_shuts_it(arch, capsys):
    root, cfg, conn = arch
    conn.execute("UPDATE videos SET held=NULL, index_dirty=1")                # as an archive from before this rule
    dated(arch, (0, 60, 90), ("Bergen", 60.4, 5.3, B), ("Alta", 70.0, 23.3, C))
    assert "hotel" not in words(run(arch, LATER))
    said = capsys.readouterr().out.replace("\n", " ")
    assert "what 1 video(s) say about hotels stays hidden" in said and "hold_returns = false" in said
    run(arch, LATER)
    assert "stays hidden" not in capsys.readouterr().out, "it is said when a stream is read"
    dated(arch, (0, 60, 90), ("Oslo", 59.9, 10.7, A), ("Bergen", 60.4, 5.3, B), ("Alta", 70.0, 23.3, C))
    assert "hotel" in words(run(arch, LATER)) and held(conn) is None
    dated(arch, (0, 60, 90), ("Oslo", 59.9, 10.7, A, C), ("Bergen", 60.4, 5.3, B))         # and then somebody returns
    with pytest.raises(SystemExit, match="2 video.s. still show what is said about hotels"):
        export.export(conn, cfg, root, today=LATER)
    assert "hotel" not in words(run(arch, LATER))


def test_without_the_rule_everything_is_as_it_was(arch):
    root, cfg, conn = arch
    cfg.site["hold_returns"] = False
    dated(arch, (0, 60, 90), ("Oslo", 59.9, 10.7, A, C))
    before = run(arch, LATER)
    assert "hotel" in words(before)
    del cfg.site["hold_returns"]
    assert run(arch, LATER) != before
    cfg.site["hold_returns"] = False
    assert run(arch, LATER) == before
    cfg.site = {"hold_returns": "no"}
    with pytest.raises(SystemExit, match="hold_returns must be true or false"):
        indexer.index(conn, cfg, root)


def test_a_random_minute_moves_away_from_a_moment_that_somebody_chose(arch):
    root, cfg, conn = arch
    dated(arch, (0, 60, 90), ("Oslo", 59.9, 10.7, A, C))
    run(arch, LATER)
    real, (a, b), other = sorted(held(conn), key=lambda s: not s[0] <= 1800 < s[1])
    (root / "data/diary/moments.toml").write_text("".join(f'[[moment]]\nvideo = "{A}"\nt = {t}\ntitle = "{title}"\n' for t, title in (
        ((a + b) // 2, "The fish market"), (1810, "Good night"))), encoding="utf-8")
    settle.corrections(conn, cfg, root)
    export.export(conn, cfg, root, today=LATER)                          # that a moment waits is no reason to refuse
    files = run(arch, LATER)
    assert "The fish market" in files["data/moments.json"] and "Good night" not in files["data/moments.json"]
    now = held(conn)
    assert real in now and other in now and [a, b] not in now and len(now) == 3, "the other gaps stay where they were"
    assert run(arch, LATER) == files and held(conn) == now
