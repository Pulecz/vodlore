"""How the captions write a name (T-251, D-275, DESIGN section 35). A program that writes down what is said spells a name in many
ways, and whoever searches for one of them finds only its own places. `data/diary/spellings.toml` is the truth:

    [[name]]
    name = "Mara"
    also = ["Marah", "Mahra"]      # one word each, as the captions have it

The page Words says so below a search for any of them, with a button that searches for all. No caption is changed: "Marah" can be
somebody else, and what YouTube has stays what it is (D-001)."""

from pathlib import Path

from . import diary, takeout, ui
from .diary import Broken
from .tokenizer import tokenize

FILE = diary.DIR / "spellings.toml"
NAME = "data/spellings.json"
KNOWN = {"name": {"name", "also"}}
LONG, WAYS = 40, 20                  # letters of a spelling; spellings of one name


def parse(text):
    """[[word, ...]] as the search has them, the name itself first; raises Broken."""
    out, seen = [], {}
    for _, i, b in diary.sections(text, KNOWN):
        also, words = b.get("also"), []
        if not isinstance(also, list) or not 1 <= len(also) <= WAYS:
            raise Broken(f"name {i}: also is a list of 1 to {WAYS} spellings")
        for one in (b.get("name"), *also):
            found = tokenize(one) if isinstance(one, str) and len(one) <= LONG and diary.visible(one) == one else []
            if len(found) != 1:
                raise Broken(f"name {i}: {one!r} is not one word of at most {LONG} letters")
            if (other := seen.setdefault(found[0], i)) != i:
                raise Broken(f"name {i}: \"{one}\" is name {other} already")
            if found[0] not in words:
                words.append(found[0])
        if len(words) > 1:
            out.append(words)
    return out


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def build(conn, root):
    """[{"said": [word, ...], "not": [word, ...]}] of the names that the captions of this archive write in another way than somebody
    may type them; None without one. `not`: what nobody finds, most often the right spelling. A word that is taken out of the
    site is in neither."""
    try:
        found = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, a search finds one spelling of a name at a time")
        return None
    blocked, out = takeout.blocked_of(conn), []
    for words in found:
        free = [w for w in words if takeout.clean(w, blocked) == w]
        said = [w for w in free if conn.execute("SELECT 1 FROM words WHERE word=? AND total>0", (w,)).fetchone()]
        if said and len(free) > 1:
            out.append({"said": said, "not": [w for w in free if w not in said]})
    return out or None
