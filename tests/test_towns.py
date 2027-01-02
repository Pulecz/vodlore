"""towns.py and its part of the page "Where" (T-124, D-164): proposed from titles and chapters inside one
country, taken along by a press, and taken back byte for byte."""

import json
import sqlite3

import pytest

from tests.helpers import was_in
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from tests.test_where import days, desk, head, heard, open_desk, readable, refused, right, yid  # noqa: F401  (fixtures)
from vodlore import admin, checks, export, frames, nights, places, sights, towns
from vodlore.door import Refused

JP, TW = dict.fromkeys(range(11, 15), ["JP"]), dict.fromkeys(range(15, 18), ["TW"])


def title(conn, day, text):
    conn.execute("UPDATE videos SET title=? WHERE id=?", (text, day))


def found(conn, day, codes=None):
    return [(t.name, code, sorted(source)) for _, code, t, source in towns.Finder(conn, codes or JP | TW).of(day)]


def test_the_list_knows_towns_by_all_their_names():
    [tokyo] = [t for t in towns.named("JP", "tokyo") if t.people > 1e6]
    assert round(tokyo.lat) == 36 and round(tokyo.lon) == 140
    assert towns.named("KR", "\uc11c\uc6b8")[0].name == towns.named("KR", "Seoul")[0].name, "in the letters of the country, too"
    assert towns.named("TW", "Kaohsiung City")[0].name == "Kaohsiung" and not towns.named("TW", "Tokyo") and not towns.named("TW", " ")
    assert towns.in_text("US", "From New York City to Boston") == [("new", "york", "city"), ("boston",)], "the longest name wins"
    assert towns.named("FR", "Nice") and not towns.in_text("JP", "Nice weather"), "only the towns of the country count"
    assert towns.named("VN", "Hue") and not towns.in_text("VN", "What a hue"), "too short to be looked for, not to be typed"


def test_titles_and_chapters_propose_and_talk_alone_does_not(arch):  # noqa: F811
    conn = arch[2]
    assert found(conn, 11) == [], "Tokyo is said, and that proves nothing"
    title(conn, 12, "Ramen in Osaka")
    chapter(conn, 13, "Arriving in Kyoto", "Lunch", "Kyoto by night")
    assert found(conn, 12) == [("Osaka", "JP", ["title"])] and found(conn, 13) == [("Kyoto", "JP", ["chapter"])]
    title(conn, 15, "From Osaka to Taipei")
    assert [t[:2] for t in found(conn, 15)] == [("Taipei", "TW")], "a town of the country before is none of this one"


def test_a_small_town_needs_a_near_one_on_the_same_days(arch):  # noqa: F811
    conn = arch[2]
    small = next(t for some in towns.of_country("JP")[0].values() for t in some if t.people < towns.SMALL and len(some) == 1 and
                 towns._km(t, towns.named("JP", "Osaka")[0]) < 20 and len(towns.tokenize(t.name)) == 1)
    chapter(conn, 13, f"A walk in {small.name}")
    assert found(conn, 13) == [], "nothing else speaks for it"
    title(conn, 12, "Ramen in Osaka")
    assert found(conn, 13) == [(small.name, "JP", ["chapter"])]


def test_the_goal_of_a_trip_is_no_visit(arch):  # noqa: F811
    conn = arch[2]
    for day in range(11, 15):
        title(conn, day, f"Day {day} [ride to Osaka]")
    assert found(conn, 12) == []
    title(conn, 14, "Osaka at last, what a town")
    assert found(conn, 14) == [("Osaka", "JP", ["title"])], "but the day of the arrival is"


def test_a_word_of_everybody_is_no_town(arch):  # noqa: F811
    conn = arch[2]
    title(conn, 12, "Ramen in Osaka")
    conn.execute("INSERT INTO words (word, slug) SELECT 'osaka', 'osaka-x' WHERE NOT EXISTS (SELECT 1 FROM words WHERE word='osaka')")
    (word,) = conn.execute("SELECT id FROM words WHERE word='osaka'").fetchone()
    for day in (18, 19, 20):
        conn.execute("INSERT OR REPLACE INTO postings (word_id, video_id, n) VALUES (?,?,5)", (word, day))
    assert found(conn, 12) == [], "said as often where nobody was"


