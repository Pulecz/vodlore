"""The pictures of the site on the page for the people around a streamer (scripts/team_page.py), and when
an export takes them away (D-198).

A picture keeps showing what was taken out of the site since. So it goes with the first export after that:
a cut, a blocked word, a hidden stream or picture, a private place, a town whose hotels are hidden now. What
is only new, a stream above all, leaves it alone. `noted` writes down what the site shows when the pictures
are made and what it keeps back, as numbers without a meaning, in the database: beside the pictures anybody could read it.
"""

import hashlib
import json
import re
from pathlib import Path

TEAM = "site/extra/team"
PICTURES = ("home", "words", "trip", "country", "map")     # the script takes these and no other: what is not here, no export removes
PICTURE = re.compile(rf"(?:{'|'.join(PICTURES)})-[a-z]{{2}}\.png")
RULE = 2                           # goes up when `_shown` counts something more
FIGURE = re.compile(r"<figure\b.*?</figure>\n?", re.S)


def _number(*what):
    return int.from_bytes(hashlib.sha256(json.dumps(what, sort_keys=True).encode()).digest()[:8], signed=True)


def _shown(site):
    """What the files of the site say, one number for each thing that could be taken out by itself. What is not
    here says nothing of that kind; tests/test_shots.py has a list of it, so that no new key is forgotten."""
    def read(name, none):
        try:
            return json.loads((site / "data" / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return none
    meta = read("meta.json", {})
    out = {_number("rule", RULE)} | {_number("site", k, str(v)) for k, v in meta.get("site", {}).items()} | {_number("door", d["title"], d["text"], d["picture"]) for d in meta.get("doors", ())}
    out |= {_number("second", p.stem) for p in (site / "data/pictures/at").glob("*.jpg")}      # of a place, a town, a moment
    for vid, v in read("videos.json", {}).items():
        out |= {_number("video", int(vid)), _number("title", vid, v.get("title"))} | ({_number("picture", vid)} if v.get("pic") else set())
    out |= {_number("chapter", vid, *c[:2]) for vid, found in read("titles.json", []) for c in found}
    for m in read("moments.json", []):
        out |= {_number("moment", m["v"], m["t"], m["title"]), *(_number("tag", m["v"], m["t"], x) for x in m.get("tags", ()))}
    places = read("places.json", {})
    out |= {_number("country", c[0], vid) for c in places.get("countries", ()) for vid in (*c[4], *c[5])}
    out |= {_number("town", t[0], t[1], vid) for t in places.get("towns", ()) for vid in t[4]}
    out |= {_number("trip", c["title"]) for c in read("collections.json", {}).values()}
    out |= {_number("fan", cid, str(t["fan"])) for cid, t in read("trips.json", {}).get("trips", {}).items() if t.get("fan")}
    out |= {_number("own count", n, day) for n, day, *_ in places.get("own", ())}
    for name in ("recap.json", "years.json"):
        out |= {_number("challenge", of, c["title"], c.get("note")) for of, r in read(name, {}).items() for c in r.get("challenges", ())}
    out |= {_number("counter", c["name"]) for c in read("counters.json", [])}
    for path in (site / "data/country").glob("*.json"):
        page = read(f"country/{path.name}", {})
        out |= {_number("place", path.stem, p["name"], v[0]) for p in page.get("places", ()) for v in p["v"]}
        out |= {_number("wish", path.stem, w["what"]) for w in page.get("wishes", ())}
        out |= {_number("idea", path.stem, {k: v for k, v in i.items() if k not in ("want", "done")}) for i in page.get("ideas", ())}
    for path in (site / "data/geo").glob("*/markers.json"):
        out |= {_number("mark", path.parent.name, m["name"], m["lat"], m["lng"]) for m in json.loads(path.read_text(encoding="utf-8"))}
    for path in (site / "data/geo").glob("*/routes.geojson"):
        out |= {_number("route", path.parent.name, f) for f in json.loads(path.read_text(encoding="utf-8"))["features"]}
    return out


def _kept_back(conn):
    """{number: video, None for all of them} of what is said and not on the site: words, and minutes."""
    out = {_number("word", *row): None for row in conn.execute("SELECT * FROM blocked_words")}
    for vid, cuts, held in conn.execute("SELECT id, cuts, held FROM videos WHERE cuts IS NOT NULL OR held IS NOT NULL"):
        out |= {_number("minutes", vid, *span): vid for span in json.loads(cuts or "[]") + (json.loads(held)["spans"] if held else [])}
    return out


def noted(conn, root):
    """The pictures are made from the site as it is now."""
    rows = [(n, 0) for n in _shown(Path(root) / "site")] + [(n, 1) for n in _kept_back(conn)]
    with conn:
        conn.execute("DELETE FROM team_pictures")
        conn.executemany("INSERT INTO team_pictures (number, back) VALUES (?, ?)", rows)


def outdated(conn, root):
    """Remove the pictures when something was taken out since. -> their paths, for the server has to lose them too."""
    folder = Path(root) / TEAM
    old = sorted(p for p in folder.glob("*.png") if PICTURE.fullmatch(p.name)) if folder.is_dir() else []
    if old and not _taken_out(conn, Path(root) / "site"):
        old = []
    for p in old:
        p.unlink()
    without_gone(folder)
    return [str(p.relative_to(Path(root) / "site")) for p in old]


def _taken_out(conn, site):
    then, back = ({n for (n,) in conn.execute("SELECT number FROM team_pictures WHERE back=?", (b,))} for b in (0, 1))
    if _number("rule", RULE) not in then:
        return True                           # made before anybody wrote that down, or when less of it was written down
    return not then <= _shown(site) or any(n not in back and (vid is None or _number("video", vid) in then) for n, vid in _kept_back(conn).items())


def without_gone(folder):
    """Take every picture out of the page whose file is not there, so that it never shows an empty frame."""
    page = folder / "index.html"
    if not page.is_file():
        return
    text = page.read_text(encoding="utf-8")
    there = FIGURE.sub(lambda f: f[0] if all((folder / n).is_file() for n in PICTURE.findall(f[0])) else "", text)
    if there != text:
        page.write_text(there, encoding="utf-8")
