"""Build src/vodlore/states.json, the outlines of the states of the US (D-185).

    curl -o ne_states.zip https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_1_states_provinces.zip
    uv run python -I scripts/states.py ne_states.zip

Natural Earth 1:50 million, public domain. The checksum of the archive is pinned, so the file can always
be made again. Needs `ogr2ogr` (Arch package gdal). Of its columns only the code, the name and the kind
are read. Washington DC is in the file and is no state: it is told apart by `state`.
"""

import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

SHA256 = "61f79e6705e62a55d6bcf698394295a589af5e24a4b2684c6519dd35c1300bf6"
OUT = Path(__file__).resolve().parents[1] / "src" / "vodlore" / "states.json"
LAYER = "ne_50m_admin_1_states_provinces"

# Albers, a map with true areas, three times: (middle, its parallels, the point of the map that stands at `to`)
WIDE = 1070
PARTS = {"US-AK": (-154, (55, 65), (-2, 58.5), 0.35 * WIDE, (151, 465)), "US-HI": (-157, (8, 18), (-3, 19.9), WIDE, (261, 477)),
         None: (-96, (29.5, 45.5), (-0.6, 38.7), WIDE, (480, 250))}


def on_map(code):
    middle, (low, high), (x0, y0), scale, (left, top) = PARTS.get(code, PARTS[None])
    n = (math.sin(math.radians(low)) + math.sin(math.radians(high))) / 2
    c = 1 + math.sin(math.radians(low)) * (2 * n - math.sin(math.radians(low)))

    def raw(x, y):
        r, a = math.sqrt(c - 2 * n * math.sin(math.radians(y))) / n, n * math.radians(x)
        return r * math.sin(a), math.sqrt(c) / n - r * math.cos(a)
    cx, cy = raw(x0, y0)

    def at(lon, lat):
        x, y = raw((lon - middle + 180) % 360 - 180, lat)
        return left + scale * (x - cx), top - scale * (y - cy)
    return at


def path(code, rings):
    at, out = on_map(code), []
    for ring in rings:
        some = []
        for p in ring:
            q = [round(v, 1) for v in at(*p)]
            if not some or abs(q[0] - some[-1][0]) + abs(q[1] - some[-1][1]) >= 0.8:
                some.append(q)
        if len(some) > 2:
            out.append("M" + "L".join(f"{x:g} {y:g}" for x, y in some) + "Z")
    return "".join(out)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: states.py ne_50m_admin_1_states_provinces.zip")
    source = Path(sys.argv[1]).resolve()
    if hashlib.sha256(source.read_bytes()).hexdigest() != SHA256:
        sys.exit(f"{source.name}: not the pinned file (sha256 differs)")
    raw = subprocess.run(["ogr2ogr", "-f", "GeoJSON", "-lco", "COORDINATE_PRECISION=2", "-select", "iso_3166_2,name,type", "-where", "iso_a2='US'",
                          "/vsistdout/", f"/vsizip/{source}/{LAYER}.shp"], check=True, capture_output=True, text=True).stdout
    out = []
    for f in json.loads(raw)["features"]:
        p, g = f["properties"], f["geometry"]
        rings = [r[0] for r in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]])]
        rings = [[pt for i, pt in enumerate(r) if i == 0 or pt != r[i - 1]] for r in rings]
        out.append({"code": p["iso_3166_2"], "name": {"US-DC": "Washington DC"}.get(p["iso_3166_2"], p["name"]), "state": int(p["type"] == "State"), "rings": [r for r in rings if len(r) > 3], "path": path(p["iso_3166_2"], rings)})
    out.sort(key=lambda s: s["name"])
    if sum(s["state"] for s in out) != 50 or len(out) != 51:
        sys.exit(f"{len(out)} parts, of which {sum(s['state'] for s in out)} are states: not the 50 and Washington DC")
    OUT.write_text(json.dumps({"source": "Natural Earth, 1:50m, public domain", "US": out}, separators=(",", ":")) + "\n", encoding="ascii")
    print(f"{OUT.name}: {len(out)} parts, {sum(len(r) for s in out for r in s['rings'])} points, {OUT.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()

