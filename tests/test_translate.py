"""`vodlore translate` against a small fake of ollama's chat endpoint (T-031, T-032)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from tests.helpers import A, C, seed_archive
from vodlore import archive, cli, report, translate


class FakeOllama:
    """Answers `T(text)` per numbered line. `spoil(n_lines, texts)` may return another
    answer text, or a dict that replaces the whole reply, or None for the honest one."""

    def __init__(self, spoil=None):
        fake = self
        self.asked, self.bodies = [], []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                rows = [ln.split("\t", 1) for ln in body["messages"][1]["content"].split("\n")]
                fake.bodies.append(body)
                fake.asked.append(len(rows))
                bad = spoil(len(rows), [t for _, t in rows]) if spoil else None
                text = "\n".join(f"{n}\tT({t})" for n, t in rows)
                reply = {"message": {"content": bad if isinstance(bad, str) else text},
                         "done": True, "done_reason": "stop", "eval_count": 9}
                if isinstance(bad, dict):
                    reply = bad
                data = json.dumps(reply).encode()
                self.send_response(500 if "error" in reply else 200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.server.shutdown()
        self.server.server_close()


def config(root, url, into='[[translate.into]]\nlang = "en"\n'):
    f = root / archive.CONFIG_NAME
    f.write_text(f'[translate]\nurl = "{url}"\n{into}', encoding="utf-8")
    return archive.load_config(f)


def srt(root, yid, lang="en"):
    return translate.path_of(root, yid, lang)


def test_only_streams_in_another_language_and_a_second_run_does_nothing(tmp_path):
    root, _, conn = seed_archive(tmp_path)                # A, B English; C Korean
    with FakeOllama() as o:
        cfg = config(root, o.url)
        assert translate.translate(conn, cfg, root) == 0
        assert [p.name for p in (root / translate.DIR).iterdir()] == [f"{C}.en.srt"]
        assert "T(old bear)" in srt(root, C).read_text(encoding="utf-8")
        assert "00:00:03,000 -->" in srt(root, C).read_text(encoding="utf-8")
        n = len(o.asked)
        translate.translate(conn, cfg, root)
        assert len(o.asked) == n
    body = o.bodies[0]
    assert body["think"] is False and body["options"]["num_predict"]
    assert "from Korean to English" in body["messages"][0]["content"]
    assert translate.counts(conn, root) == {"made": 1}
    assert conn.execute("SELECT count(*) FROM words WHERE word='t'").fetchone() == (0,)


def test_a_file_edited_by_hand_survives_even_redo(tmp_path, capsys):
    root, _, conn = seed_archive(tmp_path)
    with FakeOllama() as o:
        cfg = config(root, o.url)
        translate.translate(conn, cfg, root)
        srt(root, C).write_text("1\n00:00:03,000 --> 00:00:04,000\nmine\n", encoding="utf-8")
        conn.execute("UPDATE videos SET subs_sha1='other' WHERE youtube_id=?", (C,))
        translate.translate(conn, cfg, root, redo=True)
        assert "mine" in srt(root, C).read_text(encoding="utf-8")
    report.status(conn, root)
    assert "translated: 1 edited by hand" in capsys.readouterr().out


def test_a_changed_original_is_stale_until_redo(tmp_path):
    root, _, conn = seed_archive(tmp_path)
    with FakeOllama() as o:
        cfg = config(root, o.url)
        translate.translate(conn, cfg, root)
        conn.execute("UPDATE videos SET subs_sha1='other' WHERE youtube_id=?", (C,))
        assert translate.counts(conn, root) == {"stale": 1}
        n = len(o.asked)
        translate.translate(conn, cfg, root)
        assert len(o.asked) == n
        translate.translate(conn, cfg, root, redo=True)
        assert translate.counts(conn, root) == {"made": 1}


def test_a_short_answer_is_asked_again_in_halves(tmp_path):
    texts = [f"line {i}" for i in range(20)]
    with FakeOllama(lambda n, t: "1\tall in one" if n > 5 else None) as o:
        got = translate.translate_lines(translate.Model(o.url, "m"), "ko", "en", texts)
    assert got == [f"T({t})" for t in texts]
    assert o.asked == [20, 10, 5, 5, 10, 5, 5]


def test_a_line_answered_with_a_dot_is_asked_alone_and_then_lost():
    def spoil(n, texts):
        return "\n".join(f"{i}\t{'.' if t == 'bad' else 'T(' + t + ')'}"
                         for i, t in enumerate(texts, 1))
    with FakeOllama(spoil) as o:
        got = translate.translate_lines(translate.Model(o.url, "m"), "ko", "en",
                                        ["a", "bad", "c"])
    assert got == ["T(a)", None, "T(c)"] and o.asked == [3, 1]


def test_too_many_lost_lines_write_no_file_and_fail(tmp_path):
    root, _, conn = seed_archive(tmp_path)
    conn.close()
    with FakeOllama(lambda n, t: "nothing numbered") as o:
        config(root, o.url)
        with pytest.raises(SystemExit) as e:
            cli.main(["-C", str(root), "translate"])
    assert e.value.code == 1 and not srt(root, C).exists()


@pytest.mark.parametrize("reply, says", [
    ({"error": "ErrorDeviceLost"}, "ErrorDeviceLost"),
    ({"message": {"content": "1\tx"}, "done": False}, "stopped in the middle"),
])
def test_a_failing_server_is_named_and_never_a_translation(tmp_path, reply, says):
    root, _, conn = seed_archive(tmp_path)
    conn.close()
    with FakeOllama(lambda n, t: reply) as o:
        config(root, o.url)
        with pytest.raises(SystemExit, match=says):
            cli.main(["-C", str(root), "translate"])
    assert not srt(root, C).exists()
    assert not archive.Lock(root, ".vodlore-translate.lock").busy()


def test_a_cut_answer_counts_as_a_bad_one():
    cut = {"message": {"content": "1\tx"}, "done": True, "done_reason": "length", "eval_count": 4096}
    with FakeOllama(lambda n, t: cut if n > 1 else None) as o:
        assert translate.translate_lines(translate.Model(o.url, "m"), "ko", "en",
                                         ["a", "b"]) == ["T(a)", "T(b)"]


def test_an_answer_stopped_for_repeating_itself_counts_as_a_bad_one():
    """ollama sends HTTP 500 for it; one such line ("aegyo aegyo aegyo") ended a whole run."""
    stop = {"error": "prediction aborted, token repeat limit reached"}
    with FakeOllama(lambda n, t: stop if "la la la" in t else None) as o:
        got = translate.translate_lines(translate.Model(o.url, "m"), "ko", "en",
                                        ["a", "b", "la la la", "d"])
    assert got == ["T(a)", "T(b)", None, "T(d)"] and o.asked == [4, 2, 2, 1, 1]


def test_a_language_for_some_trips_only(tmp_path):
    root, _, conn = seed_archive(tmp_path, collection=True)          # trip1 = A (en), C (ko)
    with FakeOllama() as o:
        cfg = config(root, o.url, '[[translate.into]]\nlang = "ko"\ncollections = ["trip1"]\n')
        translate.translate(conn, cfg, root)
        assert [p.name for p in (root / translate.DIR).iterdir()] == [f"{A}.ko.srt"]
        with pytest.raises(SystemExit, match="not in the .translate. list"):
            translate.translate(conn, cfg, root, to="fr")
        translate.translate(conn, cfg, root, to="fr", ids=[C])
        assert srt(root, C, "fr").exists()


def test_no_list_says_what_to_write(tmp_path):
    root, cfg, conn = seed_archive(tmp_path)
    with pytest.raises(SystemExit, match="translate.into"):
        translate.translate(conn, cfg, root)
    (root / archive.CONFIG_NAME).write_text('[[translate.into]]\nlang = "English"\n')
    with pytest.raises(SystemExit, match="two or three small letters"):
        archive.load_config(root / archive.CONFIG_NAME)


def test_lines_end_at_a_pause_a_full_stop_or_a_length_and_tags_are_left_out():
    words = [(0, "[Music]"), (2, "one"), (2.2, "two"), (2.4, "three."), (2.6, "four"), (9, "five")]
    words += [(20 + i * 0.2, "w") for i in range(30)]
    got = translate.lines(words, "en")
    assert [t for _, _, t in got][:3] == ["one two three.", "four", "five"]
    assert [len(t.split()) for _, _, t in got][3:] == [24, 6]
    assert [len(t.split()) for _, _, t in translate.lines(words, "ko")][3:] == [12, 12, 6]
    assert got[0][:2] == (2, 2.6)


@pytest.mark.parametrize("text", ["1\ta\n3\tb", "1\ta\n1\tb", "2\ta\n1\tb", "1\ta\n2\tb\n3\tc",
                                  "1\ta", "1 a\n2 b", "1\ta\t2\tb"])
def test_only_the_same_numbers_in_order_are_an_answer(text):
    assert translate.parse_reply(text, 2) is None
    assert translate.parse_reply("1\ta\n\n2\tb\n", 2) == {0: "a", 1: "b"}


def test_a_raised_two_is_no_number():
    assert translate.parse_reply("1\tone\n\u00b2\ttwo", 2) is None and translate.parse_reply("1\tone\n2\ttwo", 2) == {0: "one", 1: "two"}