def town(name, code, *videos):
    t = towns.named(code, name)[0]
    return {"code": code, "name": t.name, "at": [t.lat, t.lon], "videos": list(videos)}


def answer(desk, videos, codes, *chosen):  # noqa: F811
    return was_in(desk, {"videos": videos, "codes": [[c, False] for c in codes], "who": "Ana", "towns": list(chosen)})


def noted(conn):
    return {(v, name) for v, name in conn.execute("SELECT video_id, name FROM towns")}


def test_a_stay_takes_its_towns_along_and_all_of_it_is_one_change(desk, arch):  # noqa: F811
    root, _, conn = arch
    title(conn, 12, "Ramen in Osaka")
    chapter(conn, 13, "Arriving in Kyoto")
    conn.commit()
    before = files(root)
    stay = desk.where.stay(yid(11))
    assert [(t["name"], t["sure"], t["noted"], t["videos"]) for t in stay["towns"]] == [("Osaka", True, False, [yid(12)]), ("Kyoto", False, False, [yid(13)])]
    assert stay["towns"][1]["line"] == {"video": yid(13), "date": "2024-05-13", "t": 0, "text": "Arriving in Kyoto", "by": "chapter"}
    said = answer(desk, days(11, 14), ["JP"], town("Osaka", "JP", yid(12), yid(13)))
    assert noted(conn) == {(12, "Osaka"), (13, "Osaka")} and desk.edits.today()[0]["what"].endswith("; 1 town")
    assert said["stays"][0]["towns"] is True and checks.holding(conn, "towns").keys() == {11, 12, 13, 14}, "no town is an answer, too"
    assert [t["name"] for t in desk.where.stay(yid(11))["towns"]] == ["Osaka"], "what was refused is not proposed again"
    assert towns.parse((root / towns.FILE).read_text(encoding="utf-8"))[0]["videos"] == [yid(12), yid(13)]
    assert answer(desk, days(11, 14), ["JP"], town("Osaka", "JP", yid(12), yid(13)))["saved"] is None
    desk.undo({"ids": [said["saved"]]})
    assert files(root) == before and not noted(conn)


def test_a_stay_confirmed_before_there_were_towns_waits_for_them_alone(desk, arch):  # noqa: F811
    said = right(desk, days(11, 14), "JP")
    assert (said["stays"][0]["state"], said["stays"][0]["towns"]) == ("checked", False)
    said = answer(desk, days(11, 14), ["JP"])
    assert said["stays"][0]["towns"] and said["saved"] and desk.edits.today()[0]["what"] == "Japan: 4 streams, 2024-05-11 to 2024-05-14"


def test_another_country_takes_the_towns_away_and_a_cut_leaves_the_others(desk, arch):  # noqa: F811
    conn = arch[2]
    answer(desk, days(11, 14), ["JP"], town("Osaka", "JP", yid(12), yid(13)))
    answer(desk, [yid(13)], ["TW"], town("Tainan", "TW", yid(13)))
    assert noted(conn) == {(12, "Osaka"), (13, "Tainan")}
    right(desk, [yid(12)], "KR")
    assert noted(conn) == {(13, "Tainan")}, "also by an answer that says nothing of towns"
    assert 12 not in checks.holding(conn, "towns"), "so it is asked again"


def test_another_country_is_asked_for_its_towns_and_a_name_for_what_it_means(desk, arch):  # noqa: F811
    conn = arch[2]
    title(conn, 12, "Is this Tainan?")
    conn.commit()
    assert desk.where.stay(yid(12))["towns"] == []
    assert [t["name"] for t in desk.where.towns({"videos": days(11, 14), "code": "TW"})["towns"]] == ["Tainan"]
    conn.execute("UPDATE videos SET off_site=1 WHERE id=12")
    conn.commit()
    assert desk.where.towns({"videos": [yid(12)], "code": "TW"})["towns"] == [], "a hidden stream is no error"
    meant = desk.where.towns({"videos": [yid(12)], "code": "US", "name": "springfield"})["meant"]
    assert len(meant) > 1 and meant[0]["people"] >= meant[-1]["people"] and {t["name"] for t in meant} == {"Springfield"}
    with pytest.raises(Refused, match="no such town in the list of Japan"):
        desk.where.towns({"videos": [yid(12)], "code": "JP", "name": "Nowhere at all"})


