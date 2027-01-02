"""Map tiles in the archive (M5, D-060, D-068).

The basemap is PMTiles files in `data/tiles/`: `world.pmtiles` (the whole globe to a
low zoom) and one `<slug>.pmtiles` per trip (street zoom around the trip). The export
hard-links them into `site/data/tiles/` (Writer.link) and first checks that every
marked place of a trip lies inside its corridor, so no marker sits on blurry tiles.

A corridor that vodlore cuts is a set of zoom-11 cells: the cells the route passes
through and every marker's cell, plus one ring of neighbours, written next to the
tiles as `<slug>.region.geojson` (rectangles, one per run of cells in a row) and handed
to `pmtiles extract --region`. Corridors cut elsewhere (wayword's, by a bounding box)
have no region file; their coverage is the bounds in the PMTiles header.

vodlore never contacts a tile host itself: `vodlore tiles` runs the `pmtiles` tool on
a source the operator names (D-039).
"""

import filecmp, hashlib, json, math, os, re, struct, subprocess
from pathlib import Path

from . import ui

CELL_ZOOM = 11      # corridor cell size: about 19.6 km at the equator, 13.8 km at 45N
RING = 1            # neighbour rings around every touched cell: the corridor's buffer
CUT_ZOOM = 12       # street zoom of a corridor vodlore cuts (D-060)
WORLD_ZOOM = 6      # the globe base (wayword's world.pmtiles: 43 MB)
MIN_STREET_ZOOM = 12  # a corridor shallower than this does not count as coverage
MAX_LAT = 85.0511287798  # Web Mercator's edge
HEADER_LEN = 127
TILES = Path("data") / "tiles"


# --- PMTiles v3 header ------------------------------------------------------------

def read_header(path):
    """Zooms and bounds of a PMTiles v3 file, from its fixed 127-byte header:
    {"min_zoom", "max_zoom", "bounds": [west, south, east, north]}."""
    with open(path, "rb") as f:
        raw = f.read(HEADER_LEN)
    if len(raw) < HEADER_LEN or raw[:7] != b"PMTiles" or raw[7] != 3:
        raise SystemExit(f"{path}: not a PMTiles v3 file")
    min_zoom, max_zoom = raw[100], raw[101]
    w, s, e, n = (v / 1e7 for v in struct.unpack_from("<4i", raw, 102))
    return {"min_zoom": min_zoom, "max_zoom": max_zoom, "bounds": [w, s, e, n]}


# --- corridor cells -----------------------------------------------------------------

def _frac_xy(lon, lat, z):
    """Fractional Web Mercator tile coordinates of a point at zoom z."""
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    n = 1 << z
    x = (lon + 180.0) / 360.0 * n
    r = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * n
    return min(max(x, 0.0), n - 1e-9), min(max(y, 0.0), n - 1e-9)


def cell_of(lon, lat, z=CELL_ZOOM):
    x, y = _frac_xy(lon, lat, z)
    return int(x), int(y)


def cell_box(x, y, z=CELL_ZOOM):
    """[west, south, east, north] of a tile."""
    n = 1 << z

    def lat(yy):
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return [x / n * 360.0 - 180.0, lat(y + 1), (x + 1) / n * 360.0 - 180.0, lat(y)]


def corridor_cells(lines, points, z=CELL_ZOOM, ring=RING):
    """Cells a trip needs street tiles for: every cell a route line passes through
    (segments walked in steps of under half a cell) and every point's cell, grown by
    `ring` neighbours. `lines` are lists of [lon, lat]; `points` (lon, lat) pairs."""
    touched = set()
    for line in lines:
        prev = None
        for lon, lat in line:
            cur = _frac_xy(lon, lat, z)
            if prev is not None:
                steps = int(max(abs(cur[0] - prev[0]), abs(cur[1] - prev[1])) * 2) + 1
                for i in range(1, steps):
                    f = i / steps
                    touched.add((int(prev[0] + (cur[0] - prev[0]) * f),
                                 int(prev[1] + (cur[1] - prev[1]) * f)))
            touched.add((int(cur[0]), int(cur[1])))
            prev = cur
    for lon, lat in points:
        touched.add(cell_of(lon, lat, z))
    n = 1 << z
    return {((x + dx) % n, y + dy) for x, y in touched
            for dx in range(-ring, ring + 1) for dy in range(-ring, ring + 1)
            if 0 <= y + dy < n}


