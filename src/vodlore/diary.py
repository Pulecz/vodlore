"""What the diary files under data/diary/ share: reading a TOML file of repeated blocks with
errors that say where, and appending to it without touching what is there."""

import difflib
import json
import re
import tomllib
from pathlib import Path

DIR = Path("data") / "diary"
LATEST = 10 ** 6              # seconds, 11 days: a later second is in no stream
YID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
OUTSIDE_RE = re.compile(r"https://[^\s\"'<>\\/?#]+(?:[/?#][^\s\"'<>\\]*)?")
# These three stand here and not where they are used, because the program on the server (receive.py) reads what
# people send with suggestions.py and this file, and nothing else goes with it.
COUNTER_RE = re.compile(r"[a-z0-9-]{1,64}")
MAX_CLIP = 60                # seconds, D-100
STATUS = ("done", "failed", "open")        # of a challenge


class Broken(Exception):
    """The file can not be used; the text says where and why."""


def blocks(path, known):
    """[(section, its number, block)] of a file whose sections and keys are `known`
    ({section: {keys}}); [] for a missing file. Raises Broken."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")
    return sections(text, known)


def sections(text, known):
    """blocks() of a text."""
    try:
        raw = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError) as e:
        raise Broken(f"invalid TOML - {e}")
    out = []
    for section, found in raw.items():
        if section not in known:
            raise Broken(f"unknown section {section!r}; entries are "
                         + " or ".join(f"[[{k}]]" for k in known))
        if not isinstance(found, list) or not all(isinstance(b, dict) for b in found):
            raise Broken(f"write [[{section}]] with two brackets")
        for i, b in enumerate(found, 1):
            for k in b:
                if k not in known[section]:
                    hint = difflib.get_close_matches(k, known[section], 1)
                    raise Broken(f"{section} {i}: unknown key '{k}'"
                                 + (f" - did you mean '{hint[0]}'?" if hint else ""))
            out.append((section, i, b))
    return out


def append(path, first, lines):
    """Add lines at the end; a new file starts with the comment `first`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "" if path.exists() else first + "\n"
    if path.exists() and not path.read_bytes().endswith(b"\n"):
        text = "\n"                                  # a hand edit left the last line open
    with open(path, "a", encoding="utf-8") as f:
        f.write(text + "\n".join(lines) + "\n")


def quoted(text):
    """A TOML basic string: JSON's escapes are a subset of it."""
    return json.dumps("".join(c for c in text if c.isprintable()), ensure_ascii=False)


def comment(date, title):
    """'2024-03-01 The title' as the comment beside an id."""
    return "".join(c for c in f"{date or 'undated'} {title or ''}" if c.isprintable())