@pytest.mark.parametrize("bad", [{"name": "Atlantis"}, {"at": [1, 2]}, {"at": "x"}, {"code": "XX"}, {"code": ["JP"]}, {"name": 3}, {"videos": ["x"]}, {"videos": []}])
def test_what_is_not_in_the_list_is_refused(desk, arch, bad):  # noqa: F811
    before = files(arch[0])
    with pytest.raises(Refused):
        answer(desk, [yid(12)], ["JP"], town("Osaka", "JP", yid(12)) | bad)
    assert files(arch[0]) == before


GOOD = '[[town]]\nname = "Osaka"\ncountry = "JP"\nat = [34.69, 135.5]\nvideos = ["day00000012"]\n'


@pytest.mark.parametrize("text, why", [
    (GOOD.replace('"Osaka"', '""'), "name is the name"), (GOOD.replace('"JP"', '"XX"'), "town 1"), (GOOD.replace("34.69", "134.69"), "latitude"),
    (GOOD.replace("[34.69, 135.5]", "[true, 1]"), "latitude"), (GOOD.replace("day00000012", "short"), "11-letter"), (GOOD + "people = 3\n", "people")])
def test_a_broken_file_changes_nothing_and_says_where(arch, capsys, text, why):  # noqa: F811
    root, _, conn = arch
    path = root / towns.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(GOOD, encoding="utf-8")
    assert towns.apply(conn, root) and noted(conn) == {(12, "Osaka")}
    path.write_text(text, encoding="utf-8")
    assert not towns.apply(conn, root) and noted(conn) == {(12, "Osaka")}
    assert why in "".join(capsys.readouterr())


def test_a_file_written_by_hand_keeps_its_own_lines(desk, arch):  # noqa: F811
    root, _, conn = arch
    path = root / towns.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "# mine\n" + GOOD.replace('"day00000012"]', '"day00000012", "day00000013"]')
    path.write_text(text, encoding="utf-8")
    towns.apply(conn, root)
    conn.commit()
    said = answer(desk, [yid(13)], ["JP"])
    assert path.read_text(encoding="utf-8") == "# mine\n" + GOOD and noted(conn) == {(12, "Osaka")}
    desk.undo({"ids": [said["saved"]]})
    assert path.read_text(encoding="utf-8") == text


def test_the_site_gets_what_is_noted_and_no_proposal(arch):  # noqa: F811
    conn = arch[2]
    conn.executemany("INSERT OR IGNORE INTO visits (video_id, country, kind) VALUES (?, 'JP', 'stream')", [(12,), (13,)])
    title(conn, 13, "Ramen in Kyoto")
    conn.execute("INSERT INTO towns VALUES (12, 'JP', 'Osaka', 34.69, 135.5, '')")
    assert places.build(conn)["towns"] == [["JP", "Osaka", 34.69, 135.5, [12]]]
    assert "towns" not in places.build(conn, {12}), "a town waits like its country"
    conn.execute("UPDATE videos SET off_site=1 WHERE id=12")
    assert "towns" not in places.build(conn)


def everywhere(arch, word):  # noqa: F811
    """The files of the site that hold a word, after an export."""
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    return sorted(str(p.relative_to(root / "site")) for p in (root / "site").rglob("*") if p.is_file()
                  and "vendor" not in p.parts and word in str(p.name) + p.read_bytes().decode("utf-8", "replace"))


@pytest.mark.parametrize("hide, why", [
    ("INSERT INTO blocked_words (word) VALUES ('osaka')", "word"),
    (None, "place")])
