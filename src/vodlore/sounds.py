"""The sound of heard streams, kept for a while so that a person can check the words (D-142).

`vodlore listen` puts the sound of a stream here instead of deleting it, and the admin's desk
plays it: a jump in a file on this disk takes no time, one in YouTube's player takes seconds.
It goes when somebody presses "Checked", when all sounds together are larger than `[listen]
keep_sound_gb` (the oldest first), when the disk gets low, and when its stream leaves the site.

Only sound, only in `data/`, never in `site/`: vodlore keeps no copy of a video (D-008).
"""

import datetime, json, os
from pathlib import Path

from .diary import KEY_RE

DIR = "data/heard/sound"
CHECKED = "data/heard/checked.json"       # {youtube id: the day somebody said the words are right}
TYPES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".webm": "audio/webm", ".opus": "audio/ogg", ".ogg": "audio/ogg", ".mp3": "audio/mpeg"}


def kept(root):
    """[(path, bytes)] of every sound here, the oldest first."""
    out = []
    for p in (Path(root) / DIR).glob("*"):
        if p.suffix in TYPES:
            try:
                s = p.stat()
            except FileNotFoundError:                 # "Checked" was pressed this moment
                continue
            out.append((s.st_mtime_ns, p, s.st_size))
    return [(p, size) for _, p, size in sorted(out)]


def of(root, yid):
    """The sound of one stream, or None."""
    return next((p for suffix in TYPES if (p := Path(root) / DIR / f"{yid}{suffix}").is_file()), None)


def keep(root, yid, sound, most):
    """Move a loaded sound here. `most`: bytes that all of them may take, with this one."""
    if not most or sound.suffix not in TYPES or not KEY_RE.fullmatch(yid):
        return None
    home = Path(root) / DIR
    home.mkdir(parents=True, exist_ok=True)
    drop(root, yid)
    path = home / f"{yid}{sound.suffix}"
    os.utime(sound)                                   # yt-dlp may have given it the day of the upload
    os.replace(sound, path)
    room(root, most)
    return path if path.exists() else None


def room(root, most):
    """Delete the oldest until all together take at most `most` bytes. Returns the bytes that went."""
    have = kept(root)
    over = gone = sum(size for _, size in have) - most
    for p, size in have:
        if over <= 0:
            break
        p.unlink(missing_ok=True)
        over -= size
    return max(0, gone - over)


def drop(root, yid):
    """Delete the sound of one stream. Returns its bytes."""
    gone = 0
    while p := of(root, yid):
        gone += p.stat().st_size
        p.unlink()
    return gone


def tidy(conn, root):
    """Delete the sound of streams that are not on the site any more."""
    for p, _ in kept(root):
        if conn.execute("SELECT 1 FROM videos WHERE youtube_id=? AND off_site=1", (p.stem,)).fetchone():
            p.unlink(missing_ok=True)


def checked(root):
    try:
        return json.loads((Path(root) / CHECKED).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def check(root, yid, day=None):
    """Remember that a person checked the words of this stream; `day` False: it is to be checked again."""
    have = checked(root)
    if day is False:
        if have.pop(yid, None) is None:
            return
    else:
        have[yid] = day or datetime.date.today().isoformat()
    path = Path(root) / CHECKED
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(have, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)

