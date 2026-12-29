"""Chosen moments (T-042, DESIGN section 19): `data/diary/moments.toml` is the truth.

    [[moment]]
    video = "<youtube id>"
    t = "1:02:45"
    title = "Fish market"
    tags = ["food"]
    start = true             # also under "Start here", for somebody new
    clip = 20                # seconds of an own clip; leave out for none

`add` takes a YouTube link with a time and appends a block. A broken file is skipped loudly
and the archive keeps the last good state, like overrides.toml.
"""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import diary, takeout, ui
from .diary import Broken, LATEST, MAX_CLIP
from .report import EFF_DATE, EFF_TITLE

FILE = diary.DIR / "moments.toml"
KNOWN = {"moment": {"video", "t", "title", "tags", "start", "clip"}}
CLOCK_RE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d\d)")
UNITS_RE = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?")


def seconds(text):
    """'1:02:45', '62:45', 3765, '3765', '3765s' or '1h2m45s' -> seconds; ValueError."""
    if isinstance(text, int) and not isinstance(text, bool) and 0 <= text < LATEST:
        return text
    if isinstance(text, str):
        m = CLOCK_RE.fullmatch(text.strip()) or (UNITS_RE.fullmatch(text.strip()) if text.strip() else None)
        if m:
            h, mi, s = (int((x or "0").lstrip("0")[:8] or 0) for x in m.groups())
            if (t := h * 3600 + mi * 60 + s) < LATEST:
                return t
    raise ValueError(f'a time looks like "1:02:45", got {repr(text)[:60] if not isinstance(text, int) else "a number that is too large or below 0"}')


def parse_link(text):
    """(youtube id, seconds) of a YouTube link with a time in it; ValueError."""
    u = urlparse(text.strip())
    host, q = (u.hostname or "").removeprefix("www.").removeprefix("m."), parse_qs(u.query)
    if host == "youtu.be":
        yid = u.path.strip("/")
    elif host in ("youtube.com", "youtube-nocookie.com"):
        yid = q.get("v", [""])[0] or u.path.rstrip("/").rsplit("/", 1)[-1]
    else:
        raise ValueError(f"not a YouTube link: {text!r}")
    if not diary.YID_RE.fullmatch(yid):
        raise ValueError(f"no video in the link {text!r}")
    at = (q.get("t") or q.get("start") or [""])[0] or u.fragment.removeprefix("t=")
    if not at:
        raise ValueError(f"no time in the link {text!r}; on YouTube use Share, then \"Start at\"")
    return yid, seconds(at)


def read(root):
    """{(youtube id, second): {title, tags, start, clip}} of moments.toml; raises Broken. The
    same moment twice: the later one counts."""
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else {}
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def parse(text):
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        where = f"moment {i}"
        yid, title, tags, clip = b.get("video"), b.get("title"), b.get("tags", []), b.get("clip")
        if not isinstance(yid, str) or not diary.YID_RE.fullmatch(yid):
            raise Broken(f"{where}: video must be an 11-letter youtube id")
        try:
            t = seconds(b.get("t"))
        except ValueError as e:
            raise Broken(f"{where}: {e}")
        if not isinstance(title, str) or not title.strip():
            raise Broken(f"{where}: a moment needs a title")
        if not isinstance(tags, list) or not all(isinstance(x, str) and x.strip() for x in tags):
            raise Broken(f'{where}: tags look like ["food", "people"]')
        if not isinstance(b.get("start", False), bool):
            raise Broken(f"{where}: start is true or false")
        if clip is not None and (isinstance(clip, bool) or not isinstance(clip, int)
                                 or not 1 <= clip <= MAX_CLIP):
            raise Broken(f"{where}: clip is a number of seconds from 1 to {MAX_CLIP}")
        out[yid, t] = {"title": " ".join(title.split()), "tags": [" ".join(x.split()) for x in tags],
                       "start": b.get("start", False), "clip": clip}
    return out


def apply(conn, root):
    """Sync the `moments` table with the file. Returns False for a broken file, which changes
    nothing."""
    try:
        found = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the moments of the last good "
                "file are kept")
        return False
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    unknown = sorted({y for y, _ in found if y not in ids})
    ui.warn_missing(FILE, unknown, "their moments wait until it has them")
    rows = {(ids[y], t, m["title"], json.dumps(m["tags"], ensure_ascii=False), int(m["start"]), m["clip"])
            for (y, t), m in found.items() if y in ids}
    if rows != set(conn.execute("SELECT video_id, t, title, tags, start, clip FROM moments")):
        with conn:
            conn.execute("DELETE FROM moments")
            conn.executemany("INSERT INTO moments VALUES (?,?,?,?,?,?)", sorted(rows, key=lambda r: r[:2]))
        print(f"moments: {len(rows)} in the archive")
    return True


