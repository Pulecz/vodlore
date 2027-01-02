"""Streams of which somebody said the country, and something says another one (D-285).

One press answers for a stay of weeks, and a stay has edges: the first days of it were often spent at the place
before. Nothing asked about such a stream again, because somebody had said yes to it, even when its own title names
another country. So what is checked is compared with the title and the chapters, always, and where they do not fit
the desk's page "Check" asks. A "no" is kept, and that question never comes again.

Six things make a doubt:
    title     the title names another country, and not the noted one
    flag      the title has the flag of a country that is not noted
    came      a chapter says that somebody arrived in another country, or in a town of the stay before or after
    new       the title or a chapter names a country in which nobody was so far, beside the noted one
    towns     the title and the chapters name towns of the stay before or after, and none of the noted country
    ahead     the title says that the noted country is still to come ("packing, tomorrow Norway")
"""

import datetime
import re
from collections import Counter, defaultdict

from . import checks, places, stays, towns
from .report import EFF_DATE, EFF_TITLE
from .tokenizer import fold

NEAR = 6                  # days to a stream of the other country
TOWNS = 2                 # different towns in the chapters; one is enough in a title
SHORT = 5                 # letters of a town's name
COMMON = 400              # a word that is said more often in the archive is a word first, and a town only by chance
# A country after one of these is not where the stream is.
AHEAD_RE = re.compile(r"\b(?:before|b4|until|till|tmr|tomorrow|next|soon|almost to|(?:going|go|fly|flying|heading|flight|prep|packing|ticket)(?: (?:to|for|into))?|(?:leave|leaving) (?:to|for))\W*(?:the )?$")
# Such a word also takes the weight from the name of another country in a title.
ABOUT_RE = re.compile(r"\b(?:to|for|vs|from|not in|banned from|my|some|making|trying|cooking?)\W*(?:the )?$")
THING_RE = re.compile(r"\W*(?:tmr|tomorrow|soon|trip|flight|vs|food|foods|expo|friends?|style|market|town|magnet|barbecue|bbq|sauna|challenge|dessert)\b")
OTHER_RE = re.compile(r"\bnew (?:jersey|mexico|england)\b|\b(?:china|korea|japan|india)[ -]?town\b|\blittle \w+\b|\bnorth korea\b|\binner mongolia\b")
WENT_RE = re.compile(r"arriv|reach|came |explor|welcome|stopp|pass|visit|tour|strol|train|ferry|bus|drive|cross|enter|walk|beach|castle|town|city|going|way to|off to")

CAME_RE = re.compile(r"\b(?:arrived|arriving|arrival|entering|crossing into|welcome to|(?:we(?:.ve)?|i(?:.ve)?) (?:reached|made it to))\b")


def _countries(text):
    """[(code, where its name begins and ends)] of the countries that a folded text names in words."""
    rx, names = places._name_re()
    return [(names[m[0]], m.start(), m.end()) for m in rx.finditer(OTHER_RE.sub(lambda m: "_" * len(m[0]), text)) if names[m[0]] not in stays.UNCLEAR]


def _towns(text, code, here, said):
    """The names of towns in `code` that a text names, and that no noted country has, too."""
    out = set()
    for key in towns.in_text(code, text):
        name = " ".join(key)
        if len(name) < SHORT or (len(key) == 1 and key[0] in said) or not re.search(rf"\b{re.escape(key[0][:1].upper())}", text):
            continue
        if not any(key in towns.of_country(c)[0] for c in here):
            out.add(name)
    return out


def key(yid, code):
    """The name of a doubt to which somebody said no."""
    return f"doubt:{yid}:{code or ''}"


def of(conn, left=()):
    """{video id: {code, how, t, text, have}} of the checked streams that something speaks against; `code` is None when
    only the noted country is doubtful. `left`: the keys that somebody said no to."""
    world, day = places.world(), datetime.date.fromisoformat
    rows = conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos WHERE off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY 4, 3, id").fetchall()
    have, kinds, on, transit = defaultdict(list), Counter(), defaultdict(set), defaultdict(set)
    for vid, code, kind in conn.execute("SELECT video_id, country, kind FROM visits ORDER BY country"):
        if kind == "stream":
            have[vid].append(code)
            kinds[code] += 1
        else:
            transit[vid].add(code)
    for vid, _, _, date in rows:
        on[day(date)].update(have.get(vid, ()))
    chapters = defaultdict(list)
    for vid, t, title in conn.execute("SELECT video_id, t, title FROM chapters ORDER BY video_id, t"):
        chapters[vid].append((int(t), title or ""))
    said = {w for (w,) in conn.execute("SELECT word FROM words WHERE total > ?", (COMMON,))}
    checked, left, out = checks.holding(conn, "countries"), set(left), {}
    for vid, yid, title, date in rows:
        if vid not in checked:
            continue
        here, text, found = have.get(vid, []), fold(title or ""), []
        known, named = {*here, *transit[vid]}, _countries(text)
        flags = [c for c in places.flags(title) if c in world]
        ahead = {c for c, a, _ in named if AHEAD_RE.search(text[:a])}
        about = {c for c, a, b in named if ABOUT_RE.search(text[:a]) or THING_RE.match(text[b:])}
        there = [c for c in dict.fromkeys([*flags, *(c for c, *_ in named if c not in ahead | about)]) if c not in known]
        own = set(flags) & known or {c for c, *_ in named} & known - ahead
        found += [(c, "new" if own else "title", None, title) for c in there if not own or not kinds[c]]
        found += [(c, "flag", None, title) for c in flags if c not in known]
        for t, name in chapters[vid]:
            low = fold(name)
            if WENT_RE.search(low):
                came = CAME_RE.search(low)
                found += [(c, "came" if came else "new", t, name) for c, a, b in _countries(low) if c not in known and (came or not kinds[c]) and not AHEAD_RE.search(low[:a]) and not THING_RE.match(low[b:])]
        if here and not own and set(here) <= ahead:
            found.append((None, "ahead", None, title))
        near = set().union(*(on.get(day(date) + datetime.timedelta(days=i), ()) for i in range(-NEAR, NEAR + 1))) - known if here and not own else set()
        if near := near - ahead:
            texts = [(None, title or ""), *((t, n) for t, n in chapters[vid] if WENT_RE.search(fold(n)))]
            at_home = any(_towns(n, c, (), said) for c in here if c in world for _, n in texts)
            for code in sorted(near & set(world)) if not at_home else ():
                hits = [(t, n, some) for t, n in texts if (some := _towns(n, code, here, said))]
                if came := next(((t, n) for t, n, _ in hits if t is not None and CAME_RE.search(fold(n))), None):
                    found.append((code, "came", *came))
                if hits and (hits[0][0] is None or len(set().union(*(h[2] for h in hits))) >= TOWNS):
                    found.append((code, "towns", hits[0][0], hits[0][1]))
        for code, how, t, words in found:
            if key(yid, code) not in left:
                out[vid] = {"code": code, "how": how, "t": t, "text": words, "have": here}
                break
    return out
