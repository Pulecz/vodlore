"""The small pictures (D-119), against a server of our own on this computer."""

import datetime, http.server, json, threading

import pytest

from tests.helpers import A, B, C, seed_archive
from vodlore import export, geo, overrides, pictures

JPEG = b"\xff\xd8\xff\xe0" + b"picture" * 40
LARGE = JPEG * 1000       # more than a small one may have
asked_large = []


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


@pytest.fixture
def youtube(monkeypatch):
    """`answers` maps a video to (status, body); `asked` lists who was asked for, and with what."""
    answers, asked, big = {}, [], []
    asked_large[:] = [big]

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            _, _, yid, name = self.path.split("/")
            large = name == "maxresdefault.jpg"
            (big if large else asked).append((yid, self.headers.get("Cookie")))
            status, body = answers.get((yid, "large") if large else yid, (200, LARGE if large else JPEG))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    monkeypatch.setattr(pictures, "URL", f"http://127.0.0.1:{server.server_port}/vi/{{}}/{{}}.jpg")
    monkeypatch.setattr(pictures, "PAUSE", (0, 0))
    yield answers, asked
    server.shutdown()
    server.server_close()


def own_month(conn):
    """B is the longest of its month then, so each of the three is wanted large."""
    conn.execute("UPDATE videos SET stream_date='2024-04-01', title='alone' WHERE youtube_id=?", (B,))
    conn.commit()


def files(root, where=pictures.DIR):
    return {p.stem: p.stat().st_size for p in (root / where).iterdir() if p.is_file()}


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
    own_month(conn)
    pictures.fetch(conn, root)
    export.export(conn, cfg, root)
    on_site = root / "site/data/pictures"
    assert {p.name for p in on_site.iterdir() if p.is_file()} == {"1.jpg", "2.jpg", "3.jpg"}
    assert {p.name: p.read_bytes() == LARGE for p in (on_site / "large").iterdir()} == {"1.jpg": True, "2.jpg": True, "3.jpg": True}
    assert (on_site / "1.jpg").read_bytes() == JPEG
    videos = json.loads((root / "site/data/videos.json").read_text())
    assert [v.get("pic") for v in videos.values()] == [2, 2, 2], "2: a large one, too"
    limit = geo.place_limit(cfg)
    assert not export.diary_pending(conn, root / "site", limit, cfg)
    conn.execute("UPDATE videos SET hidden=1, off_site=1, export_dirty=1 WHERE id=1")
    conn.commit()
    (root / "data/overrides.toml").write_text(f"[videos.{A}]\nhidden = true\n\n[videos.{B}]\npicture = false\n")
    assert overrides.apply(conn, root)
    assert export.diary_pending(conn, root / "site", limit, cfg), "update runs an export"
    export.export(conn, cfg, root)
    assert {str(p.relative_to(on_site)) for p in on_site.rglob("*.jpg")} == {"3.jpg", "large/3.jpg"}
    videos = json.loads((root / "site/data/videos.json").read_text())
    assert "1" not in videos and "pic" not in videos["2"] and videos["3"]["pic"] == 2
    assert files(root)[B] == len(JPEG), "the archive keeps its copy"
    assert pictures.wanted(conn, root) == pictures.wanted_large(conn, root) == []


def test_the_days_of_the_game_get_large_ones_where_the_place_has_no_pictures(arch):
    """The game shows them 440 px wide; days that are over, and places that wait, get none."""
    root, _, conn = arch
    conn.execute("UPDATE videos SET stream_date='2024-03-01', duration=60*id")       # of one month: only the longest is large elsewhere
    conn.execute("DELETE FROM video_collections")
    today = datetime.datetime.now(datetime.UTC).date()
    conn.executemany("INSERT INTO guess_days (day, n, video_id, country) VALUES (?, 0, ?, 'NO')", [((today + datetime.timedelta(n)).isoformat(), vid) for n, vid in ((-1, 1), (1, 2), (2, 2))])
    conn.commit()
    (root / pictures.DIR).mkdir(parents=True)
    for yid in (A, B, C):
        (root / pictures.DIR / f"{yid}.jpg").write_bytes(JPEG)
    assert pictures.wanted_large(conn, root) == [C, B] and pictures.wanted_large(conn, root, waiting={2}) == [C]
    (root / "data/pictures/at").mkdir()
    for name in (f"{B}_100_110", f"{B}_900_910", f"{C}_5_9"):
        (root / f"data/pictures/at/{name}.jpg").write_bytes(JPEG)
    (root / f"data/pictures/at/{C}_70.jpg").touch()
    assert pictures.wanted_large(conn, root) == [C], "two pictures of the place are enough; an empty file is none"


