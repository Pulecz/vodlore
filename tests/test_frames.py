"""A picture of the exact second (D-172), against sheets of our own on a server of our own."""

import http.server
import json
import re
import shutil
import subprocess
import threading

import pytest

from tests.helpers import A, B, C, seed_archive
from vodlore import cli, export, frames, geo, indexer, overrides, pictures

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


@pytest.fixture(scope="module")
def sheets(tmp_path_factory):
    """{name: bytes}: nine frames, all grey but the fifth; the same with two rows; and nothing but grey."""
    d = tmp_path_factory.mktemp("sheets")
    out = {}
    for name, rows, kind in (("full", 3, "jpg"), ("last", 2, "jpg"), ("webp", 3, "webp"), ("grey", 3, "jpg")):
        inner = [] if name == "grey" else ["-f", "lavfi", "-i", "testsrc2=s=320x180", "-filter_complex", "overlay=320:180"]
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=gray:s=960x{rows * 180}", *inner, "-frames:v", "1", str(d / f"{name}.{kind}")], check=True)
        out[name] = (d / f"{name}.{kind}").read_bytes()
    return out


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


@pytest.fixture
def youtube(monkeypatch, sheets):
    """`answers` maps a path to (status, body), everything else is a good sheet; `asked`: every request."""
    answers, asked = {}, []

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.path, self.headers.get("Cookie")))
            status, body = answers.get(self.path, (200, sheets["full"]))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(frames, "SHEET", re.compile(re.escape(base) + "/[A-Za-z0-9_-]{11}/[0-9]+"))
    monkeypatch.setattr(pictures, "PAUSE", (0, 0))
    yield answers, asked, base
    server.shutdown()
    server.server_close()


def info(root, conn, yid, base, sheets=60, width=320, **more):
    path = f"data/info/{yid}.info.json"
    board = {"format_note": "storyboard", "width": width, "height": width * 9 // 16, "rows": 3, "columns": 3, "fps": 0.1,
             "fragments": [{"url": f"{base}/{yid}/{n}"} for n in range(sheets)]} | more
    (root / "data/info").mkdir(exist_ok=True)
    (root / path).write_text(json.dumps({"id": yid, "formats": [{"format_note": "storyboard", "width": 48}, board]}))
    conn.execute("UPDATE videos SET info_path=? WHERE youtube_id=?", (path, yid))


def place(conn, vid, t, title="Norwood Park", length=5000):
    """A chapter that names a place, in a stream whose country is known."""
    conn.execute("DELETE FROM chapters WHERE video_id=?", (vid,))
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)", [(vid, 0, t, title), (vid, 1, t + length, "Dinner")])
    conn.execute("INSERT OR REPLACE INTO visits VALUES (?, 'NO', 'stream')", (vid,))
    conn.commit()


def made(root):
    folder = root / frames.DIR
    return {p.name: p.stat().st_size > 0 for p in folder.iterdir()} if folder.is_dir() else {}


def test_which_sheet_and_which_frames():
    b = {"rows": 3, "columns": 3, "step": 10.0, "sheets": ["a", "b", "c"]}
    assert frames.on_sheet(b, 0, 30) == (0, [0, 1, 2, 3])
    assert frames.on_sheet(b, 75, 130) == (1, [0, 1, 2, 3, 4]), "of two sheets the one with more"
    assert frames.on_sheet(b, 11, 19) is None, "no frame between them"
    assert frames.on_sheet(b, 260, 900) == (2, [8]) and frames.on_sheet(b, 270, 300) is None


@pytest.mark.parametrize("change", [{"width": 160}, {"fps": 0}, {"fps": None}, {"rows": 0}, {"columns": 900}, {"fragments": [{}]}, {"fragments": [{"url": "https://example.com/x"}]},
                                    {"fragments": [{"url": "file:///etc/passwd"}]}, {"fragments": 5}, {"fps": 0.0023}])
def test_what_is_no_board(change):
    good = {"format_note": "storyboard", "width": 320, "height": 180, "rows": 3, "columns": 3, "fps": 0.1,
            "fragments": [{"url": "https://i.ytimg.com/sb/" + "a" * 11 + "/storyboard3_L3/M0.jpg?sqp=-oay&sigh=rs$AOn4"}]}
    assert frames.board({"formats": [good]})["step"] == 10
    assert frames.board({"formats": [good | change]}) is None and frames.board({"formats": None}) is None and frames.board({"formats": ["x"]}) is None


