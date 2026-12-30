"""Where a night was spent, and how the site keeps it to itself (D-123, DESIGN section 21).

On a route one day ends where the next begins, so a map of a trip is a list of beds. Around
each of these spots lies a zone: a circle whose centre is moved at random, so the spot can be
anywhere in it up to SAME_KM from its edge. A zone is drawn once and kept in the archive
(`hidden_zones`); the same spot has the same zone in every export and on every trip, so two
copies of the site say no more about it than one. A line that runs into a zone ends up to
SHORT_KM before it, by a length that stays the same too: a road points at the bed it leads to,
and `scripts/stalker.py` guessed a quarter better than blindly without that.

Private places are the same thing for home and family. They stand in `data/private.toml`, a
file for the operator alone:

    [[places]]
    name = "home"
    lat = 48.2082
    lng = 16.3738
    radius_km = 2

Inside a private zone nothing is shown at all. Neither the names nor the zones are ever
written to the site or into a message that a log could carry further than this computer.
"""

import datetime, hashlib, json, math, re, secrets, tomllib
from pathlib import Path

from .tokenizer import fold

FILE = "data/private.toml"
SAME_KM = 0.5                    # two spots this near are one bed
KM_LEAST, KM_MOST = 1.4, 2.0     # a night's zone
SHORT_KM = 2.0                   # a line ends at most this far before a zone
EDGE_S = 30 * 60                 # the first and last half hour of a day belong to the bed
KM_PER_DEGREE = 111.2
_random = secrets.SystemRandom()

# A place with one of these words in its name is where somebody slept, wherever it is ...
BEDS = re.compile(r"\b(hotels?|motels?|hostels?|air ?bnbs?|guest ?houses?|homestays?|ryokan|minshuku|"
                  r"campsites?|camp ?grounds?|check(?:ed|ing)?[ -]?in|overnight|"
                  r"(?:my|our|her|his) (?:home|house|room|flat|apartment|place|bed))\b")
# ... and with one of these when it lies near a night: "Camp Nou" is a stadium.
MAYBE = re.compile(r"\b(inn|lodges?|resorts?|apartments?|camps?|camping|home|house|room|bed|sleep|"
                   r"sleeping|night|day\W*\d+)\b")
# On a fan's map a weak word is enough anywhere, but these are no beds.
NIGHT_OUT = re.compile(r"\bnight[ -]?(?:markets?|bazaars?|clubs?|views?|life)\b")
BARE_DAY = re.compile(r"^\W*day\W*\d+\W*(?:starts?|begins?|ends?|start|end)?\W*$")


class PrivateError(SystemExit):
    """`data/private.toml` can not be read; the export must stop, not guess."""


def on(cfg):
    """Whether the zones around nights are used: yes, unless `[site] hide_nights = false`."""
    v = cfg.site.get("hide_nights", True)
    if not isinstance(v, bool):
        raise SystemExit(f"[site] hide_nights must be true or false, got {v!r}")
    return v


def _turn(degrees):
    """A longitude, or a step between two, the short way round: 179.9 and -179.9 are neighbours."""
    return degrees if -180 <= degrees <= 180 else (degrees + 180) % 360 - 180


def gap_km(a, b):
    """Km between two [lon, lat] positions that are near each other."""
    kx = math.cos(math.radians((a[1] + b[1]) / 2))
    return math.hypot(_turn(a[0] - b[0]) * kx, a[1] - b[1]) * KM_PER_DEGREE


def same(a, b):
    return gap_km(a, b) <= SAME_KM


def ends_of(lines):
    """[first, last] position of a day's lines, what `geo_routes.ends` holds."""
    return [lines[0][0], lines[-1][-1]]


# --- the zones -----------------------------------------------------------------------------

def _draw(spot, km, room, rng):
    """(lon, lat) of a centre at most `room` km from the spot, every place in it as likely."""
    r, way = room * math.sqrt(rng.random()), rng.random() * 2 * math.pi
    lat = spot[1] + r * math.sin(way) / KM_PER_DEGREE
    lon = spot[0] + r * math.cos(way) / KM_PER_DEGREE / max(math.cos(math.radians(spot[1])), 0.01)
    return _turn(lon), lat


