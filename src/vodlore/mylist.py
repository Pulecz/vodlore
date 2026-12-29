
"""The file that a visitor's own list saves (T-076, T-077): `vodlore super --list` makes one
video of it.

    {"file": "list", "version": 1, "name": "Soup in every country", "moments": [
      {"video": "<youtube id>", "t": "1:02:45", "seconds": 20, "title": "..."}]}

It comes from outside, so it is data and nothing else, like a helper's file (suggestions.py): one
field that is not as it should be, and the whole file is refused.
"""

import json
from pathlib import Path

from . import diary, moments, takeout
from .diary import Broken
from .report import EFF_DATE
from .subs import fmt_ts
from .suggestions import JOINERS, _only, _shown
from .ui import warn

MAX_BYTES = 256 * 1024
MOST, LONGEST = 100, 120         # LIST_MOST in site/common.js, LENGTHS in site/mylist.js


def parse(text):
    """{"name", "moments": [(youtube id, seconds into it, how long, title)]}; raises Broken."""
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise Broken(f"it is larger than {MAX_BYTES // 1024} KB; the site never writes such a file")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise Broken("it is not a file that the site wrote, or it was cut off")
    if not isinstance(data, dict) or data.get("file") != "list":
        raise Broken("it is no list of moments (\"Save as a file\" on the Moments page writes one)")
    if data.get("version") != 1 or isinstance(data["version"], bool):
        raise Broken("a newer version of vodlore wrote it; update this one")
    _only(data, {"file", "version", "name", "moments"}, "the file")
    rows = data.get("moments")
    if not isinstance(rows, list) or not 0 < len(rows) <= MOST:
        raise Broken(f"it needs 1 to {MOST} moments")
    return {"name": _said(data.get("name", ""), "the name"),
            "moments": [_moment(m, f"moment {i}") for i, m in enumerate(rows, 1)]}


def _moment(m, where):
    if not isinstance(m, dict):
        raise Broken(f"{where} is none")
    _only(m, {"video", "t", "seconds", "title"}, where)
    if missing := sorted({"video", "t", "seconds"} - m.keys()):
        raise Broken(f"{where} has no {missing[0]!r}")
    if not isinstance(m["video"], str) or not diary.YID_RE.fullmatch(m["video"]):
        raise Broken(f"{where} names no stream")
    try:
        t = moments.seconds(m["t"])
    except ValueError:
        raise Broken(f"{where} has a time that is none: {_shown(str(m['t']))}")
    n = m["seconds"]
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= LONGEST:
        raise Broken(f"{where} is not 1 to {LONGEST} seconds long")
    return m["video"], t, n, _said(m.get("title", ""), where)


def _said(text, where):
    """One line without signs that do something. Titles of YouTube have such signs now and then, so
    they are dropped here; a helper's file is refused for them."""
    if not isinstance(text, str):
        raise Broken(f"{where} has a text that is none")
    return "".join(c for c in " ".join(text.split()) if c.isprintable() or c in JOINERS)[:400]


def read(path):
    try:
        with open(path, "rb") as f:
            text = f.read(MAX_BYTES + 1).decode("utf-8")
        return parse(text)
    except OSError as e:
        raise SystemExit(f"super: {path}: {e.strerror}")
    except UnicodeDecodeError:
        raise SystemExit(f"super: {path}: it is no text file")
    except Broken as e:
        raise SystemExit(f"super: {path}: {e}")


def matched(conn, path, pre, post):
    """The moments as supercut._matches gives them, one row for each, in the order of the list.
    What the site keeps to itself stays out of a video too, whoever wrote the list."""
    out, blocked = [], takeout.blocked_of(conn)
    for yid, t, n, title in read(Path(path))["moments"]:
        row = conn.execute(f"SELECT {EFF_DATE}, duration, local_path, yt_removed_at IS NOT NULL, cuts, held, off_site "
                           "FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        at = f"{yid} at {fmt_ts(t)}"
        if row is None:
            warn(f"{at}: this archive has no such stream - left out")
            continue
        date, dur, local, removed, cuts, held, off = row
        a, b = max(0.0, t - pre), t + n + post
        if dur:
            b = min(b, float(dur))
        if off or any(x < b and a < y for x, y in json.loads(takeout.spans(cuts, held) or "[]")):
            warn(f"{at}: the site does not show this minute - left out")
        elif b <= a or dur and t >= dur:
            warn(f"{at}: the stream is over before that - left out")
        else:
            out.append((yid, date, dur, local, removed, [(a, b, takeout.clean(title, blocked))]))
    return out