def test_where_a_frame_is_looked_for(arch):
    root, _, conn = arch
    place(conn, 1, 1000)
    assert frames.spots(conn) == {1: {1000: (1240, 1330)}}
    place(conn, 1, 1000, length=290)
    assert frames.spots(conn) == {1: {1000: (1100, 1190)}}, "the middle of a short one"
    place(conn, 1, 1000, length=30)
    assert frames.spots(conn) == {1: {1000: (1000, 1020)}}
    place(conn, 1, 0)
    assert frames.spots(conn) == {1: {0: (600, 690)}}, "not the screen that says it starts soon"
    conn.execute("DELETE FROM visits")
    assert frames.spots(conn) == {}, "a page of a country shows it, so the country is known"
    conn.execute("INSERT INTO moments (video_id, t, title, tags, start) VALUES (1, 77, ?, ?, 0)", ("The duck", "[]"))
    assert frames.spots(conn) == {1: {77: (77, 107)}}


def test_nothing_near_a_minute_that_is_taken_out(arch):
    root, _, conn = arch
    place(conn, 1, 1000)
    for cuts, there in (("[[1340, 1345]]", False), ("[[1225, 1230]]", False), ("[[1360, 1400]]", True), ("[[900, 1100]]", False), ("[[100, 1200]]", False)):
        conn.execute("UPDATE videos SET cuts=? WHERE id=1", (cuts,))
        assert bool(frames.spots(conn)) == there, cuts
    conn.execute("UPDATE videos SET cuts=NULL, held=? WHERE id=1", (json.dumps({"rev": "x", "spans": [[1300, 1310]]}),))
    assert not frames.spots(conn), "a minute that waits"


def test_a_frame_goes_with_the_minute_it_came_from(arch, youtube):
    root, cfg, conn = arch
    _, asked, base = youtube
    info(root, conn, A, base)
    place(conn, 1, 1000)
    assert frames.fetch(conn, root, frames.spots(conn)) and made(root) == {f"{A}_1000_1300.jpg": True}
    place(conn, 1, 1000, length=30)                         # a new chapter: now it would be looked for at 1000 to 1020
    export.export(conn, cfg, root)
    at = root / "site/data/pictures/at/1_1000.jpg"
    assert at.exists()
    (root / "data/overrides.toml").write_text(f"[videos.{A}]\ncut = \"0:21:35-0:21:45\"\n")
    assert overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    assert frames.spots(conn)[1] == {1000: (1000, 1020)} and frames.ready(conn, root, frames.spots(conn)) == {}
    export.export(conn, cfg, root)
    assert not at.exists()
    assert frames.fetch(conn, root, frames.spots(conn)) and [p for p, _ in asked] == [f"/{A}/14", f"/{A}/11"], "another one is asked for"
    assert made(root) == {f"{A}_1000.jpg": False}, "all grey, and the old one is gone"


@pytest.mark.parametrize("cuts, there", [(None, True), ("[[1500, 1510]]", True), ("[[1340, 1345]]", False), ("[[1050, 1060]]", False)])
def test_a_frame_from_before_its_second_was_kept(arch, cuts, there):
    """It is not fetched again as long as nothing is taken out in all the time that it can be from."""
    root, _, conn = arch
    place(conn, 1, 1000, length=30)
    (root / frames.DIR).mkdir(parents=True)
    (root / frames.DIR / f"{A}_1000.jpg").write_bytes(b"\xff\xd8\xff")
    conn.execute("UPDATE videos SET cuts=? WHERE id=1", (cuts,))
    found = frames.spots(conn)
    assert found and bool(frames.ready(conn, root, found)) == there and (frames.wanted(conn, root, found)[1] == []) == there


@pytest.mark.parametrize("name", ["full", "last", "webp"])
def test_the_frame_with_the_most_detail_is_kept(tmp_path, sheets, name):
    (tmp_path / "s").write_bytes(sheets[name])
    assert frames.cut(tmp_path / "s", (320, 180), [("a", {3: 30, 4: 40, 5: 50}), ("b", {0: 0, 1: 10}), ("c", {8: 80}), ("d", {})], tmp_path) == 1
    assert {p.name: p.stat().st_size > 0 for p in tmp_path.glob("*.jpg")} == {"a_40.jpg": True, "b.jpg": False, "c.jpg": False, "d.jpg": False}
    size = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(tmp_path / "a_40.jpg")], capture_output=True, text=True).stdout
    assert size.strip() == "320,180" and (tmp_path / "a_40.jpg").read_bytes()[:3] == b"\xff\xd8\xff" and not list(tmp_path.glob("*.part"))


