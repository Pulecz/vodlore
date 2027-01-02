"""Geo layer (M5, DESIGN section 21) - trip routes, points of interest, moments, track.

Files-canonical (D-057), the same contract as collections.py: the truth is the files
in data/geo/<slug>/, `geo import` checks a file and copies it there, and every
index/update/export re-reads all of them into geo_routes / geo_pois / geo_anchors. A
broken file skips its whole trip LOUDLY and that trip keeps its previous rows; nothing
is half-applied.

Formats: GPX (tracks and routes -> lines, waypoints -> points), KML (LineString and
Point placemarks), GeoJSON (LineString / MultiLineString / Point features), and two
CSVs sniffed by their header: anchors (lat,lng,youtube_id,timestamp,label - wayword's
`video_stem` header is the same id) and track points (youtube_id,t_seconds,lat,lng).

Coordinate order is each parser's job and the footgun of this module: the CSVs are
lat,lng; GeoJSON and KML are lon,lat; GPX carries lat= and lon= attributes. Inside
this module a position is always (lat, lng); GeoJSON order appears only in the
stored route blob, which is GeoJSON by definition.

Parsers ported from wayword (kml2geo.py, wayword read_anchors/track), copied.
"""

import bisect, csv, datetime, hashlib, io, itertools, json, math, re, shutil, tempfile, tomllib, zlib
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.parsers import expat

from . import diary, fanmap, nights, takeout, ui
from .collections import DIR as COLLECTIONS_DIR, SLUG_RE, YID_RE, _day_numbers
from .stats import PART
from .tokenizer import fold

DIR = "data/geo"
DAYS_FILE = "days.toml"
HAND_LINES = "by-hand.geojson"     # days drawn on the admin's desk; each replaces that day of every other file
HAND_PLACES = "by-hand.toml"       # places added, changed or hidden there (D-129)
HAND_KEYS = {"place": {"of", "at", "name", "lat", "lng", "hidden", "bed"}}
ROUTE_SUFFIXES = (".gpx", ".kml", ".geojson", ".json")
LAST_DAY = 9999
DAY_RE = re.compile(r"\bday\s*(\d+)", re.I)  # wayword's rule: "Day 3", "DAY 10", "day3"
DECIMALS = 6  # about 0.1 m; GPS logs carry far more digits than they measure


class GeoError(Exception):
    """A file that cannot be read as geo; the message names the file and the spot."""


# --- positions -----------------------------------------------------------------------

def _pos(lat, lng, where):
    """(lat, lng) as rounded floats, range-checked. A latitude outside +-90 is the
    usual sign of swapped columns, so the message says so."""
    try:
        lat, lng = float(lat), float(lng)
    except (TypeError, ValueError, OverflowError):
        raise GeoError(f"{where}: position {str(lat)[:40]!r},{str(lng)[:40]!r} is not a number")
    if not -90.0 <= lat <= 90.0:
        raise GeoError(f"{where}: latitude {lat} is outside -90..90 "
                       f"(latitude and longitude swapped?)")
    if not -180.0 <= lng <= 180.0:
        raise GeoError(f"{where}: longitude {lng} is outside -180..180")
    return round(lat, DECIMALS), round(lng, DECIMALS)


def _whole_day(day, where):
    """A day as the desk knows it, 0 to 9999: it counts through all that lie between the first and the last."""
    if not 0 <= day <= LAST_DAY:
        raise GeoError(f"{where}: a day is a whole number from 0 to {LAST_DAY}")
    return day


def _seconds(text, where):
    """'1:02:03', '2:03' or '123.5' -> seconds."""
    parts = (text or "").strip().split(":")
    try:
        if len(parts) > 3 or not parts[0]:
            raise ValueError
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
    except ValueError:
        raise GeoError(f"{where}: time {text!r} is not h:mm:ss, m:ss or seconds")
    if total < 0:
        raise GeoError(f"{where}: time {text!r} is negative")
    if not total < diary.LATEST:
        raise GeoError(f"{where}: time {text[:40]!r} is later than any stream is long")
    return total


# --- one file -> lines / points / anchors / track ------------------------------------
# Each reader returns a Parsed; lines carry their name, the day is resolved later
# against days.toml (the override sits beside the files, not in them).

class Parsed:
    def __init__(self):
        self.lines = []    # (name, [(lat, lng), ...])
        self.points = []   # (name, lat, lng)
        self.anchors = []  # (youtube_id, t, lat, lng, label)
        self.track = []    # (youtube_id, t, lat, lng)
        self.pins = []     # (youtube_id, t, lat, lng, name): moments of a fan's map (D-146)
        self.ways = []     # a piece of way between two stops, or the stops of a day (D-278), only in HAND_LINES


class _Begun(Exception):
    """The first element is reached."""


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _xml_root(raw, name):
    # A DOCTYPE can hold entities that grow without an end. The parser is asked for it, not the text: a comment, an
    # encoding or a line in another place hides it from whoever reads the text. It stands before the first element.
    look = expat.ParserCreate()

    def doctype(*_):
        raise GeoError(f"{name}: a map file has no DOCTYPE")

    def element(*_):
        raise _Begun
    look.StartDoctypeDeclHandler, look.StartElementHandler = doctype, element
    try:
        look.Parse(raw, True)
    except (_Begun, expat.ExpatError):               # what is no XML is said below
        pass
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise GeoError(f"{name}: not valid XML ({e})")


def _short(text):
    """A name in a map file. It is said again for each line and point it belongs to, so a book is no name."""
    return str(text or "").strip()[:500]


def read_gpx(raw, name):
    out, root = Parsed(), _xml_root(raw, name)
    if _local(root.tag) != "gpx":
        raise GeoError(f"{name}: not a GPX file (root element <{_local(root.tag)}>)")

    def text_of(el, child):
        for c in el:
            if _local(c.tag) == child:
                return _short(c.text)
        return ""

    def pt(el, where):
        return _pos(el.get("lat"), el.get("lon"), where)

    for el in root:
        kind = _local(el.tag)
        if kind == "wpt":
            out.points.append((text_of(el, "name"), *pt(el, f"{name}: waypoint")))
        elif kind == "trk":
            trk_name = text_of(el, "name")
            for seg in (c for c in el if _local(c.tag) == "trkseg"):
                pts = [pt(p, f"{name}: track {trk_name!r}")
                       for p in seg if _local(p.tag) == "trkpt"]
                out.lines.append((trk_name, pts))
        elif kind == "rte":
            rte_name = text_of(el, "name")
            pts = [pt(p, f"{name}: route {rte_name!r}") for p in el if _local(p.tag) == "rtept"]
            out.lines.append((rte_name, pts))
    return out


def _kml_coords(text, where):
    """KML 'lon,lat[,alt] lon,lat ...' -> [(lat, lng), ...]."""
    pts = []
    for tok in (text or "").split():
        p = tok.split(",")
        if len(p) < 2:
            raise GeoError(f"{where}: coordinate {tok!r} is not lon,lat")
        pts.append(_pos(p[1], p[0], where))
    return pts


def read_kml(raw, name):
    out, root = Parsed(), _xml_root(raw, name)
    folder_of = {pm: f for f in root.iter() for pm in f if _local(pm.tag) == "Placemark"}
    folders = {}         # a folder -> its points with what is written on them
    for pm in (e for e in root.iter() if _local(e.tag) == "Placemark"):
        pm_name = next((_short(c.text) for c in pm if _local(c.tag) == "name"), "")
        where = f"{name}: placemark {pm_name!r}"
        if any(_local(e.tag) == "Placemark" for e in pm.iter() if e is not pm):       # its points would count once for each one around it
            raise GeoError(f"{where}: another placemark stands inside of it, and KML has no such thing")
        text = next(("".join(c.itertext()) for c in pm if _local(c.tag) == "description"), "")       # once, however many points it has
        found = False
        for geom in pm.iter():
            kind = _local(geom.tag)
            if kind not in ("LineString", "Point"):
                continue
            coords = next((c.text for c in geom if _local(c.tag) == "coordinates"), "")
            pts = _kml_coords(coords, where)
            if kind == "LineString":
                out.lines.append((pm_name, pts))
            elif len(pts) != 1:
                raise GeoError(f"{where}: a Point with {len(pts)} coordinates")
            else:
                out.points.append((pm_name, *pts[0]))
                folders.setdefault(folder_of.get(pm), []).append((pm_name, text, *pts[0]))
            found = True
        if not found:
            ui.warn(f"{where}: no LineString or Point (an area?) - ignored")
    try:
        out.pins, rest = fanmap.pins(folders.values())
    except ValueError as e:
        raise GeoError(f"{name}: {e}")
    if out.pins:                                     # else a map as every other: names and places
        out.points = rest
    return out


