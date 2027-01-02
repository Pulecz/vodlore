"""The page of a country (T-125, D-173): data/country/XX.json for every country of the list, so one that
nobody was in has a page, too.

    {box, shape, around, far: [{name, box, shape}], seen: [percent, percent], towns: [{name, at, v, t, about}], places: [{kind, name, v, town, at}],
     best: [{v, t, title, at}], wishes: [{what, v, t}], ideas: [ideas.shown],
     near: [[code, km], ...] for one that nobody was in, 0 km: they share a border,
     states: [[code, name, is a state, [video ids], path]] in the US only}

`box` = [west, south, east, north] of the map, `shape` the outline of the country and `around` those of
the others in sight, `far` the parts that lie outside of it, `seen` what marker.py counts. A visit is [video, second, 1 when it has a picture of its own]. Moments that a
person chose, trips and challenges are in files of their own already; the page picks its part.
"""

import functools
import hashlib
import json
import math
from collections import defaultdict

from . import diary, guess, guide, ideas, photos, places, sights, takeout, towns as town_list, ui, wishes
from .report import EFF_DATE

GUIDE = "data/guide"
FOLDER = "data/country"
BEST = 6
WIDE = 1.5                       # the map is so many times as wide as high
EDGE = 1.12                      # the land goes on behind the margin that miniMap leaves
SAME, NEAR, GROWS = 0.2, 0.15, 1.65      # which islands belong on the map: see _box
FINE, COARSE = 2400, 1000        # steps of an outline over the width of the map
GROUP, FAR, SMALL = 4, 6, 120      # islands so many degrees apart are one part; so many parts beside the map; steps of such an outline
PART_OF = {"FR": "GF GP MQ RE YT", "NO": "SJ", "NL": "BQ"}       # their towns have a code of their own in the list, their outlines have not
NEXT = 4                         # countries with a stream, the nearest to one without
CORNERS = 60                     # of an outline that a distance is measured with; it is told in steps of 50 or 100 km
EARTH = 6371


# --- its map -------------------------------------------------------------------------------

def _north(lat):
    lat = max(-85, min(85, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def _south(y):
    return math.degrees(2 * math.atan(math.exp(math.radians(y))) - math.pi / 2)


def _size(ring):
    """The land inside, in square degrees at the equator."""
    k = math.cos(math.radians(sum(y for _, y in ring) / len(ring)))
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))) / 2 * k


def _around(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _both(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _box(rings, points):
    """What the map shows: the largest part of the country, each other one with a fifth of its land, and
    islands near by that do not make the map much larger; so France is without Guiana and the United
    States without Alaska, unless one of `points`, where a stream was, lies there."""
    land = sorted(((_size(r), _around(r)) for r in rings), key=lambda x: -x[0])
    whole, box = sum(s for s, _ in land), land[0][1]
    for size, b in land[1:]:
        both = _both(box, b)
        w, h = max(0.1, box[2] - box[0]), max(0.1, box[3] - box[1])
        near = max(b[0] - box[2], box[0] - b[2]) <= NEAR * w and max(b[1] - box[3], box[1] - b[3]) <= NEAR * h
        if size >= SAME * whole or near and both[2] - both[0] <= GROWS * w and both[3] - both[1] <= GROWS * h:
            box = both
    if points:
        box = _both(box, _around(points))
    dx, dy = max(0.15, 0.06 * (box[2] - box[0])), max(0.1, 0.06 * (box[3] - box[1]))
    return [round(v, 2) for v in (max(-180, box[0] - dx), max(-85, box[1] - dy), min(180, box[2] + dx), min(85, box[3] + dy))]


def _seen(box):
    """The whole map around `box`: as wide or as high as its shape asks for."""
    w, s, e, n = box[0], _north(box[1]), box[2], _north(box[3])
    wide, high = max(e - w, WIDE * (n - s)) * EDGE, max(n - s, (e - w) / WIDE) * EDGE
    return (w + e - wide) / 2, _south((s + n - high) / 2), (w + e + wide) / 2, _south((s + n + high) / 2)


def _clip(ring, box):
    """The part of a ring inside a box (Sutherland and Hodgman)."""
    for axis, edge, keep in ((0, box[0], 1), (0, box[2], -1), (1, box[1], 1), (1, box[3], -1)):
        out = []
        for a, b in zip(ring[-1:] + ring[:-1], ring):
            ina, inb = (a[axis] - edge) * keep >= 0, (b[axis] - edge) * keep >= 0
            if ina != inb:
                u = (edge - a[axis]) / (b[axis] - a[axis])
                out.append([a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])])
            if inb:
                out.append(b)
        ring = out
        if not ring:
            return []
    return ring


