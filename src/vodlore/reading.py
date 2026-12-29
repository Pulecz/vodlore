"""`vodlore places read`: the local model reads where each stream was (D-160). It proposes, nothing more.

It gets the title, the titles around it, and the lines of the stream that name a place, and says
which country, how sure it is, and which line shows it. Its answer waits in the table `read_where`
for the desk; no file of the site is made from it. The line it names has to exist, or the answer is
worth no more than a guess."""

import hashlib
import json
import re
import time
from datetime import date

from . import checks, places, stays
from .report import EFF_DATE, EFF_TITLE
from .translate import Model
from .ui import console, escape, trunc

REV = 1                 # another question: every stream is asked again
START, NAMED, END = 5, 24, 3       # lines of the question
MOST = 160              # tokens of the answer
NEAR_DAYS, NEAR = 10, 4            # titles before and after
SYSTEM = """You get lines from one live stream of a travelling streamer: the title, the day, and numbered lines of automatic
subtitles, each with its minute. They are the start, lines that name a place, and the end.
Say in which country the streamer PHYSICALLY WAS during this stream.
People talk about other places all the time: earlier trips, plans, viewers, food, languages, games, politics. Those are not where they are.
What tells it: "here in ...", "welcome to ...", what things cost, the weather, how to get somewhere today, "when I go to X" (so not in X),
"when I was in X" (so not in X now), "last day in X".
At home people talk most about the country they miss or want to visit. A game, a song, a film or a viewer in a country says nothing.
The titles of the streams before and after help: a stay lasts for days or months.
Answer with "country", the two-letter ISO code, the number of the ONE line that shows it best, and how sure you are:
"sure" (a line says that the streamer is there now), "likely" (several lines or the titles fit), "guess" (nothing says it).
"crossed": the code of a second country only when the streamer crosses a border DURING this stream and arrives there, else ""."""
FORMAT = {"type": "object", "required": ["country", "line", "crossed", "certainty"], "properties": {
    "country": {"type": "string"}, "line": {"type": "integer"}, "crossed": {"type": "string"},
    "certainty": {"type": "string", "enum": ["sure", "likely", "guess"]}}}
PART = re.compile(r"\[ ?Part.*?\]|\d{4}[ .-]\d\d[ .-]\d\d")


def _streams(conn):
    return conn.execute(f"SELECT id, youtube_id, {EFF_DATE}, {EFF_TITLE} FROM videos "
                        f"WHERE off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY 3, 4, 1").fetchall()


def around(rows, at):
    """The titles of the streams before and after, each once: two lists of (day, title)."""
    def side(part):
        out = {}
        for _, _, day, title in part:
            title = PART.sub("", title or "").strip()
            if abs((date.fromisoformat(day) - date.fromisoformat(rows[at][2])).days) > NEAR_DAYS or len(out) == NEAR:
                break
            if title != PART.sub("", rows[at][3] or "").strip():
                out.setdefault(title, day)
        return [(day, title) for title, day in out.items()]
    return side(rows[at - 1::-1] if at else [])[::-1], side(rows[at + 1:])


def question(conn, rows, at):
    """(the text of the question, its lines [(second, text)])"""
    vid, _, day, title = rows[at]
    ws = stays.spoken(conn, vid)

    def cut(i):
        return int(ws[i][0]), " ".join(w for _, w in ws[i:i + 18])
    n = len(ws)
    lines = [cut(i) for i in range(0, min(n, START * 18), 18)]
    lines += stays.lines(conn, vid, most=NAMED)
    lines += [cut(i) for i in range(max(0, n - END * 18), n, 18)] if n > (START + END) * 18 else []
    before, after = ("\n".join(f"  {d}: {t}" for d, t in side) or "  (none)" for side in around(rows, at))
    text = "\n".join(f"{i}\t{t // 60} min\t{x}" for i, (t, x) in enumerate(lines, 1))
    return f"Title: {title}\nDay: {day}\nStreams before:\n{before}\nStreams after:\n{after}\nLines:\n{text}", lines


def answer(text, lines):
    """(country, crossed, certainty, second, line) of what the model wrote; a country that is
    none and a line that does not exist make it a guess."""
    try:
        got = json.loads(text)
        code, crossed, n, certainty = (got["country"] or "").upper(), (got["crossed"] or "").upper(), int(got["line"]), got["certainty"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    world = places.world()
    there = 0 < n <= len(lines)
    if code not in world or not there or certainty not in stays.MODEL:
        certainty = "guess"
    t, said = lines[n - 1] if there else (None, None)
    return code if code in world else "", crossed if crossed in world and crossed != code else "", certainty, t, said


def _mark(text):
    return hashlib.sha1(f"{REV}\0{text}".encode()).hexdigest()[:16]


def wanted(conn, year=None):
    """[(place in the list, video id)] of the streams nobody checked and the model has not read,
    oldest first, and all streams. A title or a subtitle that changed is asked again."""
    rows, ticked = _streams(conn), checks.holding(conn, "countries")
    spoken = {v for (v,) in conn.execute("SELECT video_id FROM tokens WHERE n_tokens>0")}
    return [i for i, r in enumerate(rows) if r[0] in spoken and r[0] not in ticked and (not year or r[2].startswith(year))], rows


def found(conn):
    """{video id: (certainty, [codes])} for stays.propose."""
    return {vid: (certainty, [c for c in (code, crossed) if c])
            for vid, code, crossed, certainty in conn.execute("SELECT video_id, country, crossed, certainty FROM read_where") if code}


def read(conn, cfg, limit=None, year=None, model=None):
    """Work the list; every answer is kept at once, so it can be stopped at any time."""
    model = model or Model(cfg.translate_url, cfg.translate_model)
    todo, rows = wanted(conn, year)
    marks = dict(conn.execute("SELECT video_id, asked FROM read_where WHERE maker=?", (model.name,)))
    began, done, none = time.monotonic(), 0, 0
    for nth, at in enumerate(todo, 1):
        if limit is not None and done >= limit:
            break
        vid, yid, day, title = rows[at]
        text, lines = question(conn, rows, at)
        if marks.get(vid) == _mark(text):
            continue
        got = answer(model.chat(SYSTEM, text, MOST, FORMAT) or "", lines)
        done += 1
        if not got:
            none += 1
            console.print(f"  {day} {yid}: no usable answer", soft_wrap=True)
            continue
        with conn:
            conn.execute("INSERT OR REPLACE INTO read_where VALUES (?,?,?,?,?,?,?,?)", (vid, *got, _mark(text), model.name))
        each = (time.monotonic() - began) / done
        console.print(f"  {day} {got[0] or '-'}{'+' + got[1] if got[1] else ''} {got[2]:<6} {escape(trunc(title, 60))}  "
                      f"[dim]{nth} of {len(todo)}, {each:.0f} s each[/]", soft_wrap=True)
    console.print(f"places read: {done} stream(s) read, {none} without a usable answer; "
                  f"{conn.execute('SELECT count(*) FROM read_where').fetchone()[0]} of {len(todo)} answered. Nothing of it is on the site.")
    return none
