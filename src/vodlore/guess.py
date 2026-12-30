"""The ten questions of each day for the game "Which country is this?" (T-148, D-197, D-204): data/guess.json.

    {"from": "2026-02-01", "days": [[[video id, country, [second, ...]], ... ten], ... thirty days]}

The seconds are those of two or three pictures of the place (frames.py): the picture of a stream is mostly a
face. Without them, in an archive that has too few, a question is asked with the picture of its stream.

People compare what they got, so a day that was drawn once stays as it is, whatever the next export brings:
a new stream, a better picture, a change of the rules below. Only a stream that can not be asked any more is
replaced, and it alone. A day is one of UTC: the new ten come for everybody at the same moment.

`data/diary/game.toml` holds the pictures that somebody took out on the desk:

    [[picture]]
    video = "abcdefghijk"
    t = "1:02:03"               # the second that the page of its country shows it for
    off = "game"                # or "site": it is nowhere on the site any more
"""

import datetime
import math
import random
from collections import Counter, defaultdict
from pathlib import Path

from . import diary, moments
from .diary import Broken

NAME = "data/guess.json"
FILE = diary.DIR / "game.toml"
FIRST = "# Pictures that the game does not ask with: \"The pictures of the game\" in the manual."
KNOWN = {"picture": {"video", "t", "off"}}
OFF = ("game", "site")
FEWEST, MOST = 2, 3          # pictures of the place in one question
TEN = 10
AHEAD = 30                   # days written down: a site without an export lives that long, then its days come again
APART = 90                   # days between two times of one stream, where the archive has enough of them
COUNTRIES = 4                # with fewer there is nothing to guess


def parse(text):
    """{(youtube id, second): "game" or "site"} of the file; raises Broken."""
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        video, t, off = b.get("video"), b.get("t"), b.get("off")
        if not isinstance(video, str) or not diary.YID_RE.fullmatch(video):
            raise Broken(f"picture {i}: video is the id of the stream, 11 letters")
        if off not in OFF:
            raise Broken(f"picture {i}: off is \"game\" or \"site\"")
        try:
            out[video, moments.seconds(t)] = off
        except (TypeError, ValueError):
            raise Broken(f"picture {i}: t is a time like \"1:02:03\"")
    return out


def taken_out(root):
    """parse() of the archive's file. One that can not be read stops the export (D-170): a picture that
    somebody took off the site would be on it again."""
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (Broken, UnicodeDecodeError) as e:
        raise SystemExit(f"{FILE}: {e}. Correct it, or the pictures that you took out would come back.")


def shots(own, out=()):
    """{video id: [second, ...]}: the pictures of the place that a stream is asked with, in the order of the
    day. `own` = {(video id, second): file} of frames.ready, `out` = taken_out(). With more than three the
    stream is parted in three, and each part gives the one with the most detail, which is the largest file."""
    of, best = defaultdict(list), {}
    for (vid, t), path in sorted(own.items()):
        if (path.name[:11], t) not in out:
            of[vid].append((path.stat().st_size, -t))
    for vid, found in of.items():
        n = min(MOST, len(found))
        if n >= FEWEST:
            best[vid] = [-max(found[i * len(found) // n:(i + 1) * len(found) // n])[1] for i in range(n)]
    return best


def _enough(pools):
    return len(pools) >= COUNTRIES and sum(map(len, pools.values())) >= TEN


def day_of(game, n):
    """The n-th day of what build() gave, "2026-02-01"."""
    return (datetime.date.fromisoformat(game["from"]) + datetime.timedelta(n)).isoformat()


def build(conn, countries, small, large, today=None, dry=False, seen=None):
    """The object behind guess.json, None where there is no game. `countries`: the rows of places.json, so
    a place that waits is no question; `small`, `large`: ids of the videos that have such a picture;
    `seen`: shots()."""
    today, seen = today or datetime.datetime.now(datetime.UTC).date(), seen or {}
    times = Counter(vid for c in countries for vid in (*c[4], *c[5]))
    gone = {vid for (vid,) in conn.execute("SELECT id FROM videos WHERE yt_removed_at IS NOT NULL")}
    every = {c[0]: vids for c in countries if (vids := [v for v in c[4] if times[v] == 1 and v in small and v not in gone])}
    if not _enough(every):
        return None
    good = {code: some for code, vids in every.items() if (some := [v for v in vids if v in seen])}
    pools, better = (good, {v for v, at in seen.items() if len(at) == MOST}) if _enough(good) else (every, large)
    begun = {vid: code for code, vids in every.items() for vid in vids}          # people have played it: it stays, also with a face
    code_of = {vid: code for code, vids in pools.items() for vid in vids}
    (secret,), drawn, used = conn.execute("SELECT value FROM site_secret").fetchone(), defaultdict(dict), defaultdict(set)
    for text, n, vid, code in conn.execute("SELECT day, n, video_id, country FROM guess_days WHERE day > ?", ((today - datetime.timedelta(APART)).isoformat(),)):
        day = datetime.date.fromisoformat(text)
        if day < today or (begun if day == today else code_of).get(vid) == code:
            drawn[day][n] = vid
            used[vid].add(day)
    out = []
    with conn:
        for day in (today + datetime.timedelta(i) for i in range(AHEAD)):
            ten = drawn[day]
            if missing := [n for n in range(TEN) if n not in ten]:
                rng = random.Random(f"{secret} {day} {missing}")        # a run with --dry-run says what the real one does
                for n, vid in zip(missing, _draw(day, len(missing), pools, used, Counter(begun[v] for v in ten.values()), better, rng)):
                    ten[n] = vid
                    used[vid].add(day)
                    if not dry:
                        conn.execute("INSERT OR REPLACE INTO guess_days (day, n, video_id, country) VALUES (?, ?, ?, ?)", (day.isoformat(), n, vid, code_of[vid]))
            out.append([[v, begun[v]] + ([seen[v]] if v in seen else []) for v in (ten[n] for n in range(TEN))])
    return {"from": today.isoformat(), "days": out}


def _draw(day, need, pools, used, had, better, rng):
    """`need` videos for a day whose other questions are from the countries `had`. A country with many
    streams comes more often than one with few, but not as much more; a stream of `better`, with more or
    with larger pictures, comes before the others. Every country comes once before one comes twice."""
    def apart(vid):
        return min((abs((day - d).days) for d in used.get(vid, ())), default=APART)

    def lots(items, weight):
        return sorted(items, key=lambda x: -math.log(1 - rng.random()) / weight(x))
    fresh = {code: vids for code, all_of in pools.items() if (vids := [v for v in all_of if apart(v) >= APART])}
    order = lots(sorted(fresh), lambda c: min(len(fresh[c]), 2 * math.sqrt(len(fresh[c]))))
    rows = [(had[code] + n, place, vid) for place, code in enumerate(order)
            for n, vid in enumerate(lots(fresh[code], lambda v: 3 if v in better else 1))]
    out = [vid for _, _, vid in sorted(rows)[:need]]
    if len(out) < need:                       # a small archive: those come again whose last time is longest ago
        rest = [v for vids in pools.values() for v in vids if v not in out and apart(v) > 0]
        rng.shuffle(rest)
        out += sorted(rest, key=lambda v: -apart(v))[:need - len(out)]
    rng.shuffle(out)
    return out
