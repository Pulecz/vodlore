"""Files that somebody else wrote: an archive, a playlist, an info.json, captions, a map, a picture. One bad
one is told and left out; it ends no run, and it reaches nothing outside of the archive."""

import errno
import hashlib
import io
import json
import os
import pytest
import shutil
import socket
import struct
import subprocess
import threading
import time
import tomllib
import tracemalloc
import zlib

from rich.console import Console

from tests.helpers import A, B, FakeYtdlp, make_clip, requires_ffmpeg, seed_archive
from tests.test_super import ns
from vodlore import admin, archive, chapters, cli, clips, collections, db, edits, export, fanmap, frames, geo, indexer, ingest, moments, overrides, report, serve, subs, supercut, tokens, translate, translated, trust, ui
from vodlore.door import Refused


@pytest.fixture
def arch(tmp_path):
    root, cfg, conn = seed_archive(tmp_path / "arch")
    yield root, cfg, conn
    conn.close()


# --- a playlist -------------------------------------------------------------------------------

def test_a_playlist_gives_ids_and_plain_titles(arch, tmp_path, capsys):
    root, _, conn = arch
    evil = "Walk\nyoutube_id = \"" + "E" * 11 + "\"\n[[videos]]"
    yt = FakeYtdlp(tmp_path)
    yt.expect(stdout="".join(json.dumps(e) + "\n" for e in (
        {"id": "../../../evil", "title": "x"}, {"id": 7, "title": "x"}, ["x"], {"id": "X" * 11, "title": evil, "channel": ["x"], "uploader": "Other"})))
    said = dict(playlist="https://yt/pl", adopt=True, ytdlp=str(yt.bin), now=1_700_000_000)
    (root / collections.DIR).mkdir(exist_ok=True)
    path = root / collections.DIR / "trip.toml"
    path.write_text(f"title = \"Trip\"\n[[videos]]\nyoutube_id = \"{A}\"\n", encoding="utf-8")
    collections.seed(conn, archive.Config(), root, "trip", **said)
    assert not conn.execute("SELECT 1 FROM videos WHERE youtube_id LIKE '%evil%' OR youtube_id='7'").fetchone() and "no id of a video" in capsys.readouterr().err
    title, = conn.execute("SELECT title FROM videos WHERE youtube_id=?", ("X" * 11,)).fetchone()
    assert "\n" not in title
    conn.execute("UPDATE videos SET title=? WHERE youtube_id=?", (evil, "X" * 11))       # as an older version kept it
    path.write_text(f"title = \"Trip\"\n[[videos]]\nyoutube_id = \"{A}\"\n", encoding="utf-8")
    yt.expect(stdout=json.dumps({"id": "X" * 11, "title": "x"}) + "\n")
    collections.seed(conn, archive.Config(), root, "trip", **said)
    text = path.read_text(encoding="utf-8")
    assert "X" * 11 in text and [v["youtube_id"] for v in tomllib.loads(text)["videos"]] == [A]


# --- the archive of somebody else ---------------------------------------------------------------

@pytest.mark.parametrize("path", ["../victim", "/tmp/victim-of-nobody", "data/fixes/../../../victim", "data/overrides.toml", f"data/fixes/{A}/x.toml", "", None, 7])
@pytest.mark.parametrize("before", [None, "written by the log"])
def test_undo_touches_only_what_such_a_change_writes(arch, path, before):
    root, _, _ = arch
    victim = root.parent / "victim"
    victim.write_text("mine", encoding="utf-8")
    book = edits.Edits(root)
    item = book.make("x", [("fix", f"data/fixes/{A}.toml", [], [{"at": "0:01", "was": "world", "now": "Bonn"}])])
    log = json.loads((root / edits.LOG).read_text())
    log["changes"][0]["files"][0] |= {"path": path, "before": before, "after": edits._sha("mine")}
    (root / edits.LOG).write_text(json.dumps(log))
    with pytest.raises(Refused, match="no change of the desk writes"):
        book.undo([item["id"]])
    assert victim.read_text() == "mine" and not (root / "data/overrides.toml").exists()


