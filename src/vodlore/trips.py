"""data/trips.json: what the home and Words pages know about trips (DESIGN section 21, D-087).

Small enough to load on every visit: per trip its videos with day and part, its length, each
day's line thinned for a map a few hundred pixels wide, the country outlines around it, and
for each video where on that line its seconds are. The map page draws the full route files.
"""

import functools
import json
import math
from bisect import bisect_right
from pathlib import Path

from . import ways
from .geo import Spine, nearest, thin

FOLDER = "data/trip"  # one file for each trip that was found
PIXELS = 800          # the small maps are drawn about this wide, retina included
MARGIN = 0.35         # land shown around a route, as a share of its longer side
SPECK = 2             # islands under this many screen pixels are left out
NEAR_KM = 10          # a place farther than this from its video's day line is not on it
KM_PER_DEGREE = 111.2
FEW_DAYS = 5          # from here on a trip says its true length although nights are hidden


def clip_ring(ring, box):
    """A closed ring cut to box = (west, south, east, north), Sutherland-Hodgman. A shape
    that leaves and re-enters keeps an edge along the box, which the page draws outside
    the visible part."""
    for axis, limit, sign in ((0, box[0], 1), (1, box[1], 1), (0, box[2], -1), (1, box[3], -1)):
        out = []
        for i, p in enumerate(ring):
            q = ring[i - 1]
            p_in, q_in = sign * (p[axis] - limit) >= 0, sign * (q[axis] - limit) >= 0
            if p_in != q_in:
                u = (limit - q[axis]) / (p[axis] - q[axis])
                cut = [q[0] + u * (p[0] - q[0]), q[1] + u * (p[1] - q[1])]
                cut[axis] = limit
                out.append(cut)
            if p_in:
                out.append(p)
        ring = out
        if not ring:
            break
    return ring


@functools.cache
def countries():
    """[(bounding box, ring), ...] of the packaged Natural Earth outlines."""
    data = json.loads((Path(__file__).resolve().parent / "countries.json").read_text("ascii"))
    return [((min(p[0] for p in r), min(p[1] for p in r),
              max(p[0] for p in r), max(p[1] for p in r)), r)
            for c in data["countries"] for r in c["rings"]]


def _tolerance(bbox):
    """One drawn pixel of a map that fits bbox, in degrees of latitude."""
    kx = math.cos(math.radians((bbox[1] + bbox[3]) / 2))
    return max((bbox[2] - bbox[0]) * kx, bbox[3] - bbox[1], 0.01) * (1 + 2 * MARGIN) / PIXELS


def land(bbox, coarse=2):
    """The country outlines around bbox, cut and thinned: [[[lon, lat], ...], ...]."""
    tol = coarse * _tolerance(bbox)  # a backdrop: one pixel of a plain screen is enough
    pad = _tolerance(bbox) * PIXELS  # generous: the page's map is wider or taller than the route
    kx = math.cos(math.radians((bbox[1] + bbox[3]) / 2))
    box = (bbox[0] - pad / kx, bbox[1] - pad, bbox[2] + pad / kx, bbox[3] + pad)
    out = []
    for (w, s, e, n), ring in countries():
        if w > box[2] or e < box[0] or s > box[3] or n < box[1]:
            continue
        if max((e - w) * kx, n - s) < SPECK * tol:
            continue
        cut = clip_ring(ring, box)
        cut = [cut[i] for i in thin(cut, tol)]
        if len(cut) > 3:
            out.append([[round(x, 2), round(y, 2)] for x, y in cut])  # the source has 2
    return out


def rising(points):
    """The longest run of (time, km) points, in time order, whose km never falls: a day is
    ridden forward, so the few points outside it are places met again or named early."""
    tails, ends, prev = [], [], []
    for i, (_, km) in enumerate(points):
        k = bisect_right(tails, km)
        prev.append(ends[k - 1] if k else None)
        if k == len(tails):
            tails.append(km)
            ends.append(i)
        else:
            tails[k], ends[k] = km, i
    out, i = [], ends[-1] if ends else None
    while i is not None:
        out.append(points[i])
        i = prev[i]
    return out[::-1]


