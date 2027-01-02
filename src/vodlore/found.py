"""Trips that nobody marked (D-283): found from the titles, the dates and the countries of the streams.

Two things make a trip. A series says so itself: the same event ("cycle tour", "...thon", "road trip") stands in the
titles of several days in a row. A stay is some days in a row in a country that is not home.

What is found is written once into data/diary/found.toml, with the address of its page, and from then on the
file is the truth: a country that somebody corrects later moves no trip under a link that people have shared.
"""

import datetime
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import NamedTuple

from . import diary, geo, places, takeout, ui
from .diary import Broken
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import fold

FILE = diary.DIR / "found.toml"
FIRST = "# Trips that were found in the streams: \"Trips that nobody marked\" in the manual. `no = true` takes one off the site; a deleted block is found again."
KNOWN = {"trip": {"slug", "from", "to", "country", "title", "ko", "checked", "no"}}
HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")      # a name in these letters is for the pages in Korean
SLUG_RE = re.compile(r"[a-z0-9-]{1,64}")
FEWEST = 3              # days with a stream, or it is an outing
PAUSE, QUIET = 4, 6     # days without a stream inside a series, and inside a stay
NAMED = 0.6             # of the streams between its first and last day carry the name of a series
LONG = 42               # days; a longer stay is where somebody lives for a while, and falls into its towns
EVENT_RE = re.compile(r"(?:(?P<thon>[a-z]{2,}a?thon)\d*|(?P<noun>trip|tour|adventure|race|anniversary|expedition|marathon|cruise|safari|pilgrimage|festival))s?")
NUMBER_RE = re.compile(r"[\W\d_]+")
DAY_RE = re.compile(r"\bday\s*(\d{1,3})\b", re.I)
DROP_RE = re.compile(r"\[?\s*part\s*\d+\s*\]?|\bday\s*\d+\b|\b(?:19|20)\d\d[ .-]\d\d[ .-]\d\d\b", re.I)
PALE = set("the a an my our this that new last first next day on in of to for and with is last final back from at we i her his big long little short best "
           "another after before during end start begin beginning continue continues part".split())


class Stream(NamedTuple):
    id: int
    key: str
    date: datetime.date
    title: str
    codes: tuple


def streams(conn, limit=None):
    """Every stream with a date on which its place may be told, in order."""
    been = defaultdict(list)
    for vid, code in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
        been[vid].append(code)
    return [Stream(vid, key, datetime.date.fromisoformat(date), title or "", tuple(been[vid])) for vid, key, date, title in conn.execute(
        f"SELECT id, youtube_id, {EFF_DATE} d, {EFF_TITLE} FROM videos WHERE off_site=0 AND hidden=0 AND d IS NOT NULL ORDER BY d, stream_ts, id")
        if not limit or date <= limit]


def home(rows):
    """The country to which they come back most often; None when it is no more than any other."""
    back, last = Counter(), None
    for r in rows:
        for code in r.codes:
            if code != last:
                back[code] += 1
                last = code
    days = Counter(code for code, _ in {(code, r.date) for r in rows for code in r.codes})
    return max(back, key=lambda c: (back[c] * days[c], c), default=None)


def _events(title):
    """The names of events in a title: "subathon", "cycle tour"."""
    words = [w for w in NUMBER_RE.sub(" ", DROP_RE.sub(" ", fold(title))).split()]
    out = set()
    for i, w in enumerate(words):
        if not (m := EVENT_RE.fullmatch(w)):
            continue
        before = words[i - 1] if i and words[i - 1] not in PALE and len(words[i - 1]) > 1 else ""
        if m["thon"] and m["thon"] != "marathon":
            out.add(m["thon"])
        elif m["noun"] == "anniversary":
            out.add("anniversary")
        elif before:
            out.add(f"{before} {m['noun'] or m['thon']}")
    return out


def _runs(rows, pause):
    """Rows in order, parted where more than `pause` days lie between two."""
    out = []
    for r in rows:
        if out and (r.date - out[-1][-1].date).days <= pause:
            out[-1].append(r)
        else:
            out.append([r])
    return out


def _days(rows):
    return len({r.date for r in rows})


def series(rows):
    """[(name, its streams)]: of several names for the same days the one that most titles carry."""
    of, out = defaultdict(list), []
    for r in rows:
        for name in _events(r.title):
            of[name].append(r)
    for name, mine in of.items():
        for run in _runs(mine, PAUSE):
            if _days(run) < FEWEST:
                continue
            span = [r for r in rows if run[0].date <= r.date <= run[-1].date]
            if len(run) >= NAMED * len(span):
                out.append((name, span, len(run)))
    out.sort(key=lambda x: (-len(x[1]), -x[2], x[0]))
    kept, used = [], set()
    for name, span, _ in out:
        ids = {r.id for r in span}
        if not ids & used:
            kept.append((name, span))
            used |= ids
    return kept


