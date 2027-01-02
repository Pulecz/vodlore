"""A trip's days as places, and how it went on from each (DESIGN section 36, D-278).

A day whose way nobody recorded has no line on the map. What is known of it are its stops: the places
of a fan's map, each with its second in the stream, or the towns that somebody confirmed. Between two of
them stands how the streamer got there, when a name, a chapter or a person says so. What a person said
or drew on the desk stands in the trip's by-hand.geojson and, read from there, in the table geo_ways."""

import itertools
import json
import re
from collections import Counter

from . import towns
from .tokenizer import tokenize

KINDS = ("plane", "train", "bus", "car", "scooter", "bike", "boat", "foot")
SAME_KM = 1.0                # the end of a drawn piece belongs to a stop at most this far away
CARRY_KM = 20.0              # a day of a fan's map begins at its first place, unless the night was this far away
PLACE_KM = {"pin": 40.0, "hand": 40.0, "town": 5.0}        # stops this near are one place for the eye of a whole trip
TRIP_KM = 80.0               # a place without a confirmed town is a day trip from one this near
SURELY_FLEW_KM = 1500.0      # nobody rides that far between two stops
ABROAD_KM = 800              # from one country into another: from here on it was a flight, unless somebody says otherwise
MOST_DAYS = 3                # between two stops; a chapter from a week before says nothing of this way
MOST = 200                   # stops of one day
ALL_ORDERS = 5               # towns of one stream that are tried in every order

# What a name says: both ends have to say it. A parking lot of an airport is at the airport.
_AIRPORT = re.compile(r"\bairport\b|\uacf5\ud56d|\u7a7a\u6e2f|\u673a\u573a|\u6a5f\u5834|flughafen|aeropuerto|a\u00e9roport|aeroporto|lotnisko", re.I)
_STATION = re.compile(r"\b(?:railway|train|central) station\b|\bbahnhof\b|\uae30\ucc28\uc5ed|\u706b\u8f66\u7ad9|\u706b\u8eca\u7ad9|\u9ad8\u94c1\u7ad9", re.I)
# What a chapter between two stops says: (kind, from how many km on and up to how many, the words). The first that
# fits counts: who flies goes to the airport by car and has a bike to give back before.
FAR = 1e9
_WORDS = [(kind, least, most, re.compile(words, re.I)) for kind, least, most, words in (
    ("plane", 100, FAR, r"\b(?:fly|flying|flew|boarding|landed|on (?:the|my|our|a) (?:plane|flight))\b"),
    ("plane", 250, FAR, r"\b(?:flight|airport|airplane|plane)\b"),
    ("train", 5, FAR, r"\b(?:bullet train|shinkansen|ktx|tgv|(?:train|railway)(?! station))\b"),
    ("train", 25, FAR, r"\b(?:train|railway) station\b"),
    ("bus", 3, 800, r"\b(?<!party )bus(?! station)\b"), ("bus", 25, 800, r"\bbus station\b"),
    ("car", 3, 1200, r"\broad ?trip\b"), ("car", 3, 300, r"(?<!cattle )\bdriv(?:e|ing)\b(?! (?:to the exit|go\b|(?:a |the |my )?(?:scooter|motorbike|speed|boat)))|\b(?:car ride|rental car|by car)\b"), ("car", 3, 60, r"\b(?:taxi|uber|grab ride)\b"),
    ("scooter", 1, 300, r"\b(?:scooter|motorbike|motorcycle|moped|vespa) (?:road )?(?:trip|tour|adventure|journey)\b"),
    ("scooter", 1, 60, r"\b(?:scooter|motorbike|motorcycle|moped|vespa)\b"),
    ("bike", 1, 60, r"\b(?:bik(?:e|ing)|bicycle|cycling)\b"),
    ("bike", 1, 100, r"^(?!.*\brent).*\b(?:bik(?:e|ing)|bicycle|cycling)\b"),
    ("boat", 3, 500, r"\b(?:ferry|cruise ship)\b"), ("boat", 3, 60, r"\b(?:boat|cruise)\b"),
    ("foot", 0.3, 10, r"\b(?:walk(?:ing)?|hik(?:e|ing)|stroll(?:ing)?|(?:wander|trek)(?:ing)?|marching|waddl(?:e|ing))\b"))]
