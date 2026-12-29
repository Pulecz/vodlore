"""How many countries by the streamer's own account, and how many it should become (T-122, D-163),
and where nobody will go.
`data/diary/goal.toml`; the desk's page "Where" writes it, or a person does:

    [[goal]]
    countries = 50

    [[own]]                  # said on stream; the newest one counts
    countries = 40
    video = "<youtube id>"
    t = "1:12:30"

    [[own]]                  # said anywhere else
    countries = 31
    day = "2024-11-02"

    [[never]]                # not going there: in no list of what is left (D-169)
    country = "AQ"

An archive knows only the countries that somebody noted, and the streamer knows better. So both
numbers stand on the site, and the gap says how much is still to be found. The export reads the
file itself; a broken one is skipped loudly, and the site then shows what was found alone.
"""

import datetime
import json
from pathlib import Path

from . import diary, places, takeout, ui
from .diary import Broken
from .moments import seconds
from .report import EFF_DATE

FILE = diary.DIR / "goal.toml"
FIRST = "# The goal, and how many countries it is by the streamer's own count: \"The goal\" in the manual."
KNOWN = {"goal": {"countries"}, "own": {"countries", "video", "t", "day"}, "never": {"country"}}
MOST = 1000


def parse(text):
    """(the goal or None, [{n, video, t, day}] as they stand in the file, [code] of "not going there")."""
    want, own, never = None, [], []
    for section, i, b in diary.sections(text, KNOWN):
        where, n = f"{section} {i}", b.get("countries")
        if section == "never":
            code = b.get("country")
            if not isinstance(code, str) or code not in places.world():
                raise Broken(f"{where}: country is the code of a country in two letters, like \"IS\"")
            never.append(code)
            continue
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MOST:
            raise Broken(f"{where}: countries is a whole number, like 40")
        if section == "goal":
            if want is not None:
                raise Broken(f"{where}: there is one goal, not two")
            want = n
            continue
        video, day = b.get("video"), b.get("day")
        if (video is None) == (day is None) or (video is None) != (b.get("t") is None):
            raise Broken(f"{where}: write the video and t where it was said, or the day")
        if video is not None and not (isinstance(video, str) and diary.YID_RE.fullmatch(video)):
            raise Broken(f"{where}: video must be an 11-letter youtube id")
        try:
            t = None if video is None else seconds(b["t"])
            if day is not None and datetime.date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError as e:
            raise Broken(f"{where}: {e if video else 'day looks like ' + chr(34) + '2024-11-02' + chr(34)}")
        except TypeError:
            raise Broken(f"{where}: day looks like \"2024-11-02\"")
        own.append({"n": n, "video": video, "t": t, "day": day})
    return want, own, never


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else (None, [], [])
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def never(root):
    """[code] of "not going there"; with a broken file none, and whoever reads the rest of it says so."""
    try:
        return read(root)[2]
    except Broken:
        return []


def build(conn, root, waiting=(), rows=()):
    """What data/places.json says about it: {goal, own: [[countries, day, video id, second]], countries: those of
    `rows` without the ones on the list "not going there"}. A country with a stream stays. The counts: the
    oldest first, and the last two are left out where nobody may see that second. A number that was
    said in a stream whose places wait comes with them: it tells of a new country."""
    try:
        want, own, nowhere = read(root)
    except Broken as e:
        ui.warn(f"{FILE}: {e} - file SKIPPED, the site shows neither the goal nor the own count, and nothing is \"not going there\"")
        return {}
    said = []
    for e in own:
        if not e["video"]:
            said.append([e["n"], e["day"]])
            continue
        row = conn.execute(f"SELECT id, {EFF_DATE}, off_site, cuts, held, duration FROM videos WHERE youtube_id=?", (e["video"],)).fetchone()
        if not row or not row[1]:
            ui.warn(f"{FILE}: {e['video']} is not in the archive or has no date; its count waits")
        elif row[0] not in waiting:
            vid, day, off, cuts, held, length = row
            shown = not off and not takeout.shut(e["t"], cuts, held) and not (length and e["t"] >= length)
            said.append([e["n"], day, *([vid, e["t"]] if shown else [])])
    out = {"goal": want} if want else {}
    if nowhere:
        out["countries"] = [r for r in rows if r[0] not in nowhere or r[4] or r[5]]
    return out | ({"own": sorted(said, key=lambda x: (x[1], json.dumps(x)))} if said else {})
