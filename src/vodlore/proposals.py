"""Proposals for chosen moments (T-079, D-138): the chapters with the most unusual names, each at
its loudest minute. The operator keeps one under a name of their own, or says no.

Nothing is proposed that a visitor would not see: a minute that is taken out or held back, a
name with a blocked word, a name that tells where somebody sleeps. And nothing of which somebody
says in the recording that it shall not be clipped (`takeout.asks`), whatever was decided about it.

The pins of a map that a fan made (D-146) are proposed too: a person found that second worth a pin.
"""

import functools, json, math, re
from collections import Counter

from . import nights, takeout, tokens
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import tokenize

# what captions hold when it gets loud: YouTube's marks, and what people shout. Not "singing", which
# is music in the background nearly every time, not "cheers", which is a toast, and not "yay",
# which thanks somebody for a subscription.
LOUD = {"laughter": 1, "laughing": 1, "cheering": 1, "screaming": 1, "gasps": 1, "applause": 0.3,
        "haha": 1, "hahaha": 1, "wow": 0.5, "whoa": 0.7, "woah": 0.7, "woohoo": 1, "omg": 1, "\ub300\ubc15": 1}
LOOKED_AT = 250              # streams whose words are read for the loudest minute
MINUTE, LEAD = 60, 8         # seconds; a moment begins a little before it gets loud
SKIP_ENDS = 120              # the first and the last minutes of a stream are hello and goodbye
LONGEST = 1800               # of a chapter, looked at for its loudest minute
PINNED = 600                 # seconds after a pin in which it may get loud


def rare(names):
    """{name: how unusual it is} of all chapter names of the archive. What counts are words that
    other names have too, but not many: a word in every tenth name ("trip", "dinner") says
    little, and one that stands in a single name is mostly the name of a place."""
    times, words = Counter(names), Counter()
    for name in times:
        words.update(set(tokenize(name)))
    of, out = len(times) or 1, {}
    for name, n in times.items():
        ws = [w for w in dict.fromkeys(tokenize(name)) if len(w) > 2 or not w.isascii()]
        known = [math.log(of / words[w]) / math.log(of) for w in ws if words[w] > 1]
        if n > 1 or len(known) < 2:
            continue
        places = sum(w[0].isupper() for w in name.split()[1:]) / max(1, len(name.split()) - 1)
        out[name] = sum(known) / len(known) * len(known) / len(ws) * (1 - places / 2)
    return out


def stamp(conn):
    """Changes with everything that the proposals are read from, and with nothing else: a kept
    moment is in the database too, and reading the streams again takes seconds."""
    return hash((*conn.execute("SELECT id, off_site, cuts, held, COALESCE(title_override, title), COALESCE(date_override, stream_date), duration FROM videos ORDER BY id"),
                 *conn.execute("SELECT video_id, t, title FROM chapters ORDER BY video_id, seq"), *conn.execute("SELECT * FROM blocked_words"),
                 *conn.execute("SELECT video_id, length(blob), n_tokens FROM tokens ORDER BY video_id"),
                 *conn.execute("SELECT video_id, t, label, lat, lng FROM geo_anchors WHERE pin=1 ORDER BY video_id, t"),
                 *conn.execute("SELECT * FROM geo_beds"), *conn.execute("SELECT kind, lng, lat, km FROM hidden_zones WHERE used=1")))


def open_ones(found, left, have):
    """Those that nobody answered yet: no "no" for them, and no chosen moment beside them."""
    return [p for p in found if key(p["video"], p["chapter"]) not in left
            and not any(y == p["video"] and abs(t - p["t"]) < (MINUTE if "clip" in p else LONGEST) for y, t in have)]


