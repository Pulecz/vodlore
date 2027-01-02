"""Trips that nobody marked (D-283): found.py reads them out of titles, dates and countries, the pages show them with a
sign, and somebody says "right", corrects them or says that one is none."""

import datetime
import json
import tomllib

import pytest

from tests.helpers import seed_archive
from tests.test_browser import _served, assert_clean, browser, goto, page  # noqa: F401
from vodlore import admin, checks, collections, export, found, inbox, indexer, suggestions
from vodlore.door import Refused


def life(conn, *parts):
    """`parts` = (day, how many days, country, title), one stream a day; {n} in a title is the number of the day."""
    for table in ("videos", "tokens", "postings", "chapters", "visits"):
        conn.execute(f"DELETE FROM {table}")
    n = 100
    for day, many, code, title in parts:
        first = datetime.date.fromisoformat(day)
        for i in range(many):
            n += 1
            date = first + datetime.timedelta(days=i)
            conn.execute("INSERT INTO videos (id, youtube_id, title, duration, stream_date) VALUES (?,?,?,3600,?)", (n, f"day{n:08d}", title.replace("{n}", str(i + 1)), str(date)))
            conn.executemany("INSERT INTO visits (video_id, country, kind) VALUES (?,?,'stream')", [(n, c) for c in (code or "").split()])
    conn.commit()


HOME = [("2024-01-01", 5, "DE", "At home"), ("2024-02-01", 5, "DE", "At home"), ("2024-03-01", 5, "DE", "Cooking"), ("2024-04-01", 5, "DE", "Games"), ("2024-06-01", 9, "DE", "Chatting")]


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


def trips(conn, *parts, marked=()):
    life(conn, *HOME, *parts)
    return [(t["name"], t["codes"], str(t["rows"][0].date)[5:], str(t["rows"][-1].date)[5:]) for t in found.find(conn, marked=marked)]


# --- what is found ---------------------------------------------------------------------------

def test_a_stay_of_three_days_is_a_trip_and_one_of_two_an_outing(arch):
    assert trips(arch[2], ("2024-01-10", 3, "NO", "Walking")) == [(None, ["NO"], "01-10", "01-12")]
    assert trips(arch[2], ("2024-01-10", 2, "NO", "Walking")) == []


def test_a_series_is_one_trip_through_all_its_countries(arch):
    assert trips(arch[2], ("2024-02-10", 3, "NO", "Cycle tour day {n}"), ("2024-02-13", 4, "SE", "Cycle tour, rain")) == [("cycle tour", ["NO", "SE"], "02-10", "02-16")]


def test_the_days_before_and_after_a_series_belong_to_it(arch):
    """It is called so from the second day on, and the last day is only "going back"."""
    assert trips(arch[2], ("2024-02-10", 2, "NO", "Landed"), ("2024-02-12", 4, "NO", "Motorbike trip"), ("2024-02-16", 1, "NO", "Going back")) == [
        ("motorbike trip", ["NO"], "02-10", "02-16")]


def test_who_counts_the_days_on_behind_the_border_is_on_the_same_trip(arch):
    assert trips(arch[2], ("2024-02-10", 3, "NO", "Lost in the hills DAY {n}"), ("2024-02-13", 1, "FI", "DAY 4"), ("2024-02-14", 1, "SE", "DAY 5")) == [(None, ["NO"], "02-10", "02-14")]
    assert trips(arch[2], ("2024-02-10", 3, "NO", "Hills"), ("2024-02-13", 3, "SE", "Lakes")) == [(None, ["NO"], "02-10", "02-12"), (None, ["SE"], "02-13", "02-15")]


def test_what_somebody_marked_is_not_found_again(arch):
    life(arch[2], *HOME, ("2024-01-10", 3, "NO", "Walking"))
    ids = [i for (i,) in arch[2].execute("SELECT id FROM videos WHERE stream_date BETWEEN '2024-01-10' AND '2024-01-12'")]
    assert found.find(arch[2], marked=ids) == []


def test_what_may_still_go_on_is_no_trip_yet(arch):
    life(arch[2], *HOME[:4], ("2024-05-01", 4, "NO", "Walking"))
    assert found.find(arch[2]) == [], "the newest stream is one of it"


# --- the file --------------------------------------------------------------------------------

@pytest.fixture
def two(arch):
    """Two found trips in the file and in the database."""
    root, cfg, conn = arch
    life(conn, *HOME, ("2024-01-10", 4, "NO", "Walking"), ("2024-02-10", 5, "SE", "Cycle tour"))
    assert found.note(conn, cfg, root) == 2 and found.note(conn, cfg, root) == 0, "written once"
    collections.import_all(conn, root)
    return arch


def blocks(root):
    return {b["slug"]: b for b in tomllib.loads((root / found.FILE).read_text(encoding="utf-8"))["trip"]}


