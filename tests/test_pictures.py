"""The small pictures (D-119), against a server of our own on this computer."""

import http.server, json, threading

import pytest

from tests.helpers import A, B, C, seed_archive
from vodlore import export, geo, overrides, pictures

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 40


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


@pytest.fixture
def youtube(monkeypatch):
    """`answers` maps a video to (status, body); `asked` lists who was asked for, and with what."""
    answers, asked = {}, []

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            yid = self.path.split("/")[2]
            asked.append((yid, self.headers.get("Cookie")))
            status, body = answers.get(yid, (200, JPEG))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setattr(pictures, "URL", f"http://127.0.0.1:{server.server_port}/vi/{{}}/mqdefault.jpg")
    monkeypatch.setattr(pictures, "PAUSE", (0, 0))
    yield answers, asked
    server.shutdown()
    server.server_close()


def files(root):
    return {p.stem: p.stat().st_size for p in (root / pictures.DIR).iterdir()}


def test_each_video_is_asked_for_once_the_newest_first(arch, youtube, capsys):
    root, _, conn = arch
    answers, asked = youtube
    answers[B] = (404, JPEG)                       # YouTube sends a grey picture along
    assert pictures.fetch(conn, root, dry=True) and asked == []
    assert pictures.fetch(conn, root, limit=1) and asked == [(B, None)]
    assert pictures.fetch(conn, root)
    assert files(root) == {A: len(JPEG), B: 0, C: len(JPEG)}
    assert "2 new" in capsys.readouterr().out
    asked.clear()
    assert pictures.fetch(conn, root) and asked == [], "an empty file is an answer too"
    assert "none missing" in capsys.readouterr().out
    assert set(pictures.ready(conn, root)) == {1, 3}


@pytest.mark.parametrize("answer, asked_for, said", [
    ((429, b""), 1, "YouTube refuses (429)"),
    ((403, b""), 1, "YouTube refuses (403)"),
    ((500, b""), 3, "3 in a row failed (last answer: 500)"),
    ((200, b"<html>are you a robot"), 3, "3 in a row failed (last answer: 200)"),
    ((200, JPEG * 2000), 3, "3 in a row failed (last answer: none)"),
    ((302, b""), 3, "3 in a row failed (last answer: 302)"),
])
def test_it_stops_when_youtube_refuses(arch, youtube, capsys, answer, asked_for, said):
    root, _, conn = arch
    answers, asked = youtube
    answers.update({yid: answer for yid in (A, B, C)})
    assert not pictures.fetch(conn, root)
    assert len(asked) == asked_for and said in capsys.readouterr().err.replace("\n", " ")
    assert files(root) == {}, "nothing half, and nobody marked as without a picture"


def test_the_site_has_them_and_loses_them_with_the_video(arch, youtube):
    root, cfg, conn = arch
    pictures.fetch(conn, root)
    export.export(conn, cfg, root)
    on_site = root / "site/data/pictures"
    assert {p.name for p in on_site.iterdir()} == {"1.jpg", "2.jpg", "3.jpg"}
    assert (on_site / "1.jpg").read_bytes() == JPEG
    videos = json.loads((root / "site/data/videos.json").read_text())
    assert [v.get("pic") for v in videos.values()] == [1, 1, 1]
    limit = geo.place_limit(cfg)
    assert not export.diary_pending(conn, root / "site", limit, cfg)
    conn.execute("UPDATE videos SET hidden=1, off_site=1, export_dirty=1 WHERE id=1")
    conn.commit()
    (root / "data/overrides.toml").write_text(f"[videos.{A}]\nhidden = true\n\n[videos.{B}]\npicture = false\n")
    assert overrides.apply(conn, root)
    assert export.diary_pending(conn, root / "site", limit, cfg), "update runs an export"
    export.export(conn, cfg, root)
    assert {p.name for p in on_site.iterdir()} == {"3.jpg"}
    videos = json.loads((root / "site/data/videos.json").read_text())
    assert "1" not in videos and "pic" not in videos["2"] and videos["3"]["pic"] == 1
    assert files(root)[B] == len(JPEG), "the archive keeps its copy"
    assert pictures.wanted(conn, root) == []


def test_a_wrong_word_in_the_overrides_is_told(arch, capsys):
    root, _, conn = arch
    (root / "data/overrides.toml").write_text(f'[videos.{A}]\npicture = "no"\n')
    assert not overrides.apply(conn, root)
    assert "picture must be true/false" in capsys.readouterr().err.replace("\n", " ")