def read_geojson(data, name):
    out = Parsed()
    if not isinstance(data, dict):
        raise GeoError(f"{name}: GeoJSON must be an object")
    if data.get("type") == "FeatureCollection":
        feats = data.get("features")
    elif data.get("type") == "Feature":
        feats = [data]
    else:
        feats = [{"type": "Feature", "properties": {}, "geometry": data}]
    if not isinstance(feats, list):
        raise GeoError(f"{name}: 'features' is not a list")
    for i, f in enumerate(feats):
        if not isinstance(f, dict):
            raise GeoError(f"{name}: feature {i} is not an object")
        geom = f.get("geometry") or {}
        props = f.get("properties") or {}
        if not isinstance(geom, dict) or not isinstance(props, dict) or not isinstance(geom.get("coordinates") or [], list):
            raise GeoError(f"{name}: feature {i} is not built as GeoJSON")
        fname = _short(props.get("name"))
        where = f"{name}: feature {i} {fname!r}"
        if name == HAND_LINES and ("from" in props or "stops" in props):
            out.ways.append(_way(props, geom.get("coordinates"), where))
            continue
        kind, coords = geom.get("type"), geom.get("coordinates")

        def pos(c):  # GeoJSON is [lon, lat]
            if not isinstance(c, list) or len(c) < 2:
                raise GeoError(f"{where}: position {c!r} is not [lon, lat]")
            return _pos(c[1], c[0], where)

        if kind == "LineString":
            out.lines.append((fname, [pos(c) for c in coords or []]))
        elif kind == "MultiLineString":
            for part in coords or []:
                if not isinstance(part, list):
                    raise GeoError(f"{where}: a part of the line is no list")
                out.lines.append((fname, [pos(c) for c in part]))
        elif kind == "Point":
            out.points.append((fname, *pos(coords)))
        else:
            ui.warn(f"{where}: geometry {kind!r} is neither a line nor a point - ignored")
    return out


def _way(props, coords, where):
    """A piece of way between two stops {"day", "from", "to", "by", "line"}, or the stops of a day {"day", "stops"}, checked."""
    from . import ways                               # which reads the towns, and they read this module
    day = props.get("day")
    if isinstance(day, bool) or not isinstance(day, int):
        raise GeoError(f"{where}: day is a whole number")

    def pos(c):
        if not isinstance(c, list) or len(c) != 2:
            raise GeoError(f"{where}: position {c!r} is not [lon, lat]")
        lat, lng = _pos(c[1], c[0], where)
        return [lng, lat]
    if "stops" not in props:
        out = {"day": _whole_day(day, where), "from": pos(props["from"]), "to": pos(props.get("to"))}
        if "by" in props:
            if props["by"] not in (*ways.KINDS, ""):
                raise GeoError(f"{where}: by is one of {', '.join(ways.KINDS)}, or \"\" for nobody knows")
            out["by"] = props["by"]
        if coords is not None:
            if not isinstance(coords, list) or len(coords) < 2:
                raise GeoError(f"{where}: a line needs two points")
            out["line"] = [pos(c) for c in coords]
        return out
    if not isinstance(props["stops"], list) or len(props["stops"]) > ways.MOST:
        raise GeoError(f"{where}: stops is a list of at most {ways.MOST}")
    stops = []
    for s in props["stops"]:
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not s["name"].strip() or not YID_RE.fullmatch(str(s.get("v"))) \
                or isinstance(s.get("t"), bool) or not isinstance(s.get("t"), (int, float, type(None))):
            raise GeoError(f"{where}: a stop has a name, at = [lon, lat], v = the id of its stream, and t = its second or null")
        stops.append({"name": s["name"], "at": pos(s.get("at")), "v": s["v"], "t": s["t"], "from": "town" if s.get("from") == "town" else "hand"})
    return {"day": _whole_day(day, where), "stops": stops}


def _csv_rows(raw, name):
    """Rows of a CSV as dicts, #-comment lines skipped (wayword's files carry them)."""
    lines = [ln for ln in raw.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    # a row longer than the header lands under the key None as a list: not a column
    rows = [{k.strip(): (v or "").strip() for k, v in row.items() if k is not None}
            for row in reader]
    return rows, [h.strip() for h in (reader.fieldnames or [])]


def read_csv(raw, name):
    """anchors (has 'label') or track points (has 't_seconds'), by the header."""
    out = Parsed()
    rows, header = _csv_rows(raw, name)
    idcol = "video_stem" if "video_stem" in header and "youtube_id" not in header \
        else "youtube_id"
    if "label" in header and "timestamp" in header:
        need, target = {"lat", "lng", idcol, "timestamp", "label"}, "anchors"
    elif "t_seconds" in header:
        need, target = {"lat", "lng", idcol, "t_seconds"}, "track"
    else:
        raise GeoError(f"{name}: header {','.join(header)!r} is neither anchors "
                       f"(lat,lng,youtube_id,timestamp,label) nor track points "
                       f"(youtube_id,t_seconds,lat,lng)")
    missing = need - set(header)
    if missing:
        raise GeoError(f"{name}: header lacks {', '.join(sorted(missing))}")
    for i, row in enumerate(rows, start=2):
        where = f"{name}: row {i}"
        yid = row[idcol]
        if not YID_RE.fullmatch(yid):
            raise GeoError(f"{where}: {idcol} {yid!r} is not an 11-character video id")
        lat, lng = _pos(row["lat"], row["lng"], where)
        if target == "anchors":
            if not row["label"]:
                raise GeoError(f"{where}: an anchor needs a label")
            out.anchors.append((yid, _seconds(row["timestamp"], where), lat, lng, row["label"]))
        else:
            out.track.append((yid, _seconds(row["t_seconds"], where), lat, lng))
    return out


def read_file(path):
    """Parse one file by its suffix (a .json is GeoJSON). Raises GeoError."""
    path = Path(path)
    name = path.name
    suffix = path.suffix.lower()
    try:
        raw = path.read_text(encoding="utf-8-sig")  # a BOM would glue to the first column
    except (OSError, UnicodeDecodeError) as e:
        raise GeoError(f"{name}: cannot read ({e})")
    if suffix == ".gpx":
        return read_gpx(raw, name)
    if suffix == ".kml":
        return read_kml(raw, name)
    if suffix in (".geojson", ".json"):
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError) as e:
            raise GeoError(f"{name}: not valid JSON ({e})")
        return read_geojson(data, name)
    if suffix == ".csv":
        return read_csv(raw, name)
    raise GeoError(f"{name}: unknown kind of file (GPX, KML, GeoJSON or CSV)")


# --- one trip directory ---------------------------------------------------------------

def _read_days(path):
    """days.toml -> ({file name: day}, {line name: day}, whether a fan's pins in China are moved)."""
    if not path.exists():
        return {}, {}, True
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        raise GeoError(f"{DAYS_FILE}: invalid TOML ({e})")
    shift = raw.pop("china_shift", True)
    if not isinstance(shift, bool):
        raise GeoError(f"{DAYS_FILE}: china_shift is true or false")
    unknown = set(raw) - {"files", "lines"}
    if unknown:
        raise GeoError(f"{DAYS_FILE}: unknown table(s) {', '.join(sorted(unknown))} "
                       f"(only china_shift, [files] and [lines])")
    out = []
    for table in ("files", "lines"):
        t = raw.get(table, {})
        if not isinstance(t, dict):
            raise GeoError(f"{DAYS_FILE}: [{table}] is not a table")
        for k, v in t.items():
            if not isinstance(v, int) or isinstance(v, bool):
                raise GeoError(f"{DAYS_FILE}: [{table}] {k!r} = {v!r}, a day must be a whole number")
            _whole_day(v, f"{DAYS_FILE}: [{table}] {k!r}")
        out.append(dict(t))
    return out[0], out[1], shift


def trip_files(tdir):
    """The files of a trip directory that hold geo, in name order."""
    return sorted(p for p in Path(tdir).iterdir()
                  if p.is_file() and p.suffix.lower() in ROUTE_SUFFIXES + (".csv",))