def place_day(videos, marks, total):
    """Where each second of a day's videos is on the day's line.

    videos = [(id, seconds)] in the order they were streamed, marks = {id: [(t, km)]}, total =
    the line's km. The videos are laid end to end; the day starts at km 0 and ends at the last
    km unless a mark says otherwise; between marks the way is spread evenly over time.
    -> {id: [[t, km], ...]}, each video with its own first and last second, so a reader
    needs nothing but the pairs."""
    start, at, points = {}, 0.0, []
    for vid, dur in videos:
        start[vid] = at
        points += [(at + t, km) for t, km in sorted(marks.get(vid, ())) if 0 <= t <= dur]
        at += dur
    points = rising(points)
    if not points or points[0][0] > 0:
        points.insert(0, (0.0, 0.0))
    if points[-1][0] < at:
        points.append((at, total))

    def km_at(t):
        i = bisect_right(points, t, key=lambda p: p[0])
        if i == 0 or i == len(points):
            return points[min(i, len(points) - 1)][1]
        (t0, k0), (t1, k1) = points[i - 1], points[i]
        return k0 + (t - t0) / (t1 - t0) * (k1 - k0)

    out = {}
    for vid, dur in videos:
        a, b = start[vid], start[vid] + dur
        inner = [(t - a, km) for t, km in points if a < t < b]
        out[vid] = [[round(t), round(km, 2)]
                    for t, km in [(0, km_at(a)), *inner, (dur, km_at(b))]]
    return out


def _marks(vid, day, trip, places):
    """([(t, km)], where they come from) of one video: its GPS fixes, else its places."""
    spine = trip["spines"][day]
    track = trip["track"].get(str(vid))
    if track:
        return [(t, frac * spine.cum[-1]) for t, frac in track["a"]], "gps"
    out = []
    for t, lng, lat in places.get(vid, ()):
        _, km, gap2 = nearest([lng, lat], {day: spine})
        if math.sqrt(gap2) * KM_PER_DEGREE <= NEAR_KM:
            out.append((t, km))
    return out, "places" if out else "time"


def _day_lines(lines, spine, tol):
    """A day's lines thinned, every vertex as [lon, lat, km along the full line]."""
    out, first = [], 0
    for line in lines:
        out.append([[round(line[i][0], 4), round(line[i][1], 4),
                     round(spine.cum[first + i], 2)] for i in thin(line, tol)])
        first += len(line)
    return out


def _between(stops, videos, entries, tol):
    """(one line for each way from a stop to the next, [which of them somebody drew], their km). Writes where the day's
    videos were into `entries`: at a stop until the next one, for nobody knows when they left; on a drawn way in between."""
    out, drawn, at, walked, marks = [], [], 0.0, 0.0, {}

    def mark(s, km, moving=False):
        if s["t"] is not None or s["v"] not in marks:
            marks.setdefault(s["v"], []).append((s["t"] or 0.0, km, moving))
    day = stops[-1]["day"]
    if stops[0]["day"] == day:
        mark(stops[0], 0.0)
    for a, b in zip(stops, stops[1:]):
        parts = b["came"].get("line")
        for line in parts or [[a["at"], b["at"]]]:
            spine = Spine(line)
            if parts:
                drawn.append(len(out))
                walked += spine.cum[-1]
            out.append([[round(line[i][0], 4), round(line[i][1], 4), round(at + spine.cum[i], 2)] for i in thin(line, tol)])
            at += spine.cum[-1]
        mark(b, at, bool(parts))
    if not out:
        out = [[[round(stops[0]["at"][0], 4), round(stops[0]["at"][1], 4), 0.0]] * 2]
    here = 0.0
    for vid, dur in videos:
        pairs = [[0, round(here, 2)]]
        for t, km, moving in sorted(marks.get(vid, ())):
            if round(km, 2) == pairs[-1][1]:
                continue
            if not moving and t - 1 > pairs[-1][0]:
                pairs.append([round(t - 1), pairs[-1][1]])
            if round(t) > pairs[-1][0]:
                pairs.append([round(t), round(km, 2)])
            else:
                pairs[-1][1] = round(km, 2)
        here = pairs[-1][1]
        if dur > pairs[-1][0]:
            pairs.append([round(dur), here])
        entries[str(vid)] |= {"by": "places" if vid in marks else "time", "a": pairs}
    return out, drawn, walked


