"""stays.py and reading.py - where the streamer was, proposed and never written (T-113, D-160)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.helpers import seed_archive, tick_all, write_srt
from vodlore import archive, checks, cli, indexer, places, reading, stays, tokens


@pytest.fixture
def arch(tmp_path):
    """Ten days: Tokyo four days, one of them silent and one talking of another country; Taipei;
    then days at home that talk of the trip. The seed's own three streams are gone."""
    root, cfg, conn = seed_archive(tmp_path)
    for table, key in (("videos", "id"), ("tokens", "video_id"), ("postings", "video_id"), ("chapters", "video_id")):
        conn.execute(f"DELETE FROM {table} WHERE {key}<10")
    days = [("Walk \U0001F1EF\U0001F1F5", "we are in Tokyo today"), ("Food", "ramen"), ("Rain", "in Korea it rains more than in Tokyo"), ("Station \U0001F1EF\U0001F1F5", "Shibuya"),
            ("Taiwan at last", "welcome to Taipei"), ("Night market", "Taipei Taipei"), ("Lanterns in Taiwan", "Tainan"),
            ("Home", "when I go to Taiwan again I miss Taiwan Taiwan Taiwan"), ("Games", "Taiwan Taiwan Taipei Taiwan"), ("Cooking", "Taiwan is hot")]
    for n, (title, text) in enumerate(days, 11):
        yid = f"day{n:08d}"
        write_srt(root / f"data/subs/{yid}.en.srt", [(60 * i + 5, t) for i, t in enumerate(["hello chat how are you", text, "good night"])])
        conn.execute("INSERT INTO videos (id, youtube_id, title, duration, stream_date, subs_path, subs_status) VALUES (?,?,?,3600,?,?,'fetched')",
                     (n, yid, title, f"2024-05-{n}", f"data/subs/{yid}.en.srt"))
    conn.commit()
    indexer.index(conn, cfg, root)
    yield root, cfg, conn
    conn.close()


def said(found):
    return [(s["code"], s["from"][-2:], s["to"][-2:]) for s in found]


def test_a_silent_day_and_one_that_talks_of_elsewhere_belong_to_the_stay_around_them(arch):
    found = stays.propose(arch[2])
    assert said(found)[0] == ("JP", "11", "14") and found[1]["code"] == "TW"
    assert not any(s["checked"] for s in found) and [v for s in found for v in s["videos"]] == list(range(11, 21)), "every stream once"


def test_a_day_that_talks_of_nothing_else_moves_no_border(arch):
    conn = arch[2]
    (taiwan,) = conn.execute("SELECT id FROM words WHERE word='taiwan'").fetchone()
    conn.execute("INSERT INTO postings VALUES (?, 12, 900)", (taiwan,))
    conn.execute("UPDATE tokens SET n_tokens=2000 WHERE video_id=12")
    assert stays.said(conn)[12]["TW"] == stays.SAID_MOST and said(stays.propose(conn))[0] == ("JP", "11", "14")


def test_what_the_model_read_ends_the_stay_that_only_talk_made_long(arch):
    conn = arch[2]
    assert said(stays.propose(conn))[-1] == ("TW", "15", "20"), "at home everybody talks about the last trip"
    found = stays.propose(conn, read={18: ("likely", ["KR"]), 19: ("guess", ["TW"]), 20: ("sure", ["KR"])})
    assert said(found)[1:] == [("TW", "15", "17"), ("KR", "18", "20")]
    assert "TW" in found[-1]["others"]


def chapter(conn, day, *names):
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(day, i, 60 * i, n) for i, n in enumerate(names)])


def test_see_you_there_is_said_on_the_day_before(arch):
    conn = arch[2]
    chapter(conn, 17, "See you in Brunei!", "Bye, see ya tomorrow in Brunei", "We see Brunei from here")
    assert stays.chapters(conn) == {17: {"BN": 1}}


def test_the_names_of_chapters_turn_the_way_and_prove_nothing(arch):
    conn = arch[2]
    chapter(conn, 18, "Talking about Brunei")
    assert said(stays.propose(conn)) == [("JP", "11", "14"), ("TW", "15", "20")], "one name moves no border"
    chapter(conn, 19, "Landing in Brunei", "Lunch", "The mosque, Brunei", "A \U0001F1E7\U0001F1F3 taxi")
    chapter(conn, 20, "Bruneian food", "Leaving Brunei \u2013 airport", "Brunei by night")
    assert stays.chapters(conn) == {18: {"BN": 1}, 19: {"BN": 3}, 20: {"BN": 3}}
    found = stays.propose(conn)
    assert said(found)[-1][0] == "BN" and said(found)[-1][2] == "20"
    assert not found[-1]["clear"] and found[-1]["says"] == 0, "a person has to look"


