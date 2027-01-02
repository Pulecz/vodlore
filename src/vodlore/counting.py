"""The page "Counters" of the admin's desk (T-093, D-143): counters and challenges, made and
changed without a terminal, and the places at which somebody has to say whether it counts.

Everything stands in the files a person would write by hand, through edits.py, so each press is
one change with an "Undo".
"""

import json, re, threading

from . import counters, edits, moments, recap, takeout, tokens
from .diary import Broken
from .door import Refused
from .report import EFF_DATE, EFF_TITLE
from .search import context
from .tokenizer import fold, tokenize

PLACES = 10                  # places shown at a time
COUNTED = 200                # confirmed ones in the list
CHANGED = "This changed since the page read it. The page shows it as it is now."


class Counting:
    def __init__(self, desk):
        self.desk = desk
        self.reader = Reader(desk)

    # --- what the page shows -----------------------------------------------------------------

    def _read(self, module):
        """What a module's parse() says of its file, and the text of the file."""
        text = edits._text(self.desk.root / module.FILE) or ""
        try:
            return module.parse(text), text
        except Broken as e:
            raise Refused(409, f"{module.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self):
        (found, counts), text = self._read(counters)
        refs = {b["id"]: b for b in edits.KINDS["counter"].entries(text)}
        with self.desk.db() as conn:
            trips = [{"slug": s, "title": t, "kind": k} for s, t, k in conn.execute(
                f"SELECT c.slug, COALESCE(c.title, c.slug), c.kind FROM collections c LEFT JOIN video_collections m ON m.collection_id=c.id "
                f"LEFT JOIN videos ON videos.id=m.video_id GROUP BY c.id ORDER BY c.kind DESC, max({EFF_DATE}) IS NULL, max({EFF_DATE}) DESC")]
            names = {t["slug"]: t["title"] for t in trips}
            out, todo = [], []
            for c in found:
                left = len(counters.unread(conn, c["words"])) if not c["every"] or counters.plain(c["words"]) is None else 0
                if left:
                    todo.append(c["words"])
                row = {**c, "ref": refs[c["id"]], "in": names.get(c["trip"], c["trip"]), "unread": left}
                if c["every"]:
                    mine = self._streams(conn, c["trip"])
                    row["n"] = sum(n for v, n in counters.times(conn, c["words"]).items() if v in mine)
                else:
                    row["n"] = sum(yes for (cid, *_), yes in counts.items() if cid == c["id"])
                    row["open"] = len(self._places(conn, c, counts))
                out.append(row)
        runs = self.reader.start(todo)
        return {"counters": out, "trips": trips, "challenges": self._challenges(names), "reading": self.reader.state(runs)}

    def _challenges(self, names):
        _, text = self._read(recap)
        return [{**b, "status": b.get("status", "open"), "trip": b.get("trip", ""), "in": names.get(b.get("trip"), b.get("trip", "no trip")), "ref": b} for b in edits.KINDS["challenge"].entries(text)]

    @staticmethod
    def _streams(conn, slug=None):
        """{id: (youtube id, title, date)} of the streams on the site that a counter counts in."""
        return {v: row for v, *row in conn.execute(
            f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos WHERE off_site=0" + (
                " AND id IN (SELECT m.video_id FROM video_collections m JOIN collections c ON c.id=m.collection_id WHERE c.slug=?)" if slug else ""),
            (slug,) if slug else ())}

    def _places(self, conn, c, counts, trip=None):
        """[(video id, second)] that nobody answered yet, the newest stream first."""
        if not c["words"]:
            return []
        streams = self._streams(conn, c["trip"] or trip)
        ids = {row[0]: v for v, row in streams.items()}
        answered = {}
        for cid, yid, t in counts:
            if cid == c["id"] and yid in ids:
                answered.setdefault(ids[yid], []).append(t)
        found = {v: at for v, at in counters.said(conn, c["words"]).items() if v in streams}
        return sorted(counters.places(found, answered), key=lambda p: (streams[p[0]][2] or "", p[0], -p[1]), reverse=True)

    def places(self, asked):
        """The places to look at of one counter, and what was counted so far."""
        (found, counts), _ = self._read(counters)
        c = next((c for c in found if c["id"] == asked.get("id")), None)
        if c is None:
            raise Refused(404, "There is no such counter any more.")
        with self.desk.db() as conn:
            left = [] if c["every"] else self._places(conn, c, counts, asked.get("trip") or None)
            streams, rows = self._streams(conn), []
            for vid, t in left[:PLACES]:
                words = tokens.decode(conn.execute("SELECT blob FROM tokens WHERE video_id=?", (vid,)).fetchone()[0])
                yid, title, date = streams[vid]
                rows.append({"video": yid, "title": title, "date": date, "t": t, "text": context(words, t, t + 1, 4.0)})
            by_id = {row[0]: row for row in streams.values()}
        done = sorted(((by_id.get(y, (y, None, None)), t) for (cid, y, t), yes in counts.items() if yes and cid == c["id"]),
                      key=lambda x: (x[0][2] or "", x[0][0], x[1]), reverse=True)
        return {"id": c["id"], "name": c["name"], "of": len(left), "list": rows, "n": len(done),
                "counted": [{"video": y, "title": title, "date": date, "t": t} for (y, title, date), t in done[:COUNTED]]}

    def of_stream(self, yid):
        """What the page Subtitles needs for its "+1": the counters that fit a stream, and the
        seconds of it that count."""
        try:
            (found, counts), _ = self._read(counters)
        except Refused:
            return {"counters": [], "counts": []}          # said on the page of the counters
        with self.desk.db() as conn:
            mine = {s for (s,) in conn.execute("SELECT c.slug FROM collections c JOIN video_collections m ON m.collection_id=c.id "
                                               "JOIN videos v ON v.id=m.video_id WHERE v.youtube_id=?", (yid,))}
        return {"counters": [{"id": c["id"], "name": c["name"]} for c in found if not c["every"] and (c["trip"] is None or c["trip"] in mine)],
                "counts": [{"id": cid, "t": t} for (cid, y, t), yes in counts.items() if yes and y == yid]}

    # --- counters ------------------------------------------------------------------------------

    def _made(self, what, changes):
        item = self.desk.edits.make(what, changes)
        note = self.desk.reread()
        return self.list() | {"saved": item["id"], "note": note}

    def counter(self, asked):
        """Make a counter, change it (`ref`: its block in the file), or take it away with all
        that was counted for it."""
        from .admin import _line_of, _short
        (found, _), text = self._read(counters)
        ref, path = asked.get("ref"), str(counters.FILE)
        if ref is not None and ref not in edits.KINDS["counter"].entries(text):
            raise Refused(409, CHANGED, ask="reload")
        if asked.get("away"):
            if ref is None:
                raise Refused(400, "no such counter")
            gone = [b for b in edits.KINDS["count"].entries(text) if b["counter"] == ref["id"]]
            if gone and not asked.get("sure"):
                raise Refused(409, f"{len(gone):,} answers go with it.", ask="Take the counter away")
            return self._made(f"Counter taken away: \"{_short(ref['name'])}\"", [("count", path, gone, []), ("counter", path, [ref], [])])
        name = _line_of(asked.get("name"))
        if len(name) > counters.NAME:
            raise Refused(422, f"A name has at most {counters.NAME} letters.", "counter-name")
        words = [" ".join("".join(ch for ch in w if ch.isprintable()).split()) for w in asked.get("words") or [] if isinstance(w, str)] if isinstance(asked.get("words"), list) else []
        words = list(dict.fromkeys(w for w in words if w))
        if bad := next((w for w in words if not tokenize(w)), None):
            raise Refused(422, f"\"{_short(bad)}\" has no word in it.", "counter-words")
        if len(words) > counters.MOST_WORDS:
            raise Refused(422, f"At most {counters.MOST_WORDS} words.", "counter-words")
        every, trip = bool(asked.get("every")), asked.get("trip") or None
        if every and not words:
            raise Refused(422, "To count every mention, name the words to look for.", "counter-words")
        with self.desk.db() as conn:
            if trip and not conn.execute("SELECT 1 FROM collections WHERE slug=?", (trip,)).fetchone():
                raise Refused(422, "There is no such trip.", "counter-trip")
        new = {"id": ref["id"] if ref else self._id(name, {c["id"] for c in found}), "name": name, "words": words, "every": every, "trip": trip,
               "show": bool(asked.get("show"))}
        new = {k: v for k, v in new.items() if v not in ([], False, None)}
        if new == ref:
            return self.list() | {"saved": None}
        shown = {None: "New counter", False: "Counter off the site", True: "Counter on the site"}
        what = shown[new.get("show", False)] if ref and ref.get("show", False) != new.get("show", False) else shown[None] if ref is None else "Counter changed"
        return self._made(f"{what}: \"{_short(name)}\"", [("counter", path, [ref] if ref else [], [new])])

    @staticmethod
    def _id(name, have):
        base = re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-")[:50].strip("-") or "counter"
        n, cid = 1, base
        while cid in have:
            n += 1
            cid = f"{base}-{n}"
        return cid

    def count(self, asked, by="", **how):
        """Somebody looked at a place: it counts, or not. `away`: the answer is taken back. The
        database hears of it with the next index or export: these presses follow each other fast."""
        from .admin import _number, _short, _yid
        (found, counts), text = self._read(counters)
        c = next((c for c in found if c["id"] == asked.get("id")), None)
        if c is None:
            raise Refused(404, "There is no such counter any more.")
        yid, t, path = _yid(asked), int(_number(asked.get("t"), 0, 10 ** 6)), str(counters.FILE)
        old = [b for b in edits.KINDS["count"].entries(text) if (b["counter"], b["video"], moments.seconds(b["t"])) == (c["id"], yid, t)]
        new = {"counter": c["id"], "video": yid, "t": moments.clock(t)} | ({} if asked.get("yes") else {"no": True})
        new = [] if asked.get("away") else [new]
        if new and new[0].get("no") is None:
            self._may_count(c, yid, t)
        if old == new:
            return {"saved": None, **self.of_stream(yid)}
        where = f"{moments.clock(t)} of {self.desk._title(yid)}"
        what = f"Not counted any more: \"{_short(c['name'])}\", {where}" if not new else f"Counted: \"{_short(c['name'])}\", {where}" if asked.get("yes") else (
            f"Does not count: \"{_short(c['name'])}\", {where}")
        item = self.desk.edits.make(what + by, [("count", path, old, new)], **how)
        return {"saved": item["id"], **self.of_stream(yid)}

    def _may_count(self, c, yid, t):
        """Refused for a second that could never be on the site."""
        with self.desk.db() as conn:
            dur, cuts, out = conn.execute("SELECT duration, cuts, NOT EXISTS (SELECT 1 FROM video_collections m JOIN collections c ON c.id=m.collection_id "
                                          "WHERE m.video_id=v.id AND c.slug=?) FROM videos v WHERE youtube_id=?", (c["trip"], yid)).fetchone() or (None, None, 1)
        if c["trip"] and out:
            raise Refused(422, "This stream is not part of the trip that this counter counts.")
        if dur and t > dur:
            raise Refused(422, f"The stream is only {moments.clock(dur)} long.")
        if takeout.in_cut(t, json.loads(cuts or "[]")):
            raise Refused(422, "This minute is taken out of the site, so it would not count there.")

    # --- challenges ------------------------------------------------------------------------------

    def challenge(self, asked, by="", **how):
        """Write a challenge, change it (`ref`: its block in the file), or take it away."""
        from .admin import _short
        _, text = self._read(recap)
        ref, path = asked.get("ref"), str(recap.FILE)
        if ref is not None and ref not in edits.KINDS["challenge"].entries(text):
            raise Refused(409, CHANGED, ask="reload")
        if asked.get("away"):
            if ref is None:
                raise Refused(400, "no such challenge")
            return self._made(f"Challenge taken away: \"{_short(ref['title'])}\"", [("challenge", path, [ref], [])])
        new = self.checked(asked)
        if new == ref:
            return self.list() | {"saved": None}
        what = f"{'Challenge changed' if ref else 'New challenge'}: \"{_short(new['title'])}\"{by}"
        changes = [("challenge", path, [ref] if ref else [], [new])]
        if how:
            return self.desk.edits.make(what, changes, **how)
        return self._made(what, changes)

    def checked(self, asked):
        """The block of a challenge as the page or a helper wrote it, in the order of the manual."""
        from .admin import _line_of
        trip, title, status = asked.get("trip"), _line_of(asked.get("title")), asked.get("status")
        if status not in recap.STATUS:
            raise Refused(422, "Done, failed or not finished?", "challenge-status")
        new = ({"trip": trip} if trip else {}) | {"title": title, "status": status}
        have, of = (_amount(asked.get(k), f"challenge-{k}") for k in ("have", "of"))
        unit = _text(asked.get("unit"), 40, "challenge-unit")
        if of == 0:
            raise Refused(422, "\"Out of how many\" is more than 0.", "challenge-of")
        if of is None and (have is not None or unit):
            raise Refused(422, "Out of how many? Or leave all three empty.", "challenge-of")
        if of is not None:                      # only how many: nothing of it yet, or all of it
            new |= {"have": have if have is not None else of if status == "done" else 0, "of": of} | ({"unit": unit} if unit else {})
        if note := _text(asked.get("note"), 300, "challenge-note"):
            new["note"] = note
        with self.desk.db() as conn:
            row = conn.execute("SELECT id FROM collections WHERE slug=?", (trip,)).fetchone()
            if not row and trip != "":
                raise Refused(422, "Choose the trip it belongs to.", "challenge-trip")
            if link := asked.get("link"):
                try:
                    yid, t = moments.parse_link(str(link))
                except ValueError as e:
                    raise Refused(422, f"{str(e)[:1].upper()}{str(e)[1:]}.", "challenge-link")
                stream = conn.execute("SELECT duration, cuts, EXISTS (SELECT 1 FROM video_collections m WHERE m.video_id=v.id AND m.collection_id=?) "
                                      "FROM videos v WHERE youtube_id=?", (row and row[0], yid)).fetchone()
                if not stream or row and not stream[2]:
                    raise Refused(422, "This stream is not part of the trip." if row else "There is no such stream in the archive.", "challenge-link")
                if stream[0] and t >= stream[0]:
                    raise Refused(422, f"The stream is only {moments.clock(stream[0])} long.", "challenge-link")
                if takeout.in_cut(t, json.loads(stream[1] or "[]")):
                    raise Refused(422, "This minute is taken out of the site, so the challenge would not show.", "challenge-link")
                new |= {"video": yid, "t": moments.clock(t)}
        return new

    def close(self):
        self.reader.close()


