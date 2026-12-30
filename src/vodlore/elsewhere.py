"""Streams that YouTube does not have, and the recordings of streams at Twitch and Kick (D-227, D-229,
DESIGN section 31).

Such a stream is a row of `videos` like every other. In the place of YouTube's id it has a key of its own:

    170628.k3f9        the day it began, and four signs made from the second

YouTube's ids have no dot, so the two are never mistaken for each other. Those that a person or a list
brought stand in data/diary/streams.toml; those that were found at Twitch or Kick have a row in the table
`recordings`. A stream that is in neither is not on the site, and its number stays taken (D-010)."""

import datetime
import hashlib
import json
import re
from pathlib import Path

from . import diary, ui
from .diary import Broken

FILE = diary.DIR / "streams.toml"
FIRST = "# Streams without a video on YouTube: \"Streams that YouTube does not have\" in the manual. Delete a block to take its stream off the site."
KNOWN = {"stream": {"key", "day", "began", "seconds", "title", "from"}}
PLACES = {"twitch": "Twitch", "kick": "Kick"}
LISTS = {"vodfrogs": ["VODFrogs", "https://vodfrogs.com"]}        # what `from` can say; the site names them (D-228)
OWN = "GLOB '*.*'"                   # of a youtube_id: a key of our own
# An own stream whose countries nobody looked at says nothing about which country was first
ASIDE = f"(v.youtube_id {OWN} AND v.id NOT IN (SELECT video_id FROM checks WHERE point='countries'))"
SIGNS = "0123456789abcdefghijklmnopqrstuvwxyz"
BEGAN = "%Y-%m-%dT%H:%M:%SZ"
LONGEST = 60 * 86400                 # seconds: one stream of this kind went on for three weeks
SAME_LENGTH = 180                    # seconds between the lengths of one stream at two places
SAME_START = 15 * 60                 # seconds between the beginnings of one stream at two places


def is_own(yid):
    return "." in yid