def shown(conn):
    return dict(conn.execute("SELECT slug, title FROM collections WHERE found>0 ORDER BY slug"))


def test_it_is_written_once_and_then_the_file_is_the_truth(two):
    root, cfg, conn = two
    assert shown(conn) == {"cycle-tour-2024-02": "Cycle tour, February 2024", "norway-2024-01": "Norway, January 2024"}
    conn.execute("UPDATE visits SET country='FI' WHERE country='NO'")
    conn.commit()
    assert found.note(conn, cfg, root) == 0 and "norway-2024-01" in blocks(root), "its address is out there"
    cfg.site["found_trips"] = False
    (root / found.FILE).unlink()
    assert found.note(conn, cfg, root) == 0 and not (root / found.FILE).exists()


@pytest.mark.parametrize("line, says", [
    ("slug = \"../x\"", "address of its page"), ("from = \"2024-02-30\"", "days like"), ("to = \"2023-01-01\"", "ends before"), ("country = \"QQ\"", "two letters"),
    ("checked = \"yes\"", "true or false"), ("colour = \"red\"", "colour"), ("title = 7", "text in quotes")])
def test_a_block_that_can_not_be_is_named_and_the_trips_stay(two, line, says, capsys):
    root, _, conn = two
    text = (root / found.FILE).read_text(encoding="utf-8")
    key = line.split(" ")[0]
    first, rest = text.split("[[trip]]", 2)[1], text.split("[[trip]]", 2)[2]
    changed = "\n".join(x for x in first.splitlines() if not x.startswith(key + " ")) + f"\n{line}\n"
    (root / found.FILE).write_text("[[trip]]" + changed + "\n[[trip]]" + rest, encoding="utf-8")
    with pytest.raises(found.Broken, match=says):
        found.read(root)
    collections.import_all(conn, root)
    assert len(shown(conn)) == 2 and found.FILE.name in capsys.readouterr().err


# --- what somebody says about one --------------------------------------------------------------

TRIP = {"kind": "trip", "trip": "norway-2024-01", "is": True, "title": "", "first": "2024-01-10", "last": "2024-01-13"}


def text(*changes):
    return json.dumps({"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24", "changes": list(changes)})


@pytest.mark.parametrize("change", [{"first": "2024-01-14"}, {"first": "2024-13-01"}, {"last": None}, {"is": 1}, {"is": "no"}, {"trip": "../x"}, {"title": "x" * 121}, {"more": 1}])
def test_an_answer_that_no_page_writes_is_refused(change):
    with pytest.raises(suggestions.Broken):
        suggestions.parse(text(TRIP | change))


@pytest.fixture
def desk(two):
    root, cfg, conn = two
    return admin.Desk(root)


def take(desk, **change):
    desk.inbox.open({"name": "a.json", "text": text(TRIP | change)})
    (row,) = [c for f in desk.inbox.list()["files"] for c in f["changes"]]
    return row


def test_right_as_it_stands_takes_the_sign_away_and_undo_brings_it_back(desk, two):
    root, _, conn = two
    row = take(desk)
    assert row["tag"] == "Trip" and row["why"] is None and row["doubt"] is None
    desk.inbox.accept({"key": row["key"]})
    assert blocks(root)["norway-2024-01"]["checked"] is True and "title" not in blocks(root)["norway-2024-01"]
    assert conn.execute("SELECT found FROM collections WHERE slug='norway-2024-01'").fetchone() == (2,)
    desk.edits.undo([desk.edits.log()[-1]["id"]])
    assert "checked" not in blocks(root)["norway-2024-01"]


def test_no_trip_goes_off_the_site_and_is_not_found_again(desk, two):
    root, cfg, conn = two
    desk.inbox.accept({"key": take(desk, **{"is": False})["key"]})
    assert list(shown(conn)) == ["cycle-tour-2024-02"] and found.note(conn, cfg, root) == 0


def test_a_name_in_korean_is_for_the_korean_pages(desk, two):
    desk.inbox.accept({"key": take(desk, title="\ub178\ub974\uc6e8\uc774\uc758 \uaca8\uc6b8", last="2024-01-12")["key"]})
    b = blocks(two[0])["norway-2024-01"]
    assert (b["ko"], b["to"], b.get("title")) == ("\ub178\ub974\uc6e8\uc774\uc758 \uaca8\uc6b8", "2024-01-12", None)
    assert two[2].execute("SELECT count(*) FROM video_collections JOIN collections c ON c.id=collection_id WHERE c.slug='norway-2024-01'").fetchone() == (3,)


@pytest.mark.parametrize("change, says", [({"trip": "nowhere"}, "no such trip"), ({"first": "2023-01-01", "last": "2023-01-05"}, "no stream on these days")])
def test_what_can_not_be_says_why(desk, change, says):
    assert says in take(desk, **change)["why"]


