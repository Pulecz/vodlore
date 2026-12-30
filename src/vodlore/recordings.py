"""What Twitch and Kick still have of the streams of a channel (T-191, D-229, DESIGN section 31).

`vodlore fetch` asks the public list of each, without a login, when `[recordings]` in vodlore.toml names the channel.
A recording is noted at the stream that it shows, so the site can lead to it. A stream that is over and that nobody
knows becomes an entry of its own, until its video is on YouTube. Kick's list says when each one began; Twitch's does
not, so a recording that is new there costs one more question."""

import datetime
import json
import re
import time

from . import db, elsewhere
from .fetch import run_ytdlp
from .ui import warn

LISTS = {"kick": "https://kick.com/{}/videos", "twitch": "https://www.twitch.tv/{}/videos?filter=archives&sort=time"}       # in this order
ONE = "https://www.twitch.tv/videos/{}"
NATIVE = {"twitch": re.compile(r"v?([0-9]{5,20})"), "kick": re.compile(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")}
OVER = 600                   # seconds since its last one: a recording that still grows ends about now
GONE = 2                     # lists in a row that do not have it
ASKED = 40                   # recordings that one run asks Twitch about
PATIENCE = 120               # seconds for one answer


def look(conn, cfg, ytdlp="yt-dlp", now=None):
    """Ask the lists and note what is new. Returns {"new": entries, "noted": recordings, "gone": recordings}."""
    now, done = now or time.time(), {"new": 0, "noted": 0, "gone": 0}
    for place, url in LISTS.items():
        if not (name := cfg.recordings.get(place)):
            continue
        said = _ask(["--flat-playlist", "-J", url.format(name)], ytdlp)
        rows = [r for r in map(_row(place), said.get("entries") or ()) if r] if said else []
        if not rows:                               # an empty list says nothing about any of them
            warn(f"{elsewhere.PLACES[place]} gave no list of the recordings of {name}; nothing was changed")
            continue
        known, asked = {n for (n,) in conn.execute("SELECT native FROM recordings WHERE place=?", (place,))}, 0
        for r in rows:
            if r["native"] in known:
                continue
            if r["began"] is None:
                if asked == ASKED:
                    continue
                asked += 1
                one = _ask(["--no-playlist", "-J", ONE.format(r["native"])], ytdlp)
                if not one or (r := _row(place)(one)) is None or r["began"] is None:
                    continue
            if not r["live"] and r["seconds"] and r["began"] + r["seconds"] < now - OVER:
                with conn:
                    new = _note(conn, place, r)
                done["new" if new else "noted"] += 1
        with conn:
            done["gone"] += _gone(conn, place, {r["native"] for r in rows})
    if cfg.recordings:
        print(f"recordings: {done['new']} new stream(s) that YouTube does not have yet, {done['noted']} at streams that are here, {done['gone']} gone")
    return done


def _ask(args, ytdlp):
    code, out, _ = run_ytdlp(args, ytdlp, timeout=PATIENCE)
    try:
        said = json.loads(out) if code == 0 else None
    except (ValueError, RecursionError):
        said = None
    return said if isinstance(said, dict) else None


def _row(place):
    def of(e):
        """{native, title, began, seconds, closed, live} of an entry, None for what is no recording."""
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not (m := NATIVE[place].fullmatch(e["id"])):
            return None
        began = db.number_of(e.get("timestamp"), below=1 << 33)
        return {"native": m[1], "title": elsewhere.one_line(e.get("title")), "began": began and int(began), "seconds": int(db.number_of(e.get("duration"), below=elsewhere.LONGEST + 1) or 0),
                "closed": int(e.get("availability") in ("subscriber_only", "premium_only", "needs_auth")), "live": bool(e.get("is_live"))}
    return of


def _note(conn, place, r):
    """Write a recording down at the stream that it shows. True when that is a new entry."""
    def keep(vid, shifts):
        elsewhere.keep(conn, vid, place, r["native"], shifts, r["closed"], r["began"])
    # the same stream at the other place, which knows how its parts lie on YouTube
    near = conn.execute("SELECT video_id, shifts, began FROM recordings WHERE place!=? AND ABS(began-?)<=?", (place, r["began"], elsewhere.SAME_START)).fetchall()
    for vid, shifts, began in near:
        keep(vid, [[a, plus + began - r["began"]] for a, plus in json.loads(shifts)])
    if near:
        return False
    own = conn.execute(f"SELECT id, stream_ts FROM videos WHERE youtube_id {elsewhere.OWN} AND ABS(stream_ts-?)<=? ORDER BY ABS(stream_ts-?)", (r["began"], elsewhere.SAME_START, r["began"])).fetchone()
    if own:
        keep(own[0], [[0, own[1] - r["began"]]])
        return False
    day = datetime.datetime.fromtimestamp(r["began"], datetime.UTC).date().isoformat()
    videos = conn.execute(f"SELECT youtube_id, id, COALESCE(date_override, stream_date), COALESCE(title_override, title), COALESCE(duration, 0) FROM videos WHERE NOT youtube_id {elsewhere.OWN} "
                          "AND id NOT IN (SELECT video_id FROM recordings WHERE place=?)", (place,)).fetchall()
    same = set(elsewhere.shown_by([v[:4] for v in videos], r["title"], day, r["seconds"]))
    whole = [vid for y, vid, _, _, long in videos if y in same and elsewhere.as_long(long, r["seconds"])]
    for vid in whole[:1] or [v[1] for v in videos if v[0] in same]:
        keep(vid, [[0, 0]] if whole else [])       # []: it was cut, so nobody knows which second is which
    if same:
        return False
    k = elsewhere.key(day, r["began"], {y for (y,) in conn.execute(f"SELECT youtube_id FROM videos WHERE youtube_id {elsewhere.OWN}")})
    keep(elsewhere.add(conn, k, r["title"], r["began"], day, r["seconds"]), [[0, 0]])
    print(f"  {k}  {elsewhere.PLACES[place]}, {r['seconds'] / 3600:.1f} h  {r['title'][:60]}")
    return True


def _gone(conn, place, there):
    """Count the lists in a row without a recording, and let it go after GONE of them. Returns how many went."""
    went = 0
    for native, missed in conn.execute("SELECT DISTINCT native, missed FROM recordings WHERE place=? AND gone=0", (place,)).fetchall():
        if native in there:
            if missed:
                conn.execute("UPDATE recordings SET missed=0 WHERE place=? AND native=?", (place, native))
            continue
        gone = missed + 1 >= GONE
        went += gone
        conn.execute("UPDATE recordings SET missed=missed+1, gone=? WHERE place=? AND native=?", (int(gone), place, native))
        if gone:
            conn.execute("UPDATE videos SET export_dirty=1 WHERE id IN (SELECT video_id FROM recordings WHERE place=? AND native=?)", (place, native))
    return went


def at_twitch(conn, vid):
    """The address of a stream's recording at Twitch, None when there is none."""
    row = conn.execute("SELECT native FROM recordings WHERE video_id=? AND place='twitch' AND gone=0 ORDER BY native DESC", (vid,)).fetchone()
    return row and ONE.format(row[0])