def _amount(v, field):
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e12:
        raise Refused(422, "That is no number.", field)
    return int(v) if v == int(v) else v


def _text(v, most, field):
    text = " ".join("".join(c for c in v if c.isprintable()).split()) if isinstance(v, str) else ""
    if len(text) > most:
        raise Refused(422, f"At most {most} letters.", field)
    return text


class Reader:
    """Looks for the words of the counters in the streams, beside the page: a word that falls in
    1,500 streams takes 40 seconds, once."""

    def __init__(self, desk):
        self.desk, self.thread, self.said, self.ends, self.failed = desk, None, None, threading.Event(), None

    def state(self, runs):
        return {"runs": runs, "done": self.said[0] if runs and self.said else 0, "of": self.said[1] if runs and self.said else 0, "failed": self.failed}

    def start(self, todo):
        """Read `todo` when nothing is read now -> whether the page has to ask again. That is asked
        once: a reader that ends after this answer had not all of it when the numbers were taken."""
        runs = self.thread is not None and self.thread.is_alive()
        if todo and not self.ends.is_set() and not runs:
            self.said, self.failed = None, None
            self.thread = threading.Thread(target=self._run, args=(todo,), daemon=True)
            self.thread.start()
            return True
        return runs

    def _run(self, todo):
        try:
            with self.desk.db(write=True) as conn:
                for words in todo:
                    counters.read_streams(conn, words, lambda done, of: setattr(self, "said", (done, of)), self.ends.is_set)
        except Refused as e:
            self.failed = str(e)

    def close(self):
        self.ends.set()
        if self.thread:
            self.thread.join()