def find(conn, left, have=(), most=60, month=None, each=1, pins=()):
    """[{video, title, date, t, chapter, name}], the best first and `each` of a stream. `left`:
    the keys that were answered with no; `have`: (youtube id, second) of the chosen moments.
    `month`: only of its streams, like "2024-03", and of all of them; else of the loudest ones.
    `pins`: [(video, second, name)] of fans' maps (`geo.pins`), every one of them."""
    blocked, by_video, chosen, pinned = takeout.blocked_of(conn), {}, {}, {}
    for vid, t, name in pins:
        pinned.setdefault(vid, []).append((t, name))
    for vid, t, name in conn.execute("SELECT c.video_id, c.t, c.title FROM chapters c JOIN videos ON videos.id=c.video_id "
                                     "WHERE off_site=0 ORDER BY c.video_id, c.t"):
        by_video.setdefault(vid, []).append((t, " ".join((name or "").split())))
    worth = rare(name for cs in by_video.values() for _, name in cs)
    for yid, t in have:
        chosen.setdefault(yid, []).append(t)
    asked = _asked(conn)
    noisy = {} if month else {vid: loud for vid, loud in conn.execute(
        f"SELECT p.video_id, sum(p.n * CASE w.word {' '.join(f'WHEN ? THEN {v}' for v in LOUD.values())} END) FROM words w "
        f"JOIN postings p ON p.word_id=w.id WHERE w.word IN ({','.join('?' * len(LOUD))}) GROUP BY p.video_id", (*LOUD, *LOUD))}
    rows = conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE}, duration, cuts, held FROM videos WHERE off_site=0").fetchall()
    rows = sorted((r for r in rows if (r[0] in by_video or r[0] in pinned) and (r[3] or "").startswith(month or "")), key=lambda r: (-noisy.get(r[0], 0) / max(r[4] or 0, 3600), r[0]))
    out = []
    for vid, yid, title, date, length, cuts, held in rows if month else rows[:LOOKED_AT]:
        hidden = [*json.loads(cuts or "[]"), *(json.loads(held)["spans"] if held else []), *asked.get(yid, ())]
        cs, marks, best = by_video.get(vid, []), None, []
        for i, (t, name) in enumerate(cs):
            end = min(cs[i + 1][0] if i + 1 < len(cs) else length or t + MINUTE, t + LONGEST)
            if (name not in worth or t < SKIP_ENDS or length and t > length - SKIP_ENDS or key(yid, t) in left
                    or takeout.clean(name, blocked) != name or nights.is_bed(name, near=True)
                    or any(a < end and t < b for a, b in hidden) or any(t - MINUTE <= x < end for x in chosen.get(yid, ()))):
                continue
            marks = marks if marks is not None else loud_of(conn, vid)
            at, loud = loudest(marks, t, end)
            score = worth[name] * (1 + min(loud, 8))
            best.append((score, {"video": yid, "title": title, "date": date, "t": int(at), "chapter": int(t), "name": name}))
        out += sorted(best, key=lambda x: -x[0])[:each]
        for t, name in pinned.get(vid, ()):
            if (key(yid, t) in left or takeout.clean(name, blocked) != name or any(a < t + MINUTE and t < b for a, b in hidden)
                    or any(abs(t - x) < MINUTE for x in chosen.get(yid, ()))):
                continue
            marks = marks if marks is not None else loud_of(conn, vid)
            out.append((1 + min(loudest(marks, t, t + PINNED)[1], 8), {"video": yid, "title": title, "date": date, "t": int(t), "chapter": int(t), "name": name, "pin": True}))
    return [p for _, p in sorted(out, key=lambda x: -x[0])[:most]]


def of_clips(conn, clips, left, have=()):
    """The same rows for the clips of viewers that have a place (`twitch.read`), the most watched
    first. They carry no name: what a stranger called a clip is shown, never offered as the name."""
    blocked, out, asked = takeout.blocked_of(conn), [], _asked(conn) if clips else {}
    taken = list(have)
    for c in sorted((c for c in clips.values() if c["video"]), key=lambda c: -c["views"]):
        yid, t = c["video"], c["t"]
        row = conn.execute(f"SELECT {EFF_TITLE}, {EFF_DATE}, cuts, held FROM videos WHERE youtube_id=? AND off_site=0", (yid,)).fetchone()
        if not row or key(yid, t) in left or takeout.clean(c["title"], blocked) != c["title"] or nights.is_bed(c["title"], near=True):
            continue
        hidden = [*json.loads(row[2] or "[]"), *(json.loads(row[3])["spans"] if row[3] else []), *asked.get(yid, ())]
        if any(a < t + c["seconds"] and t < b for a, b in hidden) or any(y == yid and abs(x - t) < MINUTE for y, x in taken):
            continue
        taken.append((yid, t))
        out.append({"video": yid, "title": row[0], "date": row[1], "t": t, "chapter": t, "name": "",
                    "clip": {"title": c["title"], "views": c["views"]}})
    return out


def _asked(conn):
    """{youtube id: [(from, to)]} of the minutes in which somebody asks to keep something out."""
    out = {}
    for a in takeout.asks(conn):
        out.setdefault(a["video"], []).append((a["from"], a["to"]))
    return out


def loud_of(conn, vid):
    """[(second, how much)] of the loud marks of a stream."""
    row = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
    return [(t, w) for t, raw in tokens.decode(row[0]) if (w := weight(raw))] if row else []


@functools.lru_cache(1 << 18)
def weight(raw):
    return sum(LOUD.get(re.sub(r"[\W_]", "", w).lower(), 0) for w in raw.split())        # a line of a hand-made file is one entry


def loudest(marks, a, b):
    """(the second at which the loudest minute between a and b begins, how loud it is)"""
    marks = [m for m in marks if a <= m[0] < b]
    if not marks:
        return a, 0
    loud, first = max((sum(v for t, v in marks[i:] if t < start + MINUTE), -start) for i, (start, _) in enumerate(marks))
    return max(a, -first - LEAD), loud


def key(yid, chapter):
    return f"moment:{yid}:{int(chapter)}"