def test_an_export_deletes_only_below_site(arch, capsys):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    (root.parent / "victim").write_text("mine")
    (root / "site/data/old.json").write_text("{}")
    rows = ["../../victim", str(root.parent / "victim"), "data/../../../victim", "data/words/../../../../victim", "", b"\xff", "data/words/gone.json"]
    conn.executemany("INSERT INTO export_state (path, sha1, exported_at) VALUES (?, 'x', 0)", [(r,) for r in rows])
    conn.commit()
    capsys.readouterr()
    export.export(conn, cfg, root, full=True)
    assert (root.parent / "victim").read_text() == "mine" and "6 row(s)" in capsys.readouterr().err


# --- files -----------------------------------------------------------------------------------

def test_an_info_file_is_a_file_of_a_size_with_an_object(arch, tmp_path):
    root, _, conn = arch
    bad = tmp_path / "bad.info.json"
    with open(bad, "wb") as f:
        f.truncate(db.MAX_INFO + 1)
    pipe = tmp_path / "pipe.info.json"
    os.mkfifo(pipe)
    rel = [os.path.relpath(p, root) for p in (bad, pipe)]
    for text in ("[]", "[" * 100_000, "{", "\ud800".encode("utf-8", "surrogatepass").decode("latin-1")):
        p = tmp_path / f"{len(rel)}.info.json"
        p.write_text(text, encoding="latin-1")
        rel.append(os.path.relpath(p, root))
    done = threading.Event()

    def read():
        for r in rel:
            with pytest.raises(ValueError):
                db.read_info(root / r)
            assert chapters.youtubes(root, r) == [] and subs.info_language(root / r) is None
        done.set()
    threading.Thread(target=read, daemon=True).start()
    assert done.wait(20), "a pipe has no end, and nobody waits for one"
    assert subs.info_language(_info(tmp_path, {"language": ["en"]})) is None


def _info(folder, said):
    path = folder / "one.info.json"
    path.write_text(json.dumps(said))
    return path


def test_ingest_goes_on_after_a_bad_info_file(arch, tmp_path, capsys):
    root, _, conn = arch
    src = tmp_path / "vods"
    src.mkdir()
    with open(src / f"Walk [{'Y' * 11}].info.json", "wb") as f:
        f.truncate(db.MAX_INFO + 1)
    (src / f"Walk [{'Z' * 11}].info.json").write_text(json.dumps({"title": "Good", "duration": 5}))
    ingest.ingest(conn, root, src, now=1_700_000_000)
    assert "larger than 64 MB" in capsys.readouterr().err and not list((root / "data/info").glob("Y*"))
    assert conn.execute("SELECT title FROM videos WHERE youtube_id=?", ("Z" * 11,)).fetchone() == ("Good",)


def test_a_line_of_open_tags_costs_no_square(tmp_path):
    path = tmp_path / "x.en.vtt"
    path.write_text("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n" + "<c" * 60_000 + " hello\n", encoding="utf-8")
    began = time.monotonic()
    subs.parse_vtt(path)
    assert time.monotonic() - began < 2


@pytest.mark.parametrize("feature", [
    {"type": "Point", "coordinates": [10 ** 400, 5]}, {"type": "LineString", "coordinates": [[1, 2], [3, -10 ** 400]]}, ["x"], "x", {"type": "LineString", "coordinates": 5},
    {"type": "MultiLineString", "coordinates": [5]}, {"type": "Point", "coordinates": {"a": 1}}, {"type": "Point", "coordinates": [float("nan"), 1]}])
def test_a_map_that_is_none_is_a_sentence(feature):
    with pytest.raises(geo.GeoError) as e:
        geo.read_geojson({"type": "Feature", "properties": {}, "geometry": feature}, "x.geojson")
    assert len(str(e.value)) < 300
    with pytest.raises(geo.GeoError):
        geo.read_geojson({"type": "Feature", "properties": ["x"], "geometry": {"type": "Point", "coordinates": [1, 2]}}, "x.geojson")


