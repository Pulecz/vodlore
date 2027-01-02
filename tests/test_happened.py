"""What the local model says happened in a stream (T-116, D-160): kept for the desk, never on the site."""

import json
import threading

import pytest

from tests.helpers import A, B, write_srt
from tests.test_admin import arch, desk, files  # noqa: F401  (fixtures)
from tests.test_browser import assert_clean, browser, page  # noqa: F401  (fixtures)
from tests.test_desk import desk as open_desk  # noqa: F401  (fixture: the desk in a browser)
from vodlore import archive, cli, db, export, happened, indexer, translate
from vodlore.door import Refused

SECRET = "checks into the Zebrahotel"
EVERY = 75              # seconds between two sentences: 44 of them make one question


class Fake:
    """Answers question n with `say(n, text)`: an object, or raw text. Waits for `go` when it has one."""
    name = "fake"

    def __init__(self, say, go=None):
        self.say, self.go, self.asked = say, go, []

    def chat(self, system, text, most, form=None):
        self.asked.append(text)
        if self.go:
            assert self.go.wait(20)
        got = self.say(len(self.asked), text)
        if isinstance(got, Exception):
            raise got
        return got if isinstance(got, str) or got is None else json.dumps(got)


def says(happened=(), challenges=()):
    return {"happened": [{"line": n, "what": what} for n, what in happened],
            "challenges": [{"line": n, "what": what, "status": status} for n, what, status in challenges]}


def talk(root, yid=A, lines=90):
    """A stream of words: line n at second (n - 1) * EVERY."""
    write_srt(root / f"data/subs/{yid}.en.srt", [(i * EVERY, f"sentence number {i + 1} about a bridge") for i in range(lines)])
    conn = db.connect(root / "archive.db")
    conn.execute("UPDATE videos SET index_dirty=1, duration=?, subs_status='fetched', subs_path=? WHERE youtube_id=?", (lines * EVERY, f"data/subs/{yid}.en.srt", yid))
    conn.commit()
    indexer.index(conn, archive.load_config(root / archive.CONFIG_NAME), root)
    return conn


def vid_of(conn, yid=A):
    return conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()[0]


def read(conn, model, yid=A):
    return happened.read_one(conn, vid_of(conn, yid), "1 x", model)


def shown(conn, used=()):
    return [(e["t"], e["kind"], e["what"]) for e in happened.lines(conn, vid_of(conn), used)]


# --- the question and the answer ---------------------------------------------------------------------

def test_a_long_stream_is_asked_in_parts_and_every_word_once(arch):  # noqa: F811
    conn = talk(arch)
    fake = Fake(lambda n, text: says([(2, f"Thing {n} happens")]))
    assert read(conn, fake) == (2, 0) and len(fake.asked) == 2, "the last two sentences are too few for a question"
    first, second = (q.splitlines() for q in fake.asked)
    assert first[0].startswith("Title: ") and first[1].startswith("1\tsentence number 1 ") and len(first) == 45
    assert second[1].startswith("1\tsentence number 45 ")
    assert shown(conn) == [(EVERY, "happened", "Thing 1 happens"), (45 * EVERY, "happened", "Thing 2 happens")]
    assert happened.lines(conn, vid_of(conn))[0]["said"] == "sentence number 2 about a bridge sentence number 3 about a bridge"


def test_who_talks_fast_is_asked_in_smaller_parts():
    lines = [(i * 10, "word " * 28) for i in range(330)]             # 55 minutes, 9,240 words
    got = happened.parts(lines)
    assert [len(p) for p in got] == [214, 116] and sum(got, []) == lines


def test_lines_end_at_a_pause_and_leave_sounds_out():
    words = [(0, "so"), (0.4, "here"), (3, "[Music]"), (9, "we"), (9.2, "are")] + [(20 + i / 10, f"w{i}") for i in range(30)]
    got = happened.sentences(words)
    assert got[:2] == [(0, "so here"), (9, "we are")] and [len(x.split()) for _, x in got[2:]] == [28, 2]


