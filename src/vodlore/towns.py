"""In which towns a stream was (D-164, DESIGN section 28): proposed here, confirmed on the desk.

`data/diary/towns.toml` is the truth, and only what stands there reaches the site:

    [[town]]
    name = "Bergen"
    country = "NO"
    at = [60.39, 5.32]
    videos = ["<youtube id>", ...]
    from = "vodfrogs"          # said by this list and by nobody here (D-228): it opens no minute about a hotel

The country of a stream is known before its towns are looked for. So only the towns of that country
count, and "Nice" is a town in France and a word everywhere else. Titles and the names of chapters
propose; talk alone never does, because people talk most about where they are not. A small town
needs another one near by on the same days, since every second village is called like a thing."""

import datetime
import functools
import gzip
import math
import re
from collections import Counter, defaultdict, namedtuple
from pathlib import Path

from . import diary, geo, places, ui
from .diary import Broken
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import tokenize

FILE = diary.DIR / "towns.toml"
FIRST = "# Towns of the streams: \"Towns\" in the manual. Delete a line to undo it."
KNOWN = {"town": {"name", "country", "at", "videos", "from"}}
LIST = Path(__file__).with_name("towns.tsv.gz")
SHORT = 4                       # letters: a shorter name is a word somewhere, unless its letters are not Latin ones
SMALL = 15_000                  # people: a smaller town needs help
TITLE, CHAPTER, CHAPTERS = 45.0, 20.0, 60.0      # what a title and each chapter count, and all chapters together
SURE = 35.0                     # from here on 88 of 100 were right (spike S11), below it 46: only the first are ticked beforehand
TALK = 10.0                     # what is added when it is said as well, more often than usual
HELP, HELP_MOST = 15.0, 30.0    # what near towns must add to a small one, and add at most
REACH, AROUND = 25.0, 1         # km and days within which two towns speak for each other
GOAL_DAYS, GOAL = 4, 4          # "[ride to X]" in the titles of so many days, among so many before and after
COMMON, MORE, RARE = 4e-6, 3.0, 20.0     # of all words elsewhere; so many times as often at home: a name, and nothing but a name
MOST = 4                        # towns of one stream
Town = namedtuple("Town", "name lat lon people")


# --- the list ------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _lines():
    out = defaultdict(list)
    with gzip.open(LIST, "rt", encoding="utf-8") as f:
        for line in f:
            if line[2:3] == "\t":
                out[line[:2]].append(line)
    return out


@functools.lru_cache(maxsize=64)
def of_country(code):
    """({(word, ...): [Town, ...]} of every name in that country, the largest first, {first word: lengths});
    a name that is too short to be looked for in a text is only in the first."""
    names, first = defaultdict(list), defaultdict(set)
    for line in _lines().get(code, ()):
        _, name, lat, lon, people, others = line.rstrip("\n").split("\t")
        town = Town(name, float(lat), float(lon), int(people))
        for key in {tuple(tokenize(x)) for x in (name, *others.split("|")) if x}:
            if key:
                names[key].append(town)
                if len("".join(key)) >= SHORT or ord(key[0][0]) > 0x2E80:
                    first[key[0]].add(len(key))
    return dict(names), {w: sorted(n, reverse=True) for w, n in first.items()}


def named(code, name):
    """The towns that somebody can mean who types this name, the largest first."""
    return of_country(code)[0].get(tuple(tokenize(name)), []) if name.strip() else []


def in_text(code, text):
    """The names of towns of that country in a text, as keys, the longest first where two fit."""
    names, first = of_country(code)
    words, out, i = list(tokenize(text or "")), [], 0
    while i < len(words):
        n = next((n for n in first.get(words[i], ()) if tuple(words[i:i + n]) in names), 0)
        if n:
            out.append(tuple(words[i:i + n]))
        i += n or 1
    return out


# --- what is proposed ------------------------------------------------------------------------

