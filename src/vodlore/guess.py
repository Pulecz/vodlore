"""The ten questions of each day for the game "Which country is this?" (T-148, D-197, D-204): data/guess.json.

    {"from": "2026-02-01", "days": [[[video id, country, [second, ...]], ... ten], ... thirty days],
     "exact": the same for "Where exactly was this?" (T-195, D-236), with [longitude, latitude] and the name of the place behind each}

The second game has ten streams of its own each day. It is not there where thirty days of it can not be filled.

The seconds are those of two or three pictures of the place (frames.py): the picture of a stream is mostly a
face. Without them, in an archive that has too few, a question is asked with the picture of its stream.

People compare what they got, so a day that was drawn once stays as it is, whatever the next export brings:
a new stream, a better picture, a change of the rules below. Only a stream that can not be asked any more is
replaced, and it alone. A day is one of UTC: the new ten come for everybody at the same moment.

A stream that crosses a border (places.parts) can be asked for each of its countries, and only with pictures of that
part. One that may cross one, and nobody has looked (borders.waiting), is not asked.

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

from . import diary, moments, places
from .diary import Broken
from .geo import DAY_RE, _haversine_km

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
NEAR = 120                   # seconds around a border in which no picture is taken: nobody hits it to the second
WEEK = 7                     # days in which a stream is in one of the two games only: the answer of one tells the other
THERE = 300                  # seconds between a picture and the moment at a place of a route that says where it was taken
CLOSE, BESIDE = 5, 15        # km: places whose pictures are one question; a town that names a place of a route
LATE = 330                   # a picture without the second of its frame was taken within so many after its own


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


def _side(path, t, pieces):
    """The country that a picture shows, None close to a border. The frame lies up to some minutes after `t`."""
    taken = path.stem[12:].split("_")[1:]
    last = int(taken[0]) if taken else t + LATE
    a, b = (max(i for i, (begin, _) in enumerate(pieces) if begin <= max(0, s)) for s in (min(t, last) - NEAR, max(t, last) + NEAR))
    return pieces[a][1] if a == b else None


def shots(own, out=(), parts=None):
    """{video id: [second, ...]}: the pictures of the place that a stream is asked with, in the order of the
    day; {(video id, country): [...]} for one of `parts` = places.parts(). `own` = {(video id, second): file} of
    frames.ready, `out` = taken_out(). With more than three the stream is parted in three, and each part gives the
    one with the most detail, which is the largest file."""
    of, best = defaultdict(list), {}
    for (vid, t), path in sorted(own.items()):
        pieces = (parts or {}).get(vid)
        code = _side(path, t, pieces) if pieces else None
        if (path.name[:11], t) not in out and (code or not pieces):
            of[(vid, code) if pieces else vid].append((path.stat().st_size, -t))
    for vid, found in of.items():
        n = min(MOST, len(found))
        if n >= FEWEST:
            best[vid] = [-max(found[i * len(found) // n:(i + 1) * len(found) // n])[1] for i in range(n)]
    return best


def spots(conn, visited, trips, own, out=()):
    """{video id: (country, [second, ...], [longitude, latitude], name)}: where a stream was, as exactly as the site itself
    shows it. On a route it is the place of a moment, with the pictures around that second. Elsewhere it is the town, of
    a stream with one that a person said. `visited`: places.build(), `trips`: geo.build(), both without what is hidden."""
    times = Counter(vid for c in visited["countries"] for vid in (*c[4], *c[5]))
    code = {vid: c[0] for c in visited["countries"] for vid in c[4] if times[vid] == 1}
    mine = {vid for (vid,) in conn.execute("SELECT video_id FROM towns GROUP BY video_id HAVING count(*)=1 AND max(source)=''")}
    town = {vid: (name, [lon, lat]) for land, name, lat, lon, vids in visited.get("towns", ()) for vid in vids if vid in mine and code.get(vid) == land}
    seen, size, at, found = shots(own, out), defaultdict(dict), defaultdict(list), {}
    for (vid, t), path in own.items():
        if (path.name[:11], t) not in out:
            size[vid][t] = path.stat().st_size
    for vid, (name, where) in town.items():
        found[vid] = code[vid], seen.get(vid, []), where, name
    for trip in trips.values():
        for mark in trip["markers"]:
            for vid, t in mark["m"] if not (DAY_RE.search(mark["name"]) or "town" in mark) else ():          # a town is no exact place
                if vid in code and size[vid]:
                    at[vid].append((t, [mark["lng"], mark["lat"]], mark["name"]))
    for vid, marks in at.items():
        best = []
        for _, where, name in marks:
            near = [s for t, other, _ in marks if _haversine_km(where, other) <= CLOSE for s in size[vid] if abs(s - t) <= THERE]
            here = sorted(sorted(set(near), key=lambda s: -size[vid][s])[:MOST])
            if len(here) > len(best):
                best = here
                found[vid] = code[vid], here, where, town[vid][0] if vid in town and _haversine_km(town[vid][1], where) <= BESIDE else name
    return found


def _enough(pools):
    return len(pools) >= COUNTRIES and sum(map(len, pools.values())) >= TEN


def day_of(game, n):
    """The n-th day of what build() gave, "2026-02-01"."""
    return (datetime.date.fromisoformat(game["from"]) + datetime.timedelta(n)).isoformat()


def build(conn, countries, small, large, today=None, dry=False, seen=None, skip=(), exact=None):
    """The object behind guess.json, None where there is no game. `countries`: the rows of places.json, so
    a place that waits is no question; `small`, `large`: ids of the videos that have such a picture;
    `seen`: shots(); `skip`: ids of the videos that wait for an answer (borders.waiting); `exact`: spots()."""
    today, seen, pieces = today or datetime.datetime.now(datetime.UTC).date(), seen or {}, places.parts(conn)

    def shown(vid, code):
        return seen.get((vid, code) if vid in pieces else vid)
    times = Counter(vid for c in countries for vid in (*c[4], *c[5]))
    gone = {vid for (vid,) in conn.execute("SELECT id FROM videos WHERE yt_removed_at IS NOT NULL")}
    can = {c[0]: [v for v in c[4] if v in small and v not in gone and (shown(v, c[0]) if v in pieces else times[v] == 1)] for c in countries}
    begun = {(vid, code) for code, vids in can.items() for vid in vids}          # people have played it: it stays, also with a face
    every = {code: some for code, vids in can.items() if (some := [v for v in vids if v not in skip])}
    if not _enough(every):
        return None
    good = {code: some for code, vids in every.items() if (some := [v for v in vids if shown(v, code)])}
    pools = good if _enough(good) else every
    asked = {(vid, code) for code, vids in pools.items() for vid in vids}
    better = {(vid, code) for vid, code in asked if (len(shown(vid, code)) == MOST if pools is good else vid in large)}
    placed = {vid: x for vid, x in (exact or {}).items() if vid in small and vid not in gone}
    spot = defaultdict(list)
    for vid, (code, seconds, *_) in placed.items():
        if seconds and vid not in skip:
            spot[code].append(vid)
    stay = [(begun, asked), ({(vid, x[0]) for vid, x in placed.items()}, {(vid, code) for code, vids in spot.items() for vid in vids})]
    drawn, used = [defaultdict(dict), defaultdict(dict)], [defaultdict(set), defaultdict(set)]
    for text, n, vid, code in conn.execute("SELECT day, n, video_id, country FROM guess_days WHERE day > ?", ((today - datetime.timedelta(APART)).isoformat(),)):
        day, game = datetime.date.fromisoformat(text), n // TEN
        if day < today or (vid, code) in stay[game][day > today]:
            drawn[game][day][n % TEN] = vid, code
            used[game][vid].add(day)
    (secret,), days = conn.execute("SELECT value FROM site_secret").fetchone(), [today + datetime.timedelta(i) for i in range(AHEAD)]
    new = _days(days, f"{secret} ", pools, drawn[0], used, better, first=True)
    second = _days(days, f"{secret} exact ", spot, drawn[1], used[::-1], {(vid, x[0]) for vid, x in placed.items() if len(x[1]) == MOST})
    if not dry:
        with conn:
            conn.executemany("INSERT OR REPLACE INTO guess_days (day, n, video_id, country) VALUES (?, ?, ?, ?)", [*new, *((day, n + TEN, *x) for day, n, *x in second or ())])
    ten = [[[v, code] + ([shown(v, code)] if shown(v, code) else []) for v, code in (drawn[0][day][n] for n in range(TEN))] for day in days]
    return {"from": today.isoformat(), "days": ten} | ({} if second is None else {
        "exact": [[[v, *placed[v][:2], [round(x, 4) for x in placed[v][2]], placed[v][3]] for v, _ in (drawn[1][day][n] for n in range(TEN))] for day in days]})


def _days(days, seed, pools, drawn, used, better, first=False):
    """Fills what is missing in `drawn` = {day: {n: (video, country)}}; -> the new ones as rows of guess_days, None where a
    day can not be filled. `used`: the days of each stream in this game, and in the other one, which gives way to the `first`."""
    own, other = used
    new = []
    for day in days:
        ten = drawn[day]
        if missing := [n for n in range(TEN) if n not in ten]:
            here = _apart(pools, other, day) or first and pools
            if not here:
                return None
            rng = random.Random(f"{seed}{day} {missing}")        # a run with --dry-run says what the real one does
            for n, (vid, code) in zip(missing, _draw(day, len(missing), here, own, Counter(code for _, code in ten.values()), better, rng)):
                ten[n] = vid, code
                own[vid].add(day)
                new.append((day.isoformat(), n, vid, code))
    return new


def _apart(pools, other, day):
    """`pools` without what the other game asks within a week of `day`; in a small archive without that of the day."""
    for near in (WEEK, 0):
        left = {code: some for code, vids in pools.items() if (some := [v for v in vids if all(abs((day - d).days) > near for d in other.get(v, ()))])}
        if _enough(left):
            return left
    return None


def _draw(day, need, pools, used, had, better, rng):
    """`need` pairs (video, country) for a day whose other questions are from the countries `had`. A country with many
    streams comes more often than one with few, but not as much more; a stream of `better`, with more or
    with larger pictures, comes before the others. Every country comes once before one comes twice."""
    def apart(vid):
        return min((abs((day - d).days) for d in used.get(vid, ())), default=APART)

    def lots(items, weight):
        return sorted(items, key=lambda x: -math.log(1 - rng.random()) / weight(x))
    fresh = {code: vids for code, all_of in pools.items() if (vids := [v for v in all_of if apart(v) >= APART])}
    order = lots(sorted(fresh), lambda c: min(len(fresh[c]), 2 * math.sqrt(len(fresh[c]))))
    rows = [(had[code] + n, place, vid, code) for place, code in enumerate(order)
            for n, vid in enumerate(lots(fresh[code], lambda v: 3 if (v, code) in better else 1))]
    out = {}                                  # {video: country}: a stream with a border is asked for one side of it
    for _, _, vid, code in sorted(rows):
        if len(out) < need:
            out.setdefault(vid, code)
    if len(out) < need:                       # a small archive: those come again whose last time is longest ago
        rest = [(v, code) for code, vids in pools.items() for v in vids if v not in out and apart(v) > 0]
        rng.shuffle(rest)
        for vid, code in sorted(rest, key=lambda r: -apart(r[0])):
            if len(out) < need:
                out.setdefault(vid, code)
    out = list(out.items())
    rng.shuffle(out)
    return out
