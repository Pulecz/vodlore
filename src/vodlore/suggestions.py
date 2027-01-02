"""What a helper sends (D-124, D-131, DESIGN section 24): one small JSON file that the site's own
page wrote (site/suggest.js), opened by the operator in `vodlore admin`.

    {"file": "suggestions", "version": 1, "from": "Ana", "made": "2026-12-24", "changes": [
      {"kind": "subtitle", "video": "<youtube id>", "t": 4363.2, "was": "...", "now": "..."},
      {"kind": "moment", "video": "<youtube id>", "t": 2467, "title": "...", "seconds": 25, "tags": ["goats"]},
      {"kind": "place", "trip": "<slug>", "of": "...", "at": [33.2, 134.1], "name": "...", "lat": 33.2, "lng": 134.1},
      {"kind": "count", "video": "<youtube id>", "t": 2467, "counter": "cats-petted"},
      {"kind": "challenge", "trip": "<slug>", "title": "...", "status": "done", "have": 3, "of": 5, "unit": "km",   (trip "0": of no trip)
       "video": "<youtube id>", "t": 2467},
      {"kind": "where", "video": "<youtube id>", "was": ["IT"], "parts": [[0, "FR"], [5400, "IT"]], "towns": [["IT", "Genoa"]]},
      {"kind": "with", "video": "<youtube id>", "name": "Mara", "link": ""},     (link: the channel of somebody who is not in the list yet)
      {"kind": "trip", "trip": "<slug>", "is": true, "title": "", "first": "2024-08-01", "last": "2024-08-09"}]}     (a trip that was found, D-283)

Of `where`, a second of `parts` after the first one may be null, when nobody knows it, and `towns` is null when nothing
was said about them. Of `trip`, `is` says whether it is one at all, and an empty title keeps the name. `was`: the countries that the page showed. Of a challenge, `have` and `of` may both be null, and `video` and `t` too; `unit` may be empty.

The file comes from outside, so it is data and nothing else: a size, a number of changes, known
fields with known types and lengths, and text without control characters or signs that turn
other text around. One field that is not as it should be, and the whole file is refused:
suggest.js never writes such a file. Reading it changes nothing; `Desk.accept` does.
"""

import datetime, hashlib, json, re, unicodedata

from . import diary                  # and nothing else: see diary.MAX_CLIP
from .diary import Broken, JOINERS

DIR = "data/suggestions"
MAX_BYTES = 256 * 1024
MOST = 200                       # changes in one file, as in site/suggest.js
NAME, TEXT, NOTE = 120, 400, 300        # letters
IDEA = {"name": 80, "what": 300}        # letters
LINKS = 5                        # addresses of one idea
SITE = "XX"                      # in the place of a country: an idea for the site itself (D-265); no country has this code
PICKS = ("yes", "later", "no")   # what the streamer says to such an idea
KIND = {"subtitle": {"video", "t", "was", "now"}, "moment": {"video", "t", "title", "seconds", "tags"},
        "place": {"trip", "of", "at", "name", "lat", "lng"}, "count": {"video", "t", "counter"},
        "challenge": {"trip", "title", "status", "have", "of", "unit", "video", "t"}, "where": {"video", "was", "parts", "towns"}, "with": {"video", "name", "link"},
        "trip": {"trip", "is", "title", "first", "last"}}
CODE = re.compile(r"[A-Z]{2}")
PARTS, TOWNS = 6, 12             # of one stream
SLUG = re.compile(r"[a-z0-9-]{1,64}")
DAY = re.compile(r"\d{4}-\d\d-\d\d")


def filed(name, made, changes):
    """The text of a file as the server hands it on: a little longer than what was sent, since each change has a note.
    One function for the server, which asks its size, and for the computer that keeps it."""
    return json.dumps({"file": "suggestions", "version": 1, "from": name, "made": made, "changes": changes}, ensure_ascii=False)


def fits(text):
    """`text`, or Broken for one that is too large."""
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise Broken(f"it is larger than {MAX_BYTES // 1024} KB; the site never writes such a file")
    return text


