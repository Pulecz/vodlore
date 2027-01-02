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

No date and no picture: "I am there on Friday" is what a stranger must not read.

With `country = "XX"` it is an idea for the site itself, a card on the page "Ideas" (D-265), and has more:

    size = "s"                           # how much work: s, m or l; the large ones stand apart
    needs = "Somebody has to check it"   # what it can not do without
    robot = true                         # a program had the idea, and the page says so
    see = "moments.html"                 # what there is of it today, and the words of that link
    see_name = "A list of your own"
    pick = "yes"                         # what the streamer said: yes, later or no; one with a no is not on the page
    name_ko, what_ko, needs_ko, see_name_ko          # the same for readers of another language"""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote

from . import diary, places, takeout, team, ui
from .diary import Broken
from .moments import seconds
from .receive import BESIDE
from .suggestions import IDEA, LINKS, PICKS, SITE

FILE = diary.DIR / "ideas.toml"
FIRST = "# Ideas for the countries, each with the yes of the team: \"Ideas\" in the manual."
NAME = "data/next.json"                    # the cards of the page
LONG = IDEA | {"local": 80, "by": 60}      # letters
LANGUAGES = ("ko",)                        # those of site/lang/
MORE = {k: most for name, most in {"name": 80, "what": 300, "needs": 160, "see_name": 80}.items() for k in (name, *(f"{name}_{x}" for x in LANGUAGES)) if k not in IDEA}
OF_SITE = {*MORE, "size", "robot", "see", "pick"}
KNOWN = {"idea": {"id", "country", "name", "what", "links", "local", "by", "video", "t"} | OF_SITE}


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
            idea["country"] = SITE if b.get("country") == SITE else places._check_code(b.get("country"))
        except (Broken, TypeError) as e:
            raise Broken(f"{where}: {e}")
        for key, most in LONG.items():
            v = b.get(key, "")
            if not isinstance(v, str) or len(v.strip()) > most or diary.visible(v) != v or key == "name" and not v.strip():
                raise Broken(f"{where}: {key} is one line of at most {most} letters")
            idea[key] = v.strip()
        idea |= _of_site(b, where)
        idea["id"] = b.get("id", "")
        if not isinstance(idea["id"], str) or not re.fullmatch(r"([0-9a-f]{12})?", idea["id"]):
            raise Broken(f"{where}: id is what the program wrote; take the line out")
        links = b.get("links", [])
        if not isinstance(links, list) or len(links) > LINKS or not all(diary.outside(x) for x in links):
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


def with_pick(block, i, pick):
    """The block of an idea with another answer of the streamer. It gets its id, so that nothing is lost when its name changes."""
    return {k: v for k, v in block.items() if k != "pick"} | {"id": i} | ({"pick": pick} if pick else {})


def _of_site(b, where):
    """What only an idea for the site has, checked: {} for one of a country."""
    if b["country"] != SITE:
        if extra := sorted(OF_SITE & b.keys()):
            raise Broken(f"{where}: {extra[0]} belongs to an idea for the site, country = \"{SITE}\"")
        return {}
    for key, most in MORE.items():
        v = b.get(key, "")
        if not isinstance(v, str) or len(v) > most or diary.visible(v) != v:
            raise Broken(f"{where}: {key} is one line of at most {most} letters")
    for key, some in (("size", ("s", "m", "l")), ("pick", PICKS)):
        if key in b and b[key] not in some:
            raise Broken(f"{where}: {key} is one of {', '.join(some)}")
    if not isinstance(b.get("robot", False), bool):
        raise Broken(f"{where}: robot is true or false")
    see = b.get("see")
    if (see is None) != (not b.get("see_name")) or see is not None and not (isinstance(see, str) and (BESIDE.fullmatch(see.partition("#")[0]) or diary.outside(see))):
        raise Broken(f"{where}: see is a page of this site or an address, and see_name the words of its link")
    if "video" in b:
        raise Broken(f"{where}: only an idea for a country is done in a stream")
    return {k: b[k] for k in OF_SITE & b.keys() if b[k]}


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
    return next((k for k in (*LONG, *MORE) if bad(idea.get(k, ""))), None) or ("links" if any(bad(re.sub(r"[\W_]+", " ", unquote(x))) for x in idea.get("links", ())) else None)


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
        if hidden(idea, blocked) or idea["country"] == SITE:
            continue
        row = idea["video"] and conn.execute("SELECT id, cuts, held, duration FROM videos WHERE youtube_id=? AND off_site=0", (idea["video"],)).fetchone()
        done = row and row[0] not in waiting and not takeout.shut(idea["t"], row[1], row[2], quiet, *(idea[k] for k in LONG)) and not (row[3] and idea["t"] >= row[3])
        out.setdefault(idea["country"], []).append({k: idea[k] for k in ("id", "name", "what", "links", "local", "by") if idea[k]} | ({"done": [row[0], idea["t"]]} if done else {})
                                                   | ({"want": n} if (n := wants.get(idea["id"])) else {}))
    return {code: sorted(some, key=lambda x: ("done" in x, -x.get("want", 0))) for code, some in out.items()}


def cards(conn, root):
    """[{id, name, what, links, by, size, needs, robot, see, pick, want, ko: {name, what, ...}}]: the ideas for the site, as they
    stand in the file. One with a no or with a blocked word is not there."""
    try:
        found = known(conn, root)
    except Broken:                               # shown() says it
        return []
    out, blocked, wants = [], takeout.blocked_of(conn), team.state(root)["wants"]
    for idea in found:
        if idea["country"] != SITE or idea.get("pick") == "no" or hidden(idea, blocked):
            continue
        said = {x: {k: v for k in ("name", "what", "needs", "see_name") if (v := idea.get(f"{k}_{x}"))} for x in LANGUAGES}
        out.append({k: idea[k] for k in ("id", "name", "what", "links", "by", "size", "needs", "robot", "see", "see_name", "pick") if idea.get(k)}
                   | ({"want": n} if (n := wants.get(idea["id"])) else {}) | {x: some for x, some in said.items() if some})
    return out


def stamp(conn, root, waiting=(), quiet=()):
    return json.dumps(sorted(shown(conn, root, waiting, quiet).items()))