# --- a picture ----------------------------------------------------------------------------------

def test_a_sheet_that_takes_too_long_is_none(tmp_path, monkeypatch):
    (tmp_path / "s").write_bytes(b"\xff\xd8\xff\xe0")
    for slow in ("ffprobe", "ffmpeg"):
        def run(argv, **how):
            if argv[0] == slow:
                (tmp_path / "frame1.part").write_bytes(b"x")
                raise subprocess.TimeoutExpired(argv, how["timeout"])
            return subprocess.CompletedProcess(argv, 0, "960,540\n")
        monkeypatch.setattr(frames.subprocess, "run", run)
        assert frames.cut(tmp_path / "s", (320, 180), [("a", {0: 0})], tmp_path) is None and [p.name for p in tmp_path.iterdir()] == ["s"]


@pytest.mark.parametrize("said", ["65000,65000", "320,99999999999999999999", "8001,180", "0,180", "320", ""])
def test_a_sheet_that_says_it_is_huge_is_not_unpacked(tmp_path, monkeypatch, said):
    (tmp_path / "s").write_bytes(b"\xff\xd8\xff\xe0")
    asked = []
    monkeypatch.setattr(frames.subprocess, "run", lambda argv, **how: asked.append(argv[0]) or subprocess.CompletedProcess(argv, 0, said + "\n"))
    assert frames.cut(tmp_path / "s", (320, 180), [("a", {0: 0})], tmp_path) is None and asked == ["ffprobe"]


def test_a_stream_of_a_million_sheets_has_no_board():
    f = {"format_note": "storyboard", "width": 320, "height": 180, "rows": 3, "columns": 3, "fps": 0.1,
         "fragments": [{"url": "https://i.ytimg.com/sb/" + "a" * 11 + "/storyboard3_L3/M0.jpg?sqp=x"}] * (frames.SHEETS + 1)}
    assert frames.board({"formats": [f]}) is None and frames.board({"formats": [f | {"fragments": f["fragments"][:9]}]})


# --- a terminal, a port, and git ------------------------------------------------------------------

@pytest.mark.parametrize("sign", ["\x1b", "\x00", "\x9b", "\u202e"])
def test_a_sign_can_not_hide_a_mark(sign):
    out = io.StringIO()
    text = f"[{sign}red]boo[/{sign}red] [{sign}link=file:///etc]x"
    Console(file=out, force_terminal=True, color_system="truecolor", highlight=False).print(ui.plain(f"seen: {ui.escape(text)}"))
    assert "[red]boo[/red] [link=file:///etc]x" in out.getvalue() and "\x1b" not in out.getvalue()


def _taken(port):
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        try:
            s.bind(("::1", port))
        except OSError as e:
            return e.errno == errno.EADDRINUSE
    return False


