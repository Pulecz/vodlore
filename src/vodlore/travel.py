"""How the streamer got around, over all years (T-260, D-287): the layer "Travelled by" on the map of the countries.

    data/travel.json  {"spots": [[town, longitude, latitude, country], ...],
                       "plane": [[from, to, video, second, km, what says so], ...],
                       "train" | "bus" | "car" | "scooter" | "bike" | "boat": [[spot, video, second, what says so], ...]}

Where a person said how it went, nothing says so, and the row goes on with the spot and the town it lies between.

`from`, `to` and `spot` are numbers of `spots`. A flight lies between the towns of two streams in a row: a chapter says
"Flying to Lisbon", or it is so far in so few days that nothing else is left, across a border from 800 km on. The rest is what a chapter says about a
ride, at the town where the streamer was at that second. Only what the site shows anyway goes in: its towns, its titles.

data/diary/travel.toml is what a person says about it: [[came]] how it went on to a town, [[not]] a line that is no ride.
"""

import datetime
import re
from collections import Counter, defaultdict
from pathlib import Path

from . import diary, ways
from .diary import Broken
from .report import EFF_DATE, EFF_TITLE

NAME = "data/travel.json"
FILE = diary.DIR / "travel.toml"
FIRST = "# How the streamer got from town to town: \"Travelled by\" in the manual. Each block is one answer; a deleted one is asked again."
KNOWN = {"came": {"video", "to", "by"}, "not": {"video", "t", "by"}}
KINDS = ("plane", "train", "bus", "car", "scooter", "bike", "boat")
NOBODY = "unknown"           # an answer, too: it is not asked again
NEAR = 50                    # km; towns nearer than that are one dot, the one with more streams
ASK_KM = 600                 # so far apart and nothing says how: the desk asks
# What a chapter says, and the words that take it away again: who waits for a bus is not on it.
_NOT = (r"|waiting|wait for|looking for|searching|can.?t find|\bno (?:taxi|uber|bus)|miss(?:ed|ing)|without|wanna|scam|expensive|pricey|trying to (?:rent|find|get|c)|difficult|struggle|\btill\b"
        r"|museum|toy|model|hype|\btale\b|pavilion|pass(?:es|ing)\b|how (?:to|do)\b|is there")
SAYS = {kind: (re.compile(yes, re.I), re.compile(no + _NOT, re.I)) for kind, (yes, no) in {
    "train": (r"\b(?:trains?|railway|shinkansen|ktx|tgv|metro|subway|tram|monorail)\b",
              r"station|training|ticket|sandwich|street|market|food|track\b|garage|runaway|ghost|mine train|angels flight|emergency|teleport|cultural park"),
    "bus": (r"\b(?:bus|buses)\b", r"party bus|bus(?:es)? (?:station|stop|terminal)|ticket|zombie|amphibian|coins|chances?"),
    "car": (r"\b(?:road ?trip|driving|car ride|rental car|by car|renting (?:a |the )?car|taxi|uber|jeep|limo(?:usine)?|cadillac|convertible|tuk ?tuk)\b",
            r"eats|driving (?:range|me|test|licen)|mini|bike|scooter|simulator|crazy taxi|water taxi|boat|yacht|cable|k?[ck]art|\brc\b|snow|autopia|cars road|taxi (?:girl|but)|lesson|atv|party|invisible"
            r"|rude|topics|clal|viewer|self driving|drivers? like"),
    "scooter": (r"\b(?:e-?scooters?|scooters?|motorbikes?|motorcycles?|moped|vespa|bike taxi|grab ?bike)\b", r"shop|show\b|parking|\bor\b|broke"),
    "bike": (r"\b(?:bikes?|biking|bicycles?|cycling|velo)\b",
             r"motor|quad|dirt ?bike|shop|show\b|repair|broken|stolen|parking|lane|buying|taxi|test\b|upgrade|ice bik|exercise|road trip|zipline|rail bike|ferry|setting up|fixing|up-?cycling|storing|electricity"),
    "boat": (r"\b(?:ferry|boats?|cruise|sailing|yacht|canoe|kayak(?:ing)?|catamaran)\b", r"noodle|cable|lift|show\b|land boat|tom cruise|ticket|after all|where.?s|\bbus\b|jungle (?:river )?cruise"),
}.items()}
_TALK = re.compile(r"travel fair|railway|anecdotes|pavilion|peter pan", re.I)          # between two streams: no flight