class Finder:
    """Proposes for the streams of one archive. `codes` {video id: [codes]}: where each stream was,
    as far as it is known or proposed."""

    def __init__(self, conn, codes):
        self.conn, self.codes = conn, codes
        self.about = {v: (d, t or "") for v, d, t in conn.execute(f"SELECT id, {EFF_DATE}, {EFF_TITLE} FROM videos WHERE off_site=0")}
        self.by_day = defaultdict(list)
        for v, (d, _) in self.about.items():
            self.by_day[d].append(v)
        self.size = dict(conn.execute("SELECT video_id, n_tokens FROM tokens"))
        self.inside = Counter()
        for v, cs in codes.items():
            for c in cs:
                self.inside[c] += self.size.get(v, 0)
        self.total = sum(self.size.values())
        self.seen, self.words, self.rates = {}, {}, {}

    def _counts(self, word):
        """{video id: how often it is said there}"""
        if word not in self.words:
            self.words[word] = dict(self.conn.execute("SELECT p.video_id, p.n FROM words w JOIN postings p ON p.word_id=w.id WHERE w.word=?", (word,)))
        return self.words[word]

    def _rates(self, code, word):
        """How much of all that is said is this word, in streams of that country and in the others."""
        if (code, word) not in self.rates:
            counts = self._counts(word)
            here = sum(n for v, n in counts.items() if code in self.codes.get(v, ()))
            self.rates[code, word] = here / (self.inside[code] or 1), (sum(counts.values()) - here) / (self.total - self.inside[code] or 1)
        return self.rates[code, word]

    def _near_days(self, vid, most):
        if not (day := self.about[vid][0]):
            return [vid]
        d = datetime.date.fromisoformat(day)
        return [v for k in range(-most, most + 1) for v in self.by_day.get((d + datetime.timedelta(days=k)).isoformat(), ())]

    def _goal(self, vid, code, key):
        """Whether it is where a trip goes: "to X, day 7" or "[ride to X]", and in the titles of the days around, too."""
        title, name = self.about[vid][1], " ".join(key)
        inside = " ".join(w for part in re.findall(r"[\[(](.*?)[\])]", title) for w in tokenize(part))
        if f"to {name}" not in " ".join(tokenize(title)) and name not in inside:
            return False
        return len({self.about[v][0] for v in self._near_days(vid, GOAL_DAYS) if key in in_text(code, self.about[v][1])}) >= GOAL

    def _named(self, vid):
        """[(code, key, what it counts, its sources {"title": text} or {"chapter": (second, text)}, whether nothing else is meant)]
        of one stream alone."""
        if vid in self.seen:
            return self.seen[vid]
        out = []
        chapters = self.conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY seq", (vid,)).fetchall()
        for code in self.codes.get(vid, ()):
            weight, source, country = Counter(), defaultdict(dict), tuple(tokenize(places.world()[code][0]))
            for key in dict.fromkeys(in_text(code, self.about[vid][1])):
                if not self._goal(vid, code, key):
                    weight[key] += TITLE
                    source[key]["title"] = self.about[vid][1]
            by_chapter = Counter()
            for t, title in chapters:
                for key in in_text(code, title):
                    by_chapter[key] += 1
                    source[key].setdefault("chapter", (int(t), title))
            for key, n in by_chapter.items():
                weight[key] += min(CHAPTERS, CHAPTER * n)
            for key, w in weight.items():
                home, away = self._rates(code, key[0]) if len(key) == 1 else (0, 0)
                if key == country or away > COMMON and home < MORE * away:
                    continue                                       # a word of the language
                said = min(self._counts(x).get(vid, 0) for x in key)
                loud = said > 1 and said > math.e * (away * self.size.get(vid, 0) + 0.5) / 2
                only = len(key) > 1 or home > RARE * max(away, 1e-7)
                out.append((code, key, w + (TALK if loud else 0), source[key], only and loud))
        self.seen[vid] = out
        return out

    def of(self, vid):
        """[(what it counts, code, Town, its sources)] of one stream, the best first; none of a hidden one."""
        if vid not in self.about:
            return []
        around = [(min(w, TITLE), of_country(code)[0][key], v) for v in self._near_days(vid, AROUND) for code, key, w, _, _ in self._named(v)]
        around = [(w, some, v) for w, some, v in around if some[0].people >= SMALL]
        rated = []
        for code, key, w, source, only in self._named(vid):
            some, each = of_country(code)[0][key], []
            for town in some:
                near = sum(w2 * max(math.exp(-_km(town, o) / REACH) for o in others) for w2, others, v in around if not (others is some and v == vid))
                if town.people >= SMALL or near >= HELP or only:
                    each.append((near, town.people, town))
            if each:
                near, _, town = max(each)
                rated.append((near, w + min(HELP_MOST, near), code, town, source))
        held, out = any(near >= HELP for near, *_ in rated), {}
        for near, points, code, town, source in rated:
            if near < HELP and held and "title" not in source and points <= CHAPTER:
                continue                                           # alone, while the others lie together
            if town not in out or out[town][0] < points:
                out[town] = (round(points, 1), code, town, source)
        return sorted(out.values(), key=lambda x: (-x[0], x[2].name))[:MOST]