def test_a_town_that_is_hidden_after_it_was_confirmed_leaves_every_file(desk, arch, hide, why):  # noqa: F811
    root, cfg, conn = arch
    chapter(conn, 13, "Osaka by night" if why == "word" else "Lanterns")
    conn.commit()
    answer(desk, days(11, 14), ["JP"], town("Osaka", "JP", yid(12), yid(13)), town("Kyoto", "JP", yid(12)))
    assert {"data/places.json", "data/country/JP.json"} <= set(everywhere(arch, "Osaka"))
    if hide:
        conn.execute(hide)
        conn.commit()
    else:
        (root / nights.FILE).parent.mkdir(parents=True, exist_ok=True)
        (root / nights.FILE).write_text("[[places]]\nlat = 34.69\nlng = 135.5\nradius_km = 3\n", encoding="utf-8")
        nights.refresh(conn, root)
    assert export.diary_pending(conn, root / "site", 0, cfg), "`update` notices it by itself"
    left = set(everywhere(arch, "Osaka"))                    # this writes the site
    # what strangers wrote about a whole country may name any town: a restaurant in Pointe Noire is called so
    told = {f"data/guide/{p.name}" for p in (root / "site/data/guide").glob("*.json") if "Osaka" not in json.dumps(json.loads(p.read_text(encoding="utf-8")).get("towns", []))}
    assert left <= told and "data/guide/JP.json" in told and "data/places.json" in everywhere(arch, "Kyoto")
    assert not [k for k in sights.towns(conn) if k[2] == "Osaka"], "and no picture is asked for or shown for it"
    assert not frames.spots(conn).get(13)
    shut = {t["name"]: t.get("shut") for t in desk.where.stay(yid(11))["towns"]}
    assert shut == {"Osaka": why, "Kyoto": None}
    assert [t.get("shut") for t in desk.where.towns({"videos": [yid(12)], "code": "JP", "name": "Osaka"})["meant"]] == [why]


# --- in a real browser ------------------------------------------------------------------------------

@pytest.mark.browser
def test_towns_are_ticked_added_and_taken_along_by_one_press(page, open_desk):  # noqa: F811
    conn = sqlite3.connect(open_desk / "archive.db")
    title(conn, 12, "Ramen in Osaka")
    chapter(conn, 13, "Arriving in Kyoto")
    title(conn, 14, "Is this Tainan?")
    conn.commit()
    page.reload()
    head(page, "Was this Japan?")
    page.fill("#my-name", "Ana")
    page.click("#press-change")
    chips = page.locator("#change .chip")
    assert chips.all_inner_texts() == ["Osaka\n\u00d7"] and page.get_by_role("button", name="Add Kyoto, a guess").is_visible(), "one name of a chapter is only a guess"
    readable(page)
    conn.execute("INSERT INTO blocked_words (word) VALUES ('osaka')")
    conn.commit()
    page.reload()
    head(page, "Was this Japan?")
    page.click("#press-change")
    assert "a blocked word" in page.locator("#change .towns li").first.inner_text(), "why it is on no page stands there as text"
    page.get_by_label("Another town in Japan").fill("nowhere at all")
    page.click("#change-save")
    refused(page, "towns", "no such town in the list of Japan")
    page.get_by_label("Another town in Japan").fill("nagoya")
    page.get_by_label("Another town in Japan").press("Enter")
    page.locator("#change .chip", has_text="Nagoya").wait_for()
    page.get_by_role("button", name="Take Osaka out").click()
    assert [c.split("\n")[0] for c in chips.all_inner_texts()] == ["Nagoya"]
    page.click("#change-save")
    heard(page, "Japan: 4 streams.")
    head(page, "Was this Taiwan?")
    assert noted(conn) == {(n, "Nagoya") for n in range(11, 15)}
    assert_clean(page)


@pytest.mark.browser
def test_a_stay_confirmed_before_is_asked_for_its_towns(page, open_desk):  # noqa: F811
    before = admin.Desk(open_desk)
    right(before, days(11, 14), "JP")
    right(before, days(15, 20), "TW")
    before.townless.put({"videos": [yid(11)], "town": {k: v for k, v in town("Osaka", "JP").items() if k != "videos"}, "who": "Ana"})
    conn = sqlite3.connect(open_desk / "archive.db")
    conn.execute("DELETE FROM checks WHERE point='towns'")
    conn.commit()
    (open_desk / "data/checks/towns.toml").replace(open_desk / "data/checks/towns.before")
    before.close()
    page.goto(page.url.split("#")[0] + "#check/town")
    page.reload()
    head(page, "Was this Osaka?", "Towns nobody checked", "Such a town is on the site already.")
    page.fill("#my-name", "Ben")
    page.click("#press-right")
    heard(page, "Japan: 4 streams.")
    assert "Ben" in (open_desk / "data/checks/towns.toml").read_text(encoding="utf-8")
    assert_clean(page)