def read_trip(tdir, extra=()):
    """Everything in one trip directory, days resolved. `extra` = files not copied
    yet (geo import checks them together with what is already there).
    Returns {"routes": {day: [line, ...]}, "points": [...], "anchors": [...],
    "track": [...], "lost": [changes by hand that fit no place], "pins": {(youtube_id, t) of the
    anchors that a fan's map gave}, "twice": how many pins were there already, "told": {(name, lat,
    lng): whether somebody slept there}}; raises GeoError naming the first problem."""
    tdir = Path(tdir)
    by_file, by_line, shift = _read_days(tdir / DAYS_FILE)
    files = {p.name: p for p in (trip_files(tdir) if tdir.is_dir() else [])}
    for p in extra:
        files[Path(p).name] = Path(p)
    trip = {"routes": {}, "points": [], "anchors": [], "track": [], "lost": [], "pins": set(), "twice": 0, "told": {}, "drawn": set(), "ways": {}}
    drawn, pinned, spots_of, long = {}, [], 0, 0
    for fname in sorted(files):
        parsed = read_file(files[fname])
        spots_of, long = spots_of + len(parsed.pins) + len(parsed.points), long + sum(len(pts) for _, pts in parsed.lines)
        if (pinned or parsed.pins) and spots_of > fanmap.MOST:                   # asked before anything is done with them
            raise GeoError(f"{spots_of:,} pins and places are too many for one trip with a fan's map: {fanmap.MOST:,} at most")
        if parsed.pins and shift and long > fanmap.POSITIONS:
            raise GeoError(f"{fname}: lines with {long:,} positions are too many to move to where they are in China: {fanmap.POSITIONS:,} at most")
        if parsed.pins and shift:
            parsed.lines = [(n, [fanmap.true_place(*p) for p in pts]) for n, pts in parsed.lines]
            parsed.points = [(n, *fanmap.true_place(*p)) for n, *p in parsed.points]
            parsed.pins = [(y, t, *fanmap.true_place(lat, lng), n) for y, t, lat, lng, n in parsed.pins]
        pinned += parsed.pins
        for w in parsed.ways:
            of = trip["ways"].setdefault(w["day"], {})
            if "stops" in w:
                of["stops"] = w["stops"]
            else:
                of.setdefault("legs", []).append({k: v for k, v in w.items() if k != "day"})
        for lname, pts in parsed.lines:
            where = f"{fname}: line {lname!r}"
            if len(pts) < 2:
                raise GeoError(f"{where} has {len(pts)} point(s); a line needs two")
            if lname in by_line:
                day = by_line[lname]
            elif fname in by_file:
                day = by_file[fname]
            else:
                m = DAY_RE.search(lname)
                if not m:
                    raise GeoError(f"{where} has no day: name it 'Day N', or give it one "
                                   f"in {DAYS_FILE} ([lines] by its name, [files] for "
                                   f"every line of the file)")
                day = _whole_day(int(m.group(1).lstrip("0")[:6] or 0), where)
            (drawn if fname == HAND_LINES else trip["routes"]).setdefault(day, []).append(pts)
        for pname, lat, lng in parsed.points:
            if not pname:
                raise GeoError(f"{fname}: the point at {lat},{lng} has no name")
            trip["points"].append((pname, lat, lng))
        trip["anchors"].extend(parsed.anchors)
        seen = set()
        for row in parsed.track:  # wayword drops a track point repeated at the same time
            if row[:2] not in seen:
                seen.add(row[:2])
                trip["track"].append(row)
    keys = {}
    for yid, t, _lat, _lng, label in trip["anchors"]:
        if (yid, t) in keys:
            raise GeoError(f"two anchors at {yid} {t:g} s: {keys[(yid, t)]!r} and {label!r}")
        keys[(yid, t)] = label
    for pin in fanmap.together(pinned):              # a second has one place; the first one counts
        if pin[:2] in keys:
            trip["twice"] += 1
            continue
        keys[pin[:2]] = pin[4]
        trip["anchors"].append(pin)
        trip["pins"].add(pin[:2])
    trip["routes"] |= drawn
    trip["drawn"] = set(drawn)
    _places_by_hand(trip, read_hand(tdir))
    return trip


