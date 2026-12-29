"""What happened in a stream, read by the local model (T-116, D-160): lines with their second, for a
person who looks for moments and challenges.

It proposes, nothing more. About one line in seven is wrong (spike S9), and a line can name a hotel.
So the lines wait in the table `happened` for the desk, no export reads them, and a moment or a
challenge is only what a person made of one."""

import json
import re
import threading
import time

from . import stays, takeout
from .report import EFF_DATE, EFF_TITLE
from .translate import Model, ModelError
from .ui import console, escape, trunc

REV = 1                 # another question: a stream can be read again
PART = 55 * 60          # seconds of speech in one question,
WORDS = 6000            # and never more words than this: about 12,000 tokens, more in other scripts
SENTENCE, PAUSE = 28, 1.6          # a line of the question: at most so many words, or until so many seconds of silence
FEW = 20                # lines; with fewer nothing is asked
MOST = 700              # tokens of an answer
EACH_HOUR = 17          # seconds of work for an hour of stream (measured, S9)
LONGEST = 200           # letters of a line that is kept
NEAR = 60               # seconds: a line that was refused stays away when the stream is read again
TAKEN = 120             # seconds around a moment or a challenge: this line has been used
KINDS = ("happened", "challenges")
SYSTEM = """You get what was said in one part of a live stream: automatic subtitles without punctuation, each line with its number.
First list what HAPPENED, the things a viewer would want to jump to: somebody arrives, meets a person, eats something unusual, wins, loses,
gets lost, is scared, buys something, breaks something, falls, is surprised.
Not: talk about plans or about other days, opinions, greetings, thanks for money, music, what happens inside a video game.
For each: the number of the line where it begins, and one plain English sentence of at most 14 words. Say only what the lines say.
At most 4, the best first; an empty list when nothing happened.
Then "challenges": something the streamer has to do, with a rule or a goal ("eat ten of them", "no phone today", "walk to the next town").
For each: the line number, what has to be done, and "done", "failed" or "open", as far as this part says."""
_ENTRY = {"line": {"type": "integer"}, "what": {"type": "string"}}
_CHALLENGE = _ENTRY | {"status": {"type": "string", "enum": ["done", "failed", "open"]}}
FORMAT = {"type": "object", "required": list(KINDS), "properties": {
    "happened": {"type": "array", "maxItems": 4, "items": {"type": "object", "required": list(_ENTRY), "properties": _ENTRY}},
    "challenges": {"type": "array", "maxItems": 2, "items": {"type": "object", "required": list(_CHALLENGE), "properties": _CHALLENGE}}}}
SMALL = frozenset("a an and are as at by for from her his in is it its of on she he streamer that the their they this to was were with".split())


def sentences(words):
    """[(second, text)] of [(second, word)]: cut at a pause or a length, sounds like [Music] left out."""
    out, line, last = [], [], None
    for t, w in words:
        if w.startswith("[") or w.endswith("]"):
            continue
        if line and (t - last > PAUSE or len(line) >= SENTENCE):
            out.append((int(line[0][0]), " ".join(x for _, x in line)))
            line = []
        line.append((t, w))
        last = t
    return out + ([(int(line[0][0]), " ".join(x for _, x in line))] if line else [])


def parts(lines):
    """The lines of a stream, cut into what one question can hold."""
    out, words = [], 0
    for t, text in lines:
        n = len(text.split())
        if not out or t - out[-1][0][0] >= PART or words + n > WORDS:
            out.append([])
            words = 0
        out[-1].append((t, text))
        words += n
    return [p for p in out if len(p) >= FEW]