@pytest.mark.parametrize("text", ["", "no JSON", "[]", '{"happened": []}', '{"happened": [{"line": 1}], "challenges": []}', '{"happened": 5, "challenges": []}'])
def test_an_answer_that_can_not_be_read_is_none(text):
    assert happened.answer(text, [(0, "a")]) is None


def test_lines_that_do_not_exist_and_empty_ones_are_left_out():
    part = [(10, "one"), (20, "two")]
    got = happened.answer(json.dumps(says([(0, "no"), (3, "no"), (2, "  "), (2, "Eats\n  a\u0007 fish")], [(1, "Eat ten", "done"), (1, "Eat ten", "perhaps")])), part)
    assert got == [(20, "happened", "Eats a fish", "", "two"), (10, "challenges", "Eat ten", "done", "one two")]


def test_a_part_without_an_answer_is_counted_and_the_rest_kept(arch):  # noqa: F811
    conn = talk(arch)
    assert read(conn, Fake(lambda n, _: None if n == 1 else says([(1, "A dog arrives")]))) == (1, 1)
    assert shown(conn) == [(44 * EVERY, "happened", "A dog arrives")]


def test_what_was_kept_stays_when_the_model_fails(arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(1, f"Thing {n}")])))
    before = shown(conn)
    with pytest.raises(translate.ModelError):
        read(conn, Fake(lambda n, _: translate.ModelError("gone") if n == 2 else says([(3, "Another")])))
    assert happened.read_one(conn, vid_of(conn), "1 x", Fake(lambda n, _: says([(3, "Another")])), stop=lambda: True) is None
    assert shown(conn) == before


# --- what the desk shows ------------------------------------------------------------------------------

def test_a_refused_line_stays_away_also_when_the_stream_is_read_again(desk, arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(5, "The bridge is closed")]) if n == 1 else says()))
    line = desk.happened.of(A)["lines"][0]
    assert desk.happened.refuse({"video": A, **{k: line[k] for k in ("t", "kind", "what")}})["lines"] == []
    read(conn, Fake(lambda n, _: says([(5, "A closed bridge"), (20, "A horse")], [(5, "Cross it", "open")]) if n == 1 else says()))
    assert [x[2] for x in shown(conn)] == ["Cross it", "A horse"], "another kind at the same second is another thing"
    assert [e["what"] for e in desk.happened.refuse({"video": A, "t": line["t"], "kind": "happened", "what": line["what"], "back": True})["lines"]] == ["Cross it", "The bridge is closed", "A horse"]
    with pytest.raises(Refused):
        desk.happened.refuse({"video": A, "t": 5, "kind": "happened", "what": "never said"})


def test_the_same_thing_told_again_is_one_line(arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(2, "The old suspension bridge is closed"), (9, "A suspension bridge is closed today"), (30, "They find a dog")]) if n == 1 else says()))
    got = happened.lines(conn, vid_of(conn))
    assert [(e["what"], [a["t"] for a in e["also"]]) for e in got] == [("The old suspension bridge is closed", [8 * EVERY]), ("They find a dog", [])]


def test_minutes_that_are_taken_out_are_not_shown(arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(2, "In the cut"), (10, "In the hotel"), (30, "Outside")]) if n == 1 else says()))
    conn.execute("UPDATE videos SET cuts=?, held=? WHERE youtube_id=?", (json.dumps([[EVERY - 5, EVERY + 5]]), json.dumps({"spans": [[9 * EVERY, 10 * EVERY]]}), A))
    assert [x[2] for x in shown(conn)] == ["Outside"]


def test_a_moment_uses_its_line_up_and_undo_brings_it_back(desk, arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(5, "A horse arrives")], [(5, "Ride it", "done")]) if n == 1 else says()))
    now = desk.streams_page.stream(A)
    r = desk.streams_page.moment({"video": A, "mark": now["mark"], "t": "0:05:01", "title": "A horse"})
    assert [e["kind"] for e in desk.happened.of(A)["lines"]] == ["challenges"]
    c = desk.counting.challenge({"trip": "trip1", "title": "Ride it", "status": "done", "link": f"https://youtu.be/{A}?t=300"})
    assert desk.happened.of(A)["lines"] == []
    desk.undo({"ids": [c["saved"], r["saved"]]})
    assert len(desk.happened.of(A)["lines"]) == 2