def refresh(conn, root, rng=_random):
    """Give every night spot and every private place its zone; keep the ones that exist.
    Which of them are in use is noted, so a zone comes back as it was when its route does."""
    private = read_private(root)
    have = conn.execute("SELECT id, kind, spot_lng, spot_lat, km, reach FROM hidden_zones ORDER BY id").fetchall()
    used, new = set(), []
    spots = [json.loads(ends) for (ends,) in conn.execute("SELECT ends FROM geo_routes ORDER BY collection_id, day")]
    spots.append(conn.execute("SELECT lng, lat FROM geo_beds WHERE bed=1 ORDER BY collection_id, lng, lat").fetchall())
    for pair in spots:
        for spot in pair:
            near = [(gap_km(spot, (x, y)), i) for i, kind, x, y, _, _ in have if kind == "night"]
            if near and min(near)[0] <= SAME_KM:
                used.add(min(near)[1])
                continue
            km = rng.uniform(KM_LEAST, KM_MOST)
            new.append(("night", spot, km, SAME_KM, _draw(spot, km, km - SAME_KM, rng)))
            have.append((-len(new), "night", *spot, km, SAME_KM))
            used.add(-len(new))
    for p in private:
        spot, reach = (p["lng"], p["lat"]), p["radius_km"]
        old = [i for i, kind, x, y, _, r in have if kind == "private" and (x, y, r) == (*spot, reach)]
        if old:
            used.add(old[0])
            continue
        km = max(KM_LEAST, reach * rng.uniform(1.5, 2.0))
        new.append(("private", spot, km, reach, _draw(spot, km, max(0.0, km - reach), rng)))
        used.add(-len(new))
    with conn:
        for i, (kind, spot, km, reach, centre) in enumerate(new, 1):
            cur = conn.execute("INSERT INTO hidden_zones (kind, spot_lng, spot_lat, reach, lng, lat, km, used) "
                               "VALUES (?,?,?,?,?,?,?,1)", (kind, *spot, reach, *centre, km))
            used.discard(-i)
            used.add(cur.lastrowid)
        for i, was in conn.execute("SELECT id, used FROM hidden_zones").fetchall():
            if was != (i in used):
                conn.execute("UPDATE hidden_zones SET used=? WHERE id=?", (int(i in used), i))


class Zones:
    """The circles that apply to one export."""

    def __init__(self, conn, nights=True, private=True):
        kinds = [k for k, yes in (("night", nights), ("private", private)) if yes]
        self.nights = nights
        self.all = [(i, kind, x, y, km) for i, kind, x, y, km in conn.execute(
            "SELECT id, kind, lng, lat, km FROM hidden_zones WHERE used=1 ORDER BY id") if kind in kinds]
        self.private = [z for z in self.all if z[1] == "private"]

    def rev(self):
        """Changes with what is hidden. A number of a zone says nothing about its place."""
        return hashlib.sha1(json.dumps([self.nights, [z[0] for z in self.all]]).encode()).hexdigest() \
            if self.all else ""

    @staticmethod
    def _in(point, zones):
        return any(gap_km(point, (x, y)) <= km for _, _, x, y, km in zones)

    def holds(self, point):
        return self._in(point, self.all)

    def holds_private(self, point):
        return self._in(point, self.private)

    def cut(self, line, tag=""):
        """The parts of a [lon, lat] line outside every zone, each ending some way before it.
        `tag` names the line (its trip and day), so that it ends in the same place every time."""
        out = []
        for n, (part, left, right) in enumerate(self._parts(line)):
            if right:
                part = _shorter(part, self._short(part[-1], f"{tag} {n} end"))
            if left and len(part) > 1:
                part = _shorter(part[::-1], self._short(part[0], f"{tag} {n} start"))[::-1]
            if len(part) > 1:
                out.append(part)
        return out

    def _short(self, edge, tag):
        """How many km before the zone at `edge` a line ends. The centre of the zone is the
        secret in it: nobody who knows this code can work the length out."""
        zone = min(self.all, key=lambda z: abs(gap_km(edge, z[2:4]) - z[4]))
        return SHORT_KM * int.from_bytes(hashlib.sha256(f"{zone} {tag}".encode()).digest()[:8]) / 2 ** 64

    def _parts(self, line):
        """[(part outside of every zone, whether a zone cut its start, and its end)]"""
        if len(line) < 2:
            return [(line, False, False)] if line and not self.holds(line[0]) else []
        lons, lats = [line[0][0]], [p[1] for p in line]
        for p in line[1:]:                             # past 180 it goes on: 181, not -179
            lons.append(p[0] if abs(p[0] - lons[-1]) <= 180 else lons[-1] + _turn(p[0] - lons[-1]))
        box, near = (min(lons), min(lats), max(lons), max(lats)), []
        for _, _, x, y, km in self.all:
            dy = km / KM_PER_DEGREE
            kx = max(math.cos(math.radians(y)), 0.01)
            if any(box[0] - dy / kx <= x + turn <= box[2] + dy / kx for turn in (0, -360, 360)) and box[1] - dy <= y <= box[3] + dy:
                near.append((x, y, dy, kx))
        if not near:
            return [(line, False, False)]
        out, piece, was = [], [], False                # was: a zone lies before this piece
        for a, b in zip(line, line[1:]):
            at = 0.0
            for u0, u1 in _inside(a, b, near):
                if u0 > at:
                    piece += ([_between(a, b, at)] if not piece else []) + [_between(a, b, u0)]
                if len(piece) > 1:
                    out.append((piece, was, True))
                piece, was, at = [], True, u1
            if at < 1.0:
                piece += ([_between(a, b, at)] if not piece else []) + [b]
        if len(piece) > 1:
            out.append((piece, was, False))
        return out


def _shorter(line, km):
    """The line without its last `km`; one point when it is not that long."""
    line = list(line)
    while len(line) > 1:
        step = gap_km(line[-1], line[-2])
        if step > km:
            return [*line[:-1], _between(line[-1], line[-2], km / step)]
        km -= step
        line.pop()
    return line