def test_the_newest_stream_gets_a_large_one(arch):
    """The first page shows it large."""
    root, _, conn = arch
    conn.execute("UPDATE videos SET stream_date='2024-03-01', duration=60*id")
    conn.execute("UPDATE videos SET stream_date='2024-03-09' WHERE id=1")
    conn.execute("DELETE FROM video_collections")
    conn.commit()
    (root / pictures.DIR).mkdir(parents=True)
    for yid in (A, B, C):
        (root / pictures.DIR / f"{yid}.jpg").write_bytes(JPEG)
    assert pictures.wanted_large(conn, root) == [A, C]
    assert pictures.wanted_large(conn, root, waiting={1}) == [C]


def test_a_large_one_only_where_a_page_shows_it_large(arch, youtube, capsys):
    root, _, conn = arch
    answers, asked = youtube
    conn.execute("UPDATE videos SET stream_date='2024-03-01', duration=60*id")       # of one month: the longest is enough
    conn.execute("DELETE FROM video_collections")
    conn.commit()
    assert pictures.fetch(conn, root, dry=True) and "3 to get" in capsys.readouterr().out
    assert pictures.fetch(conn, root, limit=3) and asked_large[0] == [], "the limit is for both"
    assert pictures.fetch(conn, root, dry=True) and "0 to get, and 1 large" in capsys.readouterr().out
    assert pictures.fetch(conn, root) and asked_large[0] == [(C, None)] and "1 new, large" in capsys.readouterr().out
    assert files(root, pictures.LARGE) == {C: len(LARGE)} and set(pictures.ready(conn, root, pictures.LARGE)) == {3}
    asked_large[0].clear()
    assert pictures.fetch(conn, root) and asked_large[0] == [] and "none missing" in capsys.readouterr().out


def test_without_a_large_one_the_small_one_stays(arch, youtube):
    root, cfg, conn = arch
    own_month(conn)
    answers, _ = youtube
    answers[B, "large"] = (404, b"")
    assert pictures.fetch(conn, root) and files(root, pictures.LARGE)[B] == 0
    asked_large[0].clear()
    assert pictures.fetch(conn, root) and asked_large[0] == [], "an empty file is an answer too"
    export.export(conn, cfg, root)
    videos = json.loads((root / "site/data/videos.json").read_text())
    assert [v["pic"] for v in videos.values()] == [2, 1, 2] and not (root / "site/data/pictures/large/2.jpg").exists()
    (root / pictures.LARGE / f"{B}.jpg").write_bytes(LARGE)
    assert export.diary_pending(conn, root / "site", geo.place_limit(cfg), cfg), "a new large one is worth an export"


def test_a_refusal_ends_the_large_ones_too(arch, youtube, capsys):
    root, _, conn = arch
    own_month(conn)
    answers, asked = youtube
    answers[B] = (429, b"")
    assert not pictures.fetch(conn, root) and asked_large[0] == [], "after a refusal nothing more is asked"
    answers.clear()
    answers[B, "large"] = (429, b"")
    assert not pictures.fetch(conn, root) and len(asked_large[0]) == 1 and "YouTube refuses (429)" in capsys.readouterr().err.replace("\n", " ")


def test_a_wrong_word_in_the_overrides_is_told(arch, capsys):
    root, _, conn = arch
    (root / "data/overrides.toml").write_text(f'[videos.{A}]\npicture = "no"\n')
    assert not overrides.apply(conn, root)
    assert "picture must be true/false" in capsys.readouterr().err.replace("\n", " ")


def test_a_curl_that_keeps_no_limit(tmp_path, monkeypatch):
    big = tmp_path / "x"
    def run(argv, **k):
        big.write_bytes(b"x" * 50)
        return type("R", (), {"returncode": 0, "stdout": "200"})
    monkeypatch.setattr(pictures.subprocess, "run", run)
    assert pictures.get("https://i.ytimg.com/x", big, 50) == 200 and pictures.get("https://i.ytimg.com/x", big, 49) == 0
