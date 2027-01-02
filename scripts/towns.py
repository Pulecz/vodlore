"""Make src/vodlore/towns.tsv.gz, the packaged list of towns (D-164).

Usage: uv run python -I scripts/towns.py cities500.zip [OUT]

Input: https://download.geonames.org/export/dump/cities500.zip, GeoNames, CC BY 4.0 (the site
credits it on its page of licences). GeoNames changes that file every night and keeps no old
one, so there is no checksum to pin; the date and the number of towns stand in the first line.

One line for each town, sorted by country and then by people: country, name, latitude, longitude,
people, other names with "|". Left out: quarters, places that are gone, religious and farm places.
The other names of a small town are left out too: there are 100,000 of them, and most are a common
word in some language.
"""

import datetime
import gzip
import sys
import unicodedata
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "vodlore" / "towns.tsv.gz"
KEEP = {"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLA5", "PPLC", "PPLG", "PPLL", "PPLS", "STLMT"}
LEAST = 1000             # people; one that is the seat of something is kept without
BIG = 50_000             # with all of its other names


def plain(name):
    return "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))


def rows(path):
    with zipfile.ZipFile(path) as z, z.open("cities500.txt") as f:
        for line in f:
            p = line.decode("utf-8").rstrip("\n").split("\t")
            name, code, people = p[1], p[8], int(p[14])
            if p[7] not in KEEP or people < LEAST and not p[7].startswith(("PPLA", "PPLC")) or len(code) != 2:
                continue
            others = [p[2], *(p[3].split(",") if people >= BIG else [])]
            seen, more = {plain(name)}, []
            for other in others:
                if other and "|" not in other and plain(other) not in seen:
                    seen.add(plain(other))
                    more.append(other)
            yield code, name, round(float(p[4]), 2), round(float(p[5]), 2), people, "|".join(more)


def main(source, out=OUT):
    towns = sorted(rows(source), key=lambda r: (r[0], -r[4], r[1], r[2], r[3]))
    head = f"# GeoNames cities500, CC BY 4.0, https://www.geonames.org, fetched {datetime.date.today()}, {len(towns)} towns\n"
    text = head + "".join("\t".join(map(str, r)) + "\n" for r in towns)
    with open(out, "wb") as f, gzip.GzipFile("", "wb", 9, f, mtime=0) as z:
        z.write(text.encode("utf-8"))
    print(f"{out}: {len(towns)} towns, {len(text.encode()) / 1e6:.1f} MB, {Path(out).stat().st_size / 1e6:.2f} MB packed")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(*sys.argv[1:])
