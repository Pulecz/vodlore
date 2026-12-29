"""The world as lines for the small map of the first page (T-126): data/world.json.

    {"w": 960, "h": 420, "land": {code: path}, "dots": {code: [x, y]}}

The outlines of the globe are 1.4 MB, too much for a map as large as a hand. Here they are whole numbers
in steps from point to point, 20 KB on the wire. A country too small to see is a dot.
"""

import functools
import math

from . import places

NAME = "data/world.json"
WIDE, NORTH, SOUTH = 960, 84, -57       # no Antarctica: nobody streams there, and it takes a fifth of the map
STEP = 3                                # units; points closer than that are left out
SMALL = 5                               # a country that is not this large in one direction is a dot
_A = (1.340264, -0.081106, 0.000893, 0.003796)


def _equal_earth(lon, lat):
    """As equalEarth in site/wordlib.js: countries are as large as they are."""
    a, b, c, d = _A
    t = math.asin(math.sqrt(3) / 2 * math.sin(math.radians(lat)))
    t2 = t * t
    t6 = t2 ** 3
    return (2 * math.sqrt(3) * math.radians(lon) * math.cos(t) / (3 * (a + 3 * b * t2 + t6 * (7 * c + 9 * d * t2))),
            t * (a + b * t2 + t6 * (c + d * t2)))


@functools.lru_cache(maxsize=1)
def small():
    k = WIDE / 2 / _equal_earth(180, 0)[0]
    top = _equal_earth(0, NORTH)[1]
    land, boxes = {}, {}
    for code, _, _, rings, _ in places._shapes():
        for ring in rings:
            points = [(WIDE / 2 + x * k, (top - y) * k) for x, y in (_equal_earth(*p) for p in ring)]
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            box = min(xs), min(ys), max(xs), max(ys)
            size = max(box[2] - box[0], box[3] - box[1])
            if code and size > boxes.get(code, (0,))[0]:
                boxes[code] = (size, box)
            if size >= STEP and code != "AQ":
                land[code or ""] = land.get(code or "", "") + _path(points)
    dots = {c: [round((b[0] + b[2]) / 2), round((b[1] + b[3]) / 2)] for c, (size, b) in sorted(boxes.items()) if size < SMALL}
    return {"w": WIDE, "h": round((top - _equal_earth(0, SOUTH)[1]) * k), "land": {c: p for c, p in sorted(land.items()) if p}, "dots": dots}


def _path(points):
    """"m12 40l3-1 2 4z": the first point, then the steps."""
    kept = [tuple(map(round, points[0]))]
    for x, y in points[1:]:
        if abs(x - kept[-1][0]) + abs(y - kept[-1][1]) >= STEP:
            kept.append((round(x), round(y)))
    if len(kept) < 3:
        return ""
    steps = [f"{b[0] - a[0]} {b[1] - a[1]}" for a, b in zip(kept, kept[1:])]
    return f"M{kept[0][0]} {kept[0][1]}l{' '.join(steps)}z".replace(" -", "-")
