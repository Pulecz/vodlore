"""recap.py - what a trip's page tells: the counted part, the written part, and what stays out
(T-045, D-109, D-112)."""

import json
import tomllib

import pytest

from tests.helpers import A, B, C, seed_archive, tick_all
from tests.test_geo import write
from vodlore import cli, export, indexer, overrides, recap, takeout, year


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = {"place_delay_days": 0}
    yield root, cfg, conn
    conn.close()


def told(arch, text, **kw):
    """What the page of the trip says after `text` became trips.toml."""
    root, _, conn = arch
    write(root / recap.FILE, text)
    assert recap.apply(conn, root)
    return recap.build(conn, **kw)["1"]


def block(title, more=""):
    return f'[[challenge]]\ntrip = "trip1"\ntitle = "{title}"\n{more}\n'


def test_the_counted_part_equals_the_archive(arch):
    root, cfg, conn = arch
    assert recap.build(conn) == {"1": {
        "hours": 2.0, "streams": 2, "words": 6, "different": 5,
        "days": [["2023-06-01", 1.0, 1], ["2024-03-01", 1.0, 1]]}}
    conn.execute("UPDATE videos SET title='Loop part 1', date_override='2024-03-01' WHERE id=1")
    conn.execute("UPDATE videos SET title='Loop part 2', date_override='2024-03-01' WHERE id=3")
    out = recap.build(conn)["1"]
    assert out["streams"] == 1 and out["days"] == [["2024-03-01", 2.0, 1]], "two parts are one stream"
    assert recap.build(conn, waiting={1})["1"] == {
        "hours": 1.0, "streams": 1, "words": 2, "different": 2, "days": [["2024-03-01", 1.0, 1]], "later": 1}
    assert recap.build(conn, waiting={1, 3}) is None, "nothing to tell yet"
    conn.execute("UPDATE videos SET off_site=1 WHERE id=1")
    assert recap.build(conn)["1"]["hours"] == 1.0 and "later" not in recap.build(conn)["1"]


def test_a_country_has_its_number_only_where_it_was_new(arch):
    conn = arch[2]
    conn.executemany("INSERT INTO visits VALUES (?,?,?)", [
        (2, "KR", "stream"), (2, "JP", "stream"), (3, "KR", "stream"), (1, "TW", "stream"), (1, "DE", "transit")])
    assert [c[2] for c in recap.build(conn)["1"]["countries"]] == [-1, -1], "nobody checked the streams before"
    tick_all(conn, arch[0])
    assert recap.build(conn)["1"]["countries"] == [["KR", "South Korea", 1], ["TW", "Taiwan", 2]]
    conn.execute("UPDATE videos SET date_override='2022-01-01' WHERE id=2")       # now before the trip
    assert recap.build(conn)["1"]["countries"] == [["KR", "South Korea", 0], ["TW", "Taiwan", 3]]
    assert recap.build(conn, waiting={1})["1"]["countries"] == [["KR", "South Korea", 0]]


def test_confirmed_words_and_how_unusual_they_are(arch):
    out = told(arch, '[[words]]\ntrip = "trip1"\nwords = ["bear", "Hello", "never"]\n')
    assert out["said"] == [["Hello", 2, 0], ["bear", 1, 0.3]]        # 1 of 6 here, 1 of 2 elsewhere
    assert "challenges" not in out
    assert recap.build(arch[2], waiting={2})["1"]["said"] == [["Hello", 2, 0], ["bear", 1, 0]]


def test_challenges_as_written(arch):
    out = told(arch, block("Ride", 'have = 470\nof = 500\nunit = "km"\nnote = "Too  windy."')
               + block("Tent", f'status = "done"\nvideo = "{A}"\nt = "0:01:05"') + block("Diet", 'status = "failed"'))
    assert out["challenges"] == [
        {"title": "Ride", "status": "open", "have": 470, "of": 500, "unit": "km", "note": "Too windy."},
        {"title": "Tent", "status": "done", "v": 1, "t": 65}, {"title": "Diet", "status": "failed"}]