def test_chapters_that_name_many_countries_say_little(arch):
    conn = arch[2]
    chapter(conn, 12, "Peru or Chile?", "Kenya", "Brazil", "Norway", "Iceland")
    found, told = stays.evidence(conn)
    assert max(found[12][c] for c in ("PE", "CL", "KE", "BR", "NO", "IS")) < 5 and not told[12]


def test_a_route_outweighs_a_title(arch):
    assert said(stays.propose(arch[2], routes={n: ["KR"] for n in range(11, 15)}))[0] == ("KR", "11", "14")


def test_what_a_person_checked_stands_whatever_speaks_against_it(arch):
    root, _, conn = arch
    chapter(conn, 11, "Japan at last")
    chapter(conn, 13, "Back in Japan", "Japan again")
    places.add(conn, root, "VN", ["day00000012"])
    tick_all(conn, root, but=[f"day{n:08d}" for n in range(11, 21) if n not in (12, 20)])
    found = stays.propose(conn)
    assert said(found)[:3] == [("JP", "11", "11"), ("VN", "12", "12"), ("JP", "13", "14")] and found[1]["checked"] and found[1]["clear"]
    assert said(found)[-1] == ("", "20", "20"), "checked, and in no country"


def test_a_stay_that_little_speaks_for_is_not_clear(arch):
    conn = arch[2]
    conn.execute("UPDATE videos SET title='Walk' WHERE id>10")
    assert not any(s["clear"] for s in stays.propose(conn)), "a few words are no proof"
    japan = {n: ["JP"] for n in range(11, 15)}
    first = stays.propose(conn, routes=japan)[0]
    assert (first["code"], first["says"], first["against"], first["clear"]) == ("JP", 4, 0, True)
    first = stays.propose(conn, routes={**japan, 13: ["JP", "KR"]}, read={12: ("sure", ["TW"])})[0]
    assert (first["says"], first["against"], first["clear"]) == (4, 0, True), "the route names it, too"
    conn.execute("UPDATE videos SET title='Taiwan' WHERE id=12")
    first = stays.propose(conn, routes={n: ["JP"] for n in (11, 13, 14)})[0]
    assert (first["code"], first["says"], first["against"], first["clear"]) == ("JP", 3, 1, False), "one stream says another: a person has to look"


