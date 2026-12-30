"""What changed on the site, and what people asked with the answers to it: the page news.html (T-194, D-231, DESIGN
section 32). `data/diary/news.toml` is the truth:

    [[change]]
    day = "2026-02-01"
    title = "A page for every year"
    text = "The days live, the countries and the best moments."
    link = "year.html"               # a page of this site
    name = "All years"               # the words of the link
    robot = true                     # a program wrote it, and the page says so

    [[answer]]
    day = "2026-02-01"
    asked = "Could the list be longer?"
    text = "It is now."
    link, name, robot                # as above

What somebody wrote stands there without who wrote it."""

import datetime
from pathlib import Path

from . import diary, takeout, ui
from .diary import Broken
from .feedback import LINES, TEXT
from .receive import BESIDE

FILE = diary.DIR / "news.toml"
NAME = "data/news.json"
FIRST = "# What changed on the site, and answers to feedback: \"What's new\" in the manual."
LONG = {"title": 120, "asked": TEXT, "text": TEXT, "name": 80, "link": 240}                    # letters
KNOWN = {"change": {"day", "title", "text", "link", "name", "robot"}, "answer": {"day", "asked", "text", "link", "name", "robot"}}
NEEDS = {"change": ("title",), "answer": ("asked", "text")}
MANY = ("asked", "text")                                                                       # may have more than one line


def parse(text):
    """[{"kind", "day", ...}] as they stand in the file; raises Broken."""
    out = []
    for kind, i, b in diary.sections(text, KNOWN):
        where = f"{kind} {i}"
        try:
            datetime.date.fromisoformat(b["day"])
            if len(b["day"]) != 10:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise Broken(f"{where}: day is a date in quotes, like \"2026-02-01\"")
        for key, most in LONG.items():
            v = b.get(key, "")
            lines = v.split("\n") if isinstance(v, str) else []
            if not lines or len(v) > most or len(lines) > (LINES if key in MANY else 1) or any(diary.visible(x) != x for x in lines):
                raise Broken(f"{where}: {key} is {'text' if key in MANY else 'one line'} of at most {most} letters")
        for key in NEEDS[kind]:
            if not b.get(key, "").strip():
                raise Broken(f"{where}: {key} is missing")
        if b.get("link") and not BESIDE.fullmatch(b["link"]):
            raise Broken(f"{where}: link is a page of this site, like \"year.html?y=2026\"")
        if not isinstance(b.get("robot", False), bool):
            raise Broken(f"{where}: robot is true or false")
        out.append({"kind": kind} | b)
    return out


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def hidden(entry, blocked):
    """The first part of an entry with a word that is taken out of the site, or None."""
    return next((k for k in LONG if entry.get(k) and k != "link" and takeout.clean(entry[k], blocked) != entry[k]), None)


def shown(conn, root):
    """The object behind news.json, None where there is nothing: {"changes": [...], "answers": [...]}, the newest first."""
    try:
        found = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the site has no page \"What's new\"")
        return None
    blocked, out = takeout.blocked_of(conn), {"changes": [], "answers": []}
    for entry in found:
        if key := hidden(entry, blocked):
            ui.warn(f"{FILE}: the {entry['kind']} of {entry['day']} has a word in {key} that never appears on the site; it is left out")
            continue
        out[f"{entry['kind']}s"].append({k: v for k, v in entry.items() if k != "kind" and v})
    for rows in out.values():
        rows.sort(key=lambda r: r["day"], reverse=True)            # of one day, as they stand in the file
    return out if found and any(out.values()) else None
