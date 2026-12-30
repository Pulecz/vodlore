"""The places inside a country that a stream names in its chapters: a park, a temple, a market
(T-125, DESIGN section 28). Nobody has to write them down: whoever made the chapters did.

The kind of a place is read from its name, by the lists below. They are English, as the chapters
of nearly every channel are; a stream without such chapters has no places, and its page says
nothing about it. A line that only talks of a place ("Heading to the market") is none.

`data/diary/sights.toml` holds what somebody corrected on the desk, by the name:

    [[sight]]
    name = "Old Pier Market"
    kind = "sights"             # fun, food, sights, nature, or none: it is no place
"""

import functools
import re
from collections import defaultdict
from pathlib import Path

from . import diary, nights, places, proposals, takeout, ui
from .diary import Broken
from .tokenizer import fold

FILE = diary.DIR / "sights.toml"
FIRST = "# Places put into another list by hand, or taken away: \"The page of a country\" in the manual."
KNOWN = {"sight": {"name", "kind"}}
NONE = "none"
LONGEST = 200                    # letters of a name

# The first kind that fits is the one, so "theme park" is fun before "park" is nature.
KINDS = {
    "fun": r"theme parks?|amusement parks?|water ?parks?|luna park|disney\w*|universal studios|aquariums?|zoo|safari|(?:roller ?)?coasters?|"
           r"ferris wheel|cable cars?|gondolas?|ropeway|arcades?|casinos?|circus|festivals?|parade|carnival|ski (?:resort|slopes?|area)|"
           r"escape room|planetarium|bumper cars|go ?karts?|zip ?lines?|bungee|haunted house|funfair|cat cafe|petting zoo|snorkell?ing|stadium",
    "food": r"(?:night |fish |food |street |flea |central |floating |weekend |morning |christmas )*markets?(?! square)|food (?:street|court|hall|stalls?|trucks?)|street food|bazaar|hawker (?:centre|center)|souk",
    "sights": r"museums?|temples?|castles?|palaces?|cathedral|church|chapel|basilica|abbey|monastery|mosque|synagogue|shrines?|pagoda|towers?|bridges?|"
              r"(?:town |city |main |central |market )?square|old town|old city|chinatown|monuments?|memorial|statues?|ruins|fortress|fort|citadel|gallery|galleries|library|"
              r"villages?|lighthouse|opera house|observatory|observation deck|obelisk|colosseum|amphitheat(?:er|re)|city hall|parliament|city walls?|pyramids?|tombs?|harbou?r|pier|skyscrapers?|city gates?",
    "nature": r"national parks?|nature reserves?|parks?|waterfalls?|falls|lakes?|mountains?|mount|mt|beach(?:es)?|islands?|forests?|jungle|rivers?|valleys?|volcano(?:es)?|"
              r"canyons?|caves?|glaciers?|geysers?|hot springs?|cliffs?|(?:botanical |rose |zen )?gardens?|bay|coast|deserts?|dunes?|hills?|peaks?|summit|reefs?|lagoons?|rice terraces?|fjords?|"
              r"view ?points?|bamboo grove|crater|springs|gorge|woods|savannah?|countryside|meadows?",
}
KIND = re.compile("|".join(f"(?P<{k}>\\b(?:{v})\\b)" for k, v in KINDS.items()))
# What stands between two places of a name that are not one: "a temple by the lake", but "a mountain temple".
JOINS = re.compile(r"[,&(|/+-]|\b(?:and|at|in|on|by|near|next|of|for|with|to|from|over|under|above|between|behind|during)\b")
# Somebody is not there: on the way, talking, planning, or in a game.
ELSEWHERE = re.compile(r"\b(heading|head(?:ed)? (?:to|for|back|out)|on (?:the|our|my) way|way (?:to|back)|going (?:to|back|home)|plans?|planning|discuss\w*|talk\w*|chat\w*|"
                       r"stor(?:y|ies)|thoughts?|debat\w*|consider\w*|decid\w*|searching|search for|looking (?:for|up|at)|finding|next|tomorrow|yesterday|before|after|leaving|away|"
                       r"leave|towards?|journey to|(?:drive|driving|drove|ride|riding|walk|walking|waddl\w*|wobbl\w*|scoot\w*|train|bus|taxi|ferry|flight|flying) (?:back )?to|"
                       r"waiting|trying to (?:find|get|reach)|late for|journey up|closed|missed|recap|reflect\w*|memories|remember\w*|watching|video|google|map|games?|gaming|gameplay|boss|battle|quests?|raid|"
                       r"levels?|minecraft|vr|vrchat|virtual|movie|lost|route|location|destination|preparing|prep|getting ready|from the)\b")
LEAD = re.compile(r"^(?:(?:now|finally|arriv(?:ed|ing|al)|reach(?:ed|ing)|explor(?:e|ing|ation)|visit(?:ing|ed)?|tour(?:ing)?|check(?:ing)? out|stroll(?:ing)?|walk(?:ing)?|waddl(?:e|ing)|wobbl(?:e|ing)|"
                  r"wander(?:ing)?|scoot(?:ing)?|bik(?:e|ing)|cycl(?:e|ing)|driv(?:e|ing)|back|return(?:ed|ing)?|continu(?:e|ing|ed)|more|still|first|last|quick|short|stop(?:ping)?|"
                  r"enter(?:ing)?|inside|discover(?:ing)?|experienc(?:e|ing)|enjoy(?:ing)?|look(?:ing)? around|hik(?:e|ing)|climb(?:ing)?|trip|adventures?|lets|let's|dining|go|"
                  r"at|in|to|the|a|an|of|on|by|up|down|around|through|along|into|near|and|for|with|some)\b[\s,:&-]*)+", re.IGNORECASE)