def build(conn, geo_trips):
    """The object behind data/trips.json, None when the archive has no trip collection. Under "apart" stand the trips that
    were found (D-283), each for a file of its own: there are hundreds, and every page reads trips.json."""
    trips, found = {}, set()
    for cid, by_program in conn.execute("SELECT id, found FROM collections WHERE kind='trip' ORDER BY id").fetchall():
        if by_program:
            found.add(str(cid))
        members = conn.execute(
            "SELECT v.id, vc.day, vc.part, coalesce(v.duration, 0) FROM video_collections vc "
            "JOIN videos v ON v.id=vc.video_id WHERE vc.collection_id=? AND v.off_site=0 "
            "ORDER BY vc.day, vc.part, v.id", (cid,)).fetchall()
        entry = {"videos": {str(vid): {k: x for k, x in (("day", day), ("part", part))
                                       if x is not None} for vid, day, part, _ in members}}
        trips[str(cid)] = entry
        geo = geo_trips.get(cid)
        if not geo:
            continue
        if geo["fan"]:
            entry["fan"] = 1 if geo["fan"] is True else geo["fan"]
        if not geo["spines"] and not geo["stops"]:
            continue
        places = {}
        for mk in geo["markers"]:
            for vid, t in mk["m"]:
                places.setdefault(vid, []).append((t, mk["lng"], mk["lat"]))
        tol = _tolerance(geo["bbox"])
        entry["days"], entry["land"], km = {}, land(geo["bbox"], 2 if geo["spines"] else 5), 0.0       # dots need no fine coast
        for day, lines in geo["lines"].items():
            spine = geo["spines"][day]
            entry["days"][str(day)] = _day_lines(lines, spine, tol)
            km += sum(Spine(line).cum[-1] for line in lines) if len(lines) > 1 else spine.cum[-1]
            videos = [(vid, dur) for vid, d, _, dur in members if d == day]
            marks = {}
            for vid, _ in videos:
                marks[vid], entry["videos"][str(vid)]["by"] = _marks(vid, day, geo, places)
            for vid, pairs in place_day(videos, marks, spine.cum[-1]).items():
                entry["videos"][str(vid)]["a"] = pairs
        drawn = {}
        for day, stops in ways.by_day(geo["stops"]).items():
            lines, drawn[day], walked = _between(stops, [(vid, dur) for vid, d, _, dur in members if d == day], entry["videos"], tol)
            entry["days"][str(day)] = lines
            km += walked
        if geo["stops"]:                                   # D-278: no line, only places and how it went on from each
            entry["guess"] = [*drawn]
            entry["places"], entry["ways"] = ways.places(conn, geo["stops"])
        if some := {str(d): n for d, n in drawn.items() if n}:
            entry["drawn"] = some
        if not geo["spines"] and not some:                 # nobody knows how far it is from place to place
            continue
        # with hidden nights a day's km are those drawn; the true sum of a few days would say
        # how far the hidden part is, so it is rounded, and told from FEW_DAYS on (D-123)
        entry["km"] = round(geo["km"], -1) if geo["km"] and len(geo["lines"]) >= FEW_DAYS and not some else round(km)
        entry["km"] = int(entry["km"])
        if geo["cut"]:
            entry["cut"] = 1
    if not trips:
        return None
    boxes = [geo_trips[int(cid)]["bbox"] for cid, e in trips.items() if "days" in e and cid not in found]
    out = {"trips": {cid: e for cid, e in trips.items() if cid not in found}}
    if found:
        out["apart"] = {cid: trips[cid] for cid in sorted(found, key=int)}
    if boxes:
        out["land"] = land([min(b[0] for b in boxes), min(b[1] for b in boxes),
                            max(b[2] for b in boxes), max(b[3] for b in boxes)])
    return out
