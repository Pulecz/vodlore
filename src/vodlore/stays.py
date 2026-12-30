"""Where the streamer was, from when to when (D-160): a proposal, never a visit.

Nobody can look through thousands of streams. But a streamer is somewhere for days or months, so
the archive falls into a few hundred stays, and a person says yes or no to a stay.

What speaks for a country in one stream is added up: how much more often than usual it is named,
the title, the names of its chapters, a trip's route, what the local model read (reading.py), and a
neighbour in time, because a border is rare. The best way through the whole archive is found at once (Viterbi's algorithm).
What a person has checked is no evidence but fixed."""

import datetime
import functools
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import checks, geo, places, tokens, trips
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import fold, tokenize

LIST = Path(__file__).with_name("placewords.txt")
UNCLEAR = {"TR", "JO", "TD", "GN", "JE", "ML", "NE", "TG", "GE"}      # their English name is another word, too
# The weights are those of spike S9: 59 streams that a person labelled.
MOVE = 50.0             # what a border costs: so much must speak for it. Measured on 2,800 checked streams (B-7), as was that its length does not matter
SAID_MOST = 12.0        # talk alone never outweighs a border: at home people talk about elsewhere
TITLE, ROUTE, NOTED = 45.0, 200.0, 60.0      # the title names one country; a trip's route; somebody noted it, and no title says so
CHAPTER, CHAPTERS = 20.0, 60.0      # a chapter's name names it, and all those of one stream together
MODEL = {"sure": 80.0, "likely": 25.0, "guess": 3.0}
TELLS_IT = 45.0         # one piece of evidence that heavy says it: a title, a route, a "sure"
EACH = 8                # a clear stay has one such stream for every so many
NOWHERE = ""            # checked, and in no country
NEXT_RE = re.compile(r"\bsee (?:you|ya|u)\b")      # "See you in Norway" is said on the day before


@functools.cache
def words():
    """{word: country code}, from the list and the names of the countries."""
    out = {}
    for line in LIST.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            code, rest = line.split(":")
            out.update(dict.fromkeys(rest.split(), code))
    for code, (name, _) in places.world().items():
        if code not in UNCLEAR and " " not in name and "." not in name:
            out.setdefault(fold(name), code)
    return out


@functools.lru_cache(maxsize=1 << 16)
def named_in(text):
    """The countries that the name of a chapter names: by flag, by name, or by a word of the list."""
    known = words()
    return frozenset([*places.named(text), *(c for c in places.flags(text) if c in places.world()), *(known[w] for w in tokenize(text) if w in known)])


def chapters(conn):
    """{video id: {code: how many of its chapters name it}}. People wrote those names (T-122)."""
    out = defaultdict(Counter)
    for vid, title in conn.execute("SELECT video_id, title FROM chapters"):
        if title and not NEXT_RE.search(fold(title)):
            out[vid].update(named_in(title))
    return {vid: c for vid, c in out.items() if c}


def lost(conn, have):
    """[(code, [(video id, second or None, text, "read", "chapter" or "title"), ...])] of the countries that
    something names although nobody was there so far (`have`), the best told first. An hour in a small
    country ends no stay, and often its only trace is the name of a chapter."""
    out = defaultdict(dict)

    def add(vid, codes, *line):
        for code in codes:
            if code not in have and code in places.world():
                out[code].setdefault(vid, []).append(line)
    for vid, code, t, text in conn.execute("SELECT r.video_id, r.country, r.t, r.said FROM read_where r JOIN videos v ON v.id=r.video_id "
                                           "WHERE v.off_site=0 AND r.certainty='sure' AND r.country IS NOT NULL"):
        add(vid, [code], t if text else None, text or "", "read")
    for vid, title in conn.execute(f"SELECT id, {EFF_TITLE} FROM videos WHERE off_site=0"):
        add(vid, places.flags(title) or places.named(title), None, title or "", "title")
    for vid, t, title in conn.execute("SELECT c.video_id, c.t, c.title FROM chapters c JOIN videos v ON v.id=c.video_id "
                                      "WHERE v.off_site=0 ORDER BY c.video_id, c.seq"):
        add(vid, named_in(title or ""), int(t), title, "chapter")
    best = {code: sorted(((vid, x) for vid, x in by.items()), key=lambda x: -len(x[1])) for code, by in out.items()}
    return [(code, [(vid, *x[0]) for vid, x in by]) for code, by in sorted(best.items(), key=lambda x: (-len(x[1][0][1]), -len(x[1]), x[0]))]