def read_hand(tdir):
    """The [[place]] blocks of by-hand.toml, checked. A block with `of` and `at` changes the
    place of that name and position; without them it is a place of its own."""
    try:
        return parse_hand((Path(tdir) / HAND_PLACES).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except UnicodeDecodeError as e:
        raise GeoError(f"{HAND_PLACES}: not a text file ({e})")


def parse_hand(text):
    try:
        found = [b for _, _, b in diary.sections(text, HAND_KEYS)]
        for n, b in enumerate(found, 1):
            where = f"place {n}"
            if "of" in b:
                at = b.get("at")
                if not isinstance(b["of"], str) or not isinstance(at, list) or len(at) != 2:
                    raise diary.Broken(f"{where}: a change names the place with of = \"its name\" and at = [latitude, longitude]")
                b["at"] = list(_pos(*at, where))
            if ("lat" in b) != ("lng" in b) or "of" not in b and not ("lat" in b and "name" in b):
                raise diary.Broken(f"{where}: a place needs name, lat and lng")
            if "lat" in b:
                b["lat"], b["lng"] = _pos(b["lat"], b["lng"], where)
            if "name" in b and not (isinstance(b["name"], str) and b["name"].strip()):
                raise diary.Broken(f"{where}: name is text in quotes")
            for key in ("hidden", "bed"):
                if not isinstance(b.get(key, False), bool):
                    raise diary.Broken(f"{where}: {key} is true or false")
    except diary.Broken as e:
        raise GeoError(f"{HAND_PLACES}: {e}")
    return found


def _places_by_hand(trip, blocks):
    """Put the changes over the places of the files. A moment stands at the place of its name
    that is nearest to it, as on the map (build), so it goes where that place goes."""
    points, anchors = trip["points"], trip["anchors"]
    named = {}
    for i, (name, lat, lng) in enumerate(points):
        named.setdefault(name, []).append((i, lat, lng))
    gone, new = set(), {}
    for b in blocks:
        if "of" not in b:
            continue
        at = tuple(b["at"])
        spots = [i for i, lat, lng in named.get(b["of"], ()) if (lat, lng) == at]
        there = [i for i, (_, _, lat, lng, label) in enumerate(anchors) if label == b["of"] and (
            _nearest_of(named[label], lat, lng) in spots if label in named else (lat, lng) == at)]
        if not spots and not there:
            trip["lost"].append(b)
        for key in [("p", i) for i in spots] + [("a", i) for i in there]:
            gone.add(key) if b.get("hidden") else new.__setitem__(key, b)
    for i, b in ((i, b) for (kind, i), b in new.items() if kind == "p"):
        points[i] = (b.get("name", points[i][0]), b.get("lat", points[i][1]), b.get("lng", points[i][2]))
        if "bed" in b:
            trip["told"][points[i]] = b["bed"]
    for i, b in ((i, b) for (kind, i), b in new.items() if kind == "a"):
        yid, t, lat, lng, label = anchors[i]
        anchors[i] = (yid, t, b.get("lat", lat), b.get("lng", lng), b.get("name", label))
        if "bed" in b:
            trip["told"][(anchors[i][4], *anchors[i][2:4])] = b["bed"]
    trip["points"] = [p for i, p in enumerate(points) if ("p", i) not in gone]
    own = [((b["name"].strip(), b["lat"], b["lng"]), b) for b in blocks if "of" not in b and not b.get("hidden")]
    trip["points"] += [place for place, _ in own]
    trip["told"] |= {place: b["bed"] for place, b in own if "bed" in b}
    trip["anchors"] = [a for i, a in enumerate(anchors) if ("a", i) not in gone]


def _nearest_of(spots, lat, lng):
    return min(spots, key=lambda s: (s[1] - lat) ** 2 + (s[2] - lng) ** 2)[0]


def _route_blob(lines):
    """zlib(GeoJSON MultiLineString) - positions back in GeoJSON's [lon, lat] order."""
    geom = {"type": "MultiLineString",
            "coordinates": [[[lng, lat] for lat, lng in line] for line in lines]}
    return zlib.compress(json.dumps(geom, separators=(",", ":")).encode())


def _route_row(lines):
    ends = nights.ends_of([[[lng, lat] for lat, lng in line] for line in (lines[0], lines[-1])])
    return _route_blob(lines), json.dumps(ends)


def _fingerprint(trip, resolved, beds):
    """sha1 of what the trip's files say plus which of their videos exist: a video
    that arrives later changes what the map can link, so it changes the print."""
    said = [sorted(trip["routes"].items()), trip["points"], trip["anchors"], trip["track"], sorted(resolved)]
    if trip["pins"] or beds:                         # a trip without them keeps the print it had
        said += [sorted(trip["pins"]), sorted(beds.items())]
    if trip.get("drawn") or trip.get("ways"):
        said += [sorted(trip["drawn"]), sorted(trip["ways"].items())]
    data = json.dumps(said, separators=(",", ":"))
    return hashlib.sha1(data.encode()).hexdigest()


# --- import into the DB (every index / update / export) -------------------------------

def _clear(conn, cid):
    for table in ("geo_routes", "geo_ways", "geo_pois", "geo_anchors", "geo_beds"):
        conn.execute(f"DELETE FROM {table} WHERE collection_id=?", (cid,))
    conn.execute("UPDATE collections SET has_geo=0, geo_sha1=NULL WHERE id=?", (cid,))


def import_all(conn, root, told=()):
    """Re-read data/geo/<slug>/ into the geo tables. Run after collections.import_all
    (a trip must exist as a collection). Returns (n_trips, n_skipped)."""
    gdir = Path(root) / DIR
    dirs = sorted(p for p in gdir.iterdir() if p.is_dir()) if gdir.is_dir() else []
    cids = {slug: (cid, kind) for cid, slug, kind in
            conn.execute("SELECT id, slug, kind FROM collections")}
    yids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    long = dict(conn.execute("SELECT youtube_id, COALESCE(duration, 0) FROM videos"))
    done, skipped, kept = 0, 0, set()
    totals = [0, 0, 0, 0]
    for tdir in dirs:
        slug = tdir.name
        if not SLUG_RE.match(slug) or slug not in cids:
            ui.warn(f"{DIR}/{slug}: no collection '{slug}' (data/collections/{slug}.toml) - "
                    f"SKIPPED")
            skipped += 1
            continue
        cid, kind = cids[slug]
        kept.add(cid)
        if kind != "trip":
            ui.warn(f"{DIR}/{slug}: '{slug}' is a {kind} collection; geo belongs to a trip - "
                    f"SKIPPED")
            skipped += 1
            continue
        try:
            trip = read_trip(tdir)
        except GeoError as e:
            ui.warn(f"{DIR}/{slug}: {e} - trip SKIPPED, it keeps its previous geo")
            skipped += 1
            continue
        for b in trip["lost"]:
            ui.warn(f"{DIR}/{slug}/{HAND_PLACES}: no place \"{b['of']}\" at {b['at'][0]}, {b['at'][1]} any more - that change is left out")
        late = {p for p in trip["pins"] if long.get(p[0]) and p[1] > long[p[0]]}
        if late:
            ui.warn(f"{DIR}/{slug}: {len(late)} pin(s) name a second after the end of their stream - left out")
            trip["anchors"] = [a for a in trip["anchors"] if a[:2] not in late]
            trip["pins"] -= late
        resolved = {r[0] for r in trip["anchors"] + trip["track"] if r[0] in yids}
        beds = beds_of(trip, long)
        sha = _fingerprint(trip, resolved, beds)
        (old,) = conn.execute("SELECT geo_sha1 FROM collections WHERE id=?", (cid,)).fetchone()
        moments = [(yids[r[0]], *r[1:], int(r[:2] in trip["pins"])) for r in trip["anchors"] if r[0] in yids]
        track = [(yids[r[0]], *r[1:]) for r in trip["track"] if r[0] in yids]
        missing = {r[0] for r in trip["anchors"] + trip["track"]} - resolved
        n = [sum(len(v) for v in trip["routes"].values()), len(trip["points"]),
             len(moments), len(track)]
        if old != sha:  # same print: the rows already say this; no rewrite every cron tick
            with conn:
                _clear(conn, cid)
                conn.executemany("INSERT INTO geo_routes (collection_id, day, geojson, ends, hand) "
                                 "VALUES (?,?,?,?,?)", ((cid, d, *_route_row(ls), int(d in trip["drawn"]))
                                                        for d, ls in trip["routes"].items()))
                conn.executemany("INSERT INTO geo_ways (collection_id, day, hand) VALUES (?,?,?)",
                                 ((cid, d, json.dumps(w, ensure_ascii=False)) for d, w in trip["ways"].items()))
                conn.executemany("INSERT INTO geo_pois (collection_id, seq, name, lat, lng) "
                                 "VALUES (?,?,?,?,?)",
                                 ((cid, i, *p) for i, p in enumerate(trip["points"])))
                conn.executemany("INSERT INTO geo_anchors (collection_id, video_id, t, lat, "
                                 "lng, label, pin, kind) VALUES (?,?,?,?,?,?,?,'poi')",
                                 ((cid, *m) for m in moments))
                conn.executemany("INSERT INTO geo_anchors (collection_id, video_id, t, lat, "
                                 "lng, label, kind) VALUES (?,?,?,?,?,NULL,'track')",
                                 ((cid, *p) for p in track))
                conn.executemany("INSERT INTO geo_beds (collection_id, name, lat, lng, bed) "
                                 "VALUES (?,?,?,?,?)", ((cid, *k, int(v)) for k, v in beds.items()))
                has = 1 if (trip["routes"] or trip["points"] or moments) else 0
                conn.execute("UPDATE collections SET has_geo=?, geo_sha1=? WHERE id=?",
                             (has, sha, cid))
        ui.warn_missing(f"{DIR}/{slug}", missing - set(told),
                        "their places wait until it has them")
        totals = [a + b for a, b in zip(totals, n)]
        done += 1
        if old != sha and old is not None:
            print(f"geo: {slug} changed")
        if old != sha and trip["pins"] and (n_beds := sum(beds.values())):
            print(f"geo: {slug}: {n_beds} place(s) where somebody seems to have slept stay off the site; "
                  f"the desk's page Map shows them")
    with conn:  # a trip whose directory is gone loses its geo; a skipped one keeps it
        for (cid,) in conn.execute("SELECT id FROM collections WHERE geo_sha1 IS NOT NULL "
                                   "OR has_geo=1").fetchall():
            if cid not in kept:
                _clear(conn, cid)
    nights.refresh(conn, root)
    if dirs:
        print(f"geo: {done} trip(s), {totals[0]} line(s), {totals[1]} point(s), "
              f"{totals[2]} moment(s), {totals[3]} track point(s)"
              + (f", {skipped} SKIPPED" if skipped else ""))
    return done, skipped


def beds_of(trip, long):
    """{(name, lat, lng): True where somebody slept, False where a person said no}."""
    if not trip["pins"]:
        return dict(trip["told"])
    places = [(label, lat, lng, yid, t) for yid, t, lat, lng, label in trip["anchors"] if (yid, t) in trip["pins"] and yid in long]
    return nights.beds(places + [(*p, None, 0) for p in trip["points"]], long, trip["told"])


# --- geo import <slug> <file>... --------------------------------------------------------

def import_files(root, slug, files, new=None, conn=None):
    """Check files against the trip's existing ones, then copy them into
    data/geo/<slug>/. Nothing is copied when any file fails. A link of a Google map is loaded
    first (D-146). `new` = the title of a trip to make from the streams that the maps name.
    Returns the copied names."""
    with tempfile.TemporaryDirectory(prefix="vodlore-") as tmp:
        try:
            paths = [_loaded(f, Path(tmp)) for f in files]
        except fanmap.MapError as e:
            raise SystemExit(f"geo import: {e} - nothing copied")
        return _import_paths(Path(root), slug, paths, new, conn)


def _loaded(name, folder):
    """The path of a file, or of the map behind a link after loading it."""
    mid = fanmap.map_id(str(name))
    if mid is None:
        return Path(name)
    path = folder / fanmap.file_name(mid)
    path.write_bytes(fanmap.load(mid))
    return path


def _trip_of(conn, slug, title, order):
    """The collection file of a new trip: the streams that the pins name, each date a day."""
    have = {y: (y, title, date, None) for y, title, date in conn.execute(
        "SELECT youtube_id, COALESCE(title_override, title), COALESCE(date_override, stream_date) FROM videos")}
    here = [have[y] for y in order if y in have]
    ui.warn_missing(f"geo import: {slug}", set(order) - set(have), "the trip is made without them")
    if not here:
        raise SystemExit("geo import: no pin names a stream of this archive - nothing copied")
    # a day's streams go by the "Part 9" of their titles when all have one, else in the order of the map
    part = {r[0]: PART.search(r[1] or "") for r in here}
    unsaid = {r[2] for r in here if not part[r[0]]}
    here.sort(key=lambda r: (r[2] or "9999", 0 if r[2] in unsaid else int(part[r[0]][1])))
    lines = [f"title = {diary.quoted(title)}", 'kind = "trip"', "", "# Made from the pins of a map: check day and part."]
    for (yid, name, date, _), (day, part) in zip(here, _day_numbers(here)):
        lines += ["", "[[videos]]", f'youtube_id = "{yid}"  # {diary.comment(date, name)[:80]}']
        lines += [f"{k} = {v}" for k, v in (("day", day), ("part", part)) if v is not None]
    return "\n".join(lines) + "\n", [r[0] for r in here]


def planned(root, slug, paths, new, conn):
    """What an import of these files would do, checked and with nothing written: {"trip": read_trip, "order": the
    streams that the pins name, "members": those of the trip, "text": the collection file of a new one or None}."""
    if not SLUG_RE.match(slug):
        raise SystemExit(f"geo import: slug {slug!r} must match [a-z0-9-]{{1,64}}")
    toml = root / COLLECTIONS_DIR / f"{slug}.toml"
    if new is not None and toml.exists():
        raise SystemExit(f"geo import: the collection '{slug}' is there already; leave out --new")
    if new is not None and not fanmap.one_line(new):
        raise SystemExit("geo import: --new needs a title")
    if new is None and not toml.exists():
        raise SystemExit(f"geo import: no collection '{slug}' - create {toml} first "
                         f"(vodlore collection seed {slug} ...), or for a map whose pins name "
                         f"streams: --new \"The title\"")
    try:
        have = {"kind": "trip"} if new is not None else tomllib.loads(toml.read_text(encoding="utf-8"))
        kind = have.get("kind", "tag")
    except ValueError as e:                          # no TOML, or no text at all
        raise SystemExit(f"geo import: {toml} is invalid TOML ({e})")
    if kind != "trip":
        raise SystemExit(f"geo import: '{slug}' is a {kind} collection; geo belongs to a "
                         f"trip (set kind = \"trip\" in {toml})")
    for p in paths:
        if not p.is_file():
            raise SystemExit(f"geo import: {p} is not a file")
        if p.name == DAYS_FILE or p.suffix.lower() not in ROUTE_SUFFIXES + (".csv",):
            raise SystemExit(f"geo import: {p.name}: unknown kind of file "
                             f"(GPX, KML, GeoJSON or CSV)")
    names = [p.name for p in paths]
    if len(set(names)) != len(names):
        raise SystemExit("geo import: two files share a name; rename one")
    tdir = root / DIR / slug
    try:
        trip = read_trip(tdir, extra=paths)
    except GeoError as e:
        raise SystemExit(f"geo import: {e} - nothing copied")
    order = list(dict.fromkeys(yid for yid, t, *_ in trip["anchors"] if (yid, t) in trip["pins"]))
    if new is not None:
        text, members = _trip_of(conn, slug, fanmap.one_line(new), order)
    else:
        text, members = None, [v.get("youtube_id") for v in have.get("videos", []) if isinstance(v, dict)]
    return {"trip": trip, "order": order, "members": members, "text": text}


def _import_paths(root, slug, paths, new, conn):
    plan = planned(root, slug, paths, new, conn)
    trip, order, members, text = (plan[k] for k in ("trip", "order", "members", "text"))
    toml, tdir = root / COLLECTIONS_DIR / f"{slug}.toml", root / DIR / slug
    if text is not None:
        toml.parent.mkdir(parents=True, exist_ok=True)
        toml.write_text(text, encoding="utf-8")
        print(f"geo import: made {toml.relative_to(root)} with {len(members)} stream(s)")
    elif strange := [y for y in order if y not in members]:
        ui.warn(f"geo import: {len(strange)} stream(s) of the map are not in {toml.name}: {', '.join(strange[:5])}"
                f"{' ...' if len(strange) > 5 else ''}; add them there, or their pins belong to no day")
    if trip["twice"]:
        ui.warn(f"geo import: {trip['twice']} pin(s) name a second that has a place already - left out")
    tdir.mkdir(parents=True, exist_ok=True)
    for p in paths:
        dest = tdir / p.name
        if dest.exists() and dest.resolve() == p.resolve():
            print(f"geo import: checked {dest.relative_to(root)} in place")
            continue
        verb = "replaced" if dest.exists() else "added"
        shutil.copyfile(p, dest)
        print(f"geo import: {verb} {dest.relative_to(root)}")
    days = sorted(trip["routes"])
    print(f"geo import: '{slug}' now has {sum(len(v) for v in trip['routes'].values())} "
          f"line(s) over day(s) {', '.join(map(str, days)) or '-'}, "
          f"{len(trip['points'])} point(s), {len(trip['anchors'])} moment(s), "
          f"{len(trip['track'])} track point(s); the next index/update/export loads them")
    return [p.name for p in paths]


# --- export: routes.geojson, markers.json, track.json (section 21, T-022) ---------------
# build() returns plain objects; export.py serializes them with its deterministic dumps.

def _haversine_km(a, b):
    """Great-circle km between two [lon, lat] positions."""
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _cumdist(coords):
    """Cumulative km at each vertex of a [lon, lat] polyline (0 at the first)."""
    cum = [0.0]
    for i in range(1, len(coords)):
        cum.append(cum[-1] + _haversine_km(coords[i - 1], coords[i]))
    return cum


ROUTE_ERROR_M = 5  # a drawn route stays this close to the source line (D-063)
CHUNK = 64  # segments per bounding box in a Spine


class Spine:
    """One day's route as one [lon, lat] polyline (a split day joined in order), its
    cumulative km, and a bounding box per CHUNK segments. The boxes let `nearest` skip
    the stretches that cannot hold a nearer spot: projecting every place onto every
    vertex cost 25 s for a trip of hundreds of places and 100,000 vertices."""

    def __init__(self, coords):
        self.coords, self.cum = coords, _cumdist(coords)
        self.chunks = []  # (first segment, end segment, lon0, lat0, lon1, lat1)
        for i0 in range(1, len(coords), CHUNK):
            part = coords[i0 - 1:i0 + CHUNK]
            self.chunks.append((i0, min(i0 + CHUNK, len(coords)),
                                min(p[0] for p in part), min(p[1] for p in part),
                                max(p[0] for p in part), max(p[1] for p in part)))
        self.box = (min(c[2] for c in self.chunks), min(c[3] for c in self.chunks),
                    max(c[4] for c in self.chunks), max(c[5] for c in self.chunks))


def _lower(pt, kx, box):
    """The smallest squared planar gap from pt to anything inside box."""
    dx = max(box[0] - pt[0], 0.0, pt[0] - box[2]) * kx
    dy = max(box[1] - pt[1], 0.0, pt[1] - box[3])
    return dx * dx + dy * dy


def nearest(pt, spines):
    """Nearest spot to pt = [lon, lat] on any of {key: Spine} -> (key, km along that
    spine, squared planar gap). Planar with a cos(lat) x-scale: a day's corridor is
    small. Ported from wayword's project_to_polyline, with the boxes added; boxes are
    visited nearest first and the search stops at the first one farther than the best
    spot so far."""
    kx = math.cos(math.radians(pt[1]))
    px, py = pt[0] * kx, pt[1]
    best = (None, 0.0, float("inf"))
    for low, key in sorted((_lower(pt, kx, s.box), k) for k, s in spines.items()):
        if low >= best[2]:
            break
        s = spines[key]
        for low2, i0, i1 in sorted((_lower(pt, kx, c[2:]), c[0], c[1]) for c in s.chunks):
            if low2 >= best[2]:
                break
            for i in range(i0, i1):
                ax, ay = s.coords[i - 1][0] * kx, s.coords[i - 1][1]
                dx, dy = s.coords[i][0] * kx - ax, s.coords[i][1] - ay
                seg2 = dx * dx + dy * dy
                u = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx
                                                             + (py - ay) * dy) / seg2))
                gap = (px - ax - u * dx) ** 2 + (py - ay - u * dy) ** 2
                if gap < best[2]:
                    best = (key, s.cum[i - 1] + u * (s.cum[i] - s.cum[i - 1]), gap)
    return best


