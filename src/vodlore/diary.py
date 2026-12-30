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
OWN_RE = re.compile(r"[0-9]{6}\.[a-z0-9]{4}")                   # a stream that YouTube does not have (D-227)
KEY_RE = re.compile(rf"{YID_RE.pattern}|{OWN_RE.pattern}")      # any stream
OUTSIDE_RE = re.compile(r"https://[^\s\"'<>\\/?#]+(?:[/?#][^\s\"'<>\\]*)?")
ADDRESS = 300                   # letters of an address
HOST_RE = re.compile(r"(?:[^\W_](?:[\w-]{0,61}\w)?\.)+(?:[^\W\d_]{2,63}|xn--[a-z0-9-]{1,59})\.?", re.I)
JOINERS = "\u200c\u200d"        # they stand inside the words of some languages, and make one emoji out of several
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


def visible(text):
    """A line without what can not be seen or turns other text around. The one rule for all that people write and for
    the files it goes to: what one place takes, the next one can read (JOINERS)."""
    return "".join(c for c in text if c.isprintable() or c in JOINERS)


def outside(href):
    """Whether every browser can open this address: https, a host with a name, a port that there is. `new URL` in
    the pages takes less than OUTSIDE_RE. The length is asked before anything else, and the form before `_named`."""
    if not isinstance(href, str) or len(href) > ADDRESS or not OUTSIDE_RE.fullmatch(href) or not href.isprintable():
        return False
    host, _, port = re.split(r"[/?#]", href[8:], maxsplit=1)[0].partition(":")
    return bool(HOST_RE.fullmatch(host)) and bool(re.fullmatch(r"\d{0,5}", port, re.A)) and int(port or 0) < 65536 and _named(host)


def _named(host):
    """Whether a host has a form in ASCII. Python's own code for that takes four times as long for twice the letters:
    minutes for a name as long as what somebody may send."""
    try:
        host.encode("idna").decode("idna")
    except UnicodeError:
        return False
    return True


def quoted(text):
    """A TOML basic string: JSON's escapes are a subset of it."""
    return json.dumps(visible(text), ensure_ascii=False)


def comment(date, title):
    """'2024-03-01 The title' as the comment beside an id."""
    return visible(f"{date or 'undated'} {title or ''}")
