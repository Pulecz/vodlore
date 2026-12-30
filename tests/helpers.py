"""Importable test helpers (conftest fixtures can't be imported; these can)."""

import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

A, B, C = "A" * 11, "B" * 11, "C" * 11
SEED_NOW = 1_700_000_000


def write_srt(path, entries):
    """entries = [(start_seconds, text_line), ...] -> minimal SRT."""
    def ts(s):
        h, rem = divmod(int(s), 3600)
        m, sec = divmod(rem, 60)
        return f"{h:02d}:{m:02d}:{sec:02d},000"
    cues = [f"{i+1}\n{ts(s)} --> {ts(s + 1)}\n{text}\n"
            for i, (s, text) in enumerate(entries)]
    path.write_text("\n".join(cues), encoding="utf-8")


TRIP1 = f"""title = "Trip One"
kind = "trip"          # or "tag"
# sync = false

[[videos]]
youtube_id = "{A}"
day = 1
# 2024-03-01  t-AA

[[videos]]
youtube_id = "{C}"
day = 2
# 2023-06-01  t-CC
"""


def seed_archive(root_dir, collection=False):
    """Three indexed videos (A/B in 2024, C in 2023; A has one chapter) - the
    shared fixture of the export + browser suites. C's track is tagged Korean so
    the `l=` language facet has something to tell apart. `collection=True` also
    puts A+C in a trip 'trip1' so the `c=` facet has something to match. Returns
    (root, cfg, conn); the caller closes conn."""
    from vodlore import archive, db, indexer
    root = archive.init_archive(root_dir, fts=False)
    conn = db.connect(root / "archive.db")
    cfg = archive.Config()
    data = [(A, "2024-03-01", "en", [(1, "hello world"), (10, "hello again")]),
            (B, "2024-03-05", "en", [(2, "bear world")]),
            (C, "2023-06-01", "ko", [(3, "old bear")])]
    for yid, date, lang, entries in data:
        write_srt(root / "data" / "subs" / f"{yid}.{lang}.srt", entries)
        conn.execute(
            "INSERT INTO videos (youtube_id, title, stream_date, duration, subs_path, "
            "subs_status) VALUES (?,?,?,3600,?,'fetched')",
            (yid, f"t-{yid[:2]}", date, f"data/subs/{yid}.{lang}.srt"))
    conn.execute("INSERT INTO chapters (video_id, seq, t, title) VALUES (1, 0, 5.0, 'intro')")
    if collection:
        conn.execute("INSERT INTO collections (id, slug, title, kind) VALUES (1,'trip1','Trip One','trip')")
        conn.executemany("INSERT INTO video_collections (video_id, collection_id, day) VALUES (?,1,?)",
                         [(1, 1), (3, 2)])
        (root / "data/collections").mkdir(parents=True, exist_ok=True)
        (root / "data/collections/trip1.toml").write_text(TRIP1, encoding="utf-8")
    conn.commit()
    indexer.index(conn, cfg, root, now=SEED_NOW)
    return root, cfg, conn


def give_pictures(root, *yids):
    """A small picture file of each video, as `vodlore pictures` leaves it (D-119)."""
    (root / "data/pictures").mkdir(parents=True, exist_ok=True)
    for yid in yids:
        (root / f"data/pictures/{yid}.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"picture" * 40)


def german_archive(root_dir):
    """Another streamer (T-050): a made-up gardening channel in German, who never travels. No
    trips, collections, places, moments or chapters; one stream has no captions and no date."""
    from vodlore import archive, db, indexer
    root = archive.init_archive(root_dir, fts=False)
    conn = db.connect(root / "archive.db")
    cfg = archive.Config()
    cfg.site = {"title": "Gr\u00fcner Daumen"}
    talk = ["Hallo zusammen, sch\u00f6n dass ihr da seid", "heute pflanzen wir Tomaten in gro\u00dfe T\u00f6pfe",
            "die Erde muss feucht sein", "Tomaten m\u00f6gen keine nassen Bl\u00e4tter", "bis n\u00e4chste Woche, tsch\u00fcss"]
    for n in range(12):
        yid, date = f"garten{n:05d}", f"{2023 + n // 5}-{n % 12 + 1:02d}-{n + 3:02d}"
        write_srt(root / "data" / "subs" / f"{yid}.de.srt",
                  [(60 * i + n, line) for i, line in enumerate(talk[n % 3:])])
        conn.execute(
            "INSERT INTO videos (youtube_id, title, stream_date, duration, subs_path, subs_status) "
            "VALUES (?,?,?,?,?,'fetched')",
            (yid, f"Gartenstunde {n + 1}: S\u00e4en, Gie\u00dfen, Fr\u00fcchte", date, 5400 + 300 * n,
             f"data/subs/{yid}.de.srt"))
    conn.execute("INSERT INTO videos (youtube_id, title, duration, subs_status) "
                 "VALUES ('garten99999', 'Fragen und Antworten', 3600, 'none')")
    conn.commit()
    indexer.index(conn, cfg, root, now=SEED_NOW)
    return root, cfg, conn


def raster_pmtiles(rgb):
    """A whole PMTiles v3 file with one tile, zoom 0: a 1 px PNG of one colour. Enough for
    the map library to draw the world in that colour."""
    def chunk(kind, body):
        return (struct.pack(">I", len(body)) + kind + body
                + struct.pack(">I", zlib.crc32(kind + body)))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(b"\0" + bytes(rgb))) + chunk(b"IEND", b""))
    size = len(png)                      # as a varint: seven bits a byte, low ones first
    varint = bytes([size & 127 | 128, size >> 7]) if size > 127 else bytes([size])
    directory = bytes([1, 0, 1]) + varint + bytes([1])   # one entry: id 0, run 1, size, offset 0
    meta = b"{}"
    at = 127
    head = b"PMTiles" + bytes([3]) + struct.pack(
        "<11Q", at, len(directory), at + len(directory), len(meta), 0, 0,
        at + len(directory) + len(meta), size, 1, 1, 1)
    head += bytes([1, 1, 1, 2, 0, 0])    # clustered, nothing compressed, PNG, zoom 0 to 0
    head += struct.pack("<4i", -1800000000, -850000000, 1800000000, 850000000) + bytes(9)
    assert len(head) == at
    return head + directory + meta + png


