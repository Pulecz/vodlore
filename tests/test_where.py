"""The desk's page "Where" (T-114, D-160): stays confirmed, cut and corrected, each as one change that is
taken back byte for byte."""

import threading

import pytest

from tests.helpers import give_pictures, tick_all
from tests.test_admin import files
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_stays import arch, chapter  # noqa: F401  (fixture: ten days in Japan, Taiwan, and at home)
from vodlore import admin, checks, edits, places, where
from vodlore.door import Refused


def yid(day):
    return f"day{day:08d}"


def days(a, b):
    return [yid(d) for d in range(a, b + 1)]


@pytest.fixture
def desk(arch):  # noqa: F811
    root, _, conn = arch
    conn.commit()
    d = admin.Desk(root)
    yield d
    d.close()


def rows(said):
    return [(s["code"], s["from"][-2:], s["to"][-2:], s["state"]) for s in said["stays"]]


def right(desk, videos, *codes, who="Ana"):
    return desk.where.right({"videos": videos, "codes": [[c.rstrip("*"), c.endswith("*")] for c in codes], "who": who})


def visits(root):
    return {y: "".join(sorted(c + ("*" if k == "transit" else "") for c, k in codes.items())) for y, codes in places.read(root)[0].items()}


def test_a_stay_is_confirmed_with_a_name_and_taken_back(desk, arch):  # noqa: F811
    root, _, conn = arch
    before = files(root)
    said = desk.where.list()
    assert rows(said)[0] == ("JP", "11", "14", "clear") and said["checked"] == 0 and said["all"] == 10 and said["until"] == "2024-05-11"
    said = right(desk, days(11, 14), "JP")
    assert rows(said)[0] == ("JP", "11", "14", "checked") and said["checked"] == 4 and said["until"] == "2024-05-15" and said["who"] == "Ana"
    assert visits(root) == dict.fromkeys(days(11, 14), "JP")
    text = checks.path_of(root, "countries").read_text(encoding="utf-8")
    assert text.startswith(checks.first("countries")) and '"day00000012" = ["' in text and '", "Ana", "JP"]  # 2024-05-12 Food\n' in text
    assert desk.edits.today()[0]["what"] == "Japan: 4 streams, 2024-05-11 to 2024-05-14"
    assert right(desk, days(11, 14), "JP", who="Ben")["saved"] is None, "it was said already"
    desk.undo({"ids": [said["saved"]]})
    assert files(root) == before and rows(desk.where.list())[0][3] == "clear"


def test_a_part_of_a_stay_is_answered_and_the_rest_is_asked_anew(desk, arch):  # noqa: F811
    said = right(desk, days(15, 17), "TW")
    said = right(desk, days(18, 20), "KR")
    assert rows(said) == [("JP", "11", "14", "clear"), ("TW", "15", "17", "checked"), ("KR", "18", "20", "checked")]
    said = right(desk, [yid(12)])
    assert ("", "12", "12", "checked") in rows(said) and yid(12) not in visits(arch[0]), "in no country is an answer, too"


def test_the_name_of_a_chapter_speaks_for_a_stay(desk, arch):  # noqa: F811
    conn = arch[2]
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (12,?,?,?)", [(0, 0, "Good morning"), (1, 65, "The best ramen of Tokyo"), (2, 90, "Japan at night")])
    conn.commit()
    stay = desk.where.stay(yid(12))
    assert [(x["t"], x["text"]) for x in stay["lines"] if x["by"] == "chapter"] == [(65, "The best ramen of Tokyo")], "one for each stream"
    assert [s.get("chapters") for s in stay["streams"]] == [None, [{"code": "JP", "name": "Japan", "n": 2}], None, None]