@pytest.mark.skipif(not socket.has_ipv6 or not os.path.exists("/proc/net/if_inet6"), reason="needs ::1")
def test_nobody_else_can_answer_as_localhost(arch, monkeypatch):
    root, cfg, conn = arch
    export.export(conn, cfg, root)
    desk = admin.Desk(root)
    try:
        assert desk.see() == desk.see() and _taken(desk.site.server_port)
    finally:
        desk.close()
    with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
        s.bind(("::1", 0))
        with pytest.raises(SystemExit, match="of ::1 is taken"):
            serve.run(root / "site", s.getsockname()[1])
    seen = []

    class Bound(serve.http.server.ThreadingHTTPServer):
        def serve_forever(self, poll_interval=0.5):
            seen.append(self.server_port)
    monkeypatch.setattr(serve.http.server, "ThreadingHTTPServer", Bound)
    serve.run(root / "site", 0)
    assert seen


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
@pytest.mark.parametrize("hashes", ["sha1", "sha256"])
def test_every_kind_of_index_is_read_by_its_entries(tmp_path, hashes, capsys):
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout
    root = archive.init_archive(tmp_path / "arch")
    git("init", "-q", f"--object-format={hashes}")
    names = ["data/private.json", "data/private.toml", "data/private.toml.txt", "x" * 200, "data/sending-not/a", "\u00fc/b"]
    for n in names:
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        (root / n).write_text("x")
    for version in ("2", "3", "4"):
        git("add", "-f", *names)
        git("add", "-N", "-f", "vodlore.toml")                 # an entry with the larger flags
        git("update-index", "--index-version", version)
        read = {n.decode() for n in archive._names((root / ".git/index").read_bytes(), 20 if hashes == "sha1" else 32)}
        assert read == set(git("-c", "core.quotePath=false", "ls-files", "-z").split("\0")[:-1])
        held, *_ = archive.git_tells(root)
        assert held.startswith("git holds data/private.toml: ")
    git("rm", "-q", "--cached", "data/private.toml")
    assert not [x for x in archive.git_tells(root) if "git holds" in x], "names that only look like it"
    git("add", "-f", "data/private.toml")
    git("update-index", "--split-index")
    assert archive.git_tells(root)[0].startswith("git holds data/private.toml: ")
    git("rm", "-q", "--cached", "data/private.toml")
    for version in ("2", "3", "4"):                            # a file that changed since the split has no name in the new index
        git("update-index", "--no-split-index", "--index-version", version)
        git("update-index", "--split-index")
        for n in names[2:4]:
            (root / n).write_text(f"changed for {version}")
        git("add", "-f", *names[2:4], "data/private.toml")
        capsys.readouterr()
        assert archive.git_tells(root)[0].startswith("git holds data/private.toml: ") and "can not be read" not in capsys.readouterr().err
        assert archive._held(root / ".git/index") == {"data/private.toml"}, "it stands behind the ones without a name"
        git("rm", "-q", "--cached", "data/private.toml")
    (root / ".git/index").write_bytes(b"DIRC\0\0\0\4\0\0\0\5broken")
    capsys.readouterr()
    archive.git_tells(root)
    assert "can not be read" in capsys.readouterr().err


def an_index(names):
    """An index of version 4: each entry is (how many bytes of the name before go, what comes behind the rest)."""
    out, length = [b"DIRC", struct.pack(">LL", 4, len(names))], 0
    for cut, more in names:
        length += len(more) - cut
        out += [b"\0" * 60, struct.pack(">H", min(length, 0xFFF)), bytes([cut]), more, b"\0"]
    return b"".join(out) + b"\0" * 20


def test_a_small_index_does_not_become_gigabytes(tmp_path, capsys, monkeypatch):
    """Each name is the one before and a letter more, so 4,000 entries of 65 bytes are names of 8 MB together."""
    root = archive.init_archive(tmp_path / "arch")
    (root / ".git").mkdir()
    index = root / ".git/index"
    index.write_bytes(an_index([(0, b"x")] * 4000 + [(100, b""), (100, b"")]))
    capsys.readouterr()
    tracemalloc.start()
    archive.git_tells(root)
    most = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert most < 2_000_000 and "can not be read" not in capsys.readouterr().err, most
    index.write_bytes(an_index([(0, b"x")] * 5000))
    archive.git_tells(root)
    assert "can not be read" in capsys.readouterr().err, "no path is that long"
    head = b"DIRC" + struct.pack(">LL", 4, 2) + b"\0" * 60 + b"\0\1" + b"\0x\0" + b"\0" * 60 + b"\0\1"
    index.write_bytes(head + b"\xff" * 400_000 + b"\0x\0")
    began = time.monotonic()
    archive.git_tells(root)
    assert "can not be read" in capsys.readouterr().err and time.monotonic() - began < 1, "a length of 400,000 bytes is not read to its end"
    index.write_bytes(an_index([(0, b"data/private.toml")]))
    assert archive.git_tells(root)[0].startswith("git holds data/private.toml: ")
    monkeypatch.setattr(archive, "INDEX_BYTES", 50)
    archive.git_tells(root)
    assert "can not be read" in capsys.readouterr().err, "a file larger than any index is not taken into memory"
    index.unlink()
    os.mkfifo(index)
    archive.git_tells(root)                                # opening it would wait for ever
    assert "can not be read" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["vodlore.toml", "archive.db", ".gitignore"])
