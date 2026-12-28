#!/usr/bin/env python
"""Play the stalker: guess from the exported files of a trip where each night was spent.

`python -I scripts/stalker.py [NIGHTS] [SEED]` makes up a trip, exports it three ways and says
how far the best guess is from the true bed: with the nights shown, with the cut that was
first proposed (a circle of 1 km around the bed and the true kilometres), and with the hidden
zones of nights.py. The method is that of "A Run a Day Won't Keep the Hacker Away" (CCS 2022):
where the lines enter the hidden part, which way they point, and how long the hidden part is.

The zones hold when no guess is better than a blind one, the middle of the circle. The first
two are the proof that the stalker is not merely bad at it. Everything is made up; nothing of
a real archive is read. DESIGN section 21, D-123.
"""

import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from vodlore import nights  # noqa: E402

KM = nights.KM_PER_DEGREE
AT = (16.0, 45.0)                                       # the made-up trip starts here


def lonlat(x, y):
    """Km east and north of the start -> [lon, lat]."""
    return [AT[0] + x / KM / math.cos(math.radians(AT[1])), AT[1] + y / KM]


def km_xy(p):
    return (p[0] - AT[0]) * KM * math.cos(math.radians(AT[1])), (p[1] - AT[1]) * KM


# --- a made-up trip ------------------------------------------------------------------------

def streets(a, b, rng, block=0.15):
    """A walk along a grid of streets from a to b, block by block, in km."""
    out, (x, y) = [a], a
    while abs(b[0] - x) > block or abs(b[1] - y) > block:
        dx, dy = b[0] - x, b[1] - y
        if rng.random() * (abs(dx) + abs(dy)) < abs(dx):
            x += math.copysign(min(block, abs(dx)), dx)
        else:
            y += math.copysign(min(block, abs(dy)), dy)
        out.append((x, y))
    return [*out, b]


def road(a, b, rng):
    """A country road from a to b that never runs quite straight."""
    out, n = [], max(2, int(math.dist(a, b) / 0.5))
    bend, phase = rng.uniform(0.5, 3), rng.uniform(0, 6.28)
    for i in range(n + 1):
        u = i / n
        off = bend * math.sin(u * math.pi * 2 + phase) * math.sin(u * math.pi)
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        out.append((a[0] + u * dx - off * dy / length, a[1] + u * dy + off * dx / length))
    return out


def made_up(n, rng):
    """(beds, lines): n+1 beds in km and the way between them. A bed is not on the main road:
    the last kilometres go through the streets of a town, from its edge to the bed."""
    beds, lines, way = [(0.0, 0.0)], [], rng.uniform(0, 6.28)
    for _ in range(n):
        way += rng.uniform(-0.9, 0.9)
        far = rng.uniform(25, 60)
        beds.append((beds[-1][0] + far * math.cos(way), beds[-1][1] + far * math.sin(way)))
    for a, b in zip(beds, beds[1:]):
        to = math.atan2(b[1] - a[1], b[0] - a[0])
        gate_a, gate_b = ((p[0] + sign * r * math.cos(t), p[1] + sign * r * math.sin(t)) for p, sign, r, t in (
            (a, 1, rng.uniform(1, 4), to + rng.gauss(0, 0.6)), (b, -1, rng.uniform(1, 4), to + rng.gauss(0, 0.6))))
        lines.append(streets(a, gate_a, rng) + road(gate_a, gate_b, rng)[1:] + streets(gate_b, b, rng)[1:])
    return beds, lines


# --- the three exports ---------------------------------------------------------------------

def length(line):
    return sum(math.dist(p, q) for p, q in zip(line, line[1:]))


def cut_by(circles, line, tag):
    """What is left of one line, in km: cut at a circle around the bed, or by nights.py (with
    a tag), which also ends it some way before."""
    zones = nights.Zones.__new__(nights.Zones)
    zones.all = [(i, "night", *lonlat(x, y), r) for i, (x, y, r) in enumerate(circles)]
    line = [lonlat(*p) for p in line]
    parts = zones.cut(line, tag) if tag else [part for part, *_ in zones._parts(line)]
    return [[km_xy(p) for p in part] for part in parts]