def stays(rows, used, at_home, town):
    """[(country, its streams)]: days in a row outside of home that no series has. A day on which a border was
    crossed belongs to the stay that it ends."""
    out, now = [], None
    for r in rows:
        if r.id in used:
            now = None                  # a series in the middle parts a stay, or two trips would have the same days
            continue
        if not r.codes:
            continue
        codes = [c for c in r.codes if c != at_home]
        if now and now[0] in r.codes and (r.date - now[1][-1].date).days <= QUIET:
            now[1].append(r)
            continue
        now = (codes[0], [r]) if codes else None
        if now:
            out.append(now)
    return [(code, piece) for code, mine in out for piece in _pieces(mine, town)]      # a short one may belong to what lies beside it


def _pieces(mine, town):
    """A long stay in its towns: a piece begins with the third day in a row in another town than the one before."""
    if (mine[-1].date - mine[0].date).days < LONG:
        return [mine]
    runs = []
    for r in mine:
        here = town.get(r.id, ())
        if runs and (not here or runs[-1][0] in here):
            runs[-1][1].append(r)
        else:
            runs.append([here[0] if here else None, [r]])
    out = []
    for name, run in runs:
        if out and (name in (None, out[-1][0]) or _days(run) < FEWEST or _days(out[-1][1]) < FEWEST):
            out[-1][1] += run
            out[-1][0] = name if _days(run) >= FEWEST and name else out[-1][0]
        else:
            out.append([name, run])
    return [run for _, run in out]


def _began(rows, last):
    """The day before day 1, as the titles count: "DAY 14" on the 25th began on the 11th. None without such a title."""
    told = [r.date - datetime.timedelta(days=int(m[1])) for r in rows if (m := DAY_RE.search(r.title))]
    return told[-1 if last else 0] if told else None


def _joined(out):
    """A trip that goes on counting its days behind a border is one trip, and so are a series and the day or two before or
    after it in the same country."""
    joined = []
    for t in sorted(out, key=lambda t: t["rows"][0].date):
        if joined and (t["rows"][0].date - joined[-1]["rows"][-1].date).days <= QUIET:
            a, b = _began(joined[-1]["rows"], True), _began(t["rows"], False)
            one = joined[-1]
            beside = (one["name"] or t["name"]) and min(_days(one["rows"]), _days(t["rows"])) < FEWEST and set(one["rows"][-1].codes) & set(t["rows"][0].codes)
            if beside or a and b and abs((a - b).days) <= 1:
                one["rows"] = one["rows"] + t["rows"]
                one["name"] = one["name"] or t["name"]
                continue
        joined.append(t)
    return joined


def find(conn, limit=None, marked=()):
    """Every trip as {"name", "code", "rows", "codes"}, oldest first. `marked`: the streams of the trips that somebody made.
    What may still go on is none yet."""
    rows, marked, town = streams(conn, limit), set(marked), defaultdict(list)
    if not rows:
        return []
    for vid, name in conn.execute("SELECT video_id, name FROM towns ORDER BY name"):
        town[vid].append(name)
    named = series(rows)
    used = {r.id for _, mine in named for r in mine}
    out = [{"name": name, "code": None, "rows": mine} for name, mine in named]
    out += [{"name": None, "code": code, "rows": mine} for code, mine in stays(rows, used | marked, home(rows), town)]
    end = datetime.date.fromisoformat(limit) if limit else rows[-1].date
    found = []
    for t in _joined(out):
        mine = [r for r in t["rows"] if r.id not in marked]
        if len(mine) * 2 <= len(t["rows"]) or _days(mine) < FEWEST or (end - mine[-1].date).days <= QUIET:
            continue
        seen = Counter(c for r in mine for c in r.codes)
        found.append(t | {"rows": mine, "codes": list(dict.fromkeys(c for r in mine for c in r.codes if seen[c] > 1 or len(seen) == 1))})
    return sorted(found, key=lambda t: (t["rows"][0].date, t["rows"][0].id))


def journeys(conn, waiting=()):
    """[[first day, last day, days with a stream, countries]]: the times away from home, each between two streams at home."""
    rows = [r for r in streams(conn) if r.codes and r.id not in waiting]
    at_home, out, now = home(rows), [], []
    for r in rows:
        if now and at_home in r.codes:
            out.append(now)
            now = []
        if set(r.codes) != {at_home}:
            now.append(r)
    return [[str(j[0].date), str(j[-1].date), _days(j), len({c for r in j for c in r.codes if c != at_home})] for j in [*out, now] if j]


# --- the file ------------------------------------------------------------------------------

def read(root):
    """[the block of each trip], in the order of the file. Raises Broken."""
    return _checked(diary.blocks(Path(root) / FILE, KNOWN))