def test_a_day_at_a_border_and_an_airport(desk, arch):  # noqa: F811
    root = arch[0]
    right(desk, [yid(14)], "JP", "TW")
    right(desk, [yid(13)], "JP", "KR*")
    assert visits(root) == {yid(14): "JPTW", yid(13): "JPKR*"}
    said = right(desk, days(11, 14), "JP")
    assert visits(root) == {yid(11): "JP", yid(12): "JP", yid(13): "JPKR*", yid(14): "JPTW"}, "what is noted of one day stays"
    assert rows(said)[0] == ("JP", "11", "14", "checked")
    right(desk, [yid(14)], "TW")
    assert visits(root)[yid(14)] == "TW", "asked alone, the answer is the whole truth"
    right(desk, days(11, 14), "VN")
    assert visits(root) == {yid(11): "VN", yid(12): "VN", yid(13): "KR*VN", yid(14): "VN"}
    right(desk, [yid(13)], "VN")
    assert visits(root)[yid(13)] == "VN", "also about the airport"


def test_the_file_a_person_wrote_keeps_everything_else(desk, arch):  # noqa: F811
    root, _, conn = arch
    path = root / places.FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    text = ('# my own notes\n\n[[visit]]  # two in one line\ncountry = "KR"\nvideos = ["day00000011", "day00000020"]\n\n'
            '# about the next one\n[[visit]]\ncountry = "TW"\nvideos = [\n  "day00000012",  # rain\n  "day00000016",  # market\n]\n\n'
            '[[reject]]\ncountry = "JP"\nvideos = ["day00000013"]\n')
    path.write_text(text, encoding="utf-8")
    places.apply(conn, root)
    said = right(desk, days(11, 14), "JP")
    now = path.read_text(encoding="utf-8")
    assert now.startswith('# my own notes\n\n[[visit]]  # two in one line\ncountry = "KR"\nvideos = ["day00000020"]\n\n# about the next one\n[[visit]]\n'
                          'country = "TW"\nvideos = [\n  "day00000016",  # market\n]\n')
    assert "[[reject]]" not in now and '  "day00000013",  # 2024-05-13 Rain\n' in now
    assert visits(root) == {**dict.fromkeys(days(11, 14), "JP"), yid(20): "KR", yid(16): "TW"}
    desk.undo({"ids": [said["saved"]]})
    assert path.read_text(encoding="utf-8") == text


def test_a_long_file_comes_back_byte_for_byte_too(desk, arch, monkeypatch):  # noqa: F811
    monkeypatch.setattr(edits, "LONG", 100)
    root = arch[0]
    right(desk, days(11, 14), "JP")
    first = files(root)
    said = right(desk, days(13, 18), "TW")
    assert all(isinstance(f["before"], list) for f in desk.edits.log()[-1]["files"])
    desk.undo({"ids": [said["saved"]]})
    assert files(root) == first
    said, later = right(desk, days(15, 16), "TW"), right(desk, days(17, 18), "KR")
    desk.undo({"ids": [said["saved"]]})
    assert visits(root) == {**dict.fromkeys(days(11, 14), "JP"), **dict.fromkeys(days(17, 18), "KR")}, "taken back below a newer one"
    desk.undo({"ids": [later["saved"]]})
    assert set(checks.parse(checks.path_of(root, "countries").read_text())) == set(days(11, 14))


def test_hundreds_of_stays_push_nothing_out_of_the_log(desk, arch, monkeypatch):  # noqa: F811
    monkeypatch.setattr(edits, "KEEP", 3)
    desk.edits.make("a title", [("title", "data/overrides.toml", [], [{"video": yid(11), "title": "Another"}])])
    for d in range(11, 17):
        right(desk, [yid(d)], "JP")
    assert [i["what"].split(":")[0] for i in desk.edits.log()] == ["a title", "Japan", "Japan", "Japan"]


def test_what_is_not_known_is_left_for_later(desk):
    assert rows(desk.where.aside({"video": yid(11)}))[0][3] == "aside"
    assert rows(desk.where.aside({"video": yid(11), "aside": False}))[0][3] == "clear"


