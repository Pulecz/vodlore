"""What people propose for a country: a place, a dish, a thing to try (T-128, D-165, DESIGN section 28).

`data/diary/ideas.toml` is the truth. What stands there has the yes of the team, so the site shows it:

    [[idea]]
    country = "GE"
    name = "Cave town of Vardzia"
    what = "600 rooms in a cliff. Who finds the way out before the last bus?"
    links = ["https://en.wikipedia.org/wiki/Vardzia"]
    local = "..."                        # its name in the letters of the country, for a driver
    by = "Mika"                          # whose idea it was
    video = "<youtube id>"               # done, and here is the second
    t = "1:02:03"
    id = "0123456789ab"                  # on the server, when somebody sent it there

No date and no picture: "I am there on Friday" is what a stranger must not read."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

from . import diary, places, takeout, team, ui
from .diary import Broken
from .moments import seconds
from .suggestions import ADDRESS, IDEA, LINKS

FILE = diary.DIR / "ideas.toml"
FIRST = "# Ideas for the countries, each with the yes of the team: \"Ideas\" in the manual."
KNOWN = {"idea": {"id", "country", "name", "what", "links", "local", "by", "video", "t"}}
LONG = IDEA | {"local": 80, "by": 60}      # letters


def id_of(conn, country, name):
    """What an idea without an id of its own is called on the site and on the server, where people press "I want to
    see this". With the secret of the archive in it: a sum of the name alone could be tried out with a list of names, and
    the id stays when the name changes or is hidden."""
    (secret,) = conn.execute("SELECT value FROM site_secret").fetchone()
    return hashlib.sha256(f"{secret}:{country}\n{name}".encode()).hexdigest()[:12]


def known(conn, root):
    """read(), each with its id."""
    return [i | {"id": i["id"] or id_of(conn, i["country"], i["name"])} for i in read(root)]


def parse(text):
    """[{id, country, name, what, links, local, by, video, t}] as they stand in the file, "" or None for what is
    not there (an id: known()); raises Broken."""
    out = []
    for _, i, b in diary.sections(text, KNOWN):
        where, idea = f"idea {i}", {}
        try:
            idea["country"] = places._check_code(b.get("country"))
        except (Broken, TypeError) as e:
            raise Broken(f"{where}: {e}")
        for key, most in LONG.items():
            v = b.get(key, "")
            if not isinstance(v, str) or len(v.strip()) > most or diary.visible(v) != v or key == "name" and not v.strip():
                raise Broken(f"{where}: {key} is one line of at most {most} letters")
            idea[key] = v.strip()
        idea["id"] = b.get("id", "")
        if not isinstance(idea["id"], str) or not re.fullmatch(r"([0-9a-f]{12})?", idea["id"]):
            raise Broken(f"{where}: id is what the program wrote; take the line out")
        links = b.get("links", [])
        if not isinstance(links, list) or len(links) > LINKS or not all(diary.outside(x) and len(x) <= ADDRESS for x in links):
            raise Broken(f"{where}: links are at most {LINKS} addresses that begin with https://")
        video, t = b.get("video"), None
        if (video is None) != (b.get("t") is None):
            raise Broken(f"{where}: an idea that is done has the video and t")
        if video is not None:
            if not isinstance(video, str) or not diary.YID_RE.fullmatch(video):
                raise Broken(f"{where}: video must be an 11-letter youtube id")
            try:
                t = seconds(b["t"])
            except (TypeError, ValueError):
                raise Broken(f"{where}: t is the time in the stream, like \"1:02:03\"")
        out.append(idea | {"links": links, "video": video, "t": t})
    return out


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def hidden(idea, blocked):
    """The first part of an idea with a word that is taken out of the site, or None. An address is read, too:
    it names what it leads to."""
    def bad(text):
        return takeout.clean(text, blocked) != text
    return next((k for k in LONG if bad(idea.get(k, ""))), None) or ("links" if any(bad(re.sub(r"[\W_]+", " ", unquote(x))) for x in idea.get("links", ())) else None)


def shown(conn, root, waiting=(), quiet=()):
    """{country: [{id, name, what, links, local, by, want, done: [video, second]}]}, the open ones first, and of
    those the most wanted (team.state). One is open
    until the stream in which it was done may be seen. One with a blocked word is not there at all."""
    try:
        found = known(conn, root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the site shows no ideas")
        return {}
    out, blocked, wants = {}, takeout.blocked_of(conn), team.state(root)["wants"]
    for idea in found:
        if hidden(idea, blocked):
            continue
        row = idea["video"] and conn.execute("SELECT id, cuts, held, duration FROM videos WHERE youtube_id=? AND off_site=0", (idea["video"],)).fetchone()
        done = row and row[0] not in waiting and not takeout.shut(idea["t"], row[1], row[2], quiet, *(idea[k] for k in LONG)) and not (row[3] and idea["t"] >= row[3])
        out.setdefault(idea["country"], []).append({k: idea[k] for k in ("id", "name", "what", "links", "local", "by") if idea[k]} | ({"done": [row[0], idea["t"]]} if done else {})
                                                   | ({"want": n} if (n := wants.get(idea["id"])) else {}))
    return {code: sorted(some, key=lambda x: ("done" in x, -x.get("want", 0))) for code, some in out.items()}


def stamp(conn, root, waiting=(), quiet=()):
    return json.dumps(sorted(shown(conn, root, waiting, quiet).items()))