def parse(text):
    return _checked(diary.sections(text, KNOWN))


def _checked(blocks):
    out, slugs = [], set()
    for _, i, b in blocks:
        where = f"trip {i}"
        if not isinstance(b.get("slug"), str) or not SLUG_RE.fullmatch(b["slug"]):
            raise Broken(f"{where}: slug is the address of its page, small letters, digits and hyphens, got {b.get("slug")!r}")
        if b["slug"] in slugs:
            raise Broken(f"{where}: slug {b["slug"]!r} is there twice")
        slugs.add(b["slug"])
        try:
            first, last = (datetime.date.fromisoformat(b.get(k, "")) for k in ("from", "to"))
        except (TypeError, ValueError):
            raise Broken(f"{where}: from and to are days like \"2024-03-01\"")
        if last < first:
            raise Broken(f"{where}: it ends before it begins")
        for k in ("title", "ko"):
            if not isinstance(b.get(k, ""), str):
                raise Broken(f"{where}: {k} is text in quotes")
        for k in ("checked", "no"):
            if not isinstance(b.get(k, False), bool):
                raise Broken(f"{where}: {k} is true or false")
        if "country" in b and b["country"] not in places.world():
            raise Broken(f"{where}: country is a code of two letters that the list has, got {b["country"]!r}")
        if not b.get("title") and "country" not in b:
            raise Broken(f"{where}: it needs a title or a country")
        out.append(b)
    return out


def judged(b, said):
    """The block of a trip after somebody looked at it. `said`: {"is": it is a trip, "first", "last", "title": a new name or ""}."""
    out = {k: v for k, v in b.items() if k not in ("checked", "no")}
    if not said["is"]:
        return out | {"no": True}
    name = {"ko" if HANGUL_RE.search(said["title"]) else "title": said["title"]} if said["title"] else {}
    return out | name | {"from": said["first"], "to": said["last"], "checked": True}


def title_of(b):
    """What a trip is called in English: as somebody named it, or "Norway, August 2024"."""
    return b.get("title") or f"{places.world()[b["country"]][0]}, {datetime.date.fromisoformat(b["from"]):%B %Y}"


def members(conn, b, marked=()):
    """[{"youtube_id", "day", "part"}] as a file of a trip has them: every stream between its two days."""
    by_day = defaultdict(list)
    for vid, key, date in conn.execute(f"SELECT id, youtube_id, {EFF_DATE} d FROM videos WHERE off_site=0 AND d BETWEEN ? AND ? ORDER BY d, stream_ts, id", (b["from"], b["to"])):
        if vid not in marked:
            by_day[date].append(key)
    first = datetime.date.fromisoformat(b["from"])
    return [{"youtube_id": key, "day": (datetime.date.fromisoformat(date) - first).days + 1} | ({"part": n} if len(keys) > 1 else {})
            for date, keys in by_day.items() for n, key in enumerate(keys, 1)]


def note(conn, cfg, root):
    """Write down every trip that the file does not have yet. Returns how many."""
    if cfg.site.get("found_trips") is False:
        return 0
    try:
        have = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - no trip is looked for")
        return 0
    blocked = takeout.blocked_of(conn)
    marked = {v for (v,) in conn.execute("SELECT video_id FROM video_collections JOIN collections c ON c.id=collection_id WHERE c.kind='trip' AND c.found=0")}
    spans, slugs, lines = [(b["from"], b["to"]) for b in have], {b["slug"] for b in have} | {s for (s,) in conn.execute("SELECT slug FROM collections")}, []
    for t in find(conn, geo.hold_limit(cfg), marked):
        first, last = str(t["rows"][0].date), str(t["rows"][-1].date)
        if any(a <= last and first <= b for a, b in spans):
            continue
        code = t["code"] or (t["codes"] or [None])[0]
        if not code:
            continue
        stem = re.sub(r"[^a-z0-9]+", "-", fold(t["name"] or places.world()[code][0])).strip("-")[:40] + f"-{first[:7]}"
        slug = next(s for s in (stem, *(f"{stem}-{n}" for n in range(2, 99))) if s not in slugs)
        slugs.add(slug)
        lines += ["", "[[trip]]", f"slug = {diary.quoted(slug)}", f"from = {diary.quoted(first)}", f"to = {diary.quoted(last)}", f"country = {diary.quoted(code)}"]
        if t["name"]:
            lines.append(f"title = {diary.quoted(_written(takeout.clean(t["name"], blocked) or "Trip") + f", {t["rows"][0].date:%B %Y}")}")
    if lines:
        diary.append(Path(root) / FILE, FIRST, lines)
    return lines.count("[[trip]]")


def _written(name):
    return name[0].upper() + name[1:]
