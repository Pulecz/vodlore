"""One photo for each town and country where a stream was, out of Wikimedia Commons (D-259).

The travel guide names it; Commons says who took it and under which licence, and a photo without either is not
taken. Each is fetched once and lies in `data/guide/`, with what is known about it in `photos.json`; so no visitor's
browser asks Wikimedia. A photo that Commons no longer has is written down as none and never asked for again."""

import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import guide, ui
from .live import Straight

DIR = Path("data") / "guide"
FILE = DIR / "photos.json"
API = "https://commons.wikimedia.org/w/api.php"
FROM = ("https://thumb.wikimedia.org/", "https://upload.wikimedia.org/")
WIDE = 500                       # pixels, one of the sizes that Wikimedia keeps ready
MOST = 600_000                   # bytes of one photo
AT_ONCE = 50                     # names in one question
PAUSE = 0.5                      # seconds between two photos; faster, and Wikimedia answers "too many requests"
LONG = 90                        # seconds at most that it may ask to wait
# "Public domain" on Commons often means free in the USA only, so that word alone is not enough.
FREE = re.compile(r"CC0|CC BY(-SA)? (\d\.\d)( [a-z]{2,4})?")
OURS = re.compile(r"[0-9a-f]{16}\.jpg")      # the names we give; no path, whatever a file from elsewhere says
PAGE = "https://commons.wikimedia.org/wiki/File:"
A_RUN = 100                      # photos of one `update`; `vodlore pictures` gets all
NAME = {"User-Agent": "photo-list/1.0"}


def known(root):
    """{the name at Commons: {file, w, h, by, licence, url, page}, or None for one that can not be had}."""
    try:
        found = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        return {k: v for k, v in found.items() if v is None or OURS.fullmatch(v["file"]) and (Path(root) / DIR / v["file"]).is_file()}      # one that is gone is fetched again
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return {}


def _text(value):
    text = " ".join(html.unescape(re.sub(r"<[^<>]*>", " ", value or "")).split())
    return re.sub(r"^User: ?|\(WT-(shared|en)\) ?| at (wts|English) wikivoyage$", "", text, flags=re.IGNORECASE).strip()


def _ask(names):
    """{name: what Commons says about it} for at most AT_ONCE names."""
    q = {"action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo", "iiprop": "url|extmetadata|mime", "iiurlwidth": WIDE,
         "iiextmetadatafilter": "Artist|LicenseShortName", "titles": "|".join(f"File:{n}" for n in names)}
    with urllib.request.build_opener(Straight).open(urllib.request.Request(API, urllib.parse.urlencode(q).encode(), NAME), timeout=30) as r:
        said = json.loads(r.read(4 << 20))["query"]
    other = {x["to"]: x["from"] for x in said.get("normalized", ())}
    out = {}
    for page in said.get("pages", ()):
        info, name = (page.get("imageinfo") or [None])[0], other.get(page["title"], page["title"]).removeprefix("File:")
        out[name] = info and _checked(info)
    return out


def _checked(info):
    more = {k: _text(v.get("value")) for k, v in (info.get("extmetadata") or {}).items() if isinstance(v.get("value"), str)}
    by, free = more.get("Artist", ""), FREE.fullmatch(more.get("LicenseShortName", ""))
    if not free or not (by or free[0] == "CC0") or info.get("mime") != "image/jpeg" or not str(info.get("thumburl", "")).startswith(FROM) or not str(info.get("descriptionurl", "")).startswith(PAGE):
        return None
    text = "publicdomain/zero/1.0/" if free[0] == "CC0" else f"licenses/by{(free[1] or '').lower()}/{free[2]}/" + (f"{free[3].strip()}/" if free[3] else "")
    return {"from": info["thumburl"].split("?")[0], "w": info["thumbwidth"], "h": info["thumbheight"], "by": by if len(by) <= 80 else by[:77].rsplit(" ", 1)[0] + "...", "licence": free[0],
            "url": f"https://creativecommons.org/{text}", "page": info["descriptionurl"]}


def _get(address):
    """The bytes of a photo; asked once more when Wikimedia says how long to wait."""
    ask = urllib.request.Request(address, headers=NAME)
    for again in (True, False):
        try:
            with urllib.request.build_opener(Straight).open(ask, timeout=30) as r:
                return r.read(MOST + 1)
        except urllib.error.HTTPError as e:
            said = e.headers.get("Retry-After", "")
            if e.code != 429 or not again or not said.isdecimal() or int(said) > LONG:
                raise
            time.sleep(int(said) + 1)


def wanted(visited):
    """The names of the photos of where somebody was; `visited` = places.build."""
    lands = [guide.about_country(c[0]) for c in visited["countries"] if c[4]]
    return [a.picture for a in (*lands, *(guide.about_town(t[0], t[1], t[2:4]) for t in visited.get("towns", ()))) if a and a.picture]


def _keep(root, have):
    tmp = Path(root) / f"{FILE}.part"
    tmp.write_text(json.dumps(have, indent=0, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(Path(root) / FILE)


def fetch(root, names, limit=None):
    """Get the photos that are missing, `limit` at most. False when no answer came; the next run goes on."""
    have, folder = known(root), Path(root) / DIR
    todo = [n for n in dict.fromkeys(names) if n and "|" not in n and n not in have]
    if not todo:
        print("photos of the towns: none missing")
        return True
    later, todo = len(todo[limit or len(todo):]), todo[:limit]
    folder.mkdir(parents=True, exist_ok=True)
    got, good = 0, True
    try:
        for i in range(0, len(todo), AT_ONCE):
            for name, about in _ask(todo[i:i + AT_ONCE]).items():
                if about:
                    data = _get(about.pop("from"))
                    file = f"{hashlib.sha256(name.encode()).hexdigest()[:16]}.jpg"
                    about = {"file": file} | about if len(data) <= MOST and data[:3] == b"\xff\xd8\xff" else None
                    if about:
                        (folder / file).write_bytes(data)
                        got += 1
                    time.sleep(PAUSE)
                have[name] = about
            _keep(root, have)                    # a run that is stopped loses at most these few
    except (OSError, ValueError, KeyError) as e:
        ui.warn(f"photos of the towns: {e}. The rest comes with the next run")
        good = False
    _keep(root, have)
    none = sum(have.get(n, 1) is None for n in todo)
    print(f"photos of the towns: {got} new, {none} that may not be shown" + (f", {later} for the next run" if later else ""))
    return good
