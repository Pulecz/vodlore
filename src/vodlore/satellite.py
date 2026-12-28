"""The satellite picture of the globe (D-096): NASA's Blue Marble as tiles of our own.

`vodlore tiles --satellite` downloads the eight pictures of July 2004 (500 m a pixel) once,
checks each against a pinned sha256, and makes `data/tiles/satellite.pmtiles`: web Mercator,
512 px WebP tiles, zoom 0 to 6. The export publishes it like the other tiles. The work
happens in `data/tiles/satellite-src/`; a run that stops goes on where it was, and one that
finished removes exactly the files it made there.

Tools: curl, gdal, pmtiles. NASA allows the use with the source named; the map page does.
"""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from .tiles import TILES, read_header

NAME = "satellite.pmtiles"
SRC = "satellite-src"
BASE = ("https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/"
        "bmng-topography-bathymetry/july/world.topo.bathy.200407.3x21600x21600.")
MB = 420            # what the eight files weigh together
ZOOM = 6            # the trips' street maps start at 7; each level more triples the size
QUALITY = 75
EDGE = 20037508.342789244           # half the width of the web Mercator square, metres
PINS = {            # letter: 90 degrees of longitude from 180 W; digit: north, south
    "A1": "cda310b5a180c7a7da95a605bc3a3a3fa082ecf870e0d9ea48994813216bcb70",
    "B1": "15d8ceb55676e6b3e7fdcd72217d1edd665b5e7f7396c606e7b98c427b28558e",
    "C1": "ee8490ab1eb35d620d8d1ad8e69b3234c0b050e4eddb80e7232a2d165e475aa0",
    "D1": "47480a4e98289d830adc689c32356771a83cd55a003cdbf32db7ade2a6609b56",
    "A2": "1f0b66979774a6a5704d6e597024e80b9e1fe71ab64ca871d195763ae625ad02",
    "B2": "37ce4c49ff093781eb1da10c14876cea317dfdf4d93af44d8e0c3b394bcd86d7",
    "C2": "3237e61c6ed8eaab15d7cdf797b6de3ee5c62314aa05381478b76dabcba2660b",
    "D2": "6883c2d0141b8165e0c336a3df7535bd494d56e75b0d1bce6d25719644237ea5",
}


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def corner(tile):
    """[west, north, east, south] of one of the eight pictures."""
    west = -180 + 90 * "ABCD".index(tile[0])
    north = 90 if tile[1] == "1" else 0
    return [west, north, west + 90, north - 90]


def steps(src, out, zoom=ZOOM, tools=None):
    """The commands that turn the eight pictures into one PMTiles file, in order, each with
    the file it makes."""
    t = {"translate": "gdal_translate", "vrt": "gdalbuildvrt", "warp": "gdalwarp",
         "addo": "gdaladdo", "pmtiles": "pmtiles", **(tools or {})}
    side = str(512 << zoom)
    cmds = [([t["translate"], "-q", "-of", "VRT", "-a_srs", "EPSG:4326", "-a_ullr",
              *map(str, corner(p)), str(src / f"{p}.jpg"), str(src / f"{p}.vrt")], src / f"{p}.vrt")
            for p in PINS]
    world, merc, mb = src / "world.vrt", src / "mercator.tif", src / "tiles.mbtiles"
    cmds += [
        ([t["vrt"], "-q", str(world), *(str(src / f"{p}.vrt") for p in PINS)], world),
        ([t["warp"], "-q", "-overwrite", "-t_srs", "EPSG:3857",
          "-te", str(-EDGE), str(-EDGE), str(EDGE), str(EDGE), "-ts", side, side,
          "-r", "lanczos", "-multi", "-wo", "NUM_THREADS=ALL_CPUS", "-wm", "1500",
          "-co", "TILED=YES", "-co", "BLOCKXSIZE=512", "-co", "BLOCKYSIZE=512",
          "-co", "COMPRESS=ZSTD", "-co", "NUM_THREADS=ALL_CPUS", "-co", "BIGTIFF=IF_SAFER",
          str(world), str(merc)], merc),
        ([t["translate"], "-q", "-of", "MBTILES", "-co", "TILE_FORMAT=WEBP",
          "-co", f"QUALITY={QUALITY}", "-co", "BLOCKSIZE=512", str(merc), str(mb)], mb),
        ([t["addo"], "-q", "-r", "average", str(mb), *(str(2 << i) for i in range(zoom))], None),
        ([t["pmtiles"], "convert", str(mb), str(out)], out),
    ]
    return cmds