def test_a_challenge_without_a_moment_needs_a_stream_that_may_be_seen(arch):
    root, _, conn = arch
    assert told(arch, block("Ride"))["challenges"]
    here = [v for (v,) in conn.execute("SELECT video_id FROM video_collections WHERE collection_id=1")]
    assert [c["title"] for c in year.build(conn)["2024"]["challenges"]] == ["Ride"]
    assert [c["title"] for c in year.build(conn, waiting=set(here[1:]))["2024"]["challenges"]] == ["Ride"], "one stream is enough"
    assert "challenges" not in year.build(conn, waiting=set(here)).get("2024", {}), "the trip is not told yet"


def test_a_hotel_in_a_challenge_without_a_moment_waits_while_its_trip_is_new(arch):
    _, _, conn = arch
    told(arch, block("Ride") + block("Find the hotel") + block("Swim", 'note = "behind the hotel"'))
    conn.execute("UPDATE videos SET held=NULL")
    of = lambda: [[c["title"] for c in found["challenges"]] for found in (recap.build(conn, quiet=[("hotel",)])["1"], year.build(conn, quiet=[("hotel",)])["2024"])]  # noqa: E731
    assert of() == [["Ride", "Find the hotel", "Swim"]] * 2
    conn.execute("UPDATE videos SET held=? WHERE id=(SELECT MAX(video_id) FROM video_collections WHERE collection_id=1)", (takeout.NOT_LOOKED,))
    assert of() == [["Ride"]] * 2, "one new stream is enough"


def test_a_challenge_of_no_trip(arch, capsys):
    """100 countries belong to no trip: it stands with the numbers of all years, with a moment also in the year of that (D-261)."""
    root, _, conn = arch
    write(root / recap.FILE, '[[challenge]]\ntitle = "100 countries"\nhave = 71\nof = 100\n' + block("Ride") + f'[[challenge]]\ntitle = "No phone"\nvideo = "{A}"\nt = "0:01:05"\n')
    assert recap.apply(conn, root)
    of = lambda found, key: [c["title"] for c in found.get(key, {}).get("challenges", [])]  # noqa: E731
    out = recap.build(conn)
    assert of(out, recap.NO_TRIP) == ["100 countries", "No phone"] and of(out, "1") == ["Ride"]
    year_of = conn.execute("SELECT substr(stream_date, 1, 4) FROM videos WHERE youtube_id=?", (A,)).fetchone()[0]
    assert "No phone" in of(year.build(conn), year_of) and not any("100 countries" in of(year.build(conn), y) for y in year.build(conn))
    assert of(recap.build(conn, waiting={1}), recap.NO_TRIP) == ["100 countries"], "a moment that waits takes its challenge along"
    write(root / recap.FILE, '[[challenge]]\ntitle = "Sleep in a hotel of ice"\n')
    assert recap.apply(conn, root)
    conn.execute("UPDATE videos SET held=NULL")
    assert of(recap.build(conn, quiet=[("hotel",)]), recap.NO_TRIP)
    conn.execute("UPDATE videos SET held=? WHERE id=2", (takeout.NOT_LOOKED,))
    assert not of(recap.build(conn, quiet=[("hotel",)]), recap.NO_TRIP), "as long as any stream is new"
    recap.add_challenge(conn, root, recap.NO_TRIP, "Every continent", have=6, of=7, link=f"https://youtu.be/{B}?t=3")
    assert tomllib.loads((root / recap.FILE).read_text(encoding="utf-8"))["challenge"][1].keys() == {"title", "status", "have", "of", "video", "t"}
    assert "Every continent (not finished)" in capsys.readouterr().out
    write(root / recap.FILE, '[[challenge]]\ntrip = ""\ntitle = "x"\n')
    assert not recap.apply(conn, root), "an empty name is a slip, not a choice"


def test_the_unit_of_a_challenge_is_cleaned_too(arch):
    root, _, conn = arch
    conn.execute("INSERT INTO blocked_words (word) VALUES ('harald')")
    assert told(arch, block("Visits", "have = 1\nof = 3\nunit = \"times at Harald\""))["challenges"][0]["unit"] == "times at"
    assert "unit" not in told(arch, block("Visits", "have = 1\nof = 3\nunit = \"Harald\""))["challenges"][0]