# --- the file --------------------------------------------------------------------------------

def parse(text):
    return _checked(diary.sections(text, KNOWN))


def read(root):
    """{"came": {(video, town): kind}, "not": {(video, second, kind)}}. Raises Broken."""
    return _checked(diary.blocks(Path(root) / FILE, KNOWN))


def _checked(blocks):
    out = {"came": {}, "not": set()}
    for section, i, b in blocks:
        where = f"{section} {i}"
        if not isinstance(b.get("video"), str) or not diary.KEY_RE.fullmatch(b["video"]):
            raise Broken(f"{where}: video is the id of a stream, got {b.get('video')!r}")
        if b.get("by") not in KINDS and (section == "not" or b.get("by") != NOBODY):
            raise Broken(f"{where}: by is one of {', '.join(KINDS)}{'' if section == 'not' else f' or {NOBODY}'}, got {b.get('by')!r}")
        if section == "not":
            if isinstance(b.get("t"), bool) or not isinstance(b.get("t"), int) or b["t"] < 0:
                raise Broken(f"{where}: t is a second of the stream, got {b.get('t')!r}")
            out["not"].add((b["video"], b["t"], b["by"]))
        else:
            if not isinstance(b.get("to"), str) or not b["to"].strip():
                raise Broken(f"{where}: to is the name of a town, got {b.get('to')!r}")
            out["came"][b["video"], b["to"]] = b["by"]
    return out


# --- what the titles say -----------------------------------------------------------------------

def gather(towns, titles, videos, said):
    """(the object behind data/travel.json, [{a, b, day, video, km}] of what nobody knows, [(stream, town)] where each
    flight arrives). `towns`: [[country, name, latitude,
    longitude, [videos]], ...], `titles`: {video: [[second, title], ...]}, `videos`: {video: (its key, day, title)}, `said`: read()."""
    here = defaultdict(list)
    for code, name, lat, lon, vids in towns:
        for v in vids:
            if v in videos and videos[v][1]:
                here[v].append({"name": name, "at": [lon, lat], "v": v, "from": "town", "c": code})
    spots, number = [], _spots(here)
    for (name, *at, code) in number.pop("list"):
        spots.append([name, *at, code])
    part = {v: int(m[1]) for v in here if (m := re.search(r"\bpart ?(\d+)", videos[v][2] or "", re.I))}
    order = sorted(here, key=lambda v: (videos[v][1], part.get(v, 0), -v))
    stops, last = [], None
    for n, v in enumerate(order):
        rows = [s | {"t": _second(s, titles), "day": videos[v][1]} for s in here[v]]
        after = here[order[n + 1]] if n + 1 < len(order) else []
        for s in ways._ordered(rows, last, after):
            stops.append(s)
            last = s
    out, ask, flights = {"spots": spots, **{kind: [] for kind in KINDS}}, [], []
    for v in order:
        rows = sorted((s | {"t": _second(s, titles)} for s in here[v]), key=lambda s: s["t"] or 0)
        lines = titles.get(v) or [(0, videos[v][2] or "")]
        for kind, (yes, no) in SAYS.items():
            if found := next(((int(t), x) for t, x in lines if yes.search(x) and not no.search(x) and (videos[v][0], int(t), kind) not in said["not"]), None):
                before = [s for s in rows if s["t"] is not None and s["t"] <= found[0]]
                out[kind].append([number[(before[-1] if before else rows[0])["c"], (before[-1] if before else rows[0])["name"]], v, *found])
    for a, b in zip(stops, stops[1:]):
        _way(a, b, titles, videos, said, number, out, ask, flights)
    return out, ask, flights