def test_the_desk_reads_one_stream_at_a_time(desk, arch):  # noqa: F811
    talk(arch).close()
    talk(arch, B).close()
    go = threading.Event()
    desk.happened.model = fake = Fake(lambda n, _: says([(1, "A dog arrives")]), go)
    before = desk.happened.of(A)
    assert (before["read"], before["runs"], before["words"], before["minutes"]) == (None, False, True, 1)
    assert desk.happened.start({"video": A})["runs"]
    assert (desk.happened.of(B)["runs"], desk.happened.of(B)["other"]) == (False, True)
    for yid in (A, B):
        with pytest.raises(Refused):
            desk.happened.start({"video": yid})
    go.set()
    desk.happened.thread.join(20)
    after = desk.happened.of(A)
    assert after["read"] and not after["runs"] and not after["old"] and len(after["lines"]) == 1 and len(fake.asked) == 2
    talk(arch, A, 80).close()
    assert desk.happened.of(A)["old"], "other captions came"


@pytest.mark.parametrize("lines", [90, 44])                   # two questions, one question
def test_closing_the_desk_keeps_nothing_of_a_half_read_stream(desk, arch, lines):  # noqa: F811
    talk(arch, A, lines).close()
    asked, go = threading.Event(), threading.Event()
    desk.happened.model = fake = Fake(lambda n, _: says([(1, "A dog arrives")]), go)
    fake.asked = type("Asked", (list,), {"append": lambda self, x: (list.append(self, x), asked.set())})()
    desk.happened.start({"video": A})
    assert asked.wait(20)
    desk.happened.close()
    go.set()
    desk.happened.thread.join(20)
    assert len(fake.asked) == 1 and desk.happened.of(A)["read"] is None and desk.happened.of(A)["lines"] == []


def test_a_model_that_is_not_there_is_said(desk, arch):  # noqa: F811
    talk(arch).close()
    desk.happened.model = Fake(lambda *_: translate.ModelError("is ollama running?"))
    desk.happened.start({"video": A})
    desk.happened.thread.join(20)
    got = desk.happened.of(A)
    assert got["failed"] == "is ollama running?" and got["read"] is None and got["lines"] == [] and desk.happened.of(B)["failed"] is None


@pytest.mark.parametrize("asked", [{"video": "nothinghere"}, {"video": 5}, {}])
def test_only_a_stream_with_words_is_read(desk, asked):  # noqa: F811
    with pytest.raises(Refused):
        desk.happened.start(asked)
    assert desk.happened.thread is None


# --- the command, and the site -------------------------------------------------------------------------

def test_the_command_reads_the_newest_first_and_goes_on(arch, monkeypatch, capsys):  # noqa: F811
    talk(arch).close()
    talk(arch, B).close()
    fake = Fake(lambda n, _: says([(1, "A dog arrives")]))
    monkeypatch.setattr(happened, "Model", lambda url, name: fake)

    def run(*args):
        with pytest.raises(SystemExit) as e:
            cli.main(["-C", str(arch), "read", *args])
        return e.value.code, " ".join(capsys.readouterr().out.split())
    code, _ = run()
    assert "are not read" in code and "--limit" in code and fake.asked == []
    code, out = run("--limit", "1")
    assert code is None and B in out and A not in out and "1 stream(s) read" in out
    code, out = run("--limit", "1")
    assert code is None and A in out and B not in out
    assert "no such stream" in run("nothinghere")[0]
    asked = len(fake.asked)
    assert A in run(A)[1] and len(fake.asked) == asked + 2, "a stream that is named is read again"