def parse(text):
    """{"from", "made", "changes"} of a file's text, each change with "note"; raises Broken."""
    fits(text)
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise Broken("it is not a file that the site wrote, or it was cut off")
    if not isinstance(data, dict) or data.get("file") != "suggestions":
        raise Broken("it holds no suggestions")
    if data.get("version") != 1 or isinstance(data["version"], bool):
        raise Broken("a newer version of vodlore wrote it; update this one")
    _only(data, {"file", "version", "from", "made", "changes"}, "the file")
    changes = data.get("changes")
    if not isinstance(changes, list) or not 0 < len(changes) <= MOST:
        raise Broken(f"it needs 1 to {MOST} changes")
    made = data.get("made", "")
    if not isinstance(made, str) or made and not DAY.fullmatch(made):
        raise Broken("its day is no day")
    out, seen = [_change(c, f"change {i}") for i, c in enumerate(changes, 1)], {}
    for i, c in enumerate(out, 1):                 # the desk shows one of them and would write the other
        if (other := seen.setdefault(key(c), c)) is not c and _what(other) != _what(c):
            raise Broken(f"change {i} can not be told from another one")
    return {"from": _line(data.get("from", ""), 60, "the name", empty=True), "made": made, "changes": out}


def _change(c, where):
    kind = c.get("kind") if isinstance(c, dict) else None
    if not isinstance(kind, str) or kind not in KIND:
        raise Broken(f"{where} is of no known kind")
    _only(c, KIND[kind] | {"kind", "note"}, where)
    if missing := sorted(KIND[kind] - c.keys()):
        raise Broken(f"{where} has no {missing[0]!r}")
    out = {"kind": kind, "note": _line(c.get("note", ""), NOTE, where, empty=True)}
    if kind in ("place", "challenge", "trip") and (not isinstance(c["trip"], str) or not SLUG.fullmatch(c["trip"])):
        raise Broken(f"{where} names no trip")
    if kind == "challenge":
        return out | _challenge(c, where)
    if kind == "trip":
        if not isinstance(c["is"], bool) or not all(_is_day(c[k]) for k in ("first", "last")) or c["last"] < c["first"]:
            raise Broken(f"{where} has days that can not be")
        return out | {"trip": c["trip"], "is": c["is"], "title": _line(c["title"], NAME, where, empty=True), "first": c["first"], "last": c["last"]}
    if kind == "place":
        if not isinstance(c["at"], list) or len(c["at"]) != 2:
            raise Broken(f"{where} has no position")
        return out | {"trip": c["trip"], "of": _line(c["of"], 200, where), "at": [_number(c["at"][0], 90, where), _number(c["at"][1], 180, where)],
                      "name": _line(c["name"], NAME, where), "lat": _number(c["lat"], 90, where), "lng": _number(c["lng"], 180, where)}
    if not isinstance(c["video"], str) or not diary.YID_RE.fullmatch(c["video"]):
        raise Broken(f"{where} names no stream")
    if kind == "where":
        return out | {"video": c["video"]} | _countries(c, where)
    if kind == "with":
        if c["link"] != "" and not diary.outside(c["link"]):
            raise Broken(f"{where} has no address that begins with https://")
        return out | {"video": c["video"], "name": _line(c["name"], 60, where), "link": c["link"]}
    t = _number(c["t"], 10 ** 6, where, low=0)
    out |= {"video": c["video"], "t": round(t, 1)}
    if kind == "count":
        if not isinstance(c["counter"], str) or not diary.COUNTER_RE.fullmatch(c["counter"]):
            raise Broken(f"{where} names no counter")
        return out | {"t": int(t), "counter": c["counter"]}
    if kind == "subtitle":
        out |= {"was": _line(c["was"], TEXT, where), "now": _line(c["now"], TEXT, where, empty=True)}
        if out["was"] == out["now"]:
            raise Broken(f"{where} changes nothing")
        return out
    tags, seconds = c["tags"], c["seconds"]
    if not isinstance(tags, list) or len(tags) > 8:
        raise Broken(f"{where} has more than 8 tags, or none that can be read")
    if isinstance(seconds, bool) or not isinstance(seconds, int) or not 1 <= seconds <= diary.MAX_CLIP:
        raise Broken(f"{where} is not 1 to {diary.MAX_CLIP} seconds long")
    return out | {"t": int(t), "title": _line(c["title"], NAME, where), "seconds": seconds, "tags": [_line(x, 40, where) for x in tags]}


def _is_day(x):
    try:
        return isinstance(x, str) and DAY.fullmatch(x) is not None and bool(datetime.date.fromisoformat(x))
    except ValueError:
        return False