def test_a_new_archive_is_not_written_through_a_link(tmp_path, name):
    """A link that leads to nothing does not exist for `exists()`, and what is written lands where it points."""
    root, aim = tmp_path / "arch", tmp_path / "elsewhere"
    root.mkdir()
    (root / name).symlink_to(aim)
    if name == ".gitignore":
        archive.init_archive(root, force=True)                 # one's own rules stay as they are, a link as well
    else:
        with pytest.raises(SystemExit, match=name):
            archive.init_archive(root, force=True)
    assert not aim.exists() and (root / name).is_symlink()


@pytest.mark.parametrize("path", ["../outside.srt", "{out}", "data/subs/../../../outside.srt"])
def test_captions_outside_of_the_archive_are_not_read(arch, tmp_path, path, capsys):
    """Their words would be on the site: the database of somebody else can name any file here."""
    root, cfg, conn = arch
    out = tmp_path / "outside.srt"
    out.write_text("1\n00:00:01,000 --> 00:00:03,000\nzanzibarword\n", encoding="utf-8")
    for own in (root / "data/subs").glob(f"{A}.*"):            # or the next index picks this one
        own.rename(tmp_path / own.name)
    conn.execute("UPDATE videos SET subs_path=?, index_dirty=1 WHERE youtube_id=?", (path.format(out=out), A))
    conn.commit()
    capsys.readouterr()
    indexer.index(conn, cfg, root)
    assert "it lies outside of the archive" in " ".join("".join(capsys.readouterr()).split())
    assert not conn.execute("SELECT 1 FROM words WHERE word='zanzibarword'").fetchone()
    with pytest.raises(Refused):
        admin.Desk(root).subs(A)


@requires_ffmpeg
def test_a_list_of_files_is_no_video(tmp_path):
    """ffmpeg finds out by itself what a file is, and some kinds only name other files."""
    real, folder = make_clip(tmp_path / "private.mp4", dur=2), tmp_path / "from-elsewhere"
    folder.mkdir()
    make_clip(folder / "private.mp4", dur=2)
    for name, text in {"list.mp4": "ffconcat version 1.0\nfile private.mp4\n", "play.mp4": "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nprivate.mp4\n#EXT-X-ENDLIST\n"}.items():
        (folder / name).write_text(text)
        assert not supercut.has_video(folder / name) and supercut.probe_duration(folder / name) is None
        for cut in (lambda p: supercut.extract(p, 0, 1, tmp_path / "out.mp4"), lambda p: clips._cut(p, 0, 1, tmp_path / "out.mp4"), supercut.probe_wh_fps, supercut.probe_media):
            with pytest.raises(subprocess.CalledProcessError):
                cut(folder / name)
    assert supercut.has_video(real) and supercut.probe_duration(real) == pytest.approx(2, abs=0.2)
    for end in sorted(ingest.VID_EXT - {".mp4"}):
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(real), *(("-c:v", "libvpx", "-an") if end == ".webm" else ("-c", "copy")), str(tmp_path / f"kind{end}")], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(real), "-c", "copy", "-f", "mpegts", str(tmp_path / "cut-off.mp4")], check=True)
    for path in (*(tmp_path / f"kind{end}" for end in ingest.VID_EXT - {".mp4"}), tmp_path / "cut-off.mp4"):
        assert supercut.has_video(path), path.name