def add(conn, root, items, tags=(), start=False, clip=None, dry=False):
    """Append [(link, title), ...]. Everything is checked before the first line is written."""
    try:
        have = read(root)
    except Broken as e:
        raise SystemExit(f"{FILE}: {e}; fix the file first")
    if clip is not None and not 1 <= clip <= MAX_CLIP:
        raise SystemExit(f"moments: --clip takes 1 to {MAX_CLIP} seconds")
    new = []
    for link, title in items:
        try:
            yid, t = parse_link(link)
        except ValueError as e:
            raise SystemExit(f"moments: {e}")
        title = " ".join(title.split())
        row = conn.execute(f"SELECT {EFF_DATE}, {EFF_TITLE}, duration, cuts, id FROM videos "
                           "WHERE youtube_id=?", (yid,)).fetchone()
        if not row:
            raise SystemExit(f"moments: {yid} is not in the archive")
        if not title:
            raise SystemExit(f"moments: {link}: give it a title")
        if row[2] and t >= row[2]:
            raise SystemExit(f"moments: {clock(t)} is after the end of {yid} ({clock(row[2])})")
        if takeout.in_cut(t, json.loads(row[3] or "[]")):
            raise SystemExit(f"moments: {clock(t)} of {yid} is taken out in data/overrides.toml")
        if (yid, t) in have or any(n[:2] == (yid, t) for n in new):
            print(f"  already there: {yid} {clock(t)}")
            continue
        new.append((yid, t, title, *row[:2]))
    out = []
    for yid, t, title, date, stream in new:
        print(f"  {date or 'undated'} {clock(t)}  {title}")
        out += ["", "[[moment]]", f'video = "{yid}"  # {diary.comment(date, stream)}',
                f't = "{clock(t)}"', f"title = {diary.quoted(title)}"]
        if tags:
            out.append(f"tags = [{', '.join(diary.quoted(x) for x in tags)}]")
        if start:
            out.append("start = true")
        if clip:
            out.append(f"clip = {clip}")
    if dry or not new:
        print(f"moments: would write {len(new)}" if new else "moments: nothing new to write")
        return len(new)
    diary.append(Path(root) / FILE, "# Chosen moments. Delete a block to undo it.", out)
    print(f"moments: wrote {len(new)} into {FILE}")
    apply(conn, root)
    return len(new)


def parse_lines(text):
    """[(link, title)] of pasted lines, as the site's "Suggest this moment" copies them: a
    link, a blank, the title. Empty lines are skipped."""
    return [(ln.split(None, 1) + [""])[:2] for ln in text.splitlines() if ln.strip()]


def clock(s):
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def build(conn, waiting=(), clips=None, quiet=(), own=()):
    """The list behind data/moments.json, newest stream first, None without one that may
    show. A cut minute, a blocked word and a fresh stream (D-106, D-107) stay out here too, and
    what a new stream says about hotels (`quiet`, D-162). `clips` is what clips.ready says, `own`
    the (video, second) that have a picture of their own (frames.ready)."""
    blocked, out = takeout.blocked_of(conn), []
    for vid, t, title, tags, start, cuts, held in conn.execute(
            f"SELECT m.video_id, m.t, m.title, m.tags, m.start, v.cuts, v.held FROM moments m "
            f"JOIN videos v ON v.id=m.video_id WHERE v.off_site=0 "
            f"ORDER BY COALESCE({EFF_DATE}, '') DESC, m.video_id DESC, m.t"):
        title = takeout.clean(title, blocked)
        if vid in waiting or not title or takeout.shut(t, cuts, held, quiet, title, *json.loads(tags)):
            continue
        entry = {"v": vid, "t": t, "title": title}
        tags = [x for x in (takeout.clean(x, blocked) for x in json.loads(tags)) if x]
        if tags:
            entry["tags"] = tags
        if start:
            entry["start"] = 1
        if (vid, t) in own:
            entry["at"] = 1
        if clips and (vid, t) in clips:
            entry["clip"], entry["len"] = clips[vid, t]
        out.append(entry)
    return out or None