def old_slug(word):
    """The slug rule before D-046 (schema v2): unbounded readable part, 24-bit hash."""
    clean = re.sub(r"[^a-z0-9]+", "_", word.lower()).strip("_") or "w"
    return f"{clean}_{hashlib.sha1(word.encode('utf-8')).hexdigest()[:6]}"


def colliding_pair():
    """Two Hangul words the old rule mapped to ONE slug (defect D9). Every
    non-ASCII word shares the readable part "w", so 24 bits collide after a few
    thousand words; the search is deterministic."""
    seen = {}
    for a in range(0xAC00, 0xD7A4):
        for b in range(0xAC00, 0xAC40):
            word = chr(a) + chr(b)
            slug = old_slug(word)
            if slug in seen:
                return seen[slug], word
            seen[slug] = word
    raise AssertionError("no collision found")


FAKE_YTDLP_SCRIPT = """\
#!/usr/bin/env python3
'''Queue-driven fake yt-dlp: consumes numbered response specs from its own dir.'''
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
cnt = os.path.join(d, "count")
n = int(open(cnt).read()) + 1 if os.path.exists(cnt) else 1
open(cnt, "w").write(str(n))
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
spec_p = os.path.join(d, "%d.json" % n)
if not os.path.exists(spec_p):
    sys.stderr.write("fake yt-dlp: unexpected call #%d\\n" % n)
    sys.exit(97)
spec = json.load(open(spec_p))
for path, content in spec.get("files", {}).items():
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write(content)
sys.stdout.write(spec.get("stdout", ""))
sys.stderr.write(spec.get("stderr", ""))
sys.exit(spec.get("code", 0))
"""


class FakeYtdlp:
    """Fake yt-dlp binary for fetch tests. Each expected invocation consumes one
    response spec in order; an unexpected extra call exits 97 (fails the test)."""

    def __init__(self, tmp_path):
        self.dir = tmp_path / "fake-ytdlp"
        self.dir.mkdir()
        self.bin = self.dir / "yt-dlp"
        self.bin.write_text(FAKE_YTDLP_SCRIPT)
        self.bin.chmod(0o755)
        self.n = 0

    def expect(self, stdout="", stderr="", code=0, files=None):
        """files: {absolute_path: content} the fake writes (info.json, subs)."""
        self.n += 1
        (self.dir / f"{self.n}.json").write_text(json.dumps(
            {"stdout": stdout, "stderr": stderr, "code": code,
             "files": {str(k): v for k, v in (files or {}).items()}}))

    def calls(self):
        p = self.dir / "calls.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text().splitlines()]


def make_clip(path, dur=2, size="160x120", rate=30, freq=440):
    """Generate a tiny synthetic VOD (testsrc + sine) for supercut media tests."""
    subprocess.run(
        ["ffmpeg", "-y",
         "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={dur}",
         "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur}",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-ar", "48000", "-ac", "2", str(path)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return path


requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not on PATH",
)


def tick_all(conn, root, point="countries", but=()):
    """Somebody checked this point of every stream, but not of `but` (youtube ids)."""
    from vodlore import checks
    now, path = checks.POINTS[point][1](conn), checks.path_of(root, point)
    ticks = {yid: ("2026-01-02", "Ana", now.get(vid, "")) for vid, yid in conn.execute("SELECT id, youtube_id FROM videos") if yid not in but}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(checks.changed("", point, ticks, {}), encoding="utf-8")
    checks.apply(conn, root)


def in_towns(root, *rows):
    """data/diary/towns.toml: `rows` = (name, latitude, longitude, *youtube ids)."""
    (root / "data/diary").mkdir(parents=True, exist_ok=True)
    (root / "data/diary/towns.toml").write_text("".join(
        f'[[town]]\nname = "{name}"\ncountry = "NO"\nat = [{lat}, {lon}]\nvideos = {json.dumps(yids)}\n' for name, lat, lon, *yids in rows), encoding="utf-8")


def script(name):
    """A file of `scripts/` as a module."""
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent.parent / f"scripts/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def was_in(desk, asked):
    """Say where some streams were, as the page "Check" does; -> what the page "Countries" shows after it, with `saved`."""
    said = desk.questions.said(asked)
    return desk.where.list() | said


def go(page, name):
    """Open this page of the desk the way an address does; its menu has a test of its own (test_desk.py)."""
    page.evaluate("(to) => { window.location.hash = to; }", name)
    page.locator(f"#page-{name.split('/')[0]}").wait_for()