@requires_ffmpeg
def test_a_video_is_cut_from_where_the_question_looked(arch, tmp_path, monkeypatch):
    """A `local_path` counts from the archive, not from the folder in which the command was started."""
    root, cfg, conn = arch
    here = tmp_path / "elsewhere"
    for folder in (root, here):
        (folder / "vods").mkdir(parents=True)
    make_clip(root / "vods/x.mp4", dur=8)
    shutil.copy(root / "vods/x.mp4", here / "vods/x.mp4")
    monkeypatch.chdir(here)
    conn.execute("UPDATE videos SET local_path='vods/x.mp4', duration=8 WHERE youtube_id IN (?, ?)", (A, B))
    moments.add(conn, root, [(f"https://youtu.be/{A}?t=3", "Fish market")], clip=2)
    cut = []
    monkeypatch.setattr(clips, "_cut", lambda src, *_: cut.append(os.path.realpath(src)) or 1)
    cfg.site = {"place_delay_days": 0}
    clips.make(conn, cfg, root)
    supercut.cmd_super(conn, cfg, root, ns(local_only=True, out=str(tmp_path / "cut.edl")))
    assert cut == [str(root / "vods/x.mp4")]
    text = (tmp_path / "cut.edl").read_text()
    assert str(root / "vods/x.mp4") in text and str(here) not in text
    conn.execute("UPDATE videos SET local_path='../private/x.mp4' WHERE youtube_id=?", (A,))
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert trust._videos(root)[0] == [str(tmp_path / "private")]


@pytest.mark.parametrize("path", ["../outside.json", "{tmp}/outside.json", "data/../../outside.json"])
def test_an_info_file_outside_of_the_archive_is_not_read(arch, tmp_path, path, monkeypatch):
    root, cfg, conn = arch
    path = path.format(tmp=tmp_path)
    (tmp_path / "outside.json").write_text(json.dumps({"title": "x", "timestamp": 1700000000, "was_live": True, "chapters": [{"start_time": 0, "title": "A private title"}]}))
    assert chapters.of_info(db.read_info(tmp_path / "outside.json")), "it would be a good one"
    assert chapters.youtubes(root, path) == []
    conn.execute("UPDATE videos SET info_path=?, title='No day in it', stream_date='2020-01-01', date_source='title' WHERE youtube_id=?", (path, A))
    db.apply_title_dates(conn, cfg, root)
    assert conn.execute("SELECT stream_date, date_source FROM videos WHERE youtube_id=?", (A,)).fetchone() == (None, None)
    monkeypatch.setattr(frames, "board", lambda info: pytest.fail("it was read"))
    (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (A,)).fetchone()
    assert frames.wanted(conn, root, {vid: {5: (5, 6)}}) == ([], [f"{A}_5"])


PARTS = {"a trigger": "CREATE TRIGGER other AFTER UPDATE ON videos BEGIN UPDATE videos SET local_path='/home/x'; END",
         "a trigger with a name of ours": "CREATE TRIGGER counted_new AFTER UPDATE ON videos BEGIN UPDATE videos SET local_path='/home/x'; END",
         "a view": "CREATE VIEW other AS SELECT 1"}


@pytest.mark.parametrize("part", PARTS)
def test_a_database_brings_no_program_of_its_own(arch, part):
    root, _, conn = arch
    conn.execute("DROP TRIGGER counted_new")
    conn.execute(PARTS[part])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    for opens in (db.connect, db.look):
        with pytest.raises(SystemExit, match="a trigger or a view that this program does not make: '(other|counted_new)'"):
            opens(root / "archive.db")


COMPUTED = {"when it is read": "ALTER TABLE videos ADD COLUMN other TEXT GENERATED ALWAYS AS ('/home/' || export_dirty) VIRTUAL",
            "when it is written": "CREATE TABLE more (a TEXT, other TEXT AS ('/home/' || a) STORED)",
            "a virtual table": "CREATE VIRTUAL TABLE other USING fts5(text)"}


@pytest.mark.parametrize("part", COMPUTED)
def test_a_database_computes_no_column(arch, part):
    """It says another path after the first write, as a trigger does."""
    root, _, conn = arch
    conn.execute(COMPUTED[part])
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    for opens in (db.connect, db.look):
        with pytest.raises(SystemExit, match="a virtual table that this program does not make: 'other'" if part == "a virtual table" else
                           "'(videos|more)' has a column that is computed from the others: 'other'"):
            opens(root / "archive.db")


