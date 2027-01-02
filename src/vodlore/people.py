"""Who else is in a stream (T-229, D-267, DESIGN section 34): people with a channel of their own, for the one box (D-272) and the
page of a stream. `data/diary/people.toml` is the truth:

    [[guest]]
    name = "Mara"
    link = "https://www.twitch.tv/mara"      # their channel: without one nobody is on this list
    titles = ["maralive"]                    # how a title or a chapter writes them besides the name
    here = ["<youtube id>"]                  # they are there, and no title says so
    not_here = ["<youtube id>"]              # a title or a chapter names them, and they are not there

A title that names them counts by itself. A chapter only proposes (a map of a "Berry" farm names nobody), and the desk asks.

`data/diary/notes.tsv`, when there is one, has what other people wrote about the streams, one line each: the youtube id, a tab, the
text. The desk asks about it as it does about chapters. Nothing of it goes on the site (D-273): `build` does not read it."""

import re
from pathlib import Path

from . import archive, diary, takeout, ui
from .diary import Broken
from .report import EFF_TITLE

FILE = diary.DIR / "people.toml"
NAME = "data/people.json"
NOTES = diary.DIR / "notes.tsv"
FIRST = "# People with a channel of their own who are in a stream: \"Who else is in a stream\" in the manual."
KNOWN = {"guest": {"name", "link", "titles", "here", "not_here"}}
LONG, SHORT, WAYS = 60, 3, 12                 # letters of a name, and the fewest; ways to write one
MAX_NOTES = 8 << 20                           # bytes
JOINED = re.compile(r"(?:\bwith|\bw/|&|,|\+|\band|\bfeat\.?|\bft\.?)\s*$", re.I)                    # before a name: they are there
COMES = re.compile(r"\s*(?:\(?POV\b|(?:joins|joined|arrives|visits)\b)", re.I)                         # behind it
AWAY = re.compile(r"\b(?:without|no|not|calls?|called|calling|phone|talk\w*|about|from|of|react\w*|watch\w*|ask\w*|miss\w*|messag\w*|text\w*|look\w*|search\w*|wait\w*|song|video|stream)\b", re.I)


def parse(text):
    """[{"name", "link", "titles", "here", "not_here"}] as they stand in the file; raises Broken."""
    out, seen = [], {}
    for _, i, b in diary.sections(text, KNOWN):
        name, titles = b.get("name"), b.get("titles", [])
        for one in (name, *titles) if isinstance(titles, list) else (None,):
            if not isinstance(one, str) or not SHORT <= len(one.strip()) <= LONG or diary.visible(one) != one:
                raise Broken(f"guest {i}: name and titles are names of {SHORT} to {LONG} letters")
            if (other := seen.setdefault(one.strip().lower(), i)) != i:
                raise Broken(f"guest {i}: \"{one}\" is guest {other} already")
        if len(titles) > WAYS:
            raise Broken(f"guest {i}: at most {WAYS} titles")
        if not diary.outside(b.get("link")):
            raise Broken(f"guest {i}: link is the address of their channel; it begins with https://. Nobody is on this list without one")
        for key in ("here", "not_here"):
            some = b.get(key, [])
            if not isinstance(some, list) or not all(isinstance(y, str) and diary.KEY_RE.fullmatch(y) for y in some):
                raise Broken(f"guest {i}: {key} is a list of youtube ids")
        if both := {*b.get("here", [])} & {*b.get("not_here", [])}:
            raise Broken(f"guest {i}: {min(both)} stands under here and under not_here")
        out.append({"name": name.strip(), "link": b["link"], "titles": [t.strip() for t in titles], "here": b.get("here", []), "not_here": b.get("not_here", [])})
    return out


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def named(guest):
    """What finds them in a text: one of their names as a word of its own. "yuna_tv" names Yuna, "yunara" does not."""
    return re.compile(r"(?<![^\W_])(?:" + "|".join(re.escape(n) for n in sorted((guest["name"], *guest["titles"]), key=len, reverse=True)) + r")(?![^\W_])", re.I)


def notes(root):
    """{youtube id: what other people wrote about this stream}; raises Broken."""
    try:
        raw = archive.plain_bytes(Path(root) / NOTES, MAX_NOTES).decode("utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Broken(str(e))
    out = {}
    for i, line in enumerate(raw.split("\n"), 1):
        if not line.strip():
            continue
        key, tab, text = line.partition("\t")
        if not tab or not diary.KEY_RE.fullmatch(key):
            raise Broken(f"line {i}: a line is a youtube id, a tab, and a text")
        if text := diary.visible(text.replace("\t", " ")).strip():
            out[key] = f"{out[key]} / {text}" if key in out else text
    return out


def plainly(text, name):
    """Whether a note says without a doubt that they are there: "dinner with Mara and Nils", "[Mara POV]", "Nils joins".
    `name`: the match. "A call with Mara" and "looking for Nils" are for somebody to read."""
    before = re.split(r"[;|\[\](){}]|\s/\s|[.!?]\s", text[:name.start()])[-1]
    return not AWAY.search(before) and bool(JOINED.search(before) or COMES.match(text[name.end():]))


def streams(conn):
    """[(id, key, title)] of the streams that the site shows."""
    return conn.execute(f"SELECT id, youtube_id, {EFF_TITLE} FROM videos WHERE off_site=0 ORDER BY id").fetchall()


def where(guest, rows):
    """[ids]: the streams of `rows` in which they are."""
    rx, here, away = named(guest), {*guest["here"]}, {*guest["not_here"]}
    return [vid for vid, key, title in rows if key not in away and (key in here or rx.search(title or ""))]


def build(conn, root):
    """[{"name", "link", "on": [ids]}], who is there most often first; None for nobody. "aka": other names by which somebody
    may look for them. A name that is taken out of the site is not there."""
    try:
        found = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the site does not say who else is in a stream")
        return None
    if not found:
        return None
    rows, blocked, out = streams(conn), takeout.blocked_of(conn), []
    for guest in found:
        if takeout.clean(guest["name"], blocked) == guest["name"] and (on := where(guest, rows)):
            aka = [n for n in guest["titles"] if takeout.clean(n, blocked) == n]
            out.append({"name": guest["name"], "link": guest["link"], "on": on} | ({"aka": aka} if aka else {}))
    return sorted(out, key=lambda g: (-len(g["on"]), g["name"].lower())) or None
