"""Build src/vodlore/countries.json, the country outlines behind the small trip maps.

    curl -o ne.zip https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip
    uv run python scripts/countries.py ne.zip

Natural Earth 1:50 million, public domain. The archive's checksum is pinned, so the file in
the repo can always be made again from the same source. Needs `ogr2ogr` (Arch package gdal);
MADE is the checksum of the result, the same with GDAL 3.13.4. A result that differs is not
written: look why, then change MADE.
"""

import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SHA256 = "5fed433373581fa648920435f937d95f2d3c0200e067409c6478dcdf1b853139"
MADE = "24d06be91f454cab4b7348899936223db620f255429bf50d72b284fad9c3dd6a"
OUT = Path(__file__).resolve().parents[1] / "src" / "vodlore" / "countries.json"
LAYER = "ne_50m_admin_0_countries"


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: countries.py ne_50m_admin_0_countries.zip")
    path = Path(sys.argv[1]).resolve()
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA256:
        sys.exit(f"{path.name}: not the pinned file (sha256 differs)")
    version = zipfile.ZipFile(path).read(f"{LAYER}.VERSION.txt").decode().strip()
    raw = subprocess.run(
        ["ogr2ogr", "-f", "GeoJSON", "-lco", "COORDINATE_PRECISION=2", "-select",
         "ISO_A2_EH,NAME,CONTINENT", "/vsistdout/", f"/vsizip/{path}/{LAYER}.shp"],
        check=True, capture_output=True, text=True).stdout
    out = []
    for f in json.loads(raw)["features"]:
        p, g = f["properties"], f["geometry"]
        polygons = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        # outer rings only: the few holes (Lesotho, San Marino) are countries themselves
        rings = [[pt for i, pt in enumerate(r[0]) if i == 0 or pt != r[0][i - 1]]
                 for r in polygons]
        out.append({"a2": p["ISO_A2_EH"], "name": p["NAME"], "continent": p["CONTINENT"],
                    "rings": [r for r in rings if len(r) > 3]})
    out.sort(key=lambda c: (c["a2"], c["name"]))
    made = json.dumps({"source": f"Natural Earth {version}, 1:50m, public domain",
                       "countries": out}, separators=(",", ":")) + "\n"
    if (sha := hashlib.sha256(made.encode("ascii")).hexdigest()) != MADE:
        gdal = subprocess.run(["ogr2ogr", "--version"], check=True, capture_output=True, text=True).stdout
        sys.exit(f"the result differs from the pinned one, nothing is written: {sha}, {gdal.strip()}")
    OUT.write_text(made, encoding="ascii")
    print(f"{OUT.name}: {len(out)} countries, {sum(len(c['rings']) for c in out)} rings, "
          f"{sum(len(r) for c in out for r in c['rings'])} points, "
          f"{OUT.stat().st_size / 1e6:.2f} MB, Natural Earth {version}")


if __name__ == "__main__":
    main()