def ways(beds, rng):
    yield "nights shown", [(*b, 0.0) for b in beds], True
    yield "1 km around the bed, true km", [(*b, 1.0) for b in beds], True
    circles = []
    for b in beds:
        r = rng.uniform(nights.KM_LEAST, nights.KM_MOST)
        circles.append((*km_xy(nights._draw(lonlat(*b), r, r - nights.SAME_KM, rng)), r))
    yield "hidden zones", circles, False


# --- the attack ----------------------------------------------------------------------------

def heading(line, back):
    """Where a line points at its end, over its last `back` km."""
    end, i, d = line[-1], len(line) - 1, 0.0
    while i and d < back:
        d += math.dist(line[i], line[i - 1])
        i -= 1
    dx, dy = end[0] - line[i][0], end[1] - line[i][1]
    n = math.hypot(dx, dy) or 1
    return dx / n, dy / n


def cross(p, u, q, v):
    """The point nearest to two lines in the plane, None when they are nearly parallel."""
    det = u[0] * -v[1] + u[1] * v[0]
    if abs(det) < 0.2:
        return None
    s = ((q[0] - p[0]) * -v[1] + (q[1] - p[1]) * v[0]) / det
    return p[0] + s * u[0], p[1] + s * u[1]


def guesses(before, after, hidden, circle):
    """{how: (x, y)}: `before` ends and `after` starts at the hidden part of one night;
    `hidden` = km of way inside for both together, None when nobody can tell."""
    p, q = before[-1], after[0]
    mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
    out = {"between the two ends": mid}
    for back in (0.5, 3, 15):
        u, v = heading(before, back), heading(after[::-1], back)
        if at := cross(p, u, q, v):
            out[f"where the last {back} km point to"] = at
        for r in (0.7, 1.2, 1.7, 2.3, 3):
            out[f"{r} km on, by the last {back} km"] = (mid[0] + r * (u[0] + v[0]) / 2, mid[1] + r * (u[1] + v[1]) / 2)
    if hidden is not None:                               # the study's: on a street grid the way in
        best = min(((abs(sum(abs(p[0] - x) + abs(p[1] - y) for p in (p, q)) - hidden)
                     + (abs(math.dist((x, y), p) - circle[2]) + abs(math.dist((x, y), q) - circle[2])) * 4, x, y)
                    for x in (circle[0] + i / 10 for i in range(-20, 21)) for y in (circle[1] + i / 10 for i in range(-20, 21))))
        out["the length of the hidden way"] = best[1:]
    x, y, r = circle                                     # nobody guesses outside of the circle
    for how, (gx, gy) in out.items():
        far = math.dist((gx, gy), (x, y))
        if far > r > 0:
            out[how] = (x + (gx - x) * r / far, y + (gy - y) * r / far)
    return out


def attack(n, seed):
    """{way of export: ({how: median error in km}, median error of a blind guess)}"""
    rng = random.Random(seed)
    beds, lines = made_up(n + 1, rng)
    result = {}
    for name, circles, true_km in ways(beds, rng):
        cut = [cut_by((a, b), line, not true_km and f"day {n}") if a[2] else [line]
               for n, (line, a, b) in enumerate(zip(lines, circles, circles[1:]))]
        errors, blind = {}, []
        for i in range(1, len(beds) - 1):
            before, after = cut[i - 1], cut[i]
            if not before or not after:
                continue
            hidden = None
            if true_km and circles[i][2]:                # each line hides one part at each end: half of it
                hidden = sum(length(lines[k]) - sum(map(length, cut[k])) for k in (i - 1, i)) / 2
            for how, at in guesses(before[-1], after[0], hidden, circles[i]).items():
                errors.setdefault(how, []).append(math.dist(at, beds[i]))
            blind.append(math.dist(circles[i][:2], beds[i]))
        result[name] = {h: statistics.median(e) for h, e in errors.items() if len(e) > len(blind) / 3}, statistics.median(blind)
    return result


if __name__ == "__main__":
    n, seed = (int(x) for x in (sys.argv[1:] + ["400", "1"][len(sys.argv) - 1:]))
    for name, (errors, blind) in attack(n, seed).items():
        how = min(errors, key=errors.get)
        print(f"{name}: best guess {errors[how] * 1000:.0f} m from the bed ({how}); blind {blind * 1000:.0f} m")
        for h, e in sorted(errors.items(), key=lambda x: x[1])[:6]:
            print(f"    {e * 1000:5.0f} m  {h}")
