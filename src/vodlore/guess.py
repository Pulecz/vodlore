"""The ten pictures of each day for the game "Which country is this?" (T-148, D-197): data/guess.json.

    {"from": "2026-02-01", "days": [[[video id, country], ... ten], ... thirty days]}

People compare what they got, so a day that was drawn once stays as it is, whatever the next export brings:
a new stream, a large picture, a change of the rules below. Only a picture that can not be asked any more is
replaced, and it alone. A day is one of UTC: the new ten come for everybody at the same moment.
"""

import datetime
import math
import random
from collections import Counter, defaultdict

NAME = "data/guess.json"
TEN = 10
AHEAD = 30                   # days written down: a site without an export lives that long, then its days come again
APART = 90                   # days between two times of one stream, where the archive has enough of them
COUNTRIES = 4                # with fewer there is nothing to guess


def build(conn, countries, small, large, today=None, dry=False):
    """The object behind guess.json, None where there is no game. `countries`: the rows of places.json, so
    a place that waits is no question; `small`, `large`: ids of the videos that have such a picture."""
    today = today or datetime.datetime.now(datetime.UTC).date()
    times = Counter(vid for c in countries for vid in (*c[4], *c[5]))
    gone = {vid for (vid,) in conn.execute("SELECT id FROM videos WHERE yt_removed_at IS NOT NULL")}
    pools = {c[0]: vids for c in countries if (vids := [v for v in c[4] if times[v] == 1 and v in small and v not in gone])}
    if len(pools) < COUNTRIES or sum(map(len, pools.values())) < TEN:
        return None
    code_of = {vid: code for code, vids in pools.items() for vid in vids}
    (secret,), drawn, used = conn.execute("SELECT value FROM site_secret").fetchone(), defaultdict(dict), defaultdict(set)
    for text, n, vid, code in conn.execute("SELECT day, n, video_id, country FROM guess_days WHERE day > ?", ((today - datetime.timedelta(APART)).isoformat(),)):
        day = datetime.date.fromisoformat(text)
        if day < today or code_of.get(vid) == code:
            drawn[day][n] = vid
            used[vid].add(day)
    out = []
    with conn:
        for day in (today + datetime.timedelta(i) for i in range(AHEAD)):
            ten = drawn[day]
            if missing := [n for n in range(TEN) if n not in ten]:
                rng = random.Random(f"{secret} {day} {missing}")        # a run with --dry-run says what the real one does
                for n, vid in zip(missing, _draw(day, len(missing), pools, used, Counter(code_of[v] for v in ten.values()), large, rng)):
                    ten[n] = vid
                    used[vid].add(day)
                    if not dry:
                        conn.execute("INSERT OR REPLACE INTO guess_days (day, n, video_id, country) VALUES (?, ?, ?, ?)", (day.isoformat(), n, vid, code_of[vid]))
            out.append([[ten[n], code_of[ten[n]]] for n in range(TEN)])
    return {"from": today.isoformat(), "days": out}


def _draw(day, need, pools, used, had, large, rng):
    """`need` videos for a day whose other pictures are from the countries `had`. A country with many
    streams comes more often than one with few, but not as much more; a stream with a large picture comes
    before one with a small. Every country comes once before one comes twice."""
    def apart(vid):
        return min((abs((day - d).days) for d in used.get(vid, ())), default=APART)

    def lots(items, weight):
        return sorted(items, key=lambda x: -math.log(1 - rng.random()) / weight(x))
    fresh = {code: vids for code, all_of in pools.items() if (vids := [v for v in all_of if apart(v) >= APART])}
    order = lots(sorted(fresh), lambda c: min(len(fresh[c]), 2 * math.sqrt(len(fresh[c]))))
    rows = [(had[code] + n, place, vid) for place, code in enumerate(order)
            for n, vid in enumerate(lots(fresh[code], lambda v: 3 if v in large else 1))]
    out = [vid for _, _, vid in sorted(rows)[:need]]
    if len(out) < need:                       # a small archive: those come again whose last time is longest ago
        rest = [v for vids in pools.values() for v in vids if v not in out and apart(v) > 0]
        rng.shuffle(rest)
        out += sorted(rest, key=lambda v: -apart(v))[:need - len(out)]
    rng.shuffle(out)
    return out