def _thin(ring, step):
    out = []
    for x, y in ring:
        if not out or abs(x - out[-1][0]) >= step or abs(y - out[-1][1]) >= step:
            out.append([round(x, 3), round(y, 3)])
    return out if len(out) > 2 else []


def _far(code, rings, seen):
    """[{name, box, shape}] of the parts of a country that lie outside its map: islands and lands over the sea, where no
    stream was, or the map would reach there (D-286). Each is called after its largest town; one without a town is
    left out, and the United States have a map of their states."""
    groups = []
    for ring in () if code == "US" else sorted(rings, key=_size, reverse=True):
        b = _around(ring)
        if b[0] < seen[2] and seen[0] < b[2] and b[1] < seen[3] and seen[1] < b[3]:
            continue
        near = next((g for g in groups if max(b[0] - g[0][2], g[0][0] - b[2], b[1] - g[0][3], g[0][1] - b[3]) < GROUP), None)
        if near:
            near[:] = [_both(near[0], b), [*near[1], ring]]
        else:
            groups.append([b, [ring]])
    out, people = [], [t for c in (code, *PART_OF.get(code, "").split()) for some in town_list.of_country(c)[0].values() for t in some] if groups else []
    for box, some in groups[:FAR]:
        there = [t for t in people if box[0] - 0.1 <= t.lon <= box[2] + 0.1 and box[1] - 0.1 <= t.lat <= box[3] + 0.1]
        if there:
            step = max(box[2] - box[0], box[3] - box[1]) / SMALL
            shape = [r for r in (_thin(ring, step) for ring in some) if r]
            out.append({"name": max(there, key=lambda t: t.people or 0).name, "box": [round(v, 2) for v in box], "shape": shape})
    return [p for p in out if p["shape"]]


@functools.lru_cache(maxsize=512)
def _drawn(code, points):
    own = [r for c, _, _, rings, _ in places._shapes() if c == code for r in rings]
    box = _box(own, points)
    seen = _seen(box)
    wide = seen[2] - seen[0]
    others = [r for c, _, _, rings, b in places._shapes() if c != code and b[0] < seen[2] and seen[0] < b[2] and b[1] < seen[3] and seen[1] < b[3]
              for r in rings]
    far = _far(code, own, seen)
    return {"box": box, "shape": [r for r in (_thin(_clip(r, seen), wide / FINE) for r in own) if r],
            "around": [r for r in (_thin(_clip(r, seen), wide / COARSE) for r in others) if r]} | ({"far": far} if far else {})