def test_a_challenge_goes_with_its_moment(arch):
    """Cut, still waiting, or on a video that left the site: the title would tell the same."""
    root, cfg, conn = arch
    text = block("Tent", f'video = "{A}"\nt = "0:01:05"') + block("Jane Doe rides", 'note = "with Jane Doe"')
    assert len(told(arch, text)["challenges"]) == 2
    assert [c["title"] for c in recap.build(conn, waiting={1})["1"]["challenges"]] == ["Jane Doe rides"]
    write(root / "data/overrides.toml", f'blocked_words = ["Jane Doe"]\n[videos.{A}]\ncut = ["1:00-1:10"]\n')
    overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    assert recap.build(conn)["1"]["challenges"] == [{"title": "rides", "status": "open", "note": "with"}]
    conn.execute("UPDATE videos SET cuts=NULL, off_site=1 WHERE id=1")
    assert len(recap.build(conn)["1"]["challenges"]) == 1


@pytest.mark.parametrize("text,says", [
    ('[[challange]]\ntrip = "x"', "unknown section"), ('[[challenge]]\ntrip = ""\ntitle = "x"', "trip is"),
    ('[[challenge]]\ntrip = "trip1"', "needs a title"), (block("x", 'status = "won"'), "status is one of"),
    (block("x", "have = 3"), "both `have` and `of`"), (block("x", "have = 3\nof = 0"), "more than 0"),
    (block("x", 'have = "3"\nof = 4'), "have is a number"), (block("x", f'video = "{A}"'), "go together"),
    (block("x", f'video = "{A}"\nt = "soon"'), "a time looks like"), (block("x", "note = 3"), "note is a text"),
    ('[[words]]\ntrip = "trip1"\nwords = ["two words"]', "one word at a time"),
    ('[[words]]\ntrip = "trip1"\nwords = "ferry"', "words look like")])
def test_a_broken_file_says_where_and_changes_nothing(arch, capsys, text, says):
    root, _, conn = arch
    assert told(arch, block("Good"))["challenges"]
    write(root / recap.FILE, block("New") + text)
    assert recap.apply(conn, root) is False
    err = capsys.readouterr().err
    assert says in err and "SKIPPED" in err
    assert [c["title"] for c in recap.build(conn)["1"]["challenges"]] == ["Good"]


def test_what_is_not_in_the_archive_is_named_and_left_out(arch, capsys):
    out = told(arch, block("Here") + '[[challenge]]\ntrip = "moon"\ntitle = "x"\n'
               + block("Gone", 'video = "zzzzzzzzzzz"\nt = "1:00"'))
    assert [c["title"] for c in out["challenges"]] == ["Here"]
    err = capsys.readouterr().err
    assert "there is no collection 'moon'" in err and "1 video(s) not in the archive: zzzzzzzzzzz;" in err


def test_the_commands_write_what_reads_back(arch, capsys):
    root, _, conn = arch
    conn.execute("UPDATE chapters SET title='Tent challenge, day 1'")
    conn.commit()
    recap.suggest(conn, root, "trip1")
    out = capsys.readouterr().out
    assert f"https://youtu.be/{A}?t=5  Tent challenge, day 1" in out and "leave out the names" in out
    recap.add_challenge(conn, root, "trip1", 'The "wrong" tent', status="done", link=f"https://youtu.be/{A}?t=65",
                        have=2.5, of=3, unit="nights", note="Cold", dry=True)
    assert recap.add_words(conn, root, "trip1", ["bear"], dry=True) == 1 and not (root / recap.FILE).exists()
    recap.add_challenge(conn, root, "trip1", 'The "wrong" tent', status="done", link=f"https://youtu.be/{A}?t=65",
                        have=2.5, of=3, unit="nights", note="Cold")
    assert recap.add_words(conn, root, "trip1", ["bear", "Hello"]) == 2
    assert recap.add_words(conn, root, "trip1", ["BEAR"]) == 0
    raw = tomllib.loads((root / recap.FILE).read_text(encoding="utf-8"))
    assert raw == {"challenge": [{"trip": "trip1", "title": 'The "wrong" tent', "status": "done", "have": 2.5, "of": 3,
                                  "unit": "nights", "note": "Cold", "video": A, "t": "0:01:05"}],
                   "words": [{"trip": "trip1", "words": ["bear", "Hello"]}]}
    out = recap.build(conn)["1"]
    assert out["challenges"][0]["have"] == 2.5 and [w for w, *_ in out["said"]] == ["Hello", "bear"]


