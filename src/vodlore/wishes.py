"""What the streamer said they want to do somewhere (T-127, DESIGN section 28): "next time I come to
Bergen", "I want to visit Peru". Found by words alone; a person listens to each and says yes or no.

`data/diary/wishes.toml` is the truth, and only what stands there may reach the site:

    [[wish]]
    country = "PE"
    video = "<youtube id>"
    t = "1:02:03"
    what = "Walk the old road to Machu Picchu"      # written by whoever listened

Captions do not say who speaks, and about every third line is no wish of the streamer (spike S11).
So the lines stay on the desk. Reading all streams takes a minute or two, so `index` does it: the
lines are kept in the table `wished`, and a stream is read again only when its words changed."""

import itertools
import json
import re
from bisect import bisect_right
from pathlib import Path

from . import diary, places, stays, takeout, tokens, ui
from .diary import Broken
from .moments import seconds
from .report import EFF_DATE, EFF_TITLE

FILE = diary.DIR / "wishes.toml"
FIRST = "# What the streamer wants to do one day, and where: \"Wishes\" in the manual."
KNOWN = {"wish": {"country", "video", "t", "what"}}
LONGEST = 200                        # letters of a wish
REV = 1                              # other rules: every stream is read again
_WANT = r"i (?:really |also |still )?(?:want to|wanna|would love to|have to|need to|should)"
_HERE = r"next time (?:i|we) (?:come|visit)"      # no country named: the one they are in
_CLEAR = rf"{_WANT} visit|(?:my|the) bucket list|(?:i|we)(?:'ll| will) (?:definitely )?come back to"
_VAGUE = rf"{_WANT} (?:see|go to|try|come back to)|i(?:'ve| have) never been to"
WISH = re.compile(rf"\b(?:(?P<here>{_HERE})|(?P<clear>{_CLEAR})|{_VAGUE})\b".replace(" ", r"\s+"))      # a piece of captions has spaces of its own
NEAR = 9                             # words behind the phrase in which its country is named; Chad only as the first, captions write "chat" so
BEFORE, AFTER = 10, 34               # words around it that are shown
APART = 90                           # seconds between two of one stream
EACH = 100                           # streams that are written together


def find(words, per=1):
    """[(second, code or "" for the country of the stream, text, strong)] of [(time, piece)]; `per`: how many
    of these times are a second."""
    parts = [w for _, w in words]
    text = " ".join(parts)
    low = text.lower()
    if len(low) != len(text):                              # a few letters become two
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in text)
    ends, out, last = None, [], -APART
    for m in WISH.finditer(low):
        said = low[m.end():m.end() + 400].split()[:NEAR]
        there = [c for n in range(1, len(said) + 1) for c in stays.named_in(" ".join(said[max(0, n - 3):n])) if c != "TD" or said[0] == "chad"]
        if not there and not m["here"]:
            continue
        if ends is None:
            ends = list(itertools.accumulate(len(p) + 1 for p in parts))
        t = words[bisect_right(ends, m.start())][0] / per
        if t - last < APART:
            continue
        last = t
        before, after = text[max(0, m.start() - 200):m.start()].split()[-BEFORE:], text[m.start():m.start() + 700].split()[:AFTER]
        out.append((int(t), there[0] if there else "", " ".join(before + after), int(bool(m["here"] or m["clear"]))))
    return out


def unread(conn):
    """[(video id, its stamp)] of the streams whose words are new since they were read; None: it is gone."""
    have, out = dict(conn.execute("SELECT video_id, seen FROM read_wished")), []
    for vid, n, size in conn.execute("SELECT video_id, n_tokens, length(blob) FROM tokens"):
        if have.pop(vid, None) != (seen := f"{REV}:{n}:{size}"):
            out.append((vid, seen))
    return out + [(vid, None) for vid in have]


def refresh(conn):
    """Read the streams whose words are new. Each hundred is kept, so Ctrl-C loses little."""
    todo = unread(conn)
    with ui.progress() as prog:
        task = prog.add_task("wishes", total=len(todo), visible=len(todo) > EACH)
        for part in itertools.batched(todo, EACH):
            made = {vid: find(tokens.milliseconds(conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()[0]), 1000) for vid, seen in part if seen}
            with conn:
                for vid, seen in part:
                    conn.execute("DELETE FROM wished WHERE video_id=?", (vid,))
                    conn.execute("DELETE FROM read_wished WHERE video_id=?", (vid,))
                    if seen:
                        conn.executemany("INSERT INTO wished VALUES (?,?,?,?,?)", [(vid, *x) for x in made[vid]])
                        conn.execute("INSERT INTO read_wished VALUES (?,?)", (vid, seen))
            prog.advance(task, len(part))
    return len(todo)


def lines(conn, codes):
    """{code: [(video id, second, text, strong)]} for the desk, the clear ones first, then the newest. `codes`
    {video id: [codes]}: where each stream was. Without what is taken out or held back."""
    out = {}
    for vid, t, code, text, strong, cuts, held in conn.execute(
            f"SELECT w.video_id, w.t, w.country, w.text, w.strong, v.cuts, v.held FROM wished w JOIN videos v ON v.id=w.video_id WHERE v.off_site=0 "
            f"ORDER BY w.strong DESC, {EFF_DATE} DESC, w.video_id, w.t"):
        code = code or next(iter(codes.get(vid, ())), "")
        if code and not takeout.shut(t, cuts, held):
            out.setdefault(code, []).append((vid, t, text, strong))
    return out


# --- the file ----------------------------------------------------------------------------------

def parse(text):
    """[{country, video, t, what}] as they stand in the file, t in seconds; raises Broken."""
    out = []
    for _, i, b in diary.sections(text, KNOWN):
        where, what, video = f"wish {i}", b.get("what"), b.get("video")
        try:
            code = places._check_code(b.get("country"))
        except Broken as e:
            raise Broken(f"{where}: {e}")
        if not isinstance(what, str) or not 0 < len(what.strip()) <= LONGEST:
            raise Broken(f"{where}: what is a sentence of at most {LONGEST} letters")
        if not isinstance(video, str) or not diary.YID_RE.fullmatch(video):
            raise Broken(f"{where}: video must be an 11-letter youtube id")
        try:
            t = seconds(b["t"])
        except (KeyError, TypeError, ValueError):
            raise Broken(f"{where}: t is the time in the stream, like \"1:02:03\"")
        out.append({"country": code, "video": video, "t": t, "what": what.strip()})
    return out


def read(root):
    path = Path(root) / FILE
    try:
        return parse(path.read_text(encoding="utf-8")) if path.exists() else []
    except UnicodeDecodeError as e:
        raise Broken(f"invalid TOML - {e}")


def about(conn, yid):
    """(video id, date, title, length, cuts) of a stream that is on the site, or None."""
    row = conn.execute(f"SELECT id, {EFF_DATE}, {EFF_TITLE}, duration, cuts FROM videos WHERE youtube_id=? AND off_site=0", (yid,)).fetchone()
    return row and (*row[:4], json.loads(row[4] or "[]"))