def thin(coords, tol):
    """Indices of the [lon, lat] vertices that keep a line within `tol` degrees of latitude:
    Douglas-Peucker, after dropping vertices closer than tol/2 to the last kept one, so the
    result is within 1.5 tol. The first pass is what makes 300,000 GPS points cheap."""
    if len(coords) < 3:
        return list(range(len(coords)))
    kx = math.cos(math.radians(coords[0][1]))
    keep, (px, py) = [0], coords[0]
    near2 = (tol / 2) ** 2
    for i in range(1, len(coords) - 1):
        x, y = coords[i]
        if ((x - px) * kx) ** 2 + (y - py) ** 2 >= near2:
            keep.append(i)
            px, py = x, y
    keep.append(len(coords) - 1)
    chosen, todo, tol2 = {0, len(keep) - 1}, [(0, len(keep) - 1)], tol * tol
    while todo:
        a, b = todo.pop()
        ax, ay = coords[keep[a]][0] * kx, coords[keep[a]][1]
        dx, dy = coords[keep[b]][0] * kx - ax, coords[keep[b]][1] - ay
        seg2, far, at = dx * dx + dy * dy, tol2, None
        for i in range(a + 1, b):
            x, y = coords[keep[i]][0] * kx - ax, coords[keep[i]][1] - ay
            u = 0.0 if seg2 == 0 else max(0.0, min(1.0, (x * dx + y * dy) / seg2))
            gap = (x - u * dx) ** 2 + (y - u * dy) ** 2
            if gap > far:
                far, at = gap, i
        if at is not None:
            chosen.add(at)
            todo += [(a, at), (at, b)]
    return [keep[i] for i in sorted(chosen)]