@pytest.mark.parametrize("call,says", [
    (dict(slug="moon", title="x"), "there are: trip1"), (dict(title=" "), "give the challenge a title"),
    (dict(title="x", have=3), "both --have and --of"), (dict(title="x", link=f"https://youtu.be/{B}?t=3"), "not a video of trip1"),
    (dict(title="x", link=f"https://youtu.be/{A}?t=9999"), "after the end"),
    (dict(title="x", link=f"https://youtu.be/{C}"), "no time in the link")])
def test_a_command_refuses_before_it_writes(arch, call, says):
    root, _, conn = arch
    with pytest.raises(SystemExit, match=says):
        recap.add_challenge(conn, root, **{"slug": "trip1", **call})
    with pytest.raises(SystemExit, match="never said"):
        recap.add_words(conn, root, "trip1", ["bear", "zebra"])
    assert not (root / recap.FILE).exists()


def test_the_site_gets_it_and_update_sees_a_change(arch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)

    def on_site(name):
        return json.loads((root / "site/data" / name).read_text(encoding="utf-8"))
    assert on_site("recap.json")["1"]["hours"] == 2.0 and on_site("meta.json")["recap"] == 1
    assert not export.diary_pending(conn, root / "site", None, cfg)
    told(arch, block("New"))
    assert export.diary_pending(conn, root / "site", None, cfg)
    export.export(conn, cfg, root)
    assert on_site("recap.json")["1"]["challenges"][0]["title"] == "New"
    assert export.export(conn, cfg, root, dry=True) == []
    conn.execute("DELETE FROM video_collections")
    export.export(conn, cfg, root)
    assert not (root / "site/data/recap.json").exists() and "recap" not in on_site("meta.json")


def test_the_command_line_end_to_end(arch, capsys):
    root, _, conn = arch
    write(root / "data/collections/trip1.toml",
          f'title = "Trip One"\nkind = "trip"\n[[videos]]\nyoutube_id = "{A}"\nday = 1\n')
    cli.main(["-C", str(root), "recap", "challenge", "trip1", "No plastic", "--failed"])
    cli.main(["-C", str(root), "recap", "words", "trip1", "bear"])
    assert conn.execute("SELECT title, status FROM challenges").fetchall() == [("No plastic", "failed")]
    out = capsys.readouterr().out
    assert out.endswith("  words: bear\n  challenge: No plastic (failed)\n"
                        "To take something back, delete its block in data/diary/trips.toml.\n")
    cli.main(["-C", str(root), "recap", "suggest", "trip1"])
    out = capsys.readouterr().out
    assert "Trip One" in out and out.startswith("collections") and "Only a list; nothing is written." in out


def test_a_title_that_every_stream_shares_is_shown_once(arch, capsys):
    root, _, conn = arch
    for n in range(6):
        vid = conn.execute("INSERT INTO videos (youtube_id, title, stream_date) VALUES (?,?,?)",
                           (f"day0000000{n}", f"DAY {n} [THE 90 KM CHALLENGE]", f"2025-01-0{n + 1}")).lastrowid
        conn.execute("INSERT INTO video_collections (video_id, collection_id) VALUES (?, 1)", (vid,))
    conn.execute("UPDATE chapters SET title='Tent challenge'")
    conn.commit()
    recap.suggest(conn, root, "trip1")
    out = capsys.readouterr().out
    assert out.count("THE 90 KM CHALLENGE") == 1 and "6 streams of this trip have it" in out and "Tent challenge" in out
