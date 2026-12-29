"""Who is on the team (D-166), and what the server said last. All of it lies in data/sending/, which is private: the
numbers of the people at Discord, and the key of this archive (sending.py).

    [[person]]
    name = "Ana"
    number = "123456789012345678"        # of the account, not the name: a name can be given up and taken by another
"""

import json
from pathlib import Path

from . import diary
from .diary import Broken
from .receive import NUMBER

DIR = Path("data") / "sending"
TEAM, STATE = DIR / "team.toml", DIR / "state.json"
FIRST = "# The team: who says yes or no to what people send. \"The team and what people send\" in the manual."
KNOWN = {"person": {"name", "number"}}


def parse_team(text):
    """[{"name", "number"}]; raises Broken."""
    out = []
    for _, i, b in diary.sections(text, KNOWN):
        name, number = b.get("name"), b.get("number")
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 60 or not name.isprintable():
            raise Broken(f"person {i}: name is one line of at most 60 letters")
        if not isinstance(number, str) or not NUMBER.fullmatch(number):
            raise Broken(f"person {i}: number is the number of the account at Discord, 15 to 20 digits in quotes")
        if any(number == p["number"] for p in out):
            raise Broken(f"person {i}: this number stands there twice")
        out.append({"name": name.strip(), "number": number})
    return out


def team(root):
    path = Path(root) / TEAM
    return parse_team(path.read_text(encoding="utf-8")) if path.exists() else []


def state(root):
    """{"wants": {idea: how many}, "waiting": n, "at": when, "pending": [ids], "handled": [ids]} of the last sync."""
    try:
        said = json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
        return {"wants": dict(said["wants"]), "waiting": int(said["waiting"]), "at": said["at"], "pending": list(said["pending"]), "handled": list(said["handled"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"wants": {}, "waiting": 0, "at": None, "pending": [], "handled": []}