TAIL = re.compile(r"(?:\s*[-,:(\[|]\s*)?\b(?:part|pt\.?|day)\s*\d+\)?\]?$|\s+(?:again|continued|tour|visit|exploration|adventure|walk|stroll|experience)$|[\s!?.~:(\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]+$", re.IGNORECASE)
LONGEST = 80


def _kind(low):
    """In English the last word says what it is: a mountain temple is a temple."""
    best = None
    for m in KIND.finditer(low):
        if best and JOINS.search(low[best.end():m.start()]):
            break
        best = m
    return best and best.lastgroup


@functools.lru_cache(maxsize=None)
def read(title):
    """(kind, name) of the place that a chapter names, or None."""
    low = fold(title)
    if len(title) > LONGEST or ELSEWHERE.search(low) or nights.is_bed(title) or not (kind := _kind(low)):
        return None
    name = title.strip()
    while (short := TAIL.sub("", LEAD.sub("", name)).strip()) not in ("", name):
        name = short
    # "Exploring the market" has no name in it: then the line itself is the better one
    bare = KIND.sub("", fold(name)).strip()
    return kind, name[:1].upper() + name[1:] if bare or len(name.split()) > 1 else title.strip()


def key(name):
    """Two lines with the same key name the same place."""
    return " ".join(w for w in re.findall(r"\w+", fold(name)) if w not in ("the", "a", "of", "at", "in", "and"))


def _lines(conn, never, waiting, quiet):
    """(video id, second, name) of the chapters that a page may show without being asked. `never`: words that
    no page shows unasked, `quiet`: those about beds, `waiting`: videos whose places may not show yet."""
    blocked = takeout.blocked_of(conn)
    for vid, t, title, cuts, held in conn.execute(
            "SELECT c.video_id, c.t, c.title, v.cuts, v.held FROM chapters c JOIN videos v ON v.id=c.video_id WHERE v.off_site=0 ORDER BY c.video_id, c.t"):
        if not (vid in waiting or takeout.clean(title, blocked) != title or takeout.names(title, never) or nights.is_bed(title)
                or takeout.shut(t, cuts, held, quiet, title)):
            yield vid, int(t), title


def parse(text):
    """{key of a name: kind} of the file; raises Broken."""
    out = {}
    for _, i, b in diary.sections(text, KNOWN):
        name, kind = b.get("name"), b.get("kind")
        if not isinstance(name, str) or not key(name) or len(name) > LONGEST:
            raise Broken(f"sight {i}: name is the name of the place, as the chapter has it")
        if kind not in (*KINDS, NONE):
            raise Broken(f"sight {i}: kind is one of {', '.join(KINDS)}, or {NONE}")
        out[key(name)] = kind
    return out


def moved(root):
    """parse() of the archive's file, nothing for one that can not be read."""
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (Broken, UnicodeDecodeError) as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, every place stands where its name puts it")
        return {}


def find(conn, never=(), waiting=(), quiet=(), other=None):
    """{video id: [(second, kind, name)]} of the places, each of a stream where it comes first. `other`: moved()."""
    out, seen = defaultdict(list), set()
    for vid, t, title in _lines(conn, never, waiting, quiet):
        if (found := read(title)) and (vid, key(found[1])) not in seen:
            seen.add((vid, key(found[1])))
            kind = (other or {}).get(key(found[1]), found[0])
            if kind != NONE:
                out[vid].append((t, kind, found[1]))
    return dict(out)


def towns(conn, never=(), waiting=(), quiet=()):
    """{(video id, country, town): second} where a chapter names a town of its stream for the first time.
    A town that only the title names has no second, and one that is hidden (takeout.shut_towns) is not in it."""
    of, out, shut = defaultdict(list), {}, takeout.shut_towns(conn)
    for vid, country, name, lat, lon in conn.execute("SELECT video_id, country, name, lat, lon FROM towns ORDER BY video_id, country, name"):
        if not shut(name, lat, lon):
            of[vid].append((country, name, f" {key(name)} "))
    for vid, t, title in _lines(conn, never, waiting, quiet) if of else ():
        for country, name, words in of.get(vid, ()):
            if (vid, country, name) not in out and words in f" {key(title)} " and not ELSEWHERE.search(fold(title)):
                out[vid, country, name] = t
    return out


def best(conn, codes, never=(), waiting=(), quiet=(), most=6):
    """{country: [(video id, second, title)]} of the chapters with the most unusual names, one of a stream;
    `codes`: {video id: [country, ...]}. A place, or a line about somewhere else, is none of them."""
    pieces = places.parts(conn)
    score, of = proposals.rare([x for (x,) in conn.execute("SELECT title FROM chapters")]), defaultdict(list)
    for vid, t, title in _lines(conn, never, waiting, quiet):
        code = places.code_at(codes.get(vid, ()), pieces.get(vid), t)
        if code and title in score and not read(title) and not ELSEWHERE.search(fold(title)):
            of[code].append((-score[title], vid, t, title))
    out = {}
    for code, rows in of.items():
        seen = set()
        out[code] = [(vid, t, title) for _, vid, t, title in sorted(rows) if not (vid in seen or seen.add(vid))][:most]
    return out