def make(root, dry=False, zoom=ZOOM, tools=None, pins=None, base=None):
    """Download, check, convert. Returns the finished file, or None on a dry run."""
    tdir = Path(root) / TILES
    src, out = tdir / SRC, tdir / NAME
    pins = pins or PINS
    part = tdir / (NAME + ".part")
    have = [p for p in pins if (src / f"{p}.jpg").is_file()]
    print(f"tiles: {NAME}: NASA Blue Marble, July 2004, zoom 0-{zoom}; {len(have)} of "
          f"{len(pins)} pictures are here, all together {MB} MB")
    if dry:
        for p in pins:
            if p not in have:
                print(f"would download: {(base or BASE)}{p}.jpg")
        for argv, _ in steps(src, part, zoom, tools):
            print("would run: " + " ".join(argv))
        return None
    need = ["curl", *(argv[0] for argv, _ in steps(src, part, zoom, tools))]
    missing = sorted({n for n in need if not shutil.which(n)})
    if missing:
        raise SystemExit(f"tiles: not installed: {', '.join(missing)} (Arch packages: curl, "
                         "gdal, pmtiles)")
    src.mkdir(parents=True, exist_ok=True)
    for i, (p, sha) in enumerate(pins.items(), 1):
        pic, half = src / f"{p}.jpg", src / f"{p}.jpg.part"
        if not pic.is_file():
            print(f"downloading picture {i} of {len(pins)}", flush=True)
            code = subprocess.run(["curl", "-fL", "--retry", "3", "-C", "-", "--progress-bar",
                                   "-o", str(half), f"{base or BASE}{p}.jpg"],
                                  stdin=subprocess.DEVNULL).returncode
            if code:
                raise SystemExit(f"tiles: the download of {p}.jpg failed (curl exit {code}); "
                                 "run it again to go on from here")
            os.replace(half, pic)
        if _sha256(pic) != sha:
            bad = src / f"{p}.jpg.wrong"
            os.replace(pic, bad)
            raise SystemExit(f"tiles: {p}.jpg is not the picture this tool was made for (its "
                             f"checksum differs); kept as {bad.name}. Run it again for a "
                             "fresh download")
    made = []
    for argv, result in steps(src, part, zoom, tools):
        if result is not None and result.exists():
            result.unlink()              # a half file of a run that was stopped
        print(f"running: {Path(argv[0]).name} -> {(result or made[-1]).name}", flush=True)
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if r.returncode or (result is not None and not result.is_file()):
            raise SystemExit(f"tiles: {Path(argv[0]).name} failed (exit {r.returncode}): "
                             f"{(r.stderr or r.stdout).strip()[-400:]}\n{NAME} left as it was")
        if result is not None:
            made.append(result)
    head = read_header(part)
    if head["max_zoom"] != zoom:
        raise SystemExit(f"tiles: the result ends at zoom {head['max_zoom']}, not {zoom}; "
                         f"{NAME} left as it was")
    os.replace(part, out)
    for f in [*made[:-1], *(src / f"{p}.jpg" for p in pins)]:
        f.unlink()
        f.with_name(f.name + ".aux.xml").unlink(missing_ok=True)   # gdal's side file
    try:
        src.rmdir()
    except OSError:
        print(f"tiles: {src} still holds other files; they are left alone")
    print(f"tiles: wrote {TILES / NAME}: {out.stat().st_size / 1e6:.1f} MB, zoom "
          f"{head['min_zoom']}-{head['max_zoom']}; `vodlore export` publishes it")
    return out
