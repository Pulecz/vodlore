"""What this repo carries of other people is what they published: every such file has a line with
its checksum, its version and the place to fetch it again (tests/vendor/sources.tsv)."""

import hashlib
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OURS = {"site/vendor/README.txt", "site/vendor/LICENSES.txt", "tests/vendor/sources.tsv"}


def rows():
    lines = (ROOT / "tests/vendor/sources.tsv").read_text(encoding="ascii").splitlines()
    return [line.replace("%40", "@").split("\t") for line in lines if not line.startswith("#")]


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def test_every_file_of_others_is_listed_and_unchanged():
    here = {str(p.relative_to(ROOT)) for d in ("site/vendor", "tests/vendor") for p in (ROOT / d).rglob("*") if p.is_file()}
    listed = {path: want for path, want, _, _ in rows()}
    assert here - OURS == set(listed) and len(listed) == len(rows())
    assert [p for p, want in listed.items() if sha(p) != want] == []


def test_the_versions_are_the_ones_the_site_names():
    said = (ROOT / "site/vendor/README.txt").read_text(encoding="utf-8")
    named = {name for path, _, name, _ in rows() if path.startswith("site/")}
    assert len(named) == 6 and [n for n in named if n not in said] == []
    assert all(where.startswith(("https://registry.npmjs.org/", "https://github.com/protomaps/basemaps-assets ", "by the author of this program, ")) for *_, where in rows())


def test_every_font_that_the_map_may_ask_for_is_here():
    """Names in Nepal were rows of boxes: their letters stand only in a font of their own."""
    fonts = set(re.findall(r"\"(Noto Sans [\w ]+)\"", (ROOT / "site/vendor/basemaps.js").read_text(encoding="utf-8")))
    assert "Noto Sans Devanagari Regular v1" in fonts
    assert [f for f in fonts if not list((ROOT / "site/vendor/fonts" / f).glob("*.pbf"))] == []


def test_the_outlines_of_the_countries_are_what_the_script_made():
    assert sha("src/vodlore/countries.json") == runpy.run_path(str(ROOT / "scripts/countries.py"))["MADE"]