def said(conn):
    """{video id: {code: how much more often than usual it is named}}, 0 left out."""
    known, n = words(), defaultdict(Counter)
    for word, vid, k in conn.execute(
            f"SELECT w.word, p.video_id, p.n FROM words w JOIN postings p ON p.word_id=w.id WHERE w.word IN ({','.join('?' * len(known))})", list(known)):
        n[vid][known[word]] += k
    size = dict(conn.execute("SELECT video_id, n_tokens FROM tokens"))
    total, usual = sum(size.values()) or 1, Counter()
    for c in n.values():
        usual.update(c)
    out = {}
    for vid, c in n.items():
        score = {code: k * math.log(k / (usual[code] / total * size.get(vid, 0) + 0.5)) for code, k in c.items()}
        out[vid] = {code: min(SAID_MOST, s) for code, s in score.items() if s > 0}
    return out


def evidence(conn, routes=None, read=None):
    """({video id: {code: number}}, {video id: {codes that one heavy piece of evidence names}}).
    `routes` {video id: [codes]}, `read` {video id: (certainty, [codes])}."""
    out, told = defaultdict(Counter), defaultdict(set)

    def add(vid, codes, weight):
        for code in codes:
            out[vid][code] += weight / len(codes)
            if weight / len(codes) >= TELLS_IT:
                told[vid].add(code)
    for vid, c in said(conn).items():
        out[vid].update(c)
    # Chapters turn the way, but they are no proof (`told`): a day in Seoul has "talking about Japan", too.
    for vid, c in chapters(conn).items():
        for code, k in c.items():
            out[vid][code] += min(CHAPTERS, CHAPTER * k) * k / c.total()
    visits = defaultdict(list)
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
        visits[vid].append(code)
    for vid, title in conn.execute(f"SELECT id, {EFF_TITLE} FROM videos WHERE off_site=0"):
        names = [c for c in places.flags(title) or places.named(title) if c in places.world()]
        add(vid, names, TITLE)
        if visits[vid] and not set(visits[vid]) & set(names):
            add(vid, visits[vid], NOTED * len(visits[vid]))        # two countries at a border: each stands for itself
    for vid, codes in (routes or {}).items():
        add(vid, codes, ROUTE)
    for vid, (certainty, codes) in (read or {}).items():
        add(vid, codes, MODEL[certainty])
    return out, told


def way(streams, found, fixed):
    """The country of each of `streams` (video ids in order of time), so that all evidence
    together is greatest. `fixed` {video id: [the only codes it may have]}."""
    codes = sorted({c for vid in streams for c in found.get(vid, ())} | {c for cs in fixed.values() for c in cs} | {NOWHERE})
    best, back = dict.fromkeys(codes, 0.0), []
    for vid in streams:
        top = max(codes, key=lambda c: best[c])
        here, frm, new = found.get(vid, {}), {}, {}
        for c in codes:
            stay, move = best[c], best[top] - MOVE
            frm[c] = c if stay >= move else top
            new[c] = max(stay, move) + here.get(c, 0.0) if vid not in fixed or c in fixed[vid] else -math.inf
        best = new
        back.append(frm)
    if not streams:
        return []
    c = max(codes, key=lambda x: best[x])
    out = []
    for frm in reversed(back):
        out.append(c)
        c = frm[c]
    return out[::-1]