def test_a_stay_shows_what_speaks_for_it(desk, arch):  # noqa: F811
    root, _, conn = arch
    conn.execute("INSERT INTO read_where VALUES (18, 'KR', '', 'sure', 65, 'when I go to Taiwan again', 'x', 'm')")
    conn.execute("INSERT INTO read_where VALUES (20, 'KR', '', 'guess', 5, 'hello chat', 'x', 'm')")
    conn.commit()
    s = desk.where.stay(yid(19))
    assert (s["code"], s["streams"][0]["video"]) == ("KR", yid(18)) and s["streams"][0]["read"] == {"code": "KR", "name": "South Korea", "how": "sure"}
    assert [(x["video"], x["t"], x["by"]) for x in s["lines"] if x["code"] == "KR"] == [(yid(18), 65, "read")], "a guess speaks for nothing"
    s = desk.where.stay(yid(12))
    assert s["streams"][0]["title_says"] == ["JP"] and any("tokyo" in x["text"].lower() and x["by"] == "said" for x in s["lines"])
    tick_all(conn, root, but=[yid(d) for d in range(12, 21)])
    conn.execute("INSERT INTO visits VALUES (11, 'VN', 'stream')")
    conn.commit()
    assert desk.where.stay(yid(11))["streams"][0]["tick"]["holds"] is False, "the country changed since"


@pytest.mark.parametrize("asked", [{"videos": []}, {"videos": ["day00000099"]}, {"videos": "day00000011"}, {"codes": [["XX", False]]}, {"codes": ["JP"]}, {"codes": [["JP", 1]]}, {"who": " "}, {"who": "x" * 41}, {"who": None}])
def test_an_answer_that_is_none_writes_nothing(desk, arch, asked):  # noqa: F811
    before = files(arch[0])
    with pytest.raises(Refused):
        desk.where.right({"videos": [yid(11)], "codes": [["JP", False]], "who": "Ana"} | asked)
    assert files(arch[0]) == before


def test_no_program_writes_about_a_checked_stream(desk, arch, capsys):  # noqa: F811
    root, _, conn = arch
    right(desk, [yid(11)], "KR")
    places.confirm_flags(conn, root)
    assert visits(root)[yid(11)] == "KR" and visits(root)[yid(14)] == "JP", "the flag in its title says Japan"


def test_a_page_of_a_stream_that_is_not_there(desk):
    with pytest.raises(Refused):
        desk.where.stay("nothinghere")
    assert where._spread(list(range(10)), 3) == [0, 3, 6]


def test_a_stream_is_found_by_title_date_id_and_link(desk, arch):  # noqa: F811
    _, _, conn = arch

    def found(q):
        return [r["video"] for r in desk.where.find({"q": q})["list"]]
    assert found("taiwan LAST") == [yid(15)] and found("2024-05-13") == [yid(13)], "every word of the title in any order, and the date"
    assert found("DAY00000018") == [yid(18)] == found(f"https://www.youtube.com/watch?v={yid(18)}&t=65") == found(f"youtu.be/{yid(18)}?t=1h")
    assert found("") == found("  ") == found("nothing at all") == [] and desk.where.find({}) == {"of": 0, "list": []}
    right(desk, [yid(18)], "KR", "JP*")
    (row,) = desk.where.find({"q": yid(18)})["list"]
    assert row == {"video": yid(18), "title": "Home", "date": "2024-05-18", "noted": "JP* KR", "checked": True}
    conn.execute("UPDATE videos SET stream_date=NULL WHERE id=13")
    conn.execute("UPDATE videos SET off_site=1 WHERE id=14")
    conn.commit()
    assert found("2024") == [yid(d) for d in (20, 19, 18, 17, 16, 15, 12, 11)], "the newest first; one without a date and one off the site lie in no stay"
    assert found(yid(13)) == found(yid(14)) == []


def test_a_long_answer_says_how_many_there_are(desk, monkeypatch):
    monkeypatch.setattr(where, "FOUND", 3)
    said = desk.where.find({"q": "2024-05"})
    assert said["of"] == 10 and [r["video"] for r in said["list"]] == [yid(20), yid(19), yid(18)]


# --- in a real browser ------------------------------------------------------------------------------

@pytest.fixture
def open_desk(arch, page):  # noqa: F811
    root, _, conn = arch
    conn.commit()
    give_pictures(root, yid(11))
    server = admin.Server(root)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    page.goto(server.address)
    page.wait_for_function("() => document.getElementById('title').textContent !== '\\u2026'")
    page.get_by_role("link", name="Where", exact=True).click()
    page.wait_for_selector("#stay-right")
    yield root
    server.shutdown()
    server.server_close()
    server.desk.close()


