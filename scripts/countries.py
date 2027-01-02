"""Build src/vodlore/countries.json, the country outlines behind the small trip maps.

    curl -o ne.zip https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip
    curl -o fine.zip https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip
    uv run python scripts/countries.py ne.zip fine.zip

Natural Earth 1:50 million, public domain, and the countries of FINE out of its map 1:10 million:
one of them is not in the coarse map, and the other lies beside its place there. The checksums of
both archives are pinned, so the file in the repo can always be made again from the same source. Needs `ogr2ogr` (Arch package gdal);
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
SHA256_FINE = "ce1ac7036499a0edd641fbc093cd209a98f96a49d2eca8480aaacad35138a7f6"
FINE = ("GI", "VA")
MADE = "5f5b60bb812c35c54e6c45705eb03c0a83005fcc9d0c284fda1e3403ff66ed86"
OUT = Path(__file__).resolve().parents[1] / "src" / "vodlore" / "countries.json"
LAYER = "ne_50m_admin_0_countries"


def features(path, layer, digits, *only):
    return json.loads(subprocess.run(
        ["ogr2ogr", "-f", "GeoJSON", "-lco", f"COORDINATE_PRECISION={digits}", "-select",
         "ISO_A2_EH,NAME,CONTINENT", *only, "/vsistdout/", f"/vsizip/{path}/{layer}.shp"],
        check=True, capture_output=True, text=True).stdout)["features"]


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: countries.py ne_50m_admin_0_countries.zip ne_10m_admin_0_countries.zip")
    path, fine = (Path(p).resolve() for p in sys.argv[1:])
    for p, sha in ((path, SHA256), (fine, SHA256_FINE)):
        if hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            sys.exit(f"{p.name}: not the pinned file (sha256 differs)")
    version = zipfile.ZipFile(path).read(f"{LAYER}.VERSION.txt").decode().strip()
    out = []
    some = ", ".join(f"'{c}'" for c in FINE)
    for f in [*(f for f in features(path, LAYER, 2) if f["properties"]["ISO_A2_EH"] not in FINE),
              *features(fine, LAYER.replace("50m", "10m"), 3, "-where", f"ISO_A2_EH IN ({some})")]:
        p, g = f["properties"], f["geometry"]
        polygons = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        # outer rings only: the few holes (Lesotho, San Marino) are countries themselves
        rings = [[pt for i, pt in enumerate(r[0]) if i == 0 or pt != r[0][i - 1]]
                 for r in polygons]
        out.append({"a2": p["ISO_A2_EH"], "name": p["NAME"], "continent": p["CONTINENT"],
                    "rings": [r for r in rings if len(r) > 3]})
    out.sort(key=lambda c: (c["a2"], c["name"]))
    made = json.dumps({"source": f"Natural Earth {version}, 1:50m, two countries 1:10m, public domain",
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