# Words a place name shares with unrelated chapters (wayword's _PLACE_STOP).
_PLACE_STOP = {"the", "of", "a", "de", "la", "le", "du", "des", "el", "day",
               "start", "and", "to", "at", "in", "on"}


def _place_tokens(s):
    """Accent-folded word tokens of a place name, minus the generic ones and very
    short ones (wayword's rule; the fold is the tokenizer's, so non-Latin names keep
    their letters instead of vanishing)."""
    return [t for t in re.sub(r"\W+", " ", fold(s or "")).split()
            if t not in _PLACE_STOP and len(t) > 2]


def _chapter_hit(name, chapters):
    """First chapter whose folded title holds every significant token of the place
    name -> (video_id, t), or None. A bare "Day 3" has no tokens and matches nothing."""
    toks = _place_tokens(name)
    if not toks:
        return None
    for vid, t, folded in chapters:
        if all(tok in folded for tok in toks):
            return vid, t
    return None


PLACE_DELAY_DAYS = HOLD_DAYS = 14
AWAY_DAYS = 30               # so long without a stream in a town, and the next one there is another visit
TOWN_KM = 10                 # a suburb is the same town


def _days(cfg, key, default):
    days = cfg.site.get(key, default)
    if isinstance(days, bool) or not isinstance(days, int) or days < 0:
        raise SystemExit(f"[site] {key} must be a whole number of days, got {days!r}")
    return days


def _limit(days, today):
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    return (today - datetime.timedelta(days=days)).isoformat() if days else None


def place_limit(cfg, today=None):
    """The newest stream date whose places may show on the site, as 'YYYY-MM-DD'; None: no
    delay (D-107). A fresh route says where somebody is now."""
    return _limit(_days(cfg, "place_delay_days", PLACE_DELAY_DAYS), today)


def hold_days(cfg):
    """How many days what a stream says about hotels waits (D-162): never less than its places."""
    if (days := _days(cfg, "hold_days", HOLD_DAYS)) == 0:
        raise SystemExit("[site] hold_days is 1 or more; `hold_minutes = false` turns the waiting off")
    return max(days, _days(cfg, "place_delay_days", PLACE_DELAY_DAYS))


def hold_limit(cfg, today=None):
    """place_limit() for the minutes about hotels. A country may show the same day and the bed
    of tonight still not."""
    return _limit(hold_days(cfg), today)


# a video without a date counts from the day the archive first saw it
def loud(cfg):
    """What the operator switched off and what a visitor sees then, one sentence each (D-123). How soon
    places show is not among it: the stream itself, open to everybody, is always ahead of the map (D-183)."""
    out = []
    if not nights.on(cfg):
        out.append("[site] hide_nights = false: every place where the streamer slept is on the map, as the point where "
                   "a day ends, and anybody sees which one they come back to. Strongly advised against.")
    wait = cfg.site.get("hold_minutes", True)
    if wait and hold_days(cfg) < 7:
        out.append(f"[site] hold_days = {hold_days(cfg)}: what is said about a hotel is found {hold_days(cfg)} day(s) after the last "
                   f"night there. 14 is safer.")
    if not wait:
        out.append("[site] hold_minutes = false: \"hotel\" in the search box finds what was said about tonight's hotel. "
                   "Strongly advised against.")
    if wait and cfg.site.get("hold_returns", True) is False:
        out.append(f"[site] hold_returns = false: what is said about a hotel is found {hold_days(cfg)} days later in every town, also in "
                   f"those that the streamer comes back to. Advised against.")
    return out


_DATE = "COALESCE(v.date_override, v.stream_date, date(v.first_seen_at, 'unixepoch'))"


def fresh(conn, limit):
    """Ids of the videos whose places must still wait: younger than the delay, or of a trip
    day that waits with the rest of its stay. Pins do not say how long a stay was, so without a
    route a whole trip of them waits for its last stream (D-146)."""
    if limit is None:
        return set()
    out = {vid for (vid,) in conn.execute(
        f"SELECT v.id FROM videos v WHERE {_DATE} IS NULL OR {_DATE} > ?", (limit,))}
    for (cid,) in conn.execute("SELECT DISTINCT collection_id FROM geo_routes").fetchall():
        shown, _ = days_shown(conn, cid, limit)
        out.update(vid for vid, day in conn.execute(
            "SELECT video_id, day FROM video_collections WHERE collection_id=? AND day IN "
            "(SELECT day FROM geo_routes WHERE collection_id=?)", (cid, cid)) if day not in shown)
    for (cid,) in conn.execute("SELECT DISTINCT collection_id FROM geo_anchors WHERE pin=1").fetchall():
        if days_shown(conn, cid, limit)[1]:
            out.update(vid for (vid,) in conn.execute(
                "SELECT video_id FROM video_collections WHERE collection_id=? AND (day IS NULL OR day NOT IN "
                "(SELECT day FROM geo_routes WHERE collection_id=?))", (cid, cid)))
    return out


def days_of(conn):
    """{video id: its day}"""
    return {vid: datetime.date.fromisoformat(d) for vid, d in conn.execute(f"SELECT v.id, {_DATE} FROM videos v WHERE {_DATE} IS NOT NULL")}


def spots(conn):
    """{(latitude, longitude): {video ids}} of the towns that a person wrote down."""
    out = {}
    for vid, lat, lon in conn.execute("SELECT video_id, lat, lon FROM towns"):
        out.setdefault((lat, lon), set()).add(vid)
    return out


def near(spots, lat, lon):
    """Those of `spots` that are the same town for a hotel: at most TOWN_KM away."""
    return [(y, x) for y, x in spots if abs(y - lat) <= TOWN_KM / 111 and _haversine_km((lon, lat), (x, y)) <= TOWN_KM]


class Stays:
    """Who was where on which day, for the question whether somebody came back to a town (D-196, D-217)."""

    def __init__(self, conn):
        self.day, self.spots, self.lands, self.land = days_of(conn), spots(conn), {}, {}
        for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream'"):
            self.lands.setdefault(vid, set()).add(code)
        for code, *spot in conn.execute("SELECT DISTINCT country, lat, lon FROM towns"):
            self.land.setdefault(tuple(spot), set()).add(code)
        self.told = {vid for vids in self.spots.values() for vid in vids}

    def of(self, lat, lon, code=None):
        """(the days with a stream in this town, sorted; those with one elsewhere). Elsewhere is a stream in no
        town but others, and one without a town in no country but others. `code`: the country of a town that is new."""
        same = near(self.spots, lat, lon)
        here, codes = {vid for spot in same for vid in self.spots[spot]}, {code}.union(*(self.land[spot] for spot in same))
        away = {day for vid, day in self.day.items() if vid not in here and (vid in self.told or vid in self.lands and not self.lands[vid] & codes)}
        return sorted({self.day[vid] for vid in here if vid in self.day}), sorted(away)


def came_back(days, away=()):
    """Whether these days, sorted, are more than one visit: with more than AWAY_DAYS between two of them, or
    with one of `away`, the days with a stream elsewhere."""
    return any((b - a).days > AWAY_DAYS or bisect.bisect_right(away, a) < bisect.bisect_left(away, b) for a, b in itertools.pairwise(days))


def returns(conn):
    """Ids of the videos whose minutes about hotels stay hidden (D-196): those in a town that the streamer came
    back to, because the next stay may be in the same bed, and those whose town nobody wrote down, because that
    is not known of them. A stream in several towns stays hidden when one of them is such a town."""
    from . import checks  # local: it reads the tables of modules that import this one
    stays, sure = Stays(conn), checks.holding(conn, "towns").keys()
    sure |= {vid for (vid,) in conn.execute("SELECT video_id FROM towns GROUP BY video_id HAVING MAX(source)=''")}      # D-228: the word of a list alone opens nothing
    out = {vid for (vid,) in conn.execute("SELECT id FROM videos")} - sure | {vid for (vid,) in conn.execute("SELECT id FROM videos WHERE id NOT IN (SELECT video_id FROM towns)")}
    for spot, vids in stays.spots.items():
        if came_back(*stays.of(*spot)):
            out |= vids
    return out


