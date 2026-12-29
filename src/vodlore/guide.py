"""Sights out of Wikivoyage, the free travel guide (D-184, DESIGN section 28).

`guide.tsv.gz` is a shortened copy of it under the same licence, CC BY-SA 4.0, made by `scripts/guide.py`.
A page of a country shows a few of them for each town where a stream was, always as what they are: out
of a guide and not out of the streams. On the desk the whole list can be looked through for ideas.
Nothing asks the guide itself, neither here nor in the browser of a visitor."""

import functools
import gzip
import math
from collections import defaultdict, namedtuple
from pathlib import Path
from urllib.parse import quote

from . import sights, takeout
from .tokenizer import fold

LIST = Path(__file__).with_name("guide.tsv.gz")
NEAR = 8.0                      # km from the middle of a town
OF_A_TOWN = 3
FOUND = 30                      # answers on the desk
ARTICLE = "https://en.wikivoyage.org/wiki/"
# in the name of so many sights that it does not say which one
KINDS = frozenset("abbey avenue basilica beach botanical bridge building castle cathedral center central centre chapel church fortress fountain gallery garden gardens grand great house island lighthouse market memorial monastery monument mosque mountain museum national natural palace plaza river royal shrine square station statue street temple theater theatre tower university valley village waterfall waterfalls".split())
Sight = namedtuple("Sight", "country lat lon weight name what article")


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


def _own(name, town):
    """The words of a name that no other sight of the town has: "Akershus" of "Akershus Castle and Fortress"."""
    return {w for w in sights.key(name).split() if len(w) > 4} - KINDS - set(sights.key(town).split())


def _km(lat, lon, s):
    return math.hypot(s.lat - lat, (s.lon - lon) * math.cos(math.radians(lat))) * 111.2


def of_towns(code, towns, seen, blocked=()):
    """[[sight, ...]] for each town {"name", "at"}: the best few near it. A sight that is in `seen` (names) is
    left out, one between two towns stands at the nearer, and one with a word that never appears nowhere."""
    seen = list(seen)
    keys, out, near = {sights.key(n) for n in seen}, [[] for _ in towns], defaultdict(list)
    for s in _all().get(code, ()) if towns else ():
        far, n = min((_km(*t["at"], s), i) for i, t in enumerate(towns))
        if far <= NEAR:
            near[n].append((s.article.split("/")[0] != towns[n]["name"], s))
    for n, some in near.items():
        words = set().union(*(_own(x, towns[n]["name"]) for x in seen))
        for _, s in sorted(some, key=lambda x: (-x[1].weight, x[0], x[1].name)):
            key = sights.key(s.name)
            if len(out[n]) < OF_A_TOWN and not any(key in k or k in key for k in keys) and not words & _own(s.name, towns[n]["name"]) and takeout.clean(f"{s.name}. {s.what}", blocked) == f"{s.name}. {s.what}":
                keys.add(key)
                out[n].append(s)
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

