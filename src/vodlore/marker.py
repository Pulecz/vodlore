"""What the streamer really saw of a country (D-286): a day in one town counts as the whole country everywhere else.

The world as a black and white map, and the streamer as a marker that paints along the way: PEDANTIC km around every town
that the site names, or GENEROUS km, and then also along a way over land of at most GAP km, where the two circles
touch: of a longer one nobody knows where the rails ran. A flight paints nothing. This file
counts how much of each country is painted, and gives the page the points of the ways; the page draws the same circles
itself (site/marker.js), because it also shows one year, and the journey."""

import math

from . import places

NAME = "data/marker.json"
PEDANTIC, GENEROUS = 1, 60        # km
GAP_KM = 2 * GENEROUS             # a straight line between two towns is the way only as long as it lies inside both circles
STEP_KM = 20                      # between two points of a way; the circles are wider, so their edge looks smooth
DEGREE = 111.2                    # km
FINE = 4                          # cells of the count in one radius
SMALL = 40                        # and at least so many along a small country
LAND = frozenset({"train", "bus", "car", "bike", "scooter", "boat", "foot"})


def _flat(a, b):
    """km between two near points (longitude, latitude)."""
    return math.hypot((b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2)), b[1] - a[1]) * DEGREE


class _Land:
    """The outline of one country, for many points."""

    def __init__(self, code):
        self.rings = [(min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r), r)
                      for c, _, _, rings, _ in places._shapes() if c == code for r in rings]
        self.km2 = sum(self._area(r) for *_, r in self.rings)

    @staticmethod
    def _area(ring):
        k = math.cos(math.radians(sum(y for _, y in ring) / len(ring)))
        return abs(sum(a * d - c * b for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1]))) / 2 * k * DEGREE ** 2

    def holds(self, x, y):
        return any(w <= x <= e and s <= y <= n and places._in_ring(x, y, r) for w, s, e, n, r in self.rings)

    def painted(self, points, km):
        """km2 of land at most `km` from one of the points, counted in small squares; each square once. The outline is
        coarser than PEDANTIC, so a town at a river can lie in the water: then all around it counts."""
        cell, seen = min(km / FINE, math.sqrt(self.km2) / SMALL), {}
        boxes = [box for *box, _ in self.rings]
        for x, y in points:
            high, wide = km / DEGREE, km / DEGREE / math.cos(math.radians(y))
            near = [(w, s, e, n) for w, s, e, n in boxes if w <= x + wide and e >= x - wide and s <= y + high and n >= y - high]
            if not near and km > PEDANTIC:
                continue
            near, here = near or [(x - wide, y - high, x + wide, y + high)], []
            low, top = max(y - high, min(b[1] for b in near)), min(y + high, max(b[3] for b in near))
            for row in range(math.floor(low * DEGREE / cell), math.ceil(top * DEGREE / cell) + 1):
                lat = row * cell / DEGREE
                k = math.cos(math.radians(lat)) * DEGREE / cell
                left, right = max(x - wide, min(b[0] for b in near)), min(x + wide, max(b[2] for b in near))
                for column in range(math.floor(left * k), math.ceil(right * k) + 1):
                    if _flat((x, y), (column / k, lat)) <= km:
                        here.append((row, column))
                        if here[-1] not in seen:
                            seen[here[-1]] = self.holds(column / k, lat)
            if km <= PEDANTIC and not any(seen[at] for at in here):
                seen |= dict.fromkeys(here, True)
        return min(self.km2, sum(seen.values()) * cell * cell)

    def inside(self, points, km):
        """Whether all of it lies around one of the points; the squares of the count would miss a little at its edge."""
        return any(all(_flat(p, q) <= km for *_, r in self.rings for q in r) for p in points)


def ways(trips, dates):
    """[(day, kind, from, to)] of every way between two places that a trip of the site shows, once each, and of every place
    (kind "", from and to the same). `trips`: what trips.build gives, `dates`: {video id: day}."""
    out = {}
    for entry in [*(trips or {}).get("trips", {}).values(), *(trips or {}).get("apart", {}).values()]:
        spots, days = entry.get("places") or [], {}
        for vid, v in entry.get("videos", {}).items():
            if v.get("day") is not None and (date := dates.get(int(vid))):
                days[str(v["day"])] = min(date, days.get(str(v["day"]), date))
        for day, rows in (entry.get("ways") or {}).items():
            for i, *_ in rows:                           # the place where a day begins is known from the day before
                at = tuple(spots[i][1:3])
                out.setdefault((at, at, ""), days.get(day, ""))
            for (i, *_), (j, kind, *_) in zip(rows, rows[1:]):
                a, b = tuple(spots[i][1:3]), tuple(spots[j][1:3])
                if a != b and kind:
                    out.setdefault((a, b, kind), days.get(day, ""))
    return [(day, kind, a, b) for (a, b, kind), day in out.items()]


def build(visited, rows):
    """The object behind data/marker.json: `seen` {code: [percent at PEDANTIC, at GENEROUS]}, `all` [[km2 painted, km2] for
    both], `marks` {code: [[longitude, latitude, day], ...]} along the ways. `visited`: what places.build gives."""
    towns, marks = {}, {}
    for code, _, lat, lon, vids in visited.get("towns", ()):
        if vids:
            towns.setdefault(code, set()).add((lon, lat))
    land = {code: _Land(code) for code in sorted(towns)}
    for day, kind, a, b in sorted(rows):
        if not kind or kind in LAND and _flat(a, b) <= GAP_KM:
            n = max(1, math.ceil(_flat(a, b) / STEP_KM))
            for i in range(n + 1):
                x, y = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
                if code := next((c for c, shape in land.items() if shape.holds(x, y)), None):
                    marks.setdefault(code, {}).setdefault((round(x, 2), round(y, 2)), day)
    seen, painted = {}, [0.0, 0.0]
    for code, shape in land.items():
        km2 = [shape.km2 if shape.inside(some, km) else shape.painted(some, km)
               for some, km in ((towns[code], PEDANTIC), (towns[code] | marks.get(code, {}).keys(), GENEROUS))]
        seen[code] = [float(f"{100 * x / shape.km2:.3g}") for x in km2]
        painted = [a + b for a, b in zip(painted, km2)]
    total = sum(shape.km2 for shape in land.values())
    return {"km": [PEDANTIC, GENEROUS], "seen": seen, "all": [[round(p), round(total)] for p in painted],
            "marks": {code: [[*at, day] for at, day in some.items()] for code, some in marks.items()}}