def key(day, began, taken=()):
    """The key of a stream that began on `day` at `began` (seconds since 1970, or any text that tells it apart)."""
    for n in range(10_000):
        number = int.from_bytes(hashlib.sha256(f"{day} {began} {n}".encode()).digest()[:6], "big")
        name = f"{day[2:4]}{day[5:7]}{day[8:10]}." + "".join(SIGNS[number // 36 ** i % 36] for i in range(4))
        if name not in taken:
            return name
    raise ValueError(f"too many streams on {day}")


def parse(text):
    """{key: {key, day, began, seconds, title, from}}; raises Broken."""
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        where, k = f"stream {i}", b.get("key")
        if not isinstance(k, str) or not diary.OWN_RE.fullmatch(k):
            raise Broken(f"{where}: key is the day, a dot and four letters or digits, like \"170628.k3f9\"")
        if k in out:
            raise Broken(f"{where}: the key {k} stands there twice")
        try:
            day = datetime.date.fromisoformat(b["day"]).isoformat()
            began = seconds_of(b["began"]) if "began" in b else None
        except (KeyError, TypeError, ValueError):
            raise Broken(f"{where}: day is like \"2017-06-28\", and began like \"2017-06-28T08:28:37Z\"")
        n = b.get("seconds", 0)
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= LONGEST:
            raise Broken(f"{where}: seconds is how long it was, a whole number")
        if not all(isinstance(b.get(x, ""), str) for x in ("title", "from")):
            raise Broken(f"{where}: title and from are texts")
        out[k] = {"key": k, "day": day, "began": began, "seconds": n, "title": one_line(b.get("title", "")), "from": b.get("from", "")}
    return out


def seconds_of(text):
    """2017-06-28T08:28:37Z as seconds since 1970."""
    return int(datetime.datetime.strptime(text, BEGAN).replace(tzinfo=datetime.UTC).timestamp())


def began_of(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.UTC).strftime(BEGAN)


def one_line(text):
    from . import db  # local: db is imported by most of what this module needs
    return db.text_of(text) or ""


def apply(conn, root):
    """Bring the file into `videos`. False for a broken one, which changes nothing."""
    path = Path(root) / FILE
    try:
        have = parse(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (Broken, UnicodeDecodeError) as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the streams of the last good file are kept")
        return False
    there = {r[0]: r[1:] for r in conn.execute(f"SELECT youtube_id, title, stream_ts, stream_date, duration, unlisted FROM videos WHERE youtube_id {OWN}")}
    found = {y for (y,) in conn.execute(f"SELECT youtube_id FROM videos WHERE youtube_id {OWN} AND id IN (SELECT video_id FROM recordings)")}
    new = {k: (e["title"], e["began"], e["day"], float(e["seconds"]), 0) for k, e in have.items()}
    gone = [k for k, row in there.items() if k not in have and k not in found and not row[4]]
    with conn:
        for k, row in new.items():
            if k not in there:
                add(conn, k, *row[:4])
            elif there[k] != row:
                conn.execute("UPDATE videos SET title=?, stream_ts=?, stream_date=?, duration=?, unlisted=?, export_dirty=1 WHERE youtube_id=?", (*row, k))
        conn.executemany("UPDATE videos SET unlisted=1, export_dirty=1 WHERE youtube_id=?", ((k,) for k in gone))
    if fresh := len(new.keys() - there.keys()):
        print(f"streams: {fresh} new without a video on YouTube")
    if gone:
        print(f"streams: {len(gone)} not in {FILE.name} any more, the next export takes them off the site")
    return True


def add(conn, k, title, began, day, seconds):
    """A row for a stream without a video. 'unavailable': no run asks YouTube for it. Returns its number."""
    return conn.execute("INSERT INTO videos (youtube_id, title, stream_ts, stream_date, date_source, duration, subs_status, first_seen_at, index_dirty) "
                        "VALUES (?,?,?,?,'stream',?,'unavailable',?,0)", (k, title, began, day, seconds, began)).lastrowid


# --- the recordings ------------------------------------------------------------------------

def pieces(video, recording=(0, ())):
    """[[from, plus], ...]: from the second `from` of the video on, a second of it is `plus` later in the
    recording. Both are (the second of the stream where it begins, [(second, how many are missing there)])."""
    start, gaps = video
    plus = [[0, round(start - recording[0])]]
    for at, skip in gaps:
        plus.append([round(at), plus[-1][1] + round(skip)])
    if recording[1]:                       # a recording that lacks parts itself: no second of it is sure after the first
        first = min(at for at, _ in recording[1])
        plus = [[a, p] for a, p in plus if a + p < first] or plus[:1]
    return plus


def keep(conn, vid, place, native, shifts, closed=0, began=None):
    """Note a recording of a stream. True when it is new or says something else than before."""
    row = (began, json.dumps(shifts), int(closed))
    if conn.execute("SELECT began, shifts, closed FROM recordings WHERE place=? AND native=? AND video_id=? AND gone=0", (place, native, vid)).fetchone() == row:
        return False
    conn.execute("INSERT INTO recordings (place, native, video_id, began, shifts, closed) VALUES (?,?,?,?,?,?) "
                 "ON CONFLICT(place, native, video_id) DO UPDATE SET began=excluded.began, shifts=excluded.shifts, closed=excluded.closed, missed=0, gone=0", (place, native, vid, *row))
    conn.execute("UPDATE videos SET export_dirty=1 WHERE id=?", (vid,))
    return True


def of_site(conn):
    """{video id: {"twitch": [id, [[from, plus], ...]], "kick": [id, [...], 1]}}; the 1: for subscribers."""
    out = {}
    for vid, place, native, shifts, closed in conn.execute("SELECT video_id, place, native, shifts, closed FROM recordings WHERE gone=0 ORDER BY video_id, place, native"):
        out.setdefault(vid, {}).setdefault(place, [native, json.loads(shifts), *([1] if closed else [])])
    return out


def credit(conn, root):
    """[[name, address]] of the lists that the site has something from."""
    try:
        found = {s["from"] for s in parse((Path(root) / FILE).read_text(encoding="utf-8")).values()}
    except (OSError, ValueError):
        found = set()
    found |= {source for (source,) in conn.execute("SELECT DISTINCT t.source FROM towns t JOIN videos v ON v.id=t.video_id WHERE v.off_site=0")}
    return [said for name, said in LISTS.items() if name in found]


# --- a stream gets its video ---------------------------------------------------------------

WORD = re.compile(r"[^\W_]{2,}")
ALIKE = 0.5                          # of the words of the shorter title


def alike(a, b):
    """The share of the words of the shorter title that the other one has, too. Numbers are left out: they are mostly the day."""
    a, b = ({w.lower() for w in WORD.findall(t) if not w.isdigit()} for t in (a, b))
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def as_long(a, b):
    """Whether two lengths in seconds are those of one stream that nobody cut."""
    return abs(a - b) <= SAME_LENGTH


def shown_by(videos, title, day, seconds):
    """The YouTube ids of those `videos` [(youtube id, number, day, title)] that show a stream which began on `day`
    and went on for `seconds`: at most a day away from it, and with a title like it."""
    first = datetime.date.fromisoformat(day)
    a, b = ((first + datetime.timedelta(days=n)).isoformat() for n in (-1, 1 + int(seconds) // 86400))
    return [y for y, _, d, t in videos if d and a <= d <= b and alike(title, t or "") >= ALIKE]


def twin(conn, title, day):
    """(number, key) of the stream without a video that a new video on YouTube shows: at most a day away and
    with a title like it, the one most like it. None when there is none."""
    if not day:
        return None
    rows = conn.execute(f"SELECT id, youtube_id, COALESCE(title_override, title, '') FROM videos WHERE youtube_id {OWN} AND unlisted=0 "
                        "AND ABS(julianday(COALESCE(date_override, stream_date)) - julianday(?)) <= 1", (day,)).fetchall()
    best = max(((alike(title or "", t), vid, k) for vid, k, t in rows), default=(0, 0, ""))
    return best[1:] if best[0] >= ALIKE else None


def became(conn, root, k, yid, seconds=0):
    """The stream with the key `k` is the video `yid` now. It keeps its number, and the files say the new id. `seconds`:
    how long the video is. When something was cut out, no second of the recording is known in it any more, and
    neither are those of the words that were heard at Twitch: they go."""
    from . import chapters, fixes, indexer, listen, sounds  # local: they import what imports this
    root = Path(root)
    vid, long, subs_path = conn.execute("SELECT id, COALESCE(duration, 0), subs_path FROM videos WHERE youtube_id=?", (k,)).fetchone()
    whole = as_long(long, seconds)
    if not whole:
        conn.execute("UPDATE recordings SET shifts='[]' WHERE video_id=?", (vid,))
    for old in [*(root / listen.DIR).glob(f"{k}.*.srt"), *(root / sounds.DIR).glob(f"{k}.*"), root / fixes.DIR / f"{k}.toml", root / chapters.DIR / f"{k}.toml"]:
        if old.exists() and whole:
            old.rename(old.with_name(old.name.replace(k, yid, 1)))
        elif old.exists() and old.parent.name in ("heard", "sound"):
            old.unlink()
    if subs_path and whole:
        conn.execute("UPDATE videos SET subs_path=? WHERE id=?", (subs_path.replace(k, yid), vid))
    elif subs_path:
        indexer.forget(conn, vid)
    path = root / FILE
    if path.exists():                    # it stood there because it had no video
        from . import edits  # local: it imports most modules
        text = path.read_text(encoding="utf-8")
        try:
            mine = [e for e in edits.KINDS["stream"].entries(text) if e.get("key") == k]
            path.write_text(edits.KINDS["stream"].takes(text, mine), encoding="utf-8")
        except (ValueError, KeyError, IndexError):
            ui.warn(f"{FILE}: the block of {k} could not be taken out, please delete it by hand: the stream is {yid} on YouTube now")
    for f in (root / "data" / "overrides.toml", *sorted((root / diary.DIR).glob("*.toml")), *sorted((root / "data" / "checks").glob("*.toml")),
              *sorted((root / "data" / "collections").glob("*.toml"))):
        text = f.read_text(encoding="utf-8") if f.exists() and f != path else ""
        if f'"{k}"' in text:
            f.write_text(text.replace(f'"{k}"', f'"{yid}"'), encoding="utf-8")
    conn.execute("UPDATE videos SET youtube_id=?, subs_status='pending', meta_fetched_at=NULL, export_dirty=1 WHERE youtube_id=?", (yid, k))
    print(f"  {k} is on YouTube now: {yid}")
