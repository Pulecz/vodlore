"""Who is on the team (D-166), and what the server said last. All of it lies in data/sending/, which is private: the
numbers of the people at Discord, and the key of this archive (sending.py).

    [[person]]
    name = "Ana"
    number = "123456789012345678"        # of the account, not the name: a name can be given up and taken by another
    trusted = true                       # what they say counts at once; without it the desk asks the owner first (D-240)
    picks = true                         # they say yes, later or no to the ideas for the site: the streamer (D-266)
"""

import hashlib
import json
from pathlib import Path

from . import diary
from .diary import Broken
from .receive import NUMBER

DIR = Path("data") / "sending"
TEAM, STATE = DIR / "team.toml", DIR / "state.json"
FIRST = "# The team: who says yes or no to what people send. \"The team and what people send\" in the manual."
KNOWN = {"person": {"name", "number", "trusted", "picks"}}
LISTS = ("came", "pending", "handled", "asks", "refused", "took", "kinds")


def parse_team(text):
    """[{"name", "number", "trusted", "picks"}]; raises Broken."""
    out = []
    for _, i, b in diary.sections(text, KNOWN):
        name, number = b.get("name"), b.get("number")
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 60 or diary.visible(name) != name:
            raise Broken(f"person {i}: name is one line of at most 60 letters")
        if not isinstance(number, str) or not NUMBER.fullmatch(number):
            raise Broken(f"person {i}: number is the number of the account at Discord, 15 to 20 digits in quotes")
        if any(number == p["number"] for p in out):
            raise Broken(f"person {i}: this number stands there twice")
        if wrong := next((k for k in ("trusted", "picks") if not isinstance(b.get(k, False), bool)), None):
            raise Broken(f"person {i}: {wrong} is true or false")
        out.append({"name": name.strip(), "number": number, "trusted": b.get("trusted", False), "picks": b.get("picks", False)})
    return out


def team(root):
    path = Path(root) / TEAM
    return parse_team(path.read_text(encoding="utf-8")) if path.exists() else []


def state(root):
    """What the last sync left: {"wants": {idea: how many}, "waiting": n, "feedback": n, "at": when, "came": [ids of ideas that came from
    the server], "pending": [ids that it is told to let go of], "handled": [ids that the team took away once], "asks": [ids that
    it may only take away when the owner says so], "refused": [ids of what could not be read here], "took": [[idea, pick]] of the streamer that came with it, "kinds": [the kinds
    of changes that the program there can read], "team": what the list was when it went there (mark)}."""
    try:
        said = {"refused": [], "took": [], "kinds": []} | json.loads((Path(root) / STATE).read_text(encoding="utf-8"))          # a file from before has none
        return {"wants": dict(said["wants"]), "waiting": int(said["waiting"]), "feedback": int(said.get("feedback", 0)), "at": said["at"], "team": str(said["team"])} | {k: list(said[k]) for k in LISTS}
    except (OSError, ValueError, KeyError, TypeError):
        return {"wants": {}, "waiting": 0, "feedback": 0, "at": None, "team": ""} | {k: [] for k in LISTS}


def mark(people):
    """The list of the team in one word: whether the server knows it as it is now."""
    return hashlib.sha256(json.dumps(sorted([p["number"], p["name"], *(["picks"] if p["picks"] else [])] for p in people)).encode()).hexdigest()