def _km(a, b):
    return geo._haversine_km((a.lon, a.lat), (b.lon, b.lat))


# --- the file ----------------------------------------------------------------------------------

def parse(text):
    """[{name, country, at: (lat, lon), videos}] of the file; raises Broken."""
    out = []
    for _, i, b in diary.sections(text, KNOWN):
        where, name, at, ids = f"town {i}", b.get("name"), b.get("at"), b.get("videos")
        if not isinstance(name, str) or not name.strip():
            raise Broken(f"{where}: name is the name of the town")
        try:
            code = places._check_code(b.get("country"))
        except Broken as e:
            raise Broken(f"{where}: {e}")
        if not (isinstance(at, list) and len(at) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in at) and abs(at[0]) <= 90 and abs(at[1]) <= 180):
            raise Broken(f"{where}: at is [latitude, longitude], like [60.39, 5.32]")
        if not isinstance(ids, list) or not all(isinstance(y, str) and diary.KEY_RE.fullmatch(y) for y in ids):
            raise Broken(f"{where}: videos must be a list of 11-letter youtube ids")
        if not isinstance(b.get("from", ""), str):
            raise Broken(f"{where}: from is the name of a list")
        out.append({"name": name, "country": code, "at": tuple(at), "videos": ids, "from": b.get("from", "")})
    return out


def apply(conn, root):
    """Sync the table `towns` with the file. False for a broken file, which changes nothing."""
    path = Path(root) / FILE
    try:
        have = parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except (Broken, UnicodeDecodeError) as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the towns of the last good file are kept")
        return False
    ids = dict(conn.execute("SELECT youtube_id, id FROM videos"))
    rows = {(ids[y], t["country"], t["name"], *map(float, t["at"]), t["from"]) for t in have for y in t["videos"] if y in ids}
    rows = set({r[:3]: r for r in sorted(rows, key=lambda r: (not r[5], r))[::-1]}.values())     # one town of a stream stands once, and the word of a person first
    if rows != set(conn.execute("SELECT video_id, country, name, lat, lon, source FROM towns")):
        with conn:
            conn.execute("DELETE FROM towns")
            conn.executemany("INSERT INTO towns VALUES (?,?,?,?,?,?)", sorted(rows))
        print(f"towns: {len({r[1:3] for r in rows})} town(s) in {len({r[0] for r in rows})} stream(s)")
    return True


def block(name, code, at, videos, note, source=""):
    """The lines of one block; `videos` [(youtube id, the comment beside it)]."""
    return ["", f"[[town]]  # {places.world()[code][0]}; {datetime.date.today()}, {note}", f"name = {diary.quoted(name)}", f'country = "{code}"',
            f"at = [{at[0]:g}, {at[1]:g}]", *([f"from = {diary.quoted(source)}"] if source else []), "videos = [", *(f'  "{y}",' + (said and f"  # {said}") for y, said in videos), "]"]