def region_geojson(cells, z=CELL_ZOOM):
    """A MultiPolygon of rectangles, one per run of adjacent cells in a row."""
    rows = {}
    for x, y in cells:
        rows.setdefault(y, []).append(x)
    polys = []
    for y in sorted(rows):
        xs = sorted(rows[y])
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            w, s, _, n = cell_box(start, y, z)
            e = cell_box(prev, y, z)[2]
            polys.append([[[w, s], [e, s], [e, n], [w, n], [w, s]]])
            if x is not None:
                start = prev = x
    return {"type": "MultiPolygon", "coordinates": polys}


def _rects(region):
    return [(min(p[0] for p in poly[0]), min(p[1] for p in poly[0]),
             max(p[0] for p in poly[0]), max(p[1] for p in poly[0]))
            for poly in region["coordinates"]]


def _inside(lon, lat, box):
    return box[0] <= lon <= box[2] and box[1] <= lat <= box[3]


def trip_inputs(trip):
    """(route lines, marker points) of one trip from geo.build()."""
    lines = [line for feat in trip["routes"]["features"] for line in feat["geometry"]["coordinates"]]      # never a flight (D-278)
    points = [(m["lng"], m["lat"]) for m in trip["markers"]]
    return lines, points


# --- the name on the site ----------------------------------------------------------

def _on_site(paths, stem):
    """Those of the export's paths that are this map, under whatever name. No slug has a dot in it."""
    return sorted(p for p in paths if re.fullmatch(rf"data/tiles/{re.escape(stem)}(\.[0-9a-f]{{8}})?\.pmtiles", p))


def identity(st):
    """What tells one state of a large file from another without reading it."""
    return f"file:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}"


def names(tiles, root, state, site):
    """{file in data/tiles/: its name on the site} for what `coverage` lets through. The name has eight letters of
    the file's sum, so a map that changes gets a new one: a browser and a server keep pieces of a map for a day, and
    a page that put pieces of two together had no map at all (D-219). A map that is on the site already and is the
    same keeps its name, since a new name is a new upload, of 1.6 GB for a long trip. `state` is what the export
    wrote so far. Says which old file is not needed any more."""
    out = {}
    for name in (tiles["world"], tiles["satellite"], *tiles["corridors"].values()):
        if name:
            src, stem = Path(root) / TILES / name, name.removesuffix(".pmtiles")
            there = _on_site(state, stem)
            out[name] = _kept(src, there, state, site) or f"{stem}.{_sum(src)}.pmtiles"
            for old in there:
                if old != f"data/tiles/{out[name]}":
                    print(f"export: the map {name} changed, so it has a new name on the site: {out[name]}. The old one, {old}, is not on the site any more. "
                          "If it was uploaded, take it off the server: a day after the upload, for pages that are open, or at once when a place was hidden since")
    return out


