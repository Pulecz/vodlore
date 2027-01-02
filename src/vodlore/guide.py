"""Sights out of Wikivoyage, the free travel guide (D-184, DESIGN section 28).

`guide.tsv.gz` is a shortened copy of it under the same licence, CC BY-SA 4.0, made by `scripts/guide.py`.
A page of a country shows a few of them for each town where a stream was, always as what they are: out
of a guide and not out of the streams. On the desk the whole list can be looked through for ideas.
Nothing asks the guide itself, neither here nor in the browser of a visitor."""

import functools
import gzip
import math
import re
from collections import defaultdict, namedtuple
from pathlib import Path
from urllib.parse import quote

from . import sights, takeout
from .tokenizer import fold

LIST = Path(__file__).with_name("guide.tsv.gz")
TOLD = Path(__file__).with_name("guide-about.tsv.gz")
NEAR = 8.0                      # km from the middle of a town
OF_A_TOWN = 3
NAMED, SPELLED = 30.0, 5.0        # km: an article of the same name, and one whose first words name the town
FOUND = 30                      # answers on the desk
ARTICLE = "https://en.wikivoyage.org/wiki/"
# in the name of so many sights that it does not say which one
KINDS = frozenset("abbey avenue basilica beach botanical bridge building castle cathedral center central centre chapel church fortress fountain gallery garden gardens grand great house island lighthouse market memorial monastery monument mosque mountain museum national natural palace plaza river royal shrine square station statue street temple theater theatre tower university valley village waterfall waterfalls".split())
Sight = namedtuple("Sight", "country lat lon weight name what article")
About = namedtuple("About", "country lat lon article picture what eat polite language hello thanks capital money languages", defaults=("",) * 7)


@functools.lru_cache(maxsize=1)
def _all():
    out = defaultdict(list)
    with gzip.open(LIST, "rt", encoding="utf-8") as f:
        for line in f:
            if line[2:3] == "\t":
                code, lat, lon, weight, name, what, article = line.rstrip("\n").split("\t")
                out[code].append(Sight(code, float(lat), float(lon), int(weight), name, what, article))
    return out


@functools.lru_cache(maxsize=1)
def stamp():
    """The line that says which month the list is of."""
    with gzip.open(LIST, "rt", encoding="utf-8") as f:
        return f.readline().strip("# \n")


# --- what it says about a town and a country (D-259) ----------------------------------------

@functools.lru_cache(maxsize=1)
def _told():
    """{code: (the country's own About or None, [About of a town, ...])}."""
    lands, towns = {}, defaultdict(list)
    with gzip.open(TOLD, "rt", encoding="utf-8") as f:
        for line in f:
            if line[2:3] == "\t":
                code, lat, lon, *rest = line.rstrip("\n").split("\t")
                if lat:
                    towns[code].append(About(code, float(lat), float(lon), *rest))
                else:
                    lands[code] = About(code, None, None, *rest)
    return lands, towns


def about_country(code):
    return _told()[0].get(code)


def about_town(code, name, at):
    """The article of a town, or None: the nearest of that name, else one close by whose first words name it, for a
    guide in English calls Koeln Cologne."""
    word, best = fold(name).removesuffix(" city"), []
    for a in _told()[1].get(code, ()):
        far = _km(*at, a)
        if far > NAMED:
            continue
        own = fold(a.article.split(" (")[0]).removesuffix(" city")
        if own == word:
            best.append(("(" in a.article, far, a))       # "Valencia" before "Valencia (province)"
        elif far <= SPELLED and re.search(rf"(?<!\w){re.escape(word)}(?!\w)", fold(a.what[:90])):
            best.append((2, far, a))
    return min(best, key=lambda x: x[:2])[2] if best else None


def _own(name, town):
    """The words of a name that no other sight of the town has: "Akershus" of "Akershus Castle and Fortress"."""
    return {w for w in sights.key(name).split() if len(w) > 4} - KINDS - set(sights.key(town).split())


def _km(lat, lon, s):
    return math.hypot(s.lat - lat, (s.lon - lon) * math.cos(math.radians(lat))) * 111.2


def sights_of(code, towns, places, blocked=(), thought=()):
    """[[(sight, visit or None), ...]] for each town {"name", "at"}: first the best few that somebody stood at on a
    stream, with the visit [video, second, ...] that `places` ({name, town, v}) knows, then the best few of the others.
    A sight between two towns stands at the nearer one, one that is an idea already (`thought`, names) with the ideas,
    and one with a word that never appears nowhere."""
    out, near = [[] for _ in towns], defaultdict(list)
    for s in _all().get(code, ()) if towns else ():
        far, n = min((_km(*t["at"], s), i) for i, t in enumerate(towns))
        if far <= NEAR:
            near[n].append(s)
    for n, some in near.items():
        here = [(sights.key(p["name"]), p) for p in places if p.get("town") == n]
        been, others, named = [], [], [*(p["name"] for _, p in here), *thought]
        words = set().union(*(_own(x, towns[n]["name"]) for x in named))
        for s in sorted(some, key=lambda s: (-s.weight, s.article.split("/")[0] != towns[n]["name"], s.name)):
            key = sights.key(s.name)
            if len(key) < 5 or takeout.clean(f"{s.name}. {s.what}", blocked) != f"{s.name}. {s.what}" or any(key == sights.key(x.name) for x, _ in been + others):
                continue
            visit = next((p["v"][0] for k, p in here if f" {key} " in f" {k} " or len(k) > 9 and " " in k and f" {k} " in f" {key} "), None)
            if visit:
                been.append((s, visit))
            elif len(others) < OF_A_TOWN and not words & _own(s.name, towns[n]["name"]):          # it may be the same one
                others.append((s, None))
        out[n] = been[:2 * OF_A_TOWN] + others
    return out


def link(s):
    return ARTICLE + quote(s.article.replace(" ", "_"), safe="/()',")


def find(text, code=None):
    """The sights somebody can mean who types this, the best first: every word stands in the name, the
    article or the sentence, and one in the name or the article counts more."""
    words = fold(text).split()
    if not words and not code:
        return []
    out = []
    for s in _all().get(code, ()) if code else (s for some in _all().values() for s in some):
        head = fold(f"{s.name} {s.article}")
        first = sum(w in head for w in words)
        if first == len(words) or all(w in head or w in fold(s.what) for w in words):
            out.append((-first, -s.weight, s.name, s))
    return [x[3] for x in sorted(out)[:FOUND]]