def test_what_somebody_said_before_and_days_of_another_trip_wait_for_a_person(desk):
    assert "belong to Cycle tour, February 2024" in take(desk, last="2024-02-11")["doubt"]
    assert "slept" in desk.inbox._trip(TRIP | {"from": "Ana", "title": "Nights in the Grand Hotel"})["doubt"]
    desk.streams_page.judge({k: TRIP[k] for k in ("trip", "is", "title", "first", "last")})
    assert "right as it stands" in desk.inbox._trip(TRIP | {"title": "Snow"})["doubt"]


def test_a_trusted_person_needs_no_second_yes(desk, two, monkeypatch):
    root = two[0]
    monkeypatch.setattr(inbox.Inbox, "_team", lambda self: [{"number": "7", "name": "Ana", "trusted": True}])
    path = root / suggestions.DIR / f"{inbox.SENT}1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": "sent", "team": "7", "text": text(TRIP | {"title": "Snow and lights"})}), encoding="utf-8")
    assert desk.inbox.take() == 1 and blocks(root)["norway-2024-01"]["title"] == "Snow and lights"
    assert shown(two[2])["norway-2024-01"] == "Snow and lights"


def test_the_desk_says_it_on_the_page_of_the_streams(desk, two):
    said = {t["slug"]: t for t in desk.streams_page.list({"in": "norway-2024-01"})["trips"]}
    assert said["norway-2024-01"]["found"] == {"from": "2024-01-10", "to": "2024-01-13", "checked": None}
    r = desk.streams_page.judge({"trip": "norway-2024-01", "is": True, "title": "Norway, January 2024", "first": "2024-01-10", "last": "2024-01-12"})
    assert r["saved"] and "title" not in (b := blocks(two[0])["norway-2024-01"]) and (b["to"], b["checked"]) == ("2024-01-12", True)
    for wrong, code in (({"trip": "x"}, 404), ({"last": "soon"}, 422), ({"first": "2023-01-01", "last": "2023-01-02"}, 422)):
        with pytest.raises(Refused) as e:
            desk.streams_page.judge({"trip": "norway-2024-01", "is": True, "title": "", "first": "2024-01-10", "last": "2024-01-12"} | wrong)
        assert e.value.status == code


# --- the page ----------------------------------------------------------------------------------

def test_the_page_of_a_stream_in_a_found_trip_opens_and_its_day_stays_checked(desk, two):
    root, cfg, conn = two
    day = checks._days(conn)
    (yid, number), = conn.execute("SELECT v.youtube_id, m.day FROM video_collections m JOIN collections c ON c.id=m.collection_id JOIN videos v ON v.id=m.video_id WHERE c.slug='norway-2024-01' ORDER BY m.day LIMIT 1")
    one = desk.streams_page.stream(yid)
    assert one["trips"] == [] and [(t["slug"], t["day"]) for t in one["found"]] == [("norway-2024-01", number)], "it has no file, and nothing of it is changed here"
    assert not {t["slug"] for t in one["all_trips"]} & {"norway-2024-01"} and "norway" not in " ".join(day.values())


@pytest.mark.browser
def test_a_visitor_says_what_is_not_right(page, two):  # noqa: F811
    root, cfg, conn = two
    cfg.features["suggest_changes"] = True
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        goto(page, site, "trip.html")
        calendar, rows = page.locator("#trips-time"), page.locator("#trips-list")
        assert not rows.locator("li a").first.is_visible() and not calendar.locator(".year-row").nth(1).is_visible(), "what the program found stays folded"
        calendar.locator("summary").click()
        assert calendar.locator("summary .side-meta").inner_text() == "2 of 2 trips found by the program"
        calendar.locator("button.year-row").first.click()
        rows.locator("li a").first.wait_for()                    # a year of the calendar opens its list
        assert rows.locator("li a").all_inner_texts() == ["Cycle tour, February 2024", "Norway, January 2024"]
        assert_clean(page)
        goto(page, site, "trip.html?c=norway-2024-01")
        page.get_by_role("button", name="Is that right?").click()
        form = page.locator(".change-form")
        assert form.get_by_label("Its name").input_value() == "Norway, January 2024" and form.get_by_label("The first day").input_value() == "2024-01-10"
        assert_clean(page)
        form.get_by_label("The last day").fill("2024-01-09")
        form.get_by_role("button", name="Put it in my list").click()
        assert "It ends before it begins." in form.inner_text()
        form.get_by_label("The last day").fill("2024-01-12")
        form.get_by_role("button", name="Put it in my list").click()
        page.get_by_text("It is in your list").wait_for()
        (kept,) = page.evaluate("Object.entries(localStorage).filter(([k]) => k.startsWith('changes')).map(([, v]) => JSON.parse(v).list)[0]")
    assert {k: kept[k] for k in TRIP} == TRIP | {"last": "2024-01-12"}