def _sum(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()[:8]


def _kept(src, there, state, site):
    """The name under which exactly this file is on the site, or None."""
    now = identity(src.stat())
    for rel in there:
        if state[rel] == now:
            return Path(rel).name
    for rel in there or [f"data/tiles/{src.name}"]:                 # nothing written down: what lies there is asked
        file = Path(site) / rel
        if not file.is_file():
            continue
        if file.samefile(src):                                      # one file by a hard link, so both have changed
            if not there:
                return file.name
        elif filecmp.cmp(src, file, shallow=False):                 # a copy of the archive, or put back
            return file.name
    return None


# --- the export's check ------------------------------------------------------------

def _hidden_cells(conn, cid, trip, hide):
    """The cells that a corridor has only because of what the site hides: a private place, and with `hide` a night."""
    from . import geo
    whole = geo.build(conn, hide=None, only=cid).get(cid)
    return corridor_cells(*trip_inputs(whole)) - corridor_cells(*trip_inputs(geo.build(conn, hide=hide, only=cid).get(cid, trip))) if whole else set()


def _too_many(boxes, need, z=CELL_ZOOM):
    """How many cells the boxes of a region touch that are not in `need`. A box of more cells than all of `need`
    has too many already, and is not counted out: somebody's file can say the whole world."""
    have, tiny = set(), 1e-6                             # an edge is a rounded number of degrees
    for w, s, e, n in boxes:
        (x0, y0), (x1, y1) = _frac_xy(w, n, z), _frac_xy(e, s, z)
        xs, ys = range(int(x0 + tiny), math.ceil(x1 - tiny)), range(int(y0 + tiny), math.ceil(y1 - tiny))
        if len(xs) * len(ys) > len(need):
            return len(xs) * len(ys) - len(need)
        have |= {(x, y) for x in xs for y in ys}
    return len(have - need)


def _in_cells(cells, boxes):
    for c in cells:
        w, s, e, n = cell_box(*c)
        if any(_inside((w + e) / 2, (s + n) / 2, b) for b in boxes):
            return True
    return False


def coverage(root, trips, conn, hide=True):
    """Check every trip's markers against its corridor before the export writes
    anything (D-068). Returns {"corridors": {collection_id: file name}, "world" and
    "satellite": file name or None}; a marker outside its corridor fails the export, naming the
    trip and the places. A trip with no corridor file gets the globe only. A file whose region has
    a cell that the trip does not need as it shows now stays off the site (D-200): its shape tells what
    was taken out. Without a region file only its bounds are known, and what is hidden by a zone (`hide`
    as for geo.build) may not lie in them."""
    tdir = Path(root) / TILES
    out = {"corridors": {}, **{key: f"{key}.pmtiles" if (tdir / f"{key}.pmtiles").is_file()
                               else None for key in ("world", "satellite")}}
    failures, bare = [], []
    found = {slug for (slug,) in conn.execute("SELECT slug FROM collections WHERE found>0")}      # nobody misses streets on those (D-283)
    hidden = conn.execute(f"SELECT 1 FROM hidden_zones WHERE used=1{'' if hide else ' AND kind=\'private\''}").fetchone()
    for cid, trip in trips.items():
        slug = trip["slug"]
        tiles = tdir / f"{slug}.pmtiles"
        if trip.get("partial"):  # the corridor's shape would show the rest of the way (D-107)
            continue
        if not tiles.is_file():
            bare += [slug] if slug not in found else []
            continue
        head = read_header(tiles)
        if head["max_zoom"] < MIN_STREET_ZOOM:
            failures.append(f"{slug}: {tiles.name} stops at zoom {head['max_zoom']}, "
                            f"street tiles need {MIN_STREET_ZOOM}")
            continue
        region = tdir / f"{slug}.region.geojson"
        boxes = (_rects(json.loads(region.read_text(encoding="utf-8")))
                 if region.is_file() else [head["bounds"]])
        if (_too_many(boxes, corridor_cells(*trip_inputs(trip))) if region.is_file() else hidden and _in_cells(_hidden_cells(conn, cid, trip, hide), boxes)):
            gone = ", ".join(_on_site((p for (p,) in conn.execute("SELECT path FROM export_state")), slug)) or f"{TILES / slug}.pmtiles, or with eight letters before .pmtiles,"
            ui.warn(f"{tiles.relative_to(root)} covers more than the trip shows today, so its shape can tell what is hidden: a private place, a night, a way that was "
                    f"taken out. It is NOT on the site any more; if it was uploaded, take {gone} off the server. `vodlore tiles {slug} --source ...` cuts a new one")
            continue
        outside = [m["name"] or f"{m['lat']:.4f},{m['lng']:.4f}" for m in trip["markers"]
                   if not any(_inside(m["lng"], m["lat"], b) for b in boxes)]
        if outside:
            failures.append(f"{slug}: {len(outside)} marked place(s) outside the corridor "
                            f"{tiles.name}: {', '.join(outside[:5])}"
                            + (" ..." if len(outside) > 5 else ""))
            continue
        out["corridors"][cid] = tiles.name
    if failures:
        raise SystemExit("export: map tiles do not cover the trips (nothing written):\n  "
                         + "\n  ".join(failures)
                         + "\ncut a new corridor with `vodlore tiles <slug> --source ...`, "
                           "or move the file aside to ship that trip without street tiles")
    if bare:
        base = ("the globe only" if out["world"]
                else "no basemap (data/tiles/ has no world.pmtiles either)")
        print(f"export: no street tiles for {', '.join(bare)} - their map shows {base} "
              f"(`vodlore tiles <slug>` cuts a corridor)")
    return out


# --- vodlore tiles -----------------------------------------------------------------

def cut(conn, root, slug=None, world=False, source=None, dry=False, pmtiles="pmtiles", hide=True):
    """Cut a trip's corridor (or the globe base with world=True) from a Protomaps
    build or any larger PMTiles file. Dry-run prints the box, zoom and the exact
    command and runs nothing. `hide` is the export's: the cells of a corridor are a drawing of what it was cut from."""
    from . import geo
    root = Path(root)
    tdir = root / TILES
    if world:
        name, area = "world.pmtiles", ["--bbox=-180,-85,180,85"]
        zoom, what = WORLD_ZOOM, "the globe -180,-85,180,85"
        region = None
    else:
        trip = next((t for t in geo.build(conn, hide=hide).values() if t["slug"] == slug), None)
        if trip is None:
            raise SystemExit(f"tiles: trip {slug!r} has no geo - run "
                             f"`vodlore geo import {slug} <files>` first")
        lines, points = trip_inputs(trip)
        cells = corridor_cells(lines, points)
        region = region_geojson(cells)
        boxes = _rects(region)
        box = [min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes)]
        name, zoom = f"{slug}.pmtiles", CUT_ZOOM
        area = [f"--region={TILES / (slug + '.region.geojson')}"]
        what = (f"box {','.join(f'{v:.4f}' for v in box)}, {len(cells)} cells at zoom "
                f"{CELL_ZOOM} ({len(boxes)} rectangles, {RING} ring of buffer)")
    argv = [pmtiles, "extract", source or "<SOURCE>", str(TILES / name), *area,
            f"--maxzoom={zoom}"]
    print(f"tiles: {name}: {what}, cut to zoom {zoom}")
    if dry:
        print("would run: " + " ".join(argv))
        return None
    if not source:
        raise SystemExit("tiles: --source is required (a Protomaps build URL such as "
                         "https://build.protomaps.com/YYYYMMDD.pmtiles, or a local file)")
    tdir.mkdir(parents=True, exist_ok=True)
    part = tdir / (name + ".part")
    argv[3] = str(TILES / part.name)
    if region is not None:
        reg_next = tdir / f"{slug}.region.geojson.next"
        reg_next.write_text(json.dumps(region), encoding="utf-8")
        argv[4] = f"--region={TILES / reg_next.name}"
    print("running: " + " ".join(argv))
    code = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL).returncode
    if code != 0 or not part.is_file():
        part.unlink(missing_ok=True)
        if region is not None:
            reg_next.unlink(missing_ok=True)
        raise SystemExit(f"tiles: pmtiles extract failed (exit {code}); "
                         f"{name} left as it was")
    head = read_header(part)
    os.replace(part, tdir / name)  # its region follows at once: the check reads both
    if region is not None:
        os.replace(reg_next, tdir / f"{slug}.region.geojson")
    size = (tdir / name).stat().st_size
    print(f"tiles: wrote {TILES / name}: {size / 1e6:.1f} MB, zoom {head['min_zoom']}-"
          f"{head['max_zoom']}, bounds {','.join(f'{v:.4f}' for v in head['bounds'])}; "
          f"`vodlore export` publishes it")
    return tdir / name