def test_the_lines_that_tell_come_first(arch):
    conn = arch[2]
    text = ["Korea", "a song from Korea", "Korea Korea", "when I go to Korea", "I am in Tokyo"]
    conn.execute("UPDATE tokens SET blob=? WHERE video_id=12", (tokens.encode([(60 * i, w) for i, x in enumerate(text) for w in f"la la la la {x} la la la la".split()]),))
    assert [t // 60 for t, _ in stays.lines(conn, 12, most=2, around=3)] == [3, 4]
    assert all("tokyo" in x.lower() for _, x in stays.lines(conn, 12, codes=["JP"], around=2))
    assert stays.lines(conn, 1, codes=["PE"]) == [] and stays.lines(conn, 999) == []


def test_captions_with_a_sentence_in_one_piece_are_read_word_by_word(arch):
    assert stays.lines(arch[2], 11, ["JP"]) == [(5, "hello chat how are you we are in Tokyo today good night")]


def test_every_word_of_the_list_names_one_country():
    lines = [x for x in stays.LIST.read_text(encoding="utf-8").splitlines() if x and not x.startswith("#")]
    said = [w for x in lines for w in x.split(":")[1].split()]
    assert len(said) == len(set(said)) and {x.split(":")[0] for x in lines} <= set(places.world())
    assert stays.words()["tokyo"] == "JP" and stays.words()["japan"] == "JP" and "turkey" not in stays.words() and "chad" not in stays.words()


class FakeModel:
    """Answers each question with `say(text)`: an object, or raw text."""

    def __init__(self, say):
        fake = self
        self.asked = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.asked.append(body)
                got = say(body["messages"][1]["content"])
                data = json.dumps({"message": {"content": got if isinstance(got, str) else json.dumps(got)}, "done": True, "done_reason": "stop", "eval_count": 9}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()


def says(code, line=1, crossed="", certainty="sure"):
    return {"country": code, "line": line, "crossed": crossed, "certainty": certainty}


def test_reading_asks_each_stream_once_and_goes_on_where_it_stopped(arch, capsys):
    root, _, conn = arch
    with FakeModel(lambda text: says("JP")) as m:
        (root / archive.CONFIG_NAME).write_text(f'[translate]\nurl = "{m.url}"\n', encoding="utf-8")
        cfg = archive.load_config(root / archive.CONFIG_NAME)
        assert reading.read(conn, cfg, limit=4) == 0
        assert [b["messages"][1]["content"].split("\n")[0] for b in m.asked][:2] == ["Title: Walk \U0001F1EF\U0001F1F5", "Title: Food"], "oldest first"
        assert m.asked[0]["think"] is False and m.asked[0]["format"]["required"] and m.asked[0]["options"]["num_predict"] == reading.MOST
        reading.read(conn, cfg)
        assert len(m.asked) == 10
        reading.read(conn, cfg)
        assert len(m.asked) == 10 and "0 stream(s) read" in capsys.readouterr().out
        conn.execute("UPDATE videos SET title_override='Another title' WHERE id=20")
        tick_all(conn, root, but=["day00000020", "day00000019"])
        reading.read(conn, cfg)
        assert [b["messages"][1]["content"].split("\n")[0] for b in m.asked[10:]] == ["Title: Games", "Title: Another title"], "its neighbour's question changed, too; a checked one is not asked"
    row = conn.execute("SELECT country, certainty, t, said FROM read_where WHERE video_id=12").fetchone()
    assert row[:2] == ("JP", "sure") and row[3] and reading.found(conn)[12] == ("sure", ["JP"])
    assert conn.execute("SELECT count(*) FROM visits").fetchone()[0] == 0, "it never writes a visit"


def test_the_question_holds_the_days_around_and_the_telling_lines(arch):
    conn = arch[2]
    rows = reading._streams(conn)
    text, lines = reading.question(conn, rows, 4)
    assert "Streams before:\n  2024-05-11: Walk \U0001F1EF\U0001F1F5\n" in text and "Streams after:\n  2024-05-16: Night market\n" in text
    assert "Taipei" in text and all(f"\n{i}\t" in text for i in range(1, len(lines) + 1))
    conn.execute("UPDATE videos SET stream_date='2024-07-01' WHERE id=20")
    assert reading.around(reading._streams(conn), 9) == ([], []), "a title from weeks ago says nothing"


@pytest.mark.parametrize("got,want", [
    (says("jp", 2), ("JP", "", "sure", 65, "b")), (says("JP", 9), ("JP", "", "guess", None, None)), (says("JP", 0), ("JP", "", "guess", None, None)),
    (says("XX", 1), ("", "", "guess", 5, "a")), (says("JP", 1, "KR", "likely"), ("JP", "KR", "likely", 5, "a")), (says("JP", 1, "JP"), ("JP", "", "sure", 5, "a")),
    ("not json", None), ({"country": "JP"}, None), (says(None, 1), ("", "", "guess", 5, "a"))])
def test_an_answer_is_worth_what_can_be_checked_of_it(got, want):
    assert reading.answer(got if isinstance(got, str) else json.dumps(got), [(5, "a"), (65, "b")]) == want


def test_the_commands(arch, capsys, monkeypatch):
    root, _, conn = arch
    conn.commit()
    cli.main(["-C", str(root), "places", "stays"])
    out = capsys.readouterr().out
    assert "2024-05-11 to 2024-05-14  Japan                       4 video(s)  2 say so\n" in out and "nothing was written" in out and not (root / places.FILE).exists()
    with FakeModel(lambda text: "nonsense") as m:
        (root / archive.CONFIG_NAME).write_text(f'[translate]\nurl = "{m.url}"\n', encoding="utf-8")
        with pytest.raises(SystemExit) as e:
            cli.main(["-C", str(root), "places", "read", "--limit", "2"])
        assert e.value.code == 1 and "2 without a usable answer" in capsys.readouterr().out
    monkeypatch.setattr(reading, "read", lambda *a, **kw: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(SystemExit, match="goes on from here"):
        cli.main(["-C", str(root), "places", "read"])
    (root / archive.CONFIG_NAME).write_text('[translate]\nurl = "http://127.0.0.1:9"\n', encoding="utf-8")
    monkeypatch.undo()
    with pytest.raises(SystemExit, match="is ollama running"):
        cli.main(["-C", str(root), "places", "read"])


def test_a_check_keeps_the_whole_archive_in_order(arch):
    """Every stream is in one stay, stays do not overlap, and a border is only where the country or the check changes."""
    root, _, conn = arch
    tick_all(conn, root, but=["day00000013"])
    found = stays.propose(conn)
    assert sum(len(s["videos"]) for s in found) == 10 and all(a["to"] <= b["from"] for a, b in zip(found, found[1:]))
    assert all((a["code"], a["checked"]) != (b["code"], b["checked"]) for a, b in zip(found, found[1:]))
    assert checks.sure_until(conn) == "2024-05-13"