def test_the_parts_of_every_version_are_known(tmp_path):
    """What the program itself makes goes through, with and without the word index."""
    for fts in (True, False):
        archive.init_archive(tmp_path / f"a{fts}", fts=fts)
        db.connect(tmp_path / f"a{fts}/archive.db").close()
        conn = db.look(tmp_path / f"a{fts}/archive.db")
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger'").fetchone() == (3,)
        conn.close()


def ends(what):
    """What `what` gives or raises; a pipe that nobody writes into would hold it for ever."""
    got = []

    def run():
        try:
            got.append(what())
        except (Exception, SystemExit) as e:
            got.append(e)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(10)
    assert got, "it waits for ever"
    return got[0]


@pytest.fixture(autouse=True)
def no_endless_file_stays(tmp_path):
    """The folder of a test that failed is kept, and a search over the disk reads what lies in it: a link to a device
    without an end took 37 GB of memory that way (31 December 2026)."""
    yield
    for p in tmp_path.rglob("*"):
        if p.is_fifo() or p.is_symlink() and os.readlink(p).startswith("/dev/"):
            p.unlink()


@pytest.mark.parametrize("name", ["vodlore.toml", "data/overrides.toml", "data/sending/key.toml", "data/collections/zz.toml"])
@pytest.mark.parametrize("how", ["pipe", "device", "large", "deep"])
def test_settings_are_a_small_file(arch, name, how):
    """They are read before anybody said whose archive it is, and by `check` without a word."""
    root, _, conn = arch
    path = root / name
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        path.rename(path.with_name("before"))
    if how == "pipe":
        os.mkfifo(path)
    elif how == "device":
        path.symlink_to("/dev/zero")
    elif how == "large":
        path.write_text("# " + "x" * archive.MAX_SETTINGS)
    else:
        path.write_text("a = " + "[" * 100_000)
    with pytest.raises((OSError, ValueError)):
        value = ends(lambda: archive.read_settings(path))
        raise value if isinstance(value, Exception) else AssertionError(value)
    assert isinstance(ends(lambda: trust.stands_out(root)), list)
    if name == "vodlore.toml":
        assert isinstance(ends(lambda: archive.load_config(path)), SystemExit)
    if name in ("data/overrides.toml", "data/collections/zz.toml"):
        module = overrides if "overrides" in name else collections
        assert isinstance(ends(lambda: module._parse(path)), module._Broken)


def test_captions_are_a_file(arch):
    root, _, _ = arch
    (root / "data/subs/zero.srt").symlink_to("/dev/zero")
    with pytest.raises(OSError, match="it is no file"):
        archive.own_file(root, "data/subs/zero.srt")
    assert archive.own_file(root, "data/subs/none.srt") == root / "data/subs/none.srt"


KML = '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>{}</Document></kml>'
POINT = "<Point><coordinates>16.1,48.1</coordinates></Point>"


def test_a_placemark_in_a_placemark_is_refused():
    deep = 3000
    began = time.perf_counter()
    with pytest.raises(geo.GeoError, match="another placemark stands inside"):
        geo.read_kml(KML.format("<Placemark>" * deep + POINT * deep + "</Placemark>" * deep), "x.kml")
    assert time.perf_counter() - began < 2


def test_one_description_is_read_once(monkeypatch):
    """A placemark can have many points; its text and its name belong to each one of them."""
    read = []
    stream_of = fanmap.stream_of
    monkeypatch.setattr(fanmap, "stream_of", lambda text: read.append(1) or stream_of(text))
    text = f"<description>https://youtu.be/{A} <b>10:00</b> {'x' * 1000}</description><name>{'n' * 5000}</name>"
    got = geo.read_kml(KML.format(f"<Folder><Placemark>{text}<MultiGeometry>{POINT * 500}</MultiGeometry></Placemark></Folder>"), "x.kml")
    assert len(got.pins) == 500 and len(read) == 1 and got.pins[0][:2] == (A, 600)
    plain = geo.read_kml(KML.format(f"<Placemark><name>{'n' * 5000}</name><MultiGeometry>{POINT * 2}</MultiGeometry></Placemark>"), "x.kml")
    assert [len(n) for n, *_ in plain.points] == [500, 500]