def propose(conn, routes=None, read=None):
    """[{code, videos, from, to, checked, clear, says, against, others}, ...] in the order of time.
    `says`: how many streams name the country themselves, `against`: how many name another one. A
    stay is clear when enough do and none is against."""
    rows = conn.execute(f"SELECT id, {EFF_DATE} FROM videos WHERE off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY 2, {EFF_TITLE}, id").fetchall()
    ticked, visits = checks.holding(conn, "countries"), defaultdict(list)
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
        visits[vid].append(code)
    fixed = {vid: visits[vid] or [NOWHERE] for vid in ticked}
    found, told = evidence(conn, routes, read)
    out = []
    for (vid, date), code in zip(rows, way([r[0] for r in rows], found, fixed)):
        if not out or out[-1]["code"] != code or (vid in ticked) != out[-1]["checked"]:
            out.append({"code": code, "videos": [], "from": date, "checked": vid in ticked})
        out[-1]["videos"].append(vid)
        out[-1]["to"] = date
    for s in out:
        total = Counter()
        for vid in s["videos"]:
            total.update(found.get(vid, {}))
        s["others"] = [c for c, _ in total.most_common(4) if c != s["code"]][:3]
        s["says"] = sum(s["code"] in told[vid] for vid in s["videos"] if vid in told)
        s["against"] = sum(s["code"] not in told[vid] for vid in s["videos"] if vid in told)
        s["clear"] = s["checked"] or not s["against"] and s["says"] * EACH >= len(s["videos"])
    return out


TELLS = re.compile(r"\b(here in|we are in|we're in|i'm in|i am in|welcome to|arrived|landed|first day in|last day in|this country|leaving|fly to|"
                   r"flight|airport|border|live in|back in|when i was in|when i go|go to|going to)\b")


def spoken(conn, vid):
    """[(second, word)] of a stream. Captions made by hand hold a sentence in one piece; here it is cut."""
    row = conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()
    return [(t, w) for t, piece in tokens.decode(row[0]) for w in piece.split()] if row else []


def lines(conn, vid, codes=None, most=5, around=9):
    """[(second, text)] of a stream: where a country is named, the telling ones first, at most one a
    minute, given back in the order of time. `codes`: only these countries."""
    ws, known = spoken(conn, vid), words()
    hits = [i for i, (_, w) in enumerate(ws) if (c := known.get(fold(w).strip(".,!?\"'"))) and (not codes or c in codes)]
    ranked = []
    for i in hits:
        part = ws[max(0, i - around):i + around + 1]
        text = " ".join(w for _, w in part)
        ranked.append((not TELLS.search(text.lower()), i, int(part[0][0]), text))
    out = {}
    for _, _, t, text in sorted(ranked):
        if len(out) < most and t // 60 not in out:
            out[t // 60] = (t, text)
    return sorted(out.values())


def days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days + 1


def routes(conn):
    """{video id: [codes]} under the routes of the trips. A trip whose way was only guessed is none."""
    built = trips.build(conn, geo.build(conn, hide=None)) or {"trips": {}}
    out = {}
    for entry in built["trips"].values():
        if len(entry.get("days", ())) != len(entry.get("guess", ())):
            out.update({vid: codes for vid, codes in places.of_route(entry).items() if codes})
    return out


def show(conn, root, year=None):
    """The stays as a table, with one line that speaks for each open one."""
    from . import reading                # which reads lines from here
    found = propose(conn, routes(conn), reading.found(conn))
    if year:
        found = [s for s in found if s["from"][:4] <= year <= s["to"][:4]]
    for s in found:
        name = places.world()[s["code"]][0] if s["code"] else "no country"
        others = ", ".join(places.world()[c][0] for c in s["others"][:2])
        state = "checked" if s["checked"] else f"{s['says']} say so" + (f", {s['against']} say another" if s["against"] else "") + ("" if s["clear"] or not others else f"; or {others}?")
        print(f"{s['from']} to {s['to']}  {name:<24} {len(s['videos']):>4} video(s)  {state}")
    print(f"places stays: {len(found)}, {sum(s['checked'] for s in found)} checked, {sum(not s['clear'] for s in found)} not clear. "
          "A proposal; nothing was written.")
