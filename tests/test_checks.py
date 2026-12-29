"""checks.py - what a person checked, and what the site may claim because of it (T-112, D-159)."""

import json

import pytest

from tests.helpers import A, B, C, seed_archive, tick_all
from tests.test_browser import _served, assert_clean, browser, goto, map_ready, page  # noqa: F401  (fixtures)
from tests.test_geo import write
from vodlore import achievements, checks, db, export, places, recap, settle, year

ROW = ("2026-12-29", "Ana", "JP")


@pytest.fixture
def arch(tmp_path):
    """C 2023-06: South Korea. A 2024-03-01: Japan. B 2024-03-05: South Korea and Taiwan."""
    root, cfg, conn = seed_archive(tmp_path, collection=True)
    cfg.site = {"place_delay_days": 0}
    for code, yids in (("KR", [C, B]), ("JP", [A]), ("TW", [B])):
        places.add(conn, root, code, yids)
    yield root, cfg, conn
    conn.close()


def numbers(conn):
    return {y: {c[0]: c[2] for c in o.get("countries", [])} for y, o in year.build(conn).items()}


def test_nothing_is_first_before_somebody_looked(arch):
    root, _, conn = arch
    assert numbers(conn) == {"2023": {"KR": -1}, "2024": {"JP": -1, "KR": -1, "TW": -1}}
    assert checks.sure_until(conn) == "2023-06-01"


def test_what_is_certain_grows_from_the_oldest_stream_on(arch):
    root, _, conn = arch
    tick_all(conn, root, but=[A])
    assert checks.sure_until(conn) == "2024-03-01"
    assert numbers(conn) == {"2023": {"KR": 1}, "2024": {"JP": -1, "KR": -1, "TW": -1}}, "A may have been in any of them"
    tick_all(conn, root, but=[B])
    assert numbers(conn) == {"2023": {"KR": 1}, "2024": {"JP": 2, "KR": -1, "TW": -1}}
    tick_all(conn, root)
    assert checks.sure_until(conn) is None and numbers(conn) == {"2023": {"KR": 1}, "2024": {"JP": 2, "KR": 0, "TW": 3}}


def test_a_tick_does_not_vouch_for_what_came_later(arch):
    root, _, conn = arch
    tick_all(conn, root)
    places.add(conn, root, "CN", [C])
    assert set(checks.holding(conn, "countries")) == {1, 2} and checks.sure_until(conn) == "2023-06-01"
    assert numbers(conn)["2023"] == {"CN": -1, "KR": -1}
    places.add(conn, root, "QA", [A], kind="transit")
    assert set(checks.holding(conn, "countries")) == {2}, "a layover is a country too"
    tick_all(conn, root)
    conn.execute("UPDATE visits SET kind='stream' WHERE country='QA'")
    assert set(checks.holding(conn, "countries")) == {2, 3}, "somebody saw an airport, not a visit"


def test_every_command_reads_the_file(arch):
    root, _, conn = arch
    write(checks.path_of(root, "countries"), f'"{C}" = ["2026-12-29", "Ana", "KR"]\n"notinhere01" = ["2026-12-29", "Ana", "KR"]\n')
    settle.files(conn, root)
    assert checks.holding(conn, "countries") == {3: ("2026-12-29", "Ana")}
    write(checks.path_of(root, "countries"), "")
    settle.files(conn, root)
    assert checks.holding(conn, "countries") == {}, "a deleted line is undone"


def test_a_stream_in_no_country_can_be_checked_and_one_off_the_site_does_not_count(arch):
    root, cfg, conn = arch
    conn.execute("INSERT INTO videos (id, youtube_id, title, stream_date) VALUES (9, 'atsea000001', 'At sea', '2022-01-01')")
    tick_all(conn, root, but=["atsea000001"])
    assert checks.sure_until(conn) == "2022-01-01"
    conn.execute("UPDATE videos SET hidden=1 WHERE id=9")
    db.apply_visibility(conn, cfg)
    assert checks.sure_until(conn) is None
    conn.execute("UPDATE videos SET hidden=0 WHERE id=9")
    db.apply_visibility(conn, cfg)
    tick_all(conn, root)
    assert checks.sure_until(conn) is None and 9 in checks.holding(conn, "countries")


def test_an_unchecked_stream_without_a_date_may_be_the_oldest(arch):
    root, _, conn = arch
    tick_all(conn, root, but=[B])
    conn.execute("UPDATE videos SET stream_date=NULL WHERE id=2")
    assert checks.sure_until(conn) == "" and not checks.sure("1999-01-01", "") and not checks.sure(None, "2024-01-01")