def held(conn, cfg, today=None):
    """The takeout.Held of this archive: what waits now, and what stays hidden."""
    again = cfg.site.get("hold_returns", True)
    if not isinstance(again, bool):
        raise SystemExit(f"[site] hold_returns must be true or false, got {again!r}")
    return takeout.Held(cfg, fresh(conn, hold_limit(cfg, today)), returns(conn) if again else (), takeout.chosen(conn))


def days_shown(conn, cid, limit):
    """(route days of a trip that may show, True when that is not the whole trip). A day
    without a stream is dated from the nearest day before it that has one (else after it): a
    route planned ahead of the trip never shows early. A day waits for the last night at the
    spot where it ended (nights.last_night), so a stay shows as a whole or not at all."""
    ends = {d: json.loads(e) for d, e in conn.execute(
        "SELECT day, ends FROM geo_routes WHERE collection_id=? ORDER BY day", (cid,))}
    if limit is None:
        return list(ends), False
    dated = conn.execute(
        f"SELECT vc.day, MAX({_DATE}) FROM video_collections vc JOIN videos v ON v.id=vc.video_id "
        f"WHERE vc.collection_id=? AND {_DATE} IS NOT NULL GROUP BY vc.day", (cid,)).fetchall()
    known = {d: datetime.date.fromisoformat(x) for d, x in dated if d is not None}
    newest = max((datetime.date.fromisoformat(x) for _, x in dated), default=None)
    last = datetime.date.fromisoformat(limit)

    def when(day):
        base = max((d for d in known if d <= day), default=min(known, default=None))
        return None if base is None else known[base] + datetime.timedelta(days=day - base)
    shown = [d for d, w in nights.last_night(ends, when, newest).items() if w is not None and w <= last]
    late = not dated or any(x > limit for _, x in dated)
    return shown, late or len(shown) < len(ends)


def _rev(sha, shown, partial, hidden=""):
    """The trip's geo version as the export writes it into collections.json. Days that
    still wait are part of it, so the day they may show counts as a change; so is what the
    zones hide (nights.Zones.rev)."""
    sha = hashlib.sha1((sha + hidden).encode()).hexdigest() if sha and hidden else sha
    return f"{sha[:12]}-{len(shown)}" if sha and partial else sha[:12] if sha else None


def export_pending(conn, site_dir, limit=None, hide=True):
    """True when the last export's collections.json disagrees with the geo tables about
    which trips have geo or which version of their files. `update` runs the export
    then: a geo-only edit marks no video dirty, and a trip may have no videos yet. The
    export writes collections.json after the geo files, so a crash between the two
    still reads as pending."""
    want = {str(cid): t["rev"] for cid, t in build(conn, limit, hide).items()}
    try:
        cols = json.loads((Path(site_dir) / "data" / "collections.json").read_text(
            encoding="utf-8"))
        have = {cid: c.get("geo_rev") for cid, c in cols.items() if c.get("has_geo")}
    except (OSError, ValueError, AttributeError):
        return bool(want)
    return want != have