@functools.cache
def _land(code):
    """(its rings, their corners, some of them as points of a ball, its middle, how far it goes from there in
    radians) of the largest part of a country and the others with a fifth of its land: France without Guiana."""
    rings = sorted((r for c, _, _, some, _ in places._shapes() if c == code for r in some), key=_size, reverse=True)
    rings = [r for r in rings if _size(r) >= SAME * _size(rings[0])]
    corners = {(round(x, 4), round(y, 4)) for r in rings for x, y in r}
    points = [_ball(p) for p in sorted(corners)[::max(1, len(corners) // CORNERS)]]
    mid = [sum(p[k] for p in points) for k in range(3)]
    long = math.hypot(*mid) or 1
    mid = tuple(x / long for x in mid)
    return rings, corners, points, mid, max(_apart(mid, p) for p in points)


def _ball(p):
    lon, lat = map(math.radians, p)
    return math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)


def _apart(p, q):
    return math.acos(max(-1.0, min(1.0, p[0] * q[0] + p[1] * q[1] + p[2] * q[2])))


@functools.cache
def _between(a, b):
    """Kilometres between two countries, 0 when they share a border or one lies inside the other."""
    (rings, corners, points, *_), (around, others, theirs, *_) = _land(a), _land(b)
    if not corners.isdisjoint(others) or any(places._in_ring(*r[0], q) for some, more in ((rings, around), (around, rings)) for r in some for q in more):
        return 0
    km = EARTH * _apart(*max(((p, q) for p in points for q in theirs), key=lambda x: x[0][0] * x[1][0] + x[0][1] * x[1][1] + x[0][2] * x[1][2]))
    step = 50 if km < 500 else 100
    return max(step, round(km / step) * step)


def nearest(code, been):
    """[[code, km], ...] of the countries of `been` that are nearest to this one."""
    *_, mid, wide = _land(code)
    least = sorted((max(0, _apart(mid, _land(c)[3]) - wide - _land(c)[4]) * EARTH, c) for c in been if c != code)
    out = []
    for km, c in least:
        if len(out) >= NEXT and km > sorted(out)[NEXT - 1][0] + 50:       # nothing behind it can be nearer
            break
        out.append((_between(code, c), c))
    return [[c, km] for km, c in sorted(out)[:NEXT]]


# --- what happened there --------------------------------------------------------------------

def _proper(name):
    """Whether a name is one: "Old Pier Market" and not "Market with a lot of fish"."""
    return any(w[:1].isupper() or not w[:1].isascii() for w in name.split()[1:])


def wanted(conn, root, rows, waiting=(), quiet=()):
    """[{c, said, ideas}] of the countries of `rows` that nobody was in, those that are wanted most first; `said` =
    how many wishes for it were said on stream, `ideas` = how many are open."""
    left = {r[0]: r[1] for r in rows if not r[4] and not r[5]}
    said = {c: len(w) for c, w in _wishes(conn, root, waiting, quiet).items() if c in left}
    open_ = {c: n for c, some in ideas.shown(conn, root, waiting, quiet).items() if c in left and (n := sum("done" not in i for i in some))}
    order = sorted({*said, *open_}, key=lambda c: (-said.get(c, 0) - open_.get(c, 0), left[c]))
    return [{"c": c} | ({"said": said[c]} if c in said else {}) | ({"ideas": open_[c]} if c in open_ else {}) for c in order]


def _wishes(conn, root, waiting, quiet):
    """{country: [{what, v, t}]} of those that somebody confirmed on the desk."""
    out, blocked = defaultdict(list), takeout.blocked_of(conn)
    try:
        said = wishes.read(root)
    except diary.Broken as e:
        ui.warn(f"{wishes.FILE}: {e} - file SKIPPED, the site shows no wishes")
        return out
    for w in said:
        row = conn.execute("SELECT id, cuts, held FROM videos WHERE youtube_id=? AND off_site=0", (w["video"],)).fetchone()
        if row and row[0] not in waiting and takeout.clean(w["what"], blocked) == w["what"] and not takeout.shut(w["t"], row[1], row[2], quiet, w["what"]):
            out[w["country"]].append({"what": w["what"], "v": row[0], "t": w["t"]})
    return out


def states(towns, there):
    """The states of the US out of its towns: [[code, name, is a state, [video ids], path]], None without one.
    `there` = the streams from the country, without those that only passed through."""
    seen = defaultdict(set)
    for t in towns:
        if on := there.intersection(t["v"]):
            seen[places.state_at(t["at"][1], t["at"][0])] |= on
    return [[code, name, int(state), sorted(seen.get(code, ())), path] for code, name, state, _, path, _ in places.states()] if any(seen) else None


def about(code, page, blocked=(), shots=None):
    """data/guide/XX.json, what the free travel guide says about a country and its towns (D-259), or None:

        {land: {article, what, eat, polite, language, hello, thanks, capital, money, languages, photo},
         towns: [{name, at, people, article, what, eat, photo, sights: [[name, sentence, article, the visit]]}]}

    `page` = one of build(), and gets `about: 1`, as does each of its towns, where the fold has something to say.
    `shots` = photos.known. A text with a word that never appears on the site is left out."""
    def clean(text):
        return text if takeout.clean(text, blocked) == text else ""

    def told(a, *names):
        return {k: v for k, v in (("article", a.article), *((n, clean(getattr(a, n))) for n in names), ("photo", (shots or {}).get(a.picture))) if v}

    out, here, spots, land = [], page.get("towns", []), page.get("places", ()), guide.about_country(code)
    for i, (t, some) in enumerate(zip(here, guide.sights_of(code, here, spots, blocked, [x["name"] for x in page.get("ideas", ())]))):
        a, same = guide.about_town(code, t["name"], t["at"]), [x for x in town_list.named(code, t["name"]) if x.name == t["name"] and [x.lat, x.lon] == list(t["at"])]
        found = (told(a, "what", "eat") if a else {}) | ({"sights": [[s.name, s.what, s.article, *([v[:2]] if v else [])] for s, v in some]} if some else {})
        if found or len({v[0] for p in spots if p.get("town") == i for v in p["v"]}) > 1:       # or what other streams saw there
            t["about"] = 1
        if found:
            out.append({"name": t["name"], "at": t["at"]} | ({"people": same[0].people} if same and same[0].people else {}) | found)
    if land or spots:
        page["about"] = 1
    return {k: v for k, v in (("land", told(land, "what", "eat", "polite", "language", "hello", "thanks", "capital", "money", "languages") if land else {}), ("towns", out)) if v} or None


def rev(conn, root, waiting, quiet, own):
    """Changes with what is on these pages, and with the pictures of the game, and in no other file that `diary_pending` looks at."""
    return hashlib.sha1(json.dumps([sorted(own), sorted(places.parts(conn).items()), sorted(guess.taken_out(root).items()), sorted(_wishes(conn, root, waiting, quiet).items()), sorted(sights.moved(root).items()), ideas.stamp(conn, root, waiting, quiet), guide.stamp(), sorted(k for k, v in photos.known(root).items() if v)]).encode()).hexdigest()[:12]


def build(conn, root, visited, trips=(), never=(), waiting=(), quiet=(), own=()):
    """{code: what its page shows}. `visited` = places.build, `trips` = geo.build: a place has a point of
    its own only where the map of a trip shows one by that name."""
    codes, dates = defaultdict(list), dict(conn.execute(f"SELECT id, COALESCE({EFF_DATE}, '') FROM videos"))
    for code, _, _, _, on, _ in visited["countries"]:
        for vid in on:
            codes[vid].append(code)
    pins = defaultdict(dict)
    for trip in dict(trips).values():
        for mk in trip["markers"]:
            for vid, t in mk["m"] if "town" not in mk else ():
                pins[vid][int(t)] = (sights.key(mk["name"]), [mk["lat"], mk["lng"]])

    def visit(vid, t):
        return [vid, t, 1] if (vid, t) in own else [vid, t]

    towns, named = defaultdict(list), sights.towns(conn, never, waiting, quiet)
    for code, name, lat, lon, vids in visited.get("towns", ()):
        vids = sorted(vids, key=lambda v: (dates[v], v))
        towns[code].append({"name": name, "at": [lat, lon], "v": vids,
                            "t": [visit(v, named[v, code, name]) for v in vids if (v, code, name) in named]})
    for found in towns.values():
        found.sort(key=lambda t: (dates[t["v"][0]], t["v"][0], t["t"][0][1] if t["t"] else 0))

    def town_of(code, vid, t):
        """The town that was named last, else the only one of that stream."""
        here = [(named.get((vid, code, x["name"]), None), i) for i, x in enumerate(towns[code]) if vid in x["v"]]
        before = [(s, i) for s, i in here if s is not None and s <= t]
        return max(before)[1] if before else here[0][1] if len(here) == 1 else None

    found, pieces = defaultdict(dict), places.parts(conn)
    for vid, rows in sights.find(conn, never, waiting, quiet, sights.moved(root)).items():
        for t, kind, name in rows:
            pin = pins[vid].get(t)
            at = pin[1] if pin and (pin[0] in sights.key(name) or sights.key(name) in pin[0]) else None
            code = places.code_at(codes[vid], pieces.get(vid), t) or at and places.country_at(at[1], at[0])
            if code not in codes[vid]:
                continue                                  # two countries on one day, and nothing says which
            town = town_of(code, vid, t)
            p = found[code].setdefault((-1 if town is None else town, sights.key(name)), {"kind": kind, "name": name, "v": []})
            p["v"].append(visit(vid, t))
            if town is not None:
                p["town"] = town
            if at:
                p["at"] = at
    best, wanted, out = sights.best(conn, codes, never, waiting, quiet, BEST), _wishes(conn, root, waiting, quiet), {}
    thought = ideas.shown(conn, root, waiting, quiet)
    streams, been = {r[0]: set(r[4]) for r in visited["countries"]}, [r[0] for r in visited["countries"] if r[4]]
    nobody = {r[0] for r in visited["countries"] if not r[4] and not r[5]}
    for code in streams:
        rows = list(found[code].values())
        for p in rows:
            p["v"].sort(key=lambda x: (dates[x[0]], x))
        rows.sort(key=lambda p: (not _proper(p["name"]), len(p["v"][0]) < 3, dates[p["v"][0][0]], p["v"][0]))
        points = tuple((x["at"][1], x["at"][0]) for x in (*towns[code], *(p for p in rows if "at" in p)))
        out[code] = _drawn(code, points) | {k: v for k, v in (
            ("states", code == "US" and states(towns[code], streams[code])),
            ("towns", towns[code]), ("places", rows),
            ("best", [{"v": v, "t": t, "title": title} | ({"at": 1} if (v, t) in own else {}) for v, t, title in best.get(code, ())]),
            ("wishes", wanted.get(code)), ("ideas", thought.get(code)), ("near", code in nobody and nearest(code, been))) if v}
    return out