def _between(a, b, u):
    return a if u <= 0 else b if u >= 1 else [_turn(a[0] + u * _turn(b[0] - a[0])), a[1] + u * (b[1] - a[1])]


def _inside(a, b, zones):
    """The stretches (from, to) of the segment a-b, as shares of it, that lie in a zone;
    those that touch are one."""
    found = []
    for x, y, r, kx in zones:
        ax, ay = _turn(a[0] - x) * kx, a[1] - y
        dx, dy = _turn(b[0] - a[0]) * kx, b[1] - y - ay
        if min(ax, ax + dx) > r or max(ax, ax + dx) < -r or min(ay, ay + dy) > r or max(ay, ay + dy) < -r:
            continue
        qa, qb, qc = dx * dx + dy * dy, 2 * (ax * dx + ay * dy), ax * ax + ay * ay - r * r
        if qa == 0:
            if qc <= 0:
                found.append((0.0, 1.0))
            continue
        root = qb * qb - 4 * qa * qc
        if root <= 0:
            continue
        root = math.sqrt(root)
        u0, u1 = max(0.0, (-qb - root) / (2 * qa)), min(1.0, (-qb + root) / (2 * qa))
        if u0 < u1:
            found.append((u0, u1))
    out = []
    for u0, u1 in sorted(found):
        if out and u0 <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], u1))
        else:
            out.append((u0, u1))
    return out


# --- places --------------------------------------------------------------------------------

def is_bed(name, near=False):
    """A point that only says "Day 5", or whose name says somebody slept there; `near` = it
    lies in a zone, where a weaker word is enough."""
    name = fold(name or "")
    return bool(BARE_DAY.match(name) or BEDS.search(name) or near and MAYBE.search(name))


def beds(places, long, told):
    """{(name, lat, lng): True where somebody slept, False where a person said no} out of a fan's
    map (D-146). It has no route whose ends say so. A name says it, a weak word too, and so do
    two streams that begin or end at one spot: the one who streams goes to bed and gets up there.

    places = [(name, lat, lng, stream or None, second)], long = {stream: its seconds}, told =
    {(name, lat, lng): what a person said}."""
    def near(a, b):                                  # the first question is a quick one: 0.01 degrees are 1.1 km
        return abs(a[1] - b[1]) < 0.01 and same((a[2], a[1]), (b[2], b[1]))

    def alike(p, others):                            # the same name at the same spot, pinned again
        return any(near(p, o) and fold(p[0]) == fold(o[0]) for o in others)
    no, yes = ([k for k, v in told.items() if v is said] for said in (False, True))
    places = [p for p in places if not alike(p, no)]
    ends = [p for p in places if p[3] is not None and not EDGE_S < p[4] < long.get(p[3], 0) - EDGE_S
            and not any(near(p, o) for o in no)]
    shared = {p for p in ends if len({q[3] for q in ends if near(p, q)}) > 1}
    found = yes + [p[:3] for p in places if is_bed(NIGHT_OUT.sub(" ", fold(p[0])), near=True) or p in shared]
    return dict.fromkeys(found + [p[:3] for p in places if alike(p, found)], True) | told


# --- how long a stay was -------------------------------------------------------------------

def last_night(days, when, newest):
    """{day: the date it has to wait for}. `days` = {day: (start, end)} of a trip's route,
    `when(day)` = its date or None, `newest` = the date of the trip's newest stream.

    A day waits for the last night at the spot where it ended. That night was before the day
    the streamer rode away from there. Nobody knows that day while the route ends there or its
    next day has no stream yet; then the newest stream is the last thing known."""
    out, order = {}, sorted(days)
    for i, day in enumerate(order):
        date = when(day)
        if date is None:
            out[day] = None
            continue
        spot, left = days[day][1], None
        for later in order[i + 1:]:
            start, end = days[later]
            if same(start, spot) and same(end, spot):
                continue                         # a day out and back to the same bed
            left = when(later)
            break
        night = left - datetime.timedelta(days=1) if left and newest and left <= newest else newest or date
        out[day] = max(date, night)
    return out


# --- data/private.toml ---------------------------------------------------------------------

def read_private(root):
    path = Path(root) / FILE
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise PrivateError(f"{FILE}: {e.strerror}; nothing is written before it can be read")
    try:
        return parse_private(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:      # tomllib's error is a ValueError
        raise PrivateError(f"{FILE}: {e}; nothing is written before it can be read")


def parse_private(text):
    data = tomllib.loads(text)
    if set(data) - {"places"} or not isinstance(data.get("places", []), list):
        raise ValueError("it holds [[places]] and nothing else")
    return [_private(n, p) for n, p in enumerate(data.get("places", []), 1)]


def _private(n, p):
    if not isinstance(p, dict) or set(p) - {"name", "lat", "lng", "radius_km"}:
        raise ValueError(f"place {n} has another line than name, lat, lng and radius_km")
    out = {}
    for key, low, high, default in (("lat", -90, 90, None), ("lng", -180, 180, None), ("radius_km", 0.2, 50, 1)):
        v = p.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
            raise ValueError(f"place {n}: {key} must be a number from {low} to {high}")
        out[key] = float(v)
    return out