def _countries(c, where):
    was, parts, named, out = c["was"], c["parts"], c["towns"], []
    if not isinstance(was, list) or len(was) > 20 or not all(isinstance(x, str) and CODE.fullmatch(x) for x in was):
        raise Broken(f"{where} does not say what stood there")
    if not isinstance(parts, list) or not 0 < len(parts) <= PARTS:
        raise Broken(f"{where} needs 1 to {PARTS} countries")
    for p in parts:
        if not isinstance(p, list) or len(p) != 2 or not isinstance(p[1], str) or not CODE.fullmatch(p[1]):
            raise Broken(f"{where} names no country")
        t = None if p[0] is None and out else int(_number(p[0], 10 ** 6, where, low=0))
        begun = [s for s, _ in out if s is not None]
        if not out and t or out and (p[1] == out[-1][1] or t is not None and t <= begun[-1]):
            raise Broken(f"{where} has countries in an order that can not be")
        out.append([t, p[1]])
    if named is not None:
        if not isinstance(named, list) or len(named) > TOWNS or not all(isinstance(x, list) and len(x) == 2 and x[0] in [code for _, code in out] for x in named):
            raise Broken(f"{where} has towns that are in none of its countries")
        named = [[code, _line(name, 80, where)] for code, name in named]
    return {"was": sorted(was), "parts": out, "towns": named}


def _challenge(c, where):
    out = {"trip": c["trip"], "title": _line(c["title"], NAME, where), "status": c["status"], "unit": _line(c["unit"], 40, where, empty=True),
           "have": None, "of": None, "video": None, "t": None}
    if c["status"] not in diary.STATUS:
        raise Broken(f"{where} is neither done, nor failed, nor open")
    if (c["have"] is None) != (c["of"] is None) or (c["video"] is None) != (c["t"] is None):
        raise Broken(f"{where} is only half there")
    if c["of"] is not None:
        out |= {k: _number(c[k], 10 ** 11, where, low=0) for k in ("have", "of")}
        if not out["of"]:
            raise Broken(f"{where} has a number that can not be")
    if c["video"] is not None:
        if not isinstance(c["video"], str) or not diary.YID_RE.fullmatch(c["video"]):
            raise Broken(f"{where} names no stream")
        out |= {"video": c["video"], "t": int(_number(c["t"], 10 ** 6, where, low=0))}
    return out


def idea(data):
    """{country, name, what, links} that somebody typed on the page of a country (D-165); raises Broken."""
    if not isinstance(data, dict):
        raise Broken("it is no idea")
    _only(data, {"country", "links", *IDEA}, "the idea")
    if not isinstance(data.get("country"), str) or not re.fullmatch(r"[A-Z]{2}", data["country"]):
        raise Broken("it names no country")
    links = data.get("links", [])
    if not isinstance(links, list) or len(links) > LINKS or not all(diary.outside(x) for x in links):
        raise Broken(f"links are at most {LINKS} addresses that begin with https://")
    return {"country": data["country"], **{k: _line(data.get(k, ""), most, "the idea", empty=k != "name") for k, most in IDEA.items()}, "links": links}


def _only(d, known, where):
    if extra := sorted(d.keys() - known):
        raise Broken(f"{where} has something in it that no site writes: {_shown(extra[0])}")


def _shown(text):
    """A stranger's word in a message: short, and without signs that do something."""
    return "".join(c for c in text if c.isprintable())[:30] or "?"


def _line(text, most, where, empty=False):
    if not isinstance(text, str) or len(text) > most:
        raise Broken(f"{where} has a text that is too long, or is no text")
    if any(unicodedata.category(c)[0] == "C" and c not in JOINERS for c in text):
        raise Broken(f"{where} has signs in it that can not be seen")
    text = " ".join(text.split())
    if not text and not empty:
        raise Broken(f"{where} has an empty text")
    return text


def _number(v, high, where, low=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not (-high if low is None else low) <= v <= high:
        raise Broken(f"{where} has a number that can not be")
    return v


def _what(change):
    return json.dumps({k: v for k, v in change.items() if k != "note"}, sort_keys=True, ensure_ascii=False)


def key(change):
    """What a change is known by: the same change in a later file is not asked again. The whole sum, since a short
    one can be met on purpose, and the answer would go to another change."""
    return hashlib.sha256(_what(change).encode("utf-8", "replace")).hexdigest()