def test_a_line_changes_and_all_others_keep_their_bytes():
    old = f'# mine\n"{A}" = ["2026-01-01", "Bo",   "KR"]   # my note\n\n"{B}" = ["2026-01-01", "Bo", ""]'
    new = checks.changed(old, "countries", {A: ROW, C: ROW}, {C: ("2023-06-01", 'A "quoted" title\n')})
    assert new.split("\n") == ["# mine", f'"{A}" = ["2026-12-29", "Ana", "JP"]  # undated ', "", f'"{B}" = ["2026-01-01", "Bo", ""]',
                               f'"{C}" = ["2026-12-29", "Ana", "JP"]  # 2023-06-01 A "quoted" title', ""]
    assert checks.parse(new) == {A: ROW, B: ("2026-01-01", "Bo", ""), C: ROW}
    assert checks.parse(checks.changed(new, "countries", {}, {}, drop=[A, C])) == {B: ("2026-01-01", "Bo", "")}
    assert checks.changed("", "countries", {}, {}) == "# Streams whose countries somebody checked. Delete a line to undo it.\n"


@pytest.mark.parametrize("text,says", [
    ("x = ", "invalid TOML"), ('short = ["2026-12-29", "Ana", ""]', "no YouTube id"), (f'"{A}" = "JP"', "write ["),
    (f'"{A}" = ["yesterday", "Ana", "JP"]', "write ["), (f'"{A}" = ["2026-12-29", "Ana", 7]', "write [")])
def test_a_broken_file_is_named_and_the_last_good_one_holds(arch, capsys, text, says):
    root, _, conn = arch
    tick_all(conn, root)
    write(checks.path_of(root, "countries"), text)
    assert not checks.apply(conn, root)
    assert says in capsys.readouterr().err and checks.sure_until(conn) is None


def test_the_trip_says_no_more_than_the_year(arch):
    root, _, conn = arch
    assert [c[2] for c in recap.build(conn)["1"]["countries"]] == [-1, -1]
    tick_all(conn, root)
    assert recap.build(conn)["1"]["countries"] == [["KR", "South Korea", 1], ["JP", "Japan", 2]]


@pytest.mark.browser
def test_the_pages_claim_only_what_is_certain(page, arch):  # noqa: F811
    root, cfg, conn = arch
    tick_all(conn, root, but=[A])
    write(root / achievements.FILE, "".join(f'[[achievement]]\nname = "{name}"\nof = "countries"\ncount = {n}\n' for n, name in ((1, "Off we go"), (2, "Over a border"))))
    export.export(conn, cfg, root)
    data = json.loads((root / "site/data/places.json").read_text())
    assert (data["sure"], data["told"]) == ("2024-03-01", [3, 3])
    with _served(root, conn, cfg) as site:
        goto(page, site, "year.html?y=2024")
        where = page.get_by_role("region", name="Where it went")
        where.locator(".pill").first.wait_for()
        assert where.locator(".pill").count() == 3 and page.locator(".key-new, .key-been").count() == 0
        assert page.locator("#year-sums").inner_text().count("new") == 0
        page.locator("#f-year").select_option("2023")
        page.wait_for_function("document.querySelectorAll('.key-new').length === 2")        # the key and South Korea
        goto(page, site, "trip.html?c=trip1")
        tile = page.locator(".stat-tile", has_text="Countries")
        tile.wait_for()
        assert tile.inner_text().split("\n") == ["Countries", "2", "South Korea, Japan, one of them new"]
        goto(page, site, "stats.html")
        page.locator("#tiles .stat-tile").first.wait_for()
        assert "have a country so far" not in page.locator("#tiles").inner_text(), "every stream has one"
        reached = page.get_by_role("region", name="Achievements").locator("li")
        assert [t.split("\n") for t in reached.all_inner_texts()] == [["Off we go", "2023-06-01", "1 of 1"], ["Over a border", "2 of 2"]]
        assert reached.locator("a").all_inner_texts() == ["Off we go"], "nobody knows which stream was the second"
        ends = [r["x"] + r["width"] for r in (n.bounding_box() for n in reached.locator(".record-number").all())]
        assert abs(ends[0] - ends[1]) < 1, "the numbers stand below each other, with a link and without"
        assert_clean(page)


@pytest.mark.browser
def test_the_globe_says_how_far_the_list_is(page, arch):  # noqa: F811
    root, cfg, conn = arch
    write(root / places.FILE, f'[[visit]]\ncountry = "KR"\nvideos = ["{C}", "{B}"]\n[[visit]]\ncountry = "TW"\nvideos = ["{B}"]\n')
    places.apply(conn, root)
    export.export(conn, cfg, root)
    with _served(root, conn, cfg) as site:
        page.emulate_media(reduced_motion="reduce")
        goto(page, site, "map.html?v=countries")
        map_ready(page)
        side = page.locator("#days")
        assert "2 of 3 videos have a country so far" in side.inner_text()
        assert side.locator(".caption").text_content() == "In order of the oldest stream found so far"
        assert side.locator(".first-visits a").first.get_attribute("title") == "2 streams, found so far from 2023-06-01"
        goto(page, site, "stats.html")
        page.get_by_text("2 of 3 videos have a country so far").wait_for()
        tick_all(conn, root)
        export.export(conn, cfg, root)
        goto(page, site, "map.html?v=countries")
        map_ready(page)
        assert side.locator(".caption").text_content() == "In order of the first visit", "one without a country is checked too"
        assert "2 of 3 videos have a country so far" in side.inner_text()
        assert_clean(page)