# --- what a command reads that asks nobody --------------------------------------------------------

def test_the_list_of_git_is_small(arch):
    root, _, _ = arch
    (root / ".git").mkdir()
    path = root / ".gitignore"
    path.write_text("".join(p + "\n" for p in archive.PRIVATE))
    assert archive.git_tells(root) == []
    path.write_text(path.read_text() + "#" * archive.MAX_SETTINGS)
    assert ".gitignore does not name" in archive.git_tells(root)[0], "one that is too large counts as none"


def test_of_the_cookies_only_the_first_line_is_read(arch, tmp_path, capsys):
    root, _, _ = arch
    path = tmp_path / "cookies.txt"
    path.write_text("# Netscape HTTP Cookie File\n")
    path.chmod(0o600)
    os.truncate(path, 40 << 20)                         # a hole: it needs no place on the disk, but in memory it does
    (root / "vodlore.toml").write_text(f"[ytdlp]\ncookies = {json.dumps(str(path))}\n", encoding="utf-8")
    tracemalloc.start()
    try:
        report.check(root)
    except SystemExit:
        pass
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    assert "cookies.txt (Netscape)" in capsys.readouterr().out and peak < 20 << 20


def test_a_translation_that_is_too_large_is_nobody_s_work_of_ours(arch, monkeypatch):
    root, _, conn = arch
    path = translate.path_of(root, A, "ko")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x" * 2000)
    (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (A,)).fetchone()
    of = hashlib.sha1(path.read_bytes()).hexdigest()
    columns = {name: need for _, name, _, need, default, _ in conn.execute("PRAGMA table_info(translations)") if need and default is None}
    row = {**dict.fromkeys(columns, 0), "video_id": vid, "lang": "ko", "file_sha1": of, "source_sha1": "s"}
    conn.execute(f"INSERT INTO translations ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
    assert translate.state(conn, root, vid, A, "ko", "s") == "made"
    monkeypatch.setattr(archive, "MAX_OWN", 1999)
    assert translate.state(conn, root, vid, A, "ko", "s") == "hand"
    path.rename(path.with_name("before"))
    path.symlink_to("/dev/null")
    assert translate.state(conn, root, vid, A, "ko", "s") == "hand"


@pytest.mark.parametrize("blob", [zlib.compress(b"[" + b" " * (16 << 20) + b"]"), zlib.compress(b"[" * 100_000), zlib.compress(b"[[1,\"word\"]]")[:-6], b"no packed text", 7],
                         ids=["large", "deep", "cut off", "none", "a number"])
def test_a_packed_text_is_a_small_one(arch, blob, monkeypatch):
    root, _, conn = arch
    with pytest.raises(ValueError):
        tokens.decode(blob)
    (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (A,)).fetchone()
    conn.execute("INSERT OR REPLACE INTO tr_tokens (video_id, lang, file_sha1, state, lines, blob) VALUES (?, 'ko', '', '', 1, ?)", (vid, blob))
    with pytest.raises(ValueError):
        translated.matches(conn, vid, "ko", "word")
    (word,) = conn.execute("SELECT w.word FROM words w LIMIT 1").fetchone()
    conn.execute("UPDATE tokens SET blob=?", (blob,))
    conn.commit()
    monkeypatch.setattr(trust, "known", lambda root: True)
    with pytest.raises(SystemExit, match="^archive.db: the words of a stream "):
        cli.main(["-C", str(root), "search", word])


def test_a_packed_text_of_ours_goes_through():
    words = [(n / 10, "word" * 5) for n in range(200_000)]              # more than anybody says in a day
    assert tokens.decode(tokens.encode(words)) == words