def answer(text, part):
    """[(second, kind, what, status, what was said there)] of what the model wrote, or None when it
    can not be read. A line that does not exist is left out."""
    try:
        got = json.loads(text)
        said = [(kind, int(e["line"]), " ".join(e["what"].split()), e.get("status", "")) for kind in KINDS for e in got[kind]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    out = []
    for kind, n, what, status in said:
        what = "".join(c for c in what if c.isprintable())[:LONGEST].strip()
        if 0 < n <= len(part) and what and status in ("", "done", "failed", "open"):
            out.append((part[n - 1][0], kind, what, status, " ".join(x for _, x in part[n - 1:n + 1])[:2 * LONGEST]))
    return out


def _mark(sha):
    return f"{REV} {(sha or '')[:12]}"


def with_words(conn):
    """[(video id, youtube id, date, title, seconds, sum of its captions, mark of what was read)] of
    the streams on the site that have words, the newest first."""
    return conn.execute(f"SELECT v.id, youtube_id, {EFF_DATE} d, {EFF_TITLE}, COALESCE(duration, 0), subs_sha1, r.asked FROM videos v JOIN tokens t ON t.video_id=v.id "
                        "LEFT JOIN read_happened r ON r.video_id=v.id WHERE off_site=0 AND n_tokens>0 ORDER BY d IS NULL, d DESC, v.id DESC").fetchall()


def wanted(conn, ids=(), year=None):
    """[(video id, youtube id, date, title, seconds, mark)] of the streams that were not read;
    `ids`: exactly these, read or not."""
    rows = with_words(conn)
    if ids:
        have = {r[1]: r for r in rows}
        if lost := [yid for yid in ids if yid not in have]:
            raise SystemExit(f"read: no such stream with words on the site: {', '.join(lost)}")
        rows = [have[yid] for yid in dict.fromkeys(ids)]
    return [(*r[:5], _mark(r[5])) for r in rows if ids or r[6] != _mark(r[5]) and (not year or (r[2] or "").startswith(year))]


def read_one(conn, vid, mark, model, tick=lambda done, of: None, stop=lambda: False):
    """Read one stream and keep its lines, all at once -> (how many, how many parts had no usable
    answer), or None when it was stopped. What a person refused stays refused."""
    questions = parts(sentences(stays.spoken(conn, vid)))
    (title,) = conn.execute(f"SELECT {EFF_TITLE} FROM videos WHERE id=?", (vid,)).fetchone()
    found, lost = {}, 0
    for i, part in enumerate(questions):
        tick(i, len(questions))
        if stop():
            return None
        got = answer(model.chat(SYSTEM, f"Title: {title}\n" + "\n".join(f"{n}\t{x}" for n, (_, x) in enumerate(part, 1)), MOST, FORMAT) or "", part)
        lost += got is None
        for t, kind, what, status, said in got or ():
            found[t, kind, what] = (status, said)
    if stop():
        return None
    with conn:
        no = conn.execute("SELECT t, kind FROM happened WHERE video_id=? AND refused=1", (vid,)).fetchall()
        conn.execute("DELETE FROM happened WHERE video_id=? AND refused=0", (vid,))
        conn.executemany("INSERT OR IGNORE INTO happened VALUES (?,?,?,?,?,?,0)", [
            (vid, t, kind, what, status, said) for (t, kind, what), (status, said) in found.items()
            if not any(k == kind and abs(t - at) <= NEAR for at, k in no)])
        conn.execute("INSERT OR REPLACE INTO read_happened VALUES (?,?,?,?,?)", (vid, time.strftime("%Y-%m-%d"), len(questions) - lost, mark, model.name))
    return len(found), lost


def _bag(text):
    return {w[:5] for w in re.findall(r"\w+", text.lower())} - {w[:5] for w in SMALL}


def alike(a, b):
    """Whether two sentences tell the same thing: three words in common, and most of the shorter one."""
    a, b = _bag(a), _bag(b)
    return a == b or len(a & b) >= 3 and len(a & b) >= 0.6 * min(len(a), len(b))


def lines(conn, vid, used=()):
    """[{t, kind, what, status, said, also}] of a stream in the order of time, for the desk: without
    the refused ones, those in minutes that are taken out, and those near a second of `used`. The same
    thing told again is one line, with its other times in `also`."""
    cuts, held = conn.execute("SELECT cuts, held FROM videos WHERE id=?", (vid,)).fetchone()
    closed = json.loads(cuts or "[]") + (json.loads(held)["spans"] if held else [])
    out = []
    for t, kind, what, status, said in conn.execute("SELECT t, kind, what, status, said FROM happened WHERE video_id=? AND refused=0 ORDER BY t, kind, what", (vid,)):
        if takeout.in_cut(t, closed) or any(k == kind and abs(t - at) <= TAKEN for at, k in used):
            continue
        same = next((e for e in out if e["kind"] == kind and alike(e["what"], what)), None)
        if same:
            same["also"].append({"t": t, "what": what})
        else:
            out.append({"t": t, "kind": kind, "what": what, "status": status, "said": said, "also": []})
    return out


def _time(seconds):
    return f"{seconds / 3600:.0f} hours" if seconds >= 5400 else f"{max(1, round(seconds / 60))} minutes"


def read(conn, cfg, ids=(), limit=None, year=None, model=None):
    """`vodlore read`: work the list; every stream is kept when it is done. Returns the parts lost."""
    todo = wanted(conn, ids, year)
    work = sum(r[4] for r in todo) / 3600 * EACH_HOUR
    if not ids and limit is None:
        raise SystemExit(f"read: {len(todo)} stream(s) are not read, about {_time(work)} of work for the graphics card. "
                         "Name streams, or say how many with --limit N, the newest first.")
    model = model or Model(cfg.translate_url, cfg.translate_model)
    done = lost = 0
    for vid, yid, day, title, _, mark in todo[:limit]:
        began = time.monotonic()
        n, bad = read_one(conn, vid, mark, model)
        done, lost = done + 1, lost + bad
        console.print(f"  {day or 'undated'} {yid} {n:>2} line(s){f', {bad} part(s) without a usable answer' if bad else ''}  {escape(trunc(title, 60))}  "
                      f"[dim]{time.monotonic() - began:.0f} s[/]", soft_wrap=True)
    console.print(f"read: {done} stream(s) read, {len(todo) - done} left. The lines wait on the desk, on the page of each stream; nothing of it is on the site.")
    return lost


class Reading:
    """The desk's one reading: a stream takes a minute or two, beside the page."""

    def __init__(self, desk, model=None):
        self.desk, self.model, self.thread, self.now, self.ends = desk, model, None, None, threading.Event()

    @property
    def runs(self):
        return self.thread is not None and self.thread.is_alive()

    def of(self, yid):
        """What the page of a stream shows: its lines, and how far a reading is."""
        from .door import Refused
        with self.desk.db() as conn:
            row = conn.execute("SELECT v.id, COALESCE(duration, 0), subs_sha1, COALESCE(n_tokens, 0), r.day, r.asked FROM videos v LEFT JOIN tokens t ON t.video_id=v.id "
                               "LEFT JOIN read_happened r ON r.video_id=v.id WHERE youtube_id=? AND off_site=0", (yid,)).fetchone()
            if not row:
                raise Refused(404, "no such stream")
            vid, dur, sha, words, day, asked = row
            used = [(t, "happened") for (t,) in conn.execute("SELECT t FROM moments WHERE video_id=?", (vid,))]
            used += [(t, "challenges") for (t,) in conn.execute("SELECT t FROM challenges WHERE video_id=?", (vid,))]
            out = {"lines": lines(conn, vid, used), "read": day, "old": day is not None and asked != _mark(sha), "words": words > 0,
                   "minutes": max(1, round(dur / 3600 * EACH_HOUR / 60))}
        now = self.now or {}
        mine = now.get("video") == yid
        return out | {"runs": self.runs and mine, "other": self.runs and not mine, "done": now.get("done", 0) if mine else 0, "of": now.get("of", 0) if mine else 0,
                      "failed": now.get("failed") if mine else None, "lost": now.get("lost", 0) if mine else 0}

    def start(self, asked):
        """Let the model read one stream."""
        from .admin import _yid
        from .door import Refused
        yid = _yid(asked)
        if self.runs:
            raise Refused(409, "The model reads another stream now. Try again when it is done." if self.now["video"] != yid else "The model reads it already.")
        with self.desk.db() as conn:
            row = next((r for r in with_words(conn) if r[1] == yid), None)
        if not row:
            raise Refused(422, "This stream has no words that could be read.")
        cfg = self.desk.cfg()
        self.now = {"video": yid, "done": 0, "of": 0, "failed": None, "lost": 0}
        self.thread = threading.Thread(target=self._run, args=(self.now, row[0], _mark(row[5]), self.model or Model(cfg.translate_url, cfg.translate_model)), daemon=True)
        self.thread.start()
        return self.of(yid)

    def _run(self, now, vid, mark, model):
        from .door import Refused
        try:
            with self.desk.db(write=True) as conn:
                got = read_one(conn, vid, mark, model, lambda done, of: now.update(done=done, of=of), self.ends.is_set)
                now["lost"] = got[1] if got else 0
        except (ModelError, Refused) as e:
            now["failed"] = str(e)

    def refuse(self, asked):
        """Not worth a moment, or not true: this line is not shown again (`back`: it is)."""
        from .admin import _yid
        from .door import Refused
        yid = _yid(asked)
        with self.desk.db(write=True) as conn, conn:
            n = conn.execute("UPDATE happened SET refused=? WHERE video_id=(SELECT id FROM videos WHERE youtube_id=?) AND t=? AND kind=? AND what=?",
                             (0 if asked.get("back") else 1, yid, *(asked.get(k) if isinstance(asked.get(k), (int, str)) else None for k in ("t", "kind", "what")))).rowcount
        if not n:
            raise Refused(409, "This line is not there any more: the stream was read again.", ask="reload")
        return self.of(yid)

    def close(self):
        self.ends.set()                                   # a question that is asked now is not waited for: nothing of it is kept
