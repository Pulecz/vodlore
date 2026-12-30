"""A map that a fan made on Google My Maps: each pin names a stream and a second of it (D-146,
DESIGN section 21).

The makers of such maps paste the link of the stream into a pin's description and write the
time below it. That is all this module reads: the pin's name, its place, the stream and the
second. The file is kept as it came, in data/geo/<slug>/, and is read again at every index.

A map in mainland China is about 500 m off, because the maps sold there use a shifted grid
("GCJ-02") and Google shows its street map in it. `true_place` moves a position back.
"""

import functools
import html
import math
import re
import subprocess
from urllib.parse import parse_qs, urlparse

from .diary import LATEST
from .tokenizer import fold

PIN_LIMIT, TIME_LIMIT = 8 << 20, 60      # bytes and seconds of one download
MID_RE = re.compile(r"[A-Za-z0-9_-]{16,80}")
STREAM_RE = re.compile(r"(?:watch\?(?:[^\s\"'<>]{0,200}?[?&;])?v=|embed/|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")
CLOCK_RE = re.compile(r"(?<![\w:.-])(?:(\d{1,3}):)?(\d{1,3}):(\d\d)(?![\w:])")
LINK_TIME_RE = re.compile(r"[?&;](?:t|start)=(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?(?![\w])")
ONE_SPOT_M = 50                    # two pins of one name nearer than this are one place
MOST = 2000                        # points of a trip with such a map: each one is held against every other one
POSITIONS = 20_000                 # of the lines of such a trip: each one is looked up in the outlines of the countries
NAME_LONG = 200
LATE = "a pin names a second that is later than any stream is long"


class MapError(Exception):
    """The map can not be loaded; the message says why."""


# --- the link ------------------------------------------------------------------------------

def map_id(text):
    """The id in the link of a Google map, None when the text is no web address."""
    if not re.match(r"https?://", text, re.I):
        return None
    try:
        u = urlparse(text)
        host = (u.hostname or "").removeprefix("www.")
    except ValueError:
        raise MapError("this is no link that can be read")
    mid = parse_qs(u.query).get("mid", [""])[0]
    if not (host in ("google.com", "maps.google.com", "mapsengine.google.com") and "/d/" in u.path and MID_RE.fullmatch(mid)):
        raise MapError("only the link of a Google map can be loaded: https://www.google.com/maps/d/viewer?mid=... "
                       "(another map: save it as KML and name the file)")
    return mid


def file_name(mid):
    """The same map has the same file name, so loading it again replaces it."""
    return f"map-{mid[:16]}.kml"