# "Flying a drone", "Sunset flight around the lake", "Fjord boat tour" and "Biking in Bonn" lead nowhere else
_NO_RIDE = re.compile(r"\b(?:(?:tour|party|speed|pedal|canal) ?boat|boat (?:tour|party)|(?:boat|ferry)\b.*\blake|(?:bik\w*|cycling|scooter|car ride|driving) (?:\w+ )?(?:across|around|in|through)"
                      r"|museum|cultural park|safari|runaway|train your|boardwalk|mini train|angels flight|autopia|practice|jungle"
                      r"|drones?|jet ?packs?|wingsuit|zip ?lin(?:e|ing)|simulator|water taxi|cable car|bike taxi|(?:fly|flying|flew|flight) (?:a|my|the|around|through|above|along|over(?! to)))\b", re.I)
TOWN_KM = 15.0               # between two towns nearer than that a chapter means something else
STRONG = {k: n for n, k in enumerate(("plane", "train", "boat", "bus", "car", "scooter", "bike", "foot"))}


def km(a, b):
    """Between two [longitude, latitude]."""
    return towns._away((a[1], a[0]), (b[1], b[0]))


_TO = re.compile(r"\b(back )?to (?:the )?(\w+)", re.I)


def _other_way(title, a, b):
    """Whether a chapter tells of the way to a, or back to somewhere that is not b: "Train back to Bonn" says nothing of how it
    went on from Bonn. People write Napoli for Naples, so for "back" three letters are enough."""
    first, second = tokenize(a), tokenize(b)
    for back, name in _TO.findall(title):
        word = next(iter(tokenize(name)), "")
        if not name[0].isupper() or word in second:
            continue
        if word in first or back and not any(len(w) > 2 and w[:3] == word[:3] for w in second):
            return True
    return False


def _kind(a, b, said, far):
    """(how it went on from stop a to stop b, what says so), (None, None) when nothing does. `said` = [(video, second,
    title)] of the chapters between them."""
    for kind, name in (("plane", _AIRPORT), ("train", _STATION)):
        if name.search(a["name"]) and name.search(b["name"]) and far > 2:
            return kind, {"by": "names"}
    exact = "town" not in (a["from"], b["from"])
    for kind, least, most, words in _WORDS if exact or far >= TOWN_KM else ():
        if least <= far <= most:
            for v, t, title in said:
                if words.search(title) and not _NO_RIDE.search(title) and not _other_way(title, a["name"], b["name"]):
                    return kind, {"by": "chapter", "v": v, "t": int(t), "text": title}
    return ("plane", {"by": "far"}) if far >= SURELY_FLEW_KM else (None, None)


def _ordered(names, before, after):
    """The towns of one stream in the order of the day: those that a chapter names by its second, the others where
    the way is shortest from the stop before to the nearest one of the next stream."""
    rows = sorted(names, key=lambda s: (s["t"] is None, s["t"] or 0, s["name"]))
    if len(rows) < 2 or len(rows) > ALL_ORDERS or all(s["t"] is not None for s in rows):
        return rows

    def long(row):
        way = [before, *row] if before else list(row)
        end = min((km(row[-1]["at"], s["at"]) for s in after), default=0)
        return round(sum(km(a["at"], b["at"]) for a, b in itertools.pairwise(way)) + end)
    fit = [row for row in itertools.permutations(rows) if (at := [s["t"] for s in row if s["t"] is not None]) == sorted(at)]
    return list(min(fit, key=long))


def _towns(conn, vids, chapters):
    """{video: its stops} out of the towns that a person or a list noted."""
    out = {}
    for v in vids:
        for name, code, lat, lon in conn.execute("SELECT name, country, lat, lon FROM towns WHERE video_id=? ORDER BY name", (v,)):
            key = tuple(tokenize(name))
            told = [(_heads_for(title, key), t) for _, t, title in chapters[v] if key and key in _runs(title, len(key))]
            there = [t for heads, t in told if not heads]                      # "A ticket to Bonn", "On the train to Bonn": the last one is the nearest
            t = min(there) if there else max(t for _, t in told) if told else None
            out.setdefault(v, []).append({"name": name, "at": [lon, lat], "v": v, "t": t, "from": "town", "c": code})
    return out


def _heads_for(title, key):
    """Whether a chapter that names a town is only on its way there: "Flying to Lisbon", not "Arrived to Lisbon"."""
    words = list(tokenize(title))
    return any(words[i - 1:i + len(key)] == ["to", *key] and not (i > 1 and words[i - 2].startswith("arriv")) for i in range(1, len(words)))