def test_no_line_of_it_is_in_any_file_of_the_site(arch):  # noqa: F811
    conn = talk(arch)
    read(conn, Fake(lambda n, _: says([(1, f"Streamer {SECRET}")], [(2, f"Leave {SECRET}", "open")])))
    conn.execute("UPDATE videos SET export_dirty=1")
    conn.commit()
    export.export(conn, archive.load_config(arch / archive.CONFIG_NAME), arch)
    pages = [p for p in (arch / "site").rglob("*") if p.is_file()]
    assert len(pages) > 20 and any(b"bridge" in p.read_bytes() for p in pages), "the words of the stream are there"
    assert [p.name for p in pages if b"Zebrahotel" in p.read_bytes()] == []


# --- in a real browser ---------------------------------------------------------------------------------

@pytest.mark.browser
def test_a_line_becomes_a_moment_and_a_challenge(page, open_desk):  # noqa: F811
    root, reading = open_desk["root"], open_desk["server"].desk.happened
    talk(root).close()
    before, go = files(root), threading.Event()
    reading.model = Fake(lambda n, _: says([(5, "A horse <b>arrives</b>"), (20, "It rains")], [(9, "Ride the horse", "open")]) if n == 1 else says(), go)
    page.goto(open_desk["url"] + f"#streams/{A}")
    page.get_by_role("button", name="Read this stream").click()
    page.wait_for_function("() => document.getElementById('events-said').textContent.startsWith('The model is reading')")
    go.set()
    page.locator("#events > li").first.wait_for()
    assert page.locator("#events > li").count() == 3
    page.get_by_role("textbox", name="Name, at 0:05:00").fill("A horse")
    page.get_by_role("button", name="Make a moment: A horse").click()
    page.wait_for_function("() => document.getElementById('said').textContent.includes('A moment: A horse')")
    assert page.locator("#events > li").count() == 2 and 'title = "A horse"' in (root / "data/diary/moments.toml").read_text()
    page.get_by_role("combobox", name="How it went").select_option("done")
    page.get_by_role("button", name="Make a challenge: Ride the horse").click()
    page.wait_for_function("() => document.getElementById('checks').textContent.includes('done Ride the horse')")
    assert 'status = "done"' in (root / "data/diary/trips.toml").read_text()
    page.locator("#said").get_by_role("button", name="Undo").click()
    page.wait_for_function("() => document.querySelectorAll('#events > li').length === 2")
    page.get_by_role("button", name="No: It rains").click()
    page.wait_for_function("() => document.querySelectorAll('#events > li').length === 1")
    page.reload()
    page.locator("#events > li").first.wait_for()
    assert page.locator("#events > li").count() == 1 and page.get_by_role("button", name="Read it again").is_visible()
    changed = {p for p, text in files(root).items() if before.get(p) != text}
    assert changed == {"data/diary/moments.toml"}
    assert_clean(page)


@pytest.mark.browser
def test_the_panel_is_readable_for_everybody(page, open_desk):  # noqa: F811
    from tests.test_desk import AXE, RULES
    conn = talk(open_desk["root"])
    read(conn, Fake(lambda n, _: says([(5, "The old suspension bridge is closed " + "and long " * 15), (20, "A suspension bridge is closed")], [(9, "Ride the horse", "open")])))
    page.goto(open_desk["url"] + f"#streams/{A}")
    page.locator("#events > li").first.wait_for()
    text = page.inner_text("#one-events")
    assert "null" not in text and "Told again at" in text and text.count('"... sentence number') == page.locator("#events > li").count()
    for scheme in ("dark", "light"):
        page.emulate_media(color_scheme=scheme)
        page.set_viewport_size({"width": 390, "height": 800})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        page.set_viewport_size({"width": 1280, "height": 800})
        page.evaluate(AXE.read_text(encoding="utf-8"))
        found = page.evaluate("(tags) => axe.run(document, { runOnly: tags }).then((r) => r.violations.map((v) => [v.id, v.nodes.map((n) => n.target.join(' '))]))", RULES)
        assert found == [], scheme