def head(page, name, *more):  # noqa: F811
    page.wait_for_function("([n, more]) => { const s = document.getElementById('stay'); return s?.querySelector('h2').textContent === n && more.every((m) => s.textContent.includes(m)); }", arg=[name, list(more)])


def heard(page, text):  # noqa: F811
    page.wait_for_function("(t) => { const s = document.getElementById('said'); return !s.hidden && s.textContent.includes(t); }", arg=text)


def readable(page):  # noqa: F811
    """In both colours, on a phone and on a screen; the rules are those of the whole desk."""
    from tests.test_desk import AXE, RULES
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        page.set_viewport_size({"width": 390, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        page.set_viewport_size({"width": 1280, "height": 800})
        page.evaluate(AXE.read_text(encoding="utf-8"))
        found = page.evaluate("(tags) => axe.run(document, { runOnly: tags }).then((r) => r.violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(' '))]))", RULES)
        assert found == [], scheme


def refused(page, name, text):  # noqa: F811
    """The desk said no to this one request, and nothing else failed so far; the gate looks at the rest."""
    heard(page, text)
    assert len(page.log["failed"]) == len(page.log["console"]) == 1
    assert page.log["failed"].pop().startswith("422 ") and f"/{name} Failed to load resource" in page.log["console"].pop()


@pytest.mark.browser
def test_the_oldest_stay_comes_first_and_keys_are_enough(page, open_desk):  # noqa: F811
    root = open_desk
    before = files(root)
    head(page, "Japan", "11 May 2024 to 14 May 2024", "4 streams")
    assert page.locator("#stay-pictures img").count() == 1 and page.locator("#stretch span").count() == 2
    page.fill("#stay-who", "Ana")
    page.locator("#stay-right").focus()
    page.keyboard.press("r")
    heard(page, "Japan: 4 streams.")
    head(page, "Taiwan", "15 May 2024 to 20 May 2024")
    assert page.input_value("#stay-who") == "Ana" and visits(root) == dict.fromkeys(days(11, 14), "JP")
    page.get_by_text("Everything before 15 May 2024 is checked").wait_for()
    page.keyboard.press("u")
    heard(page, "Taken back.")
    head(page, "Japan", "4 streams")
    assert files(root) == before
    page.keyboard.press("d")
    heard(page, "Left for later")
    head(page, "Taiwan")
    page.locator("#stay-keys").uncheck()
    page.locator("#stay-right").focus()
    page.keyboard.press("r")
    page.locator("#stay-keys").check()
    assert visits(root) == {}, "the keys are off"
    assert_clean(page)


@pytest.mark.browser
def test_a_stay_is_cut_and_the_rest_gets_another_country(page, open_desk):  # noqa: F811
    root = open_desk
    page.goto(page.url.split("#")[0] + f"#where/{yid(16)}")
    head(page, "Taiwan", "6 streams")
    page.locator(f"#cut-{yid(18)}").click()
    head(page, "Taiwan", "3 streams of 6", "15 May 2024 to 17 May 2024")
    page.click("#stay-right")
    heard(page, "Taiwan: 3 streams.")
    head(page, "Taiwan", "18 May 2024 to 20 May 2024")
    page.fill("#stay-country", "south korea")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="It was: South Korea").click()
    heard(page, "South Korea: 3 streams.")
    head(page, "Japan")
    page.locator(f"#only-{yid(14)}").click()
    page.fill("#stay-country", "Taiwan")
    page.click("#stay-second")
    page.locator("#airport-TW").check()
    page.get_by_role("button", name="It was: Japan and Taiwan (airport)").click()
    heard(page, "Japan and Taiwan: 1 stream.")
    head(page, "Japan", "11 May 2024 to 13 May 2024")
    assert visits(root) == {**dict.fromkeys(days(15, 17), "TW"), **dict.fromkeys(days(18, 20), "KR"), yid(14): "JPTW*"}
    page.fill("#stay-country", "Atlantis")
    page.click("#stay-instead")
    heard(page, "is not in the list of countries")
    assert_clean(page)


@pytest.mark.browser
def test_the_goal_the_own_count_and_a_country_that_was_missing(page, arch, open_desk):  # noqa: F811
    root, _, conn = arch
    chapter(conn, 13, "Rain", "The Vatican in one hour")
    chapter(conn, 16, "Thinking of Peru")
    conn.commit()
    page.reload()
    box = page.locator("#how-many")
    box.get_by_text("0 on the site, 2 with every stay on this page").wait_for()
    page.fill("#goal-n", "100")
    page.click("#goal-save")
    heard(page, "The goal is saved.")
    page.fill("#own-n", "5")
    page.fill("#own-link", "nonsense")
    page.click("#own-save")
    heard(page, "Paste the YouTube link")
    assert page.input_value("#own-n") == "5", "what was typed stays"
    page.log["console"].clear()                                # the refusal is a 422, and meant
    page.log["failed"].clear()
    page.fill("#own-link", f"https://youtu.be/{yid(18)}?t=65")
    page.click("#own-save")
    heard(page, "The count is saved.")
    box.get_by_text("it was 5 on 18 May 2024. So 3 countries are still to be found.").wait_for()
    page.fill("#stay-who", "Ana")
    box.get_by_role("button", name="Vatican: was there, and in Japan").click()
    heard(page, "Vatican is noted.")
    assert visits(root) == {yid(13): "JPVA"}
    box.get_by_role("button", name="Peru: was not there").click()
    heard(page, "Peru is not asked again.")
    assert page.locator("#lost").count() == 0
    page.locator("#said button").click()
    box.get_by_role("button", name="Peru: was not there").wait_for()
    assert_clean(page)


@pytest.mark.browser
def test_one_stream_is_found_and_gets_a_second_country(page, open_desk):  # noqa: F811
    root = open_desk
    page.fill("#where-find", "market")
    page.locator("#where-found").get_by_role("link", name="Night market").click()
    head(page, "Taiwan", "16 May 2024, 1 stream of ")
    assert page.url.endswith(f"#where/{yid(16)}") and page.evaluate("document.activeElement.id") == "stay-country"
    assert page.input_value("#where-find") == "market", "what was searched stays"
    page.keyboard.type("Japan")
    page.click("#stay-second")
    page.get_by_role("button", name="It was: Taiwan and Japan").click()
    heard(page, "1 stream")
    assert visits(root) == {yid(16): "JPTW"}, "only this one"
    page.fill("#where-find", yid(18))
    page.locator("#where-found", has_text="Home").wait_for()
    page.locator("#where-find").press("Enter")
    page.wait_for_function("() => document.activeElement.id === 'stay-country' && document.getElementById('stay').textContent.includes('18 May 2024')")
    page.click("#stay-whole")
    assert page.locator("#stay-whole").count() == 0, "the whole stay again"
    page.fill("#where-find", "nowhere at all")
    page.get_by_text("No stream with a date has that").wait_for()
    readable(page)
    assert_clean(page)


@pytest.mark.browser
def test_an_answer_that_comes_late_is_thrown_away(page, open_desk):  # noqa: F811
    held = []
    page.route("**/find?q=tai", lambda r: held.append(r))        # Playwright can not take the method itself
    with page.expect_request("**/find?q=tai"):
        page.fill("#where-find", "tai")
    page.fill("#where-find", "home")
    found = page.locator("#where-found")
    found.get_by_role("link", name="Home").wait_for()
    with page.expect_response("**/find?q=tai"):
        held[0].continue_()
    page.evaluate("ask(\"find?q=home\").then((r) => r.of)")          # a round trip: the late one was read before it
    assert found.get_by_role("link").all_inner_texts() == ["Home"]


@pytest.mark.browser
def test_the_page_is_readable_for_everybody(page, open_desk):  # noqa: F811
    from tests.test_desk import AXE, RULES
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.evaluate("document.documentElement.scrollWidth") <= width, width
        page.evaluate(AXE.read_text(encoding="utf-8"))
        found = page.evaluate("(tags) => axe.run(document, { runOnly: tags }).then((r) => r.violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(' '))]))", RULES)
        assert found == [], scheme