def _runs(text, n):
    words = list(tokenize(text or ""))
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def read(conn, cid, seen=None, heard=lambda v, t: True):
    """The stops of a trip in the order of its days, [{"day", "name", "at": [lon, lat], "v", "t", "from": "pin", "town" or
    "hand", "came": how it came here from the stop before or None}] and {day: [what was drawn by hand and fits nowhere
    any more]}. Days with a line have none. `seen(stop)` False: the stop is left out, and what led over it becomes one.
    `heard(video, second)` False: a chapter that may not show says nothing either.
    "came" = {"km", "by", "why", "line", "said"}."""
    members = conn.execute("SELECT m.video_id, m.day, COALESCE(v.duration, 0) FROM video_collections m JOIN videos v ON v.id=m.video_id "
                           "WHERE m.collection_id=? AND m.day IS NOT NULL ORDER BY m.day, m.part, m.video_id", (cid,)).fetchall()
    routed = {d: hand for d, hand in conn.execute("SELECT day, hand FROM geo_routes WHERE collection_id=?", (cid,))}
    members = [m for m in members if m[1] not in routed]
    if not members:
        return [], {}
    long, yid = {v: dur for v, _, dur in members}, dict(conn.execute("SELECT youtube_id, id FROM videos"))
    order = {v: n for n, (v, _, _) in enumerate(members)}
    chapters = {v: [(v, t, title or "") for t, title in conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY t", (v,))] for v in order}
    hand = {d: json.loads(text) for d, text in conn.execute("SELECT day, hand FROM geo_ways WHERE collection_id=?", (cid,))}
    pins = {}
    for v, t, name, lat, lng in conn.execute("SELECT video_id, t, label, lat, lng FROM geo_anchors WHERE collection_id=? AND pin=1 ORDER BY t", (cid,)):
        pins.setdefault(v, []).append({"name": name, "at": [lng, lat], "v": v, "t": t, "from": "pin"})
    # towns only where no file recorded a way: a trip with routes has days without one that are none of its map's business
    named = _towns(conn, order, chapters) if all(routed.values()) else {}
    days, stops = {}, []
    for v, day, _ in members:
        days.setdefault(day, []).append(v)
    with_pins = {d for d, vids in days.items() if any(v in pins for v in vids)}
    flat = [v for d, vids in days.items() if d not in with_pins for v in vids if v in named]
    for day, vids in days.items():
        rows = []
        if (said := hand.get(day, {}).get("stops")) is not None:
            known = {(s["v"], s["t"]): s for v in vids for s in pins.get(v, ())}
            for s in said[:MOST]:
                if (v := yid.get(s["v"])) in long:
                    have = known.get((v, s["t"]))
                    rows.append(have if have and km(have["at"], s["at"]) < 0.01 else {"name": s["name"], "at": s["at"], "v": v, "t": s["t"], "from": s["from"]})
        elif day in with_pins:
            rows = [s for v in vids for s in pins.get(v, ())][:MOST]
        else:
            for v in vids:
                last = rows[-1] if rows else stops[-1] if stops else None
                after = next((named[x] for x in flat[flat.index(v) + 1:][:1]), []) if v in named else []
                rows += _ordered(named.get(v, ()), last, after)
        for s in rows:
            last = stops[-1] if stops else None
            if last and last["day"] == day and last["name"] == s["name"] and km(last["at"], s["at"]) < 0.3:
                continue
            stops.append({"day": day, **s})
    lost = {}
    names = {s["name"]: tuple(tokenize(s["name"])) for s in stops if s["from"] == "town"}
    named_in = {c: {n for n, key in names.items() if key and key in _runs(c[2], len(key))} for rows in chapters.values() for c in rows} if names else {}
    for a, b in itertools.pairwise(stops):
        b["came"] = _leg(a, b, order, long, chapters, named_in)
    for day, h in hand.items():
        for piece in h.get("legs", ()):
            at = next((n for n, (a, b) in enumerate(itertools.pairwise(stops)) if b["day"] == day and not b["came"].get("said") is not None
                       and km(a["at"], piece["from"]) <= SAME_KM and km(b["at"], piece["to"]) <= SAME_KM), None)
            if at is None:
                lost.setdefault(day, []).append(piece)
                continue
            a, b = stops[at], stops[at + 1]
            line = piece.get("line") and [a["at"], *piece["line"][1:-1], b["at"]]
            b["came"] |= {"said": piece, "line": line} | ({"by": piece["by"] or None, "why": {"by": "hand"}} if "by" in piece else {})
            if line:
                b["came"]["km"] = sum(km(p, q) for p, q in itertools.pairwise(line))
    return _without(stops, seen, heard) if seen else stops, lost


def _leg(a, b, order, long, chapters, named_in):
    """What the files say about the way from one stop to the next. A chapter that names a town means the way to it or
    from it: "Flying to Lisbon" says nothing of how it went to the town before."""
    first, last, apart = order[a["v"]], order[b["v"]], b["day"] - a["day"]
    lo, hi = a["t"] if a["t"] is not None else 0, b["t"] if b["t"] is not None else long[b["v"]]
    said = [c for v, n in order.items() if first <= n <= last for c in chapters[v]
            if (n > first or c[1] >= lo) and (n < last or c[1] <= hi) and (not (at := named_in.get(c)) or at & {a["name"], b["name"]})]
    far = km(a["at"], b["at"])
    by, why = _kind(a, b, said if apart <= MOST_DAYS else (), far)
    if by is None and far >= ABROAD_KM and apart <= MOST_DAYS and a.get("c") and b.get("c") and a["c"] != b["c"]:
        by, why = "plane", {"by": "far"}
    return {"km": far, "by": by, "why": why, "line": None}


def _without(stops, seen, heard):
    """The stops that may show. What led over one that may not becomes one way: its strongest kind, and a line only
    when all of it was drawn."""
    out, over = [], []
    for s in stops:
        if "came" in s:
            why = s["came"]["why"] or {}
            over.append(s["came"] if "v" not in why or heard(why["v"], why["t"]) else {**s["came"], "by": None})
        if not seen(s):
            continue
        s = {k: v for k, v in s.items() if k != "came"}
        if out:
            kinds = [leg["by"] for leg in over if leg["by"]]
            lines = [leg["line"] for leg in over]
            s["came"] = {"km": sum(leg["km"] for leg in over), "by": min(kinds, key=STRONG.get) if kinds else None,
                         "line": [p for line in lines for p in line] if all(lines) else None}
        out.append(s)
        over = []
    return out


def by_day(stops):
    """{day: its stops}, each with the one it began at: the last one of the day before, when that is another town."""
    out = {}
    for n, s in enumerate(stops):
        if s["day"] not in out:
            last = stops[n - 1] if n else None
            far = last and km(last["at"], s["at"])
            out[s["day"]] = [last] if last and far > (SAME_KM if s["from"] == "town" else CARRY_KM) else []
        out[s["day"]].append(s)
    return out


def places(conn, stops):
    """([[name, longitude, latitude, [days]]], {day: [[place, how it came there or "", ways within it?], ...]}): the few places
    of a whole trip, each with the name of its confirmed town, and each day as the way from one to the next."""
    found, each = [], []
    for s in stops:
        far, n = min(((km(p["at"], s["at"]), n) for n, p in enumerate(found)), default=(FAR, None))
        if far > PLACE_KM[s["from"]]:
            n = len(found)
            found.append({"at": s["at"], "spots": [], "names": Counter(), "days": set(), "first": s["name"]})
        found[n]["spots"].append(s["at"])
        found[n]["days"].add(s["day"])
        near = [s["name"]] if s["from"] == "town" else [name for name, lat, lon in conn.execute(
            "SELECT name, lat, lon FROM towns WHERE video_id=?", (s["v"],)) if km([lon, lat], s["at"]) <= PLACE_KM[s["from"]]]
        found[n]["names"].update(near)
        each.append(n)
    into = {n: n for n in range(len(found))}
    for n, p in enumerate(found):
        if not p["names"] and (near := [(far, m) for m, q in enumerate(found) if q["names"] and (far := km(p["at"], q["at"])) <= TRIP_KM]):
            into[n] = min(near)[1]
            found[into[n]]["days"] |= p["days"]
    kept = [n for n in into if into[n] == n]
    each, ways = [kept.index(into[n]) for n in each], {}
    for i, (s, n) in enumerate(zip(stops, each)):
        row = ways.get(s["day"])
        if row is None:
            row = ways[s["day"]] = [[each[i - 1], ""]] if i and each[i - 1] != n else []
        by = s.get("came", {}).get("by") or ""
        if not row or row[-1][0] != n:
            row.append([n, by if row else ""])
        elif by and by != "foot" and by not in row[-1][2:]:
            row[-1].append(by)
    rows = [[p["names"].most_common(1)[0][0] if p["names"] else p["first"], *(round(sum(x) / len(x), 4) for x in zip(*p["spots"])), sorted(p["days"])]
            for p in (found[n] for n in kept)]
    return rows, ways