def load(mid, curl="curl"):
    """The bytes of a map. One request to google.com, nothing else of the link is sent."""
    url = f"https://www.google.com/maps/d/kml?mid={mid}&forcekml=1"
    try:
        p = subprocess.Popen([curl, "-q", "--silent", "--show-error", "--fail", "--location", "--max-redirs", "3",
                              "--proto", "=https", "--proto-redir", "=https", "--max-time", str(TIME_LIMIT), "--", url],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        raise MapError(f"curl can not be started ({e.strerror}); save the map as KML and name the file")
    with p:
        raw = p.stdout.read(PIN_LIMIT + 1)
        if len(raw) > PIN_LIMIT:
            p.kill()
            raise MapError(f"the map is larger than {PIN_LIMIT >> 20} MB")
        why = p.stderr.read(2000).decode("utf-8", "replace")
    if p.returncode:
        why = "".join(c for c in " ".join(why.split()) if c.isprintable())
        raise MapError(f"Google did not send the map ({why or f'curl exit {p.returncode}'}). "
                       "Can everybody who has the link open it?")
    if b"<kml" not in raw[:2000]:
        raise MapError("Google sent a page and no map. Can everybody who has the link open it?")
    return raw


# --- a pin ---------------------------------------------------------------------------------

def one_line(text):
    """A stranger's text as one line without control characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:NAME_LONG].strip()


def stream_of(description):
    """The one stream that a description links, None for none or for several."""
    found = set(STREAM_RE.findall(html.unescape(description)))
    return found.pop() if len(found) == 1 else None


def second_of(description):
    """The second a description names: the last clock in its text, else the time in its link. ValueError for one
    that no stream is long enough for: a program that goes on with it ends in the middle of an update."""
    text = html.unescape(re.sub(r"<[^<>]*>", " ", description))
    clocks = [(int(h or 0), int(m), int(s)) for h, m, s in CLOCK_RE.findall(re.sub(r"https?://\S+", " ", text))]
    clocks = [(h, m, s) for h, m, s in clocks if s < 60 and (m < 60 or not h)]
    if clocks:
        h, m, s = clocks[-1]
        return _early(h * 3600 + m * 60 + s)
    for h, m, s in LINK_TIME_RE.findall(html.unescape(description)):
        if h or m or s:
            if max(map(len, (h, m, s))) > 7:
                raise ValueError(LATE)
            return _early(int(h or 0) * 3600 + int(m or 0) * 60 + int(s or 0))
    return None


def _early(t):
    if t >= LATEST:
        raise ValueError(LATE)
    return t


def pins(folders):
    """[(stream, second, lat, lng, name)] and the points that are no moment, [(name, lat, lng)].

    folders = [[(name, description, lat, lng), ...], ...]. A map of these has one folder for
    each stream, so a pin that has a time and no link takes the stream of its folder."""
    out, rest = [], []
    told = functools.cache(lambda text: (stream_of(text), second_of(text)))          # one text can belong to many points
    for folder in folders:
        read = [(name, *told(text), lat, lng) for name, text, lat, lng in folder]
        streams = {s for _, s, _, _, _ in read if s}
        only = streams.pop() if len(streams) == 1 else None
        for name, stream, second, lat, lng in read:
            stream = stream or only
            if stream and second is not None:
                out.append((stream, second, lat, lng, one_line(name) or "Pin"))
            else:
                rest.append((one_line(name) or "Pin", lat, lng))
    return out, rest


def together(pins):
    """The same pins, those of one name within some metres at one spot: set twice by hand, they would
    be two dots over each other, and a press finds only the upper one."""
    spots, out = {}, []
    for stream, second, lat, lng, name in pins:
        at = next((s for s in spots.setdefault(fold(name), []) if _metres(s, (lat, lng)) <= ONE_SPOT_M), None)
        if at is None:
            at = (lat, lng, name)
            spots[fold(name)].append(at)
        out.append((stream, second, *at))
    return out


def _metres(a, b):
    return 111_200 * math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0])))


# --- the shifted grid ----------------------------------------------------------------------

_A, _EE = 6378245.0, 0.00669342162296594323      # the ellipsoid of the shift


def _shift(lat, lng):
    """How far the shifted grid moves a position, in degrees (lat, lng)."""
    x, y, pi = lng - 105.0, lat - 35.0, math.pi
    wave = (20.0 * math.sin(6.0 * x * pi) + 20.0 * math.sin(2.0 * x * pi)) * 2.0 / 3.0
    d_lat = (-100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x)) + wave
             + (20.0 * math.sin(y * pi) + 40.0 * math.sin(y / 3.0 * pi)) * 2.0 / 3.0
             + (160.0 * math.sin(y / 12.0 * pi) + 320.0 * math.sin(y * pi / 30.0)) * 2.0 / 3.0)
    d_lng = (300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x)) + wave
             + (20.0 * math.sin(x * pi) + 40.0 * math.sin(x / 3.0 * pi)) * 2.0 / 3.0
             + (150.0 * math.sin(x / 12.0 * pi) + 300.0 * math.sin(x / 30.0 * pi)) * 2.0 / 3.0)
    rad = lat / 180.0 * pi
    magic = 1 - _EE * math.sin(rad) ** 2
    return (d_lat * 180.0 / (_A * (1 - _EE) / (magic * math.sqrt(magic)) * pi),
            d_lng * 180.0 / (_A / math.sqrt(magic) * math.cos(rad) * pi))


def true_place(lat, lng):
    """A position of the shifted grid where it is in the world; elsewhere it stays."""
    from . import places                              # places imports geo, which imports this
    if places.country_at(lng, lat) != "CN":           # Hong Kong, Macau and Taiwan are not shifted
        return lat, lng
    a, b = lat, lng
    for _ in range(4):                                # each round is about 1,000 times nearer
        d_lat, d_lng = _shift(a, b)
        a, b = lat - d_lat, lng - d_lng
    return round(a, 6), round(b, 6)