def test_what_is_no_sheet_says_so(tmp_path, sheets):
    for n, body in enumerate((b"", b"<html>robot", b"\xff\xd8\xffbroken", sheets["webp"][:len(sheets["webp"]) // 2], b"#EXTM3U\nfile:///etc/passwd")):
        (tmp_path / "s").write_bytes(body)
        assert frames.cut(tmp_path / "s", (320, 180), [("a", {0: 0})], tmp_path) is None, n
    assert not list(tmp_path.glob("*.jpg"))


def test_a_program_that_can_not_cut_marks_nothing(tmp_path, sheets, monkeypatch):
    (tmp_path / "s").write_bytes(sheets["full"])
    run = subprocess.run
    monkeypatch.setattr(frames.subprocess, "run", lambda argv, **how: run(["false"] if argv[0] == "ffmpeg" else argv, **how))
    assert frames.cut(tmp_path / "s", (320, 180), [("a", {4: 40})], tmp_path) is None and not list(tmp_path.glob("*.jpg"))


def test_each_is_asked_for_once_and_shows_on_the_site(arch, youtube):
    root, cfg, conn = arch
    answers, asked, base = youtube
    for vid, yid in ((1, A), (2, B)):
        info(root, conn, yid, base)
        place(conn, vid, 1000)
    conn.execute("INSERT INTO moments (video_id, t, title, tags, start) VALUES (1, 1280, ?, ?, 0)", ("The duck", "[]"))
    conn.commit()
    found = frames.spots(conn)
    assert frames.fetch(conn, root, found, dry=True) and asked == [] and made(root) == {}
    assert frames.fetch(conn, root, found, limit=1) and asked == [(f"/{B}/14", None)], "the newest stream first, no cookie"
    assert frames.fetch(conn, root, found) and len(asked) == 2, "two places on one sheet are one request"
    assert made(root) == {f"{A}_1000_1300.jpg": True, f"{A}_1280_1300.jpg": True, f"{B}_1000_1300.jpg": True}
    assert frames.fetch(conn, root, found) and len(asked) == 2
    export.export(conn, cfg, root)
    at = root / "site/data/pictures/at"
    assert sorted(p.name for p in at.iterdir()) == ["1_1000.jpg", "1_1280.jpg", "2_1000.jpg"]
    assert json.loads((root / "site/data/moments.json").read_text())[0]["at"] == 1
    limit = geo.place_limit(cfg)
    assert not export.diary_pending(conn, root / "site", limit, cfg)
    (root / "data/overrides.toml").write_text(f"[videos.{B}]\npicture = false\n\n[videos.{A}]\ncut = \"0:21:00-0:21:30\"\n")
    assert overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert list(at.glob("*.jpg")) == [], "a cut and `picture = false` hold for what is already here"
    assert len(made(root)) == 3, "the archive keeps its copy"


def test_a_stream_without_good_frames_is_not_asked_again(arch, youtube):
    root, _, conn = arch
    _, asked, base = youtube
    place(conn, 1, 1000)
    place(conn, 2, 1000)
    place(conn, 3, 1000)
    info(root, conn, A, base, width=160)
    info(root, conn, B, base, sheets=3)                    # they end before that second
    assert frames.fetch(conn, root, frames.spots(conn))
    assert asked == [] and made(root) == {f"{x}_1000.jpg": False for x in (A, B, C)}


@pytest.mark.parametrize("answer, requests, said", [
    ((429, b""), 1, "YouTube refuses (429)"), ((403, b""), 3, "3 streams in a row failed (last answer: 403)"), ((500, b""), 3, "last answer: 500"),
    ((200, b"<html>are you a robot"), 3, "last answer: 200")])
def test_it_stops_when_youtube_refuses(arch, youtube, capsys, answer, requests, said):
    root, _, conn = arch
    answers, asked, base = youtube
    for vid, yid in ((1, A), (2, B), (3, C)):
        info(root, conn, yid, base)
        place(conn, vid, 1000)
        answers[f"/{yid}/14"] = answer
    assert not frames.fetch(conn, root, frames.spots(conn))
    assert len(asked) == requests and said in " ".join(capsys.readouterr().err.split())
    assert made(root) == {}, "nobody is marked as without a picture"


def test_a_failure_is_no_answer(arch, youtube):
    root, _, conn = arch
    answers, asked, base = youtube
    for vid, yid in ((1, A), (2, B)):
        info(root, conn, yid, base)
        place(conn, vid, 1000)
    answers[f"/{B}/14"] = (500, b"")
    assert frames.fetch(conn, root, frames.spots(conn)) and made(root) == {f"{A}_1000_1300.jpg": True}
    answers.clear()
    assert frames.fetch(conn, root, frames.spots(conn)) and len(asked) == 3, "it is asked for again"
    assert made(root) == {f"{A}_1000_1300.jpg": True, f"{B}_1000_1300.jpg": True}


def test_one_stream_with_an_old_address_stops_nothing(arch, youtube):
    root, _, conn = arch
    answers, asked, base = youtube
    for vid, yid in ((1, A), (2, B)):
        info(root, conn, yid, base)
        place(conn, vid, 1000)
    conn.execute("INSERT INTO moments (video_id, t, title, tags, start) VALUES (2, 3000, ?, ?, 0)", ("The duck", "[]"))
    answers[f"/{B}/14"] = (403, b"")
    assert frames.fetch(conn, root, frames.spots(conn))
    assert [p for p, _ in asked] == [f"/{B}/14", f"/{A}/14"], "its other sheets have the same key"
    assert made(root) == {f"{A}_1000_1300.jpg": True, f"{B}_1000.jpg": False, f"{B}_3000.jpg": False}



# --- from all over a stream (D-243) ----------------------------------------------------------------

def test_a_stream_has_parts_and_each_has_its_middle(arch):
    root, _, conn = arch
    conn.execute("UPDATE videos SET duration=36000 WHERE id=1")
    conn.execute("UPDATE videos SET duration=900 WHERE id=2")
    conn.execute("UPDATE videos SET duration=300 WHERE id=3")
    found = frames.through(conn)
    assert list(found) == [1, 2] and len(found[1]) == 6 and list(found[2]) == [405], "a short one has one, a very short one none"
    assert list(found[1]) == [600 + 5800 * i + 2900 - 45 for i in range(6)] and found[1][3455] == (3455, 3545)
    assert 9255 not in frames.through(conn, own={(1, 7000): "x"})[1] and len(frames.through(conn, own={(1, 7000): "x"})[1]) == 5, "a part with a place has its picture"
    assert 1 not in frames.through(conn, waiting={1})
    conn.execute("UPDATE videos SET cuts='[[3400,3500]]' WHERE id=1")
    assert list(frames.through(conn)[1])[0] == 600 + 1450 - 45, "before the minute that is taken out"
    conn.execute("UPDATE videos SET cuts='[[0,6400]]' WHERE id=1")
    assert len(frames.through(conn)[1]) == 5, "nothing of that part"


def test_pictures_from_all_over_a_stream_are_on_its_page_alone(arch, youtube):
    root, cfg, conn = arch
    _, asked, base = youtube
    info(root, conn, A, base)
    info(root, conn, B, base, width=160)
    conn.execute("UPDATE videos SET info_path=NULL WHERE id=3")
    conn.commit()
    found = frames.through(conn)
    parts = sorted(found[1])
    assert parts == [675, 1395, 2115, 2835]
    assert frames.fetch(conn, root, found, what="streams") and len(asked) == 4
    inside = [next(second for second in range(t, t + 91) if f"{A}_{t}_{second}.jpg" in made(root)) for t in parts]
    assert {k for k, full in made(root).items() if not full} == {f"{B}_675.jpg", f"{C}_675.jpg"}, "one empty file says it for all of a stream"
    assert frames.fetch(conn, root, found, what="streams") and len(asked) == 4 and len(made(root)) == 6
    limit = geo.place_limit(cfg)
    export.export(conn, cfg, root)

    def page(vid):
        return json.loads((root / f"site/data/streams/{vid}.json").read_text()).get("shots")
    assert page(1) == inside and page(2) is None, "a press goes to the second of the frame itself"
    assert all((root / f"site/data/pictures/at/1_{t}.jpg").exists() for t in inside) and not export.diary_pending(conn, root / "site", limit, cfg)
    assert export.own_pictures(conn, limit, cfg, root) == {}, "the game never asks with them"
    (root / "data/diary").mkdir(parents=True, exist_ok=True)
    (root / "data/diary/game.toml").write_text(f'[[picture]]\nvideo = "{A}"\nt = "{inside[1] // 3600}:{inside[1] // 60 % 60:02}:{inside[1] % 60:02}"\noff = "site"\n')
    assert export.diary_pending(conn, root / "site", limit, cfg), "somebody took one off"
    (root / "data/overrides.toml").write_text(f"[videos.{A}]\ncut = \"0:{inside[3] // 60}:{inside[3] % 60:02}-0:{inside[3] // 60 + 1}:00\"\n")
    assert overrides.apply(conn, root)
    indexer.index(conn, cfg, root)
    export.export(conn, cfg, root)
    assert page(1) == [inside[0], inside[2]] and not (root / f"site/data/pictures/at/1_{inside[3]}.jpg").exists()


def test_an_update_gets_only_a_few_of_them(arch, monkeypatch):
    root, cfg, conn = arch
    asked = []
    monkeypatch.setattr(pictures, "fetch", lambda *a, **k: True)
    monkeypatch.setattr(frames, "fetch", lambda conn, root, found, limit, dry, what="places": asked.append((what, limit)) or True)
    for limit, through in ((None, 60), (5, 60), (None, None), (7, None)):
        cli._pictures(conn, cfg, root, limit, through=through)
    assert asked == [("places", None), ("streams", 60), ("places", 5), ("streams", 5), ("places", None), ("streams", None), ("places", 7), ("streams", 7)]