def build(conn, limit=None, hide=True, only=None):
    """{collection_id: {"slug", "rev", "partial", "routes", "markers", "track", "bbox",
    "spines", "lines", "stops", "fan"}} for every trip with geo, or with towns, that may show
    something (the last four are for trips.py, not files; `stops` = ways.read, D-278). Moments of videos off the site are left out, as everywhere in the
    export; so are days and places newer than `limit` (D-107) and moments inside a cut.

    `hide` (D-123): True leaves out nights and private places, False only private ones; None
    is the whole truth, for a command that writes nothing to the site. It happens here, so
    every file made from the result agrees. `only`: one trip."""
    from . import ways                               # which reads the towns, and they read this module
    out = {}
    zones = nights.Zones(conn, nights=bool(hide), private=hide is not None)
    trips = [t for t in conn.execute("SELECT id, slug, geo_sha1, marked_by FROM collections WHERE kind='trip' AND (has_geo=1 OR id IN "
                                     "(SELECT collection_id FROM video_collections JOIN towns USING (video_id) WHERE day IS NOT NULL)) ORDER BY id").fetchall()
             if only in (None, t[0])]
    shut = takeout.shut_towns(conn) if hide is not None else lambda *_: None
    waiting, blocked = fresh(conn, limit), takeout.blocked_of(conn)
    visible, cuts, asked = set(), {}, {}
    for vid, c, held in conn.execute("SELECT id, cuts, held FROM videos WHERE off_site=0"):
        if vid not in waiting:
            visible.add(vid)
            cuts[vid] = json.loads(takeout.spans(c, held) or "[]")
            asked[vid] = json.loads(takeout.spans(c, None) or "[]")
    for cid, slug, sha, by in trips:
        days = {d: json.loads(zlib.decompress(b))["coordinates"] for d, b in conn.execute(
            "SELECT day, geojson FROM geo_routes WHERE collection_id=? ORDER BY day", (cid,))}
        shown, partial = days_shown(conn, cid, limit)
        full = {d: Spine([p for line in lines for p in line]) for d, lines in days.items()}
        days = {d: lines for d, lines in days.items() if d in set(shown)}
        true_km = sum(Spine(line).cum[-1] for lines in days.values() for line in lines) if zones.all else None
        if zones.all:
            days = {d: left for d, lines in days.items() if (left := [
                part for n, line in enumerate(lines) for part in zones.cut(line, f"{cid} {d} {n}")])}
        tol = ROUTE_ERROR_M / 111_200  # the file only; every distance uses the full line
        routes = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"day": d},
             "geometry": {"type": "MultiLineString", "coordinates": [
                 [[round(x, 5), round(y, 5)] for x, y in (line[i] for i in thin(line, tol))]
                 for line in lines]}}
            for d, lines in days.items()]}
        # distances count along what is drawn: the whole line would say how much is hidden
        spines = {d: Spine([p for part in lines for p in part]) if zones.all else full[d] for d, lines in days.items()}
        members = conn.execute(
            "SELECT video_id, day, part FROM video_collections WHERE collection_id=? "
            "ORDER BY day, part, video_id", (cid,)).fetchall()
        member_day = {vid: day for vid, day, _ in members if vid in visible}
        beds = {(n, lat, lng): bool(b) for n, lat, lng, b in conn.execute(
            "SELECT name, lat, lng, bed FROM geo_beds WHERE collection_id=?", (cid,))}
        asleep = _asleep(conn, cid, members, beds) if hide else None
        day_start = {}
        for vid, day, part in members:
            if vid in visible and day is not None and part in (None, 1):
                day_start.setdefault(day, vid)
        chapters = {}  # day -> [(video_id, t, folded title)] in video order
        for vid, day, _ in members:
            if vid not in visible:
                continue
            for t, title in conn.execute("SELECT t, title FROM chapters WHERE video_id=? "
                                         "ORDER BY seq", (vid,)):
                if not takeout.in_cut(t, cuts[vid]):
                    chapters.setdefault(day, []).append((vid, t, fold(title)))

        anchors = conn.execute("SELECT video_id, t, lat, lng, label FROM geo_anchors "
                               "WHERE collection_id=? AND kind='poi' ORDER BY video_id, t",
                               (cid,)).fetchall()
        anchors = [a for a in anchors if a[0] in visible and not takeout.in_cut(a[1], cuts[a[0]])]
        pois = conn.execute("SELECT name, lat, lng FROM geo_pois WHERE collection_id=? "
                            "ORDER BY seq", (cid,)).fetchall()
        if partial:  # a place belongs to its nearest day; without a route nobody can say
            pois = [p for p in pois if full and nearest([p[2], p[1]], full)[0] in set(shown)]
        if zones.all or hide:
            told = {i for i, a in enumerate(anchors) if _tells(zones, hide, beds, a[4], a[2], a[3], [(a[0], a[1])], asleep)}
            gone = {anchors[i][4] for i in told}         # the place such a moment belongs to tells it too
            anchors = [a for i, a in enumerate(anchors) if i not in told]
            pois = [p for p in pois if not _tells(zones, hide, beds, *p) and not (p[0] in gone and zones.holds([p[2], p[1]]))]
        markers = [{"name": n, "lat": lat, "lng": lng, "m": []} for n, lat, lng in pois]
        by_name, loose = {}, {}
        for i, (n, _, _) in enumerate(pois):
            by_name.setdefault(n, []).append(i)
        for vid, t, lat, lng, label in anchors:  # 1. a hand-placed moment wins
            same = by_name.get(label)
            if same:  # names repeat: the nearest place of that name takes it
                i = min(same, key=lambda j: (pois[j][1] - lat) ** 2 + (pois[j][2] - lng) ** 2)
                markers[i]["m"].append([vid, t])
            elif (label, lat, lng) in loose:  # no place of that name: one marker per spot
                loose[(label, lat, lng)]["m"].append([vid, t])
            else:
                loose[(label, lat, lng)] = {"name": label, "lat": lat, "lng": lng,
                                            "m": [[vid, t]]}
                markers.append(loose[(label, lat, lng)])
        for mk in markers[:len(pois)]:
            if mk["m"]:
                continue
            day_m = DAY_RE.search(mk["name"])
            if day_m and len(day_m.group(1)) < 7 and int(day_m.group(1)) in day_start:  # 2. "Day N" -> its start
                mk["m"].append([day_start[int(day_m.group(1))], 0.0])
                continue
            if not chapters or not _place_tokens(mk["name"]):
                continue  # nothing could match: skip the projection, the costly part
            # the nearest day's chapters are searched first, then every other day's
            near = nearest([mk["lng"], mk["lat"]], spines)[0]
            order = chapters.get(near, []) + [c for d, cs in sorted(
                chapters.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))
                if d != near for c in cs]
            hit = _chapter_hit(mk["name"], order)  # 3. a chapter named like the place
            if hit:
                mk["m"].append(list(hit))
        for mk in markers:
            mk["m"].sort()
        if hide:                                     # a chapter tied some to a day's first half hour
            markers = [mk for mk in markers if not _tells(zones, hide, beds, mk["name"], mk["lat"], mk["lng"], mk["m"], asleep)]

        pinned = {(vid, t) for vid, t, _ in _pins(conn, cid, markers)}

        def may(s):
            """Whether a stop shows: a pin when its place does, a town where the site names it, one of the desk like any place."""
            at = (s["at"][1], s["at"][0])
            if s["v"] not in visible:
                return False
            if s["t"] is not None and takeout.in_cut(s["t"], cuts[s["v"]]):
                if s["from"] != "town":
                    return False
                s["t"] = None                        # the town is on the site, the minute that names it is not
            if s["from"] == "pin":
                return (s["v"], s["t"]) in pinned
            return not shut(s["name"], *at) if s["from"] == "town" else not _tells(zones, hide, beds, s["name"], *at, [(s["v"], s["t"] or 0)], asleep)
        stops, _ = ways.read(conn, cid, may, lambda v, t: v in visible and not takeout.in_cut(t, asked[v]))      # "by train" names no hotel
        for s in stops:
            s["name"] = takeout.clean(s["name"], blocked)
            if (line := s.get("came", {}).get("line")) and zones.all:      # a piece near a night is cut like any line
                s["came"]["line"] = [[p[:2] for p in part] for part in zones.cut(line, f"{cid} {s['day']} {s['v']} {s['t']}")]
            elif line:
                s["came"]["line"] = [line]
        drawn = {}
        for s in stops:
            if line := s.get("came", {}).get("line"):
                drawn.setdefault(s["day"], []).extend(line)
        routes["features"] += [{"type": "Feature", "properties": {"day": d}, "geometry": {"type": "MultiLineString", "coordinates": [
            [[round(x, 5), round(y, 5)] for x, y in (line[i] for i in thin(line, tol))] for line in lines]}} for d, lines in drawn.items()]
        townlike = {}
        for s in stops:                              # a town is a dot of the map like a place, with the streams that were there
            if s["from"] == "town":
                townlike.setdefault((s["name"], *s["at"]), []).append([s["v"], s["t"] or 0])
        markers += [{"name": n, "lat": lat, "lng": lng, "m": sorted(m), "town": 1} for (n, lng, lat), m in townlike.items()]

        track, skipped = {}, 0
        for vid, t, lat, lng in conn.execute(
                "SELECT video_id, t, lat, lng FROM geo_anchors WHERE collection_id=? AND "
                "kind='track' ORDER BY video_id, t", (cid,)):
            if vid not in visible:
                continue
            day = member_day.get(vid)
            if day not in spines:
                skipped += day not in full
                continue
            if zones.holds([lng, lat]):
                continue
            total = spines[day].cum[-1]
            km = nearest([lng, lat], {day: spines[day]})[1]
            entry = track.setdefault(str(vid), {"day": day, "km": round(total, 2), "a": []})
            entry["a"].append([t, round(km / total, 5) if total else 0.0])
        if skipped:
            ui.warn(f"geo: {slug}: {skipped} track point(s) belong to a video with no day "
                    f"route in this trip - left out of track.json")

        if (partial or zones.all or hide or not sha) and not (days or markers or track):
            continue
        for mk in markers:
            mk["name"] = takeout.clean(mk["name"], blocked)
        pts = ([p for lines in days.values() for line in lines for p in line]
               + [[mk["lng"], mk["lat"]] for mk in markers] + [p for lines in drawn.values() for line in lines for p in line])
        bbox = ([min(p[0] for p in pts), min(p[1] for p in pts),
                 max(p[0] for p in pts), max(p[1] for p in pts)] if pts else None)
        # what the stops say is no part of the trip's own files: towns, chapters, and what a person wrote
        mark = json.dumps([[s["day"], s["name"], s["at"], s["v"], s["t"], s.get("came")] for s in stops], sort_keys=True) if stops else ""
        rev = _rev(sha or hashlib.sha1(slug.encode()).hexdigest(), shown, partial, zones.rev() + mark)
        out[cid] = {"slug": slug, "rev": rev, "partial": partial, "routes": routes,
                    "markers": markers, "track": track, "bbox": bbox, "spines": spines, "lines": days, "km": true_km,
                    "stops": stops, "fan": (by or True) if pinned else None,      # a name only when that person said yes
                    "cut": bool(hide)}                      # the page says that nights are missing, never that a home is
    return out


def _pins(conn, cid, markers):
    pins = set(conn.execute("SELECT video_id, t FROM geo_anchors WHERE collection_id=? AND pin=1", (cid,)))
    return [(vid, t, mk) for mk in markers for vid, t in mk["m"] if (vid, t) in pins]


def pins(conn, hide=True):
    """[(video, second, name)] of every pin of a fan's map that may show, for the proposals of
    the desk: one where somebody slept is none of them."""
    trips = conn.execute("SELECT DISTINCT collection_id FROM geo_anchors WHERE pin=1").fetchall()
    return [(vid, t, mk["name"]) for (cid,) in trips
            for vid, t, mk in _pins(conn, cid, build(conn, None, hide, only=cid).get(cid, {"markers": ()})["markers"])]


def _edges(conn, members):
    """{video: (first, last)}: the seconds of a trip's video that are more than half an hour
    away from the start and the end of its day."""
    days, out = {}, {}
    for vid, day, _ in members:
        days.setdefault(day, []).append(vid)
    long = dict(conn.execute("SELECT id, COALESCE(duration, 0) FROM videos"))
    for day, vids in days.items():
        for n, vid in enumerate(vids):
            alone = day is None                      # no day: each video is one
            out[vid] = (nights.EDGE_S if alone or n == 0 else 0,
                        long[vid] - nights.EDGE_S if alone or n == len(vids) - 1 else long[vid])
    return out


def _asleep(conn, cid, members, beds):
    """(video, second) -> whether that is within half an hour of a bed: the start or the end of a
    trip's day. With a fan's pins every stream counts for itself, because a day of them can end
    anywhere, and so does each second at which a bed was pinned."""
    edge, pinned = _edges(conn, members), {}
    for vid, t, name, lat, lng in conn.execute("SELECT video_id, t, label, lat, lng FROM geo_anchors "
                                               "WHERE collection_id=? AND pin=1", (cid,)):
        pinned.setdefault(vid, []).extend([t] if beds.get((name, lat, lng)) else [])
    if pinned:
        edge = _edges(conn, [(vid, None, None) for vid, _, _ in members])
    return lambda vid, t: vid in edge and not edge[vid][0] < t < edge[vid][1] \
        or any(abs(t - s) <= nights.EDGE_S for s in pinned.get(vid, ()))


def _tells(zones, hide, beds, name, lat, lng, moments=(), asleep=None):
    """Whether a place says where somebody slept, or lies in a private zone. What a person said
    about it (`beds`) goes before its name."""
    at = [lng, lat]
    if zones.holds_private(at):
        return True
    if not hide:
        return False
    near, said = zones.holds(at), beds.get((name, lat, lng))
    if said or said is None and nights.is_bed(name, near):
        return True
    return near and any(asleep(vid, t) for vid, t in moments)