def _spots(here):
    """{"list": [(name, longitude, latitude, country)], (country, name): its number}: a town near a larger one is that one."""
    size, at, out = Counter(), {}, {"list": []}
    for rows in here.values():
        for s in rows:
            size[s["c"], s["name"]] += 1
            at[s["c"], s["name"]] = s["at"]
    for key, _ in sorted(size.items(), key=lambda x: (-x[1], x[0])):
        near = next((n for n, (_, *spot, _) in enumerate(out["list"]) if abs(spot[1] - at[key][1]) < 0.5 and ways.km(spot, at[key]) < NEAR), None)
        if near is None:
            near = len(out["list"])
            out["list"].append((key[1], *at[key], key[0]))
        out[key] = near
    return out


def _second(s, titles):
    """The second at which a chapter names this town: where the streamer is, before where they go to."""
    key = tuple(ways.tokenize(s["name"]))
    told = [(ways._heads_for(x, key), t) for t, x in titles.get(s["v"], ()) if key and key in ways._runs(x, len(key))]
    there = [t for heads, t in told if not heads]
    return min(there) if there else max(t for _, t in told) if told else None


def _way(a, b, titles, videos, said, number, out, ask, flights):
    far, days = ways.km(a["at"], b["at"]), (datetime.date.fromisoformat(b["day"]) - datetime.date.fromisoformat(a["day"])).days
    one, two = number[a["c"], a["name"]], number[b["c"], b["name"]]
    by = told = said["came"].get((videos[b["v"]][0], b["name"]))
    if one == two or by is None and (far < 100 or days > ways.MOST_DAYS):
        return
    row = [one, two, b["v"], int(b["t"] or 0), round(far)]
    if by is None:
        lines = [(v, t, x) for v in dict.fromkeys((a["v"], b["v"])) for t, x in titles.get(v, ())
                 if (v != a["v"] or a["t"] is None or t >= a["t"]) and (v != b["v"] or b["t"] is None or t <= b["t"] + 1) and not _TALK.search(x)]
        lines = [c for c in lines if (videos[c[0]][0], int(c[1]), "plane") not in said["not"]]
        by, why = ways._kind(a, b, lines, far)
        by = by or ("plane" if far >= ways.ABROAD_KM and a["c"] != b["c"] else None)
        if by == "plane" and why and why["by"] == "chapter":
            row = [one, two, why["v"], why["t"], round(far), why["text"]]
    if by == "plane":
        out["plane"].append(row)
        flights.append((b["v"], b["name"]))
    elif by in KINDS and told:                    # a person said so: no chapter has to
        if not any(r[1] == b["v"] for r in out[by]):
            out[by].append([two, b["v"], int(b["t"] or 0), "", one, b["name"]])
    elif by is None and far >= ASK_KM:
        ask.append({"a": a["name"], "b": b["name"], "from": a["day"], "day": b["day"], "before": a["v"], "video": b["v"], "km": round(far)})


# --- where it is read from ----------------------------------------------------------------------

def site(visited, titles, videos, root):
    """data/travel.json out of what the other files of the site hold; None without a way."""
    found, *_ = gather(visited.get("towns", ()), {v: [(c[0], c[1]) for c in rows] for v, rows in titles},
                      {int(v): (row.get("yt") or "", row.get("date"), row.get("title")) for v, row in videos.items()}, read(root))
    return found if any(found[kind] for kind in KINDS) else None


def desk(conn, root):
    """gather() out of the database, for the owner: with what the site holds back."""
    towns, titles = defaultdict(list), defaultdict(list)
    for v, *key in conn.execute("SELECT video_id, country, name, lat, lon FROM towns ORDER BY country, name, video_id"):
        towns[tuple(key)].append(v)
    for v, t, title in conn.execute("SELECT video_id, t, title FROM chapters ORDER BY video_id, t"):
        titles[v].append((t, title or ""))
    videos = {v: row for v, *row in conn.execute(f"SELECT id, youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos WHERE off_site=0")}
    return gather([[*key, vids] for key, vids in towns.items()], titles, videos, read(root))
