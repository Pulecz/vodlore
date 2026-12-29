"""Chapters corrected by hand (D-137, DESIGN section 24): `data/chapters/<youtube id>.toml`.

    [[chapter]]
    t = "1:02:30"
    title = "The ferry"

The file holds every chapter of its stream and stands in the place of YouTube's. Without the
file, or with no chapter in it, YouTube's are used again: they stay in data/info/.
"""

import hashlib, json
from pathlib import Path

from . import db, diary, moments, ui
from .diary import Broken

DIR = "data/chapters"
KNOWN = {"chapter": {"t", "title"}}
MAX_TITLE = 200


def parse(text):
    """[(second, title)] in the order of the stream; raises Broken."""
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        try:
            t = moments.seconds(b.get("t"))
        except ValueError as e:
            raise Broken(f"chapter {i}: {e}")
        title = b.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE:
            raise Broken(f"chapter {i}: a chapter needs a title of at most {MAX_TITLE} letters")
        if t in out:
            raise Broken(f"chapter {i}: two chapters begin at {moments.clock(t)}")
        out[t] = " ".join(title.split())
    return sorted(out.items())


def of_info(info):
    """The same of YouTube's info.json. A chapter without a real second or a text is left out."""
    found = info.get("chapters") if isinstance(info, dict) else None
    out = []
    for ch in found if isinstance(found, list) else ():
        t, title = (ch.get("start_time", 0.0), db.text_of(ch.get("title", ""), MAX_TITLE)) if isinstance(ch, dict) else (None, None)
        if title is not None and (t := db.number_of(t)) is not None:
            out.append((t, title))
    return out


def write(conn, vid, rows):
    conn.execute("DELETE FROM chapters WHERE video_id=?", (vid,))
    conn.executemany("INSERT INTO chapters (video_id, seq, t, title) VALUES (?,?,?,?)",
                     ((vid, i, t, title) for i, (t, title) in enumerate(rows)))


def youtubes(root, info_path):
    """What YouTube says, from the file that `fetch` left; [] when there is none."""
    try:
        return of_info(json.loads((Path(root) / info_path).read_text(encoding="utf-8"))) if info_path else []
    except (OSError, ValueError):
        return []


def apply(conn, root):
    """Bring the `chapters` table in line with the files. A file that can not be read changes
    nothing: what it said before still holds."""
    ids = {y: (vid, sha, info) for y, vid, sha, info in conn.execute("SELECT youtube_id, id, chapters_sha1, info_path FROM videos")}
    by_hand, unread, unknown = {}, set(), []
    for path in sorted((Path(root) / DIR).glob("*.toml")):
        yid = path.stem
        try:
            rows = parse(path.read_text(encoding="utf-8"))
        except (Broken, UnicodeDecodeError) as e:
            ui.warn(f"{DIR}/{path.name}: {e} - file SKIPPED, the chapters of its last good text are kept")
            unread.add(yid)
            continue
        if yid not in ids:
            unknown.append(yid)
        elif rows:
            by_hand[yid] = rows
    ui.warn_missing(DIR, unknown, "their chapters wait until it has them")
    changed = 0
    with conn:
        for yid, (vid, sha, info) in ids.items():
            rows = by_hand.get(yid)
            want = hashlib.sha1(json.dumps(rows).encode()).hexdigest() if rows else None
            if want == sha or yid in unread:
                continue
            write(conn, vid, rows or youtubes(root, info))
            conn.execute("UPDATE videos SET chapters_sha1=?, export_dirty=1 WHERE id=?", (want, vid))
            changed += 1
    if changed:
        print(f"chapters: {changed} stream(s) changed, {len(by_hand)} corrected by hand")

