"""The desk about how the streamer got around (D-287, travel.py): what the page of one stream lists, with a press that
takes a wrong one out, and the long ways of which nobody knows how, as questions of "Check".

Both answers go into data/diary/travel.toml, one change with one Undo. Nothing of the index changes: the site reads the
file with its next update.
"""

from . import checks, edits, travel
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

FILE = str(travel.FILE)
LINES = 3                    # chapters of each of the two streams of a question


class Rides:
    def __init__(self, desk):
        self.desk = desk
        self.last = None, None

    def _read(self):
        """travel.desk(), read again when the archive or the file changed."""
        files = [self.desk.root / name for name in (travel.FILE, "archive.db", "archive.db-wal")]
        stamp = [(s.st_mtime_ns, s.st_size) if p.is_file() and (s := p.stat()) else 0 for p in files]
        if self.last[0] != stamp:
            with self.desk.db() as conn:
                try:
                    found = travel.desk(conn, self.desk.root)
                except travel.Broken as e:
                    raise Refused(409, f"{FILE} can not be read: {e}. Correct it by hand first.")
                self.last = stamp, (*found, dict(conn.execute("SELECT id, youtube_id FROM videos")))
        return self.last[1]

    def waiting(self):
        """{stream: the way to it that nobody knows}; of two in one stream the second comes after the first."""
        try:
            _, ask, _, yid = self._read()
        except Refused:
            return {}                            # the page of a stream says it, and so does the export
        out = {}
        for row in ask:
            out.setdefault(yid[row["video"]], row)
        return out

    def question(self, yid, row):
        with self.desk.db() as conn:
            about = {v: {"video": y, "title": title, "date": date, "pic": (self.desk.root / f"data/pictures/{y}.jpg").is_file()}
                     for v, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos WHERE id IN (?, ?)", (row["before"], row["video"]))}
            said = {v: conn.execute("SELECT t, title FROM chapters WHERE video_id=? AND title<>'' ORDER BY t", (v,)).fetchall() for v in about}
        order = list(dict.fromkeys((row["before"], row["video"])))
        some = [(v, c) for v in order for c in ((said[v][-LINES:] if v == row["before"] else said[v][:LINES]) if len(order) == 2 else said[v][:2 * LINES])]
        return {"kind": "way", "key": yid, "a": row["a"], "b": row["b"], "km": row["km"], "from": row["from"], "day": row["day"], "streams": [about[v] for v in order],
                "lines": [{"video": about[v]["video"], "date": about[v]["date"], "t": int(t), "text": text, "by": "chapter"} for v, (t, text) in some]}

    def of(self, yid):
        """[{by, t, text, a, b, km, to}] of one stream, in the order of its seconds; `to` is the town of a flight, as an
        answer about it names it, with `video`, the stream it arrives in."""
        out, _, flights, ids = self._read()
        rows, name = [], lambda n: out["spots"][n][0]
        for (a, b, v, t, far, *text), (to, town) in zip(out["plane"], flights):
            if ids[v] == yid:
                rows.append({"by": "plane", "t": t, "text": text[0] if text else "", "a": name(a), "b": name(b), "km": far, "to": town, "video": ids[to]})
        for kind in travel.KINDS[1:]:
            for spot, v, t, *text in out[kind]:
                if ids[v] == yid:
                    rows.append({"by": kind, "t": t, "text": text[0]} if text[0] else {"by": kind, "t": t, "text": "", "a": name(text[1]), "b": name(spot), "to": text[2], "video": yid})
        return sorted(rows, key=lambda r: (r["t"], r["by"]))

    # --- an answer ---------------------------------------------------------------------------------

    def _have(self, kind):
        try:
            return edits.KINDS[kind].entries(edits._text(self.desk.root / travel.FILE) or "")
        except ValueError as e:
            raise Refused(409, f"{FILE} can not be read: {e}. Correct it by hand first.")

    def came(self, asked):
        """How it went on to this town of this stream; `by` "unknown": nobody knows, and it is not asked again."""
        video, to, by = (asked.get(k) for k in ("video", "to", "by"))
        if by not in (*travel.KINDS, travel.NOBODY) or not isinstance(video, str) or not checks.diary.KEY_RE.fullmatch(video) or not isinstance(to, str):
            raise Refused(400, "no such way")
        with self.desk.db() as conn:
            if not conn.execute("SELECT 1 FROM towns t JOIN videos v ON v.id=t.video_id WHERE v.youtube_id=? AND t.name=?", (video, to)).fetchone():
                raise Refused(404, f"This stream was not in {to}.")
        new, old = {"video": video, "to": to, "by": by}, [b for b in self._have("way") if (b.get("video"), b.get("to")) == (video, to)]
        if old == [new]:
            return {"saved": None, "note": None}
        what = f"To {to}: {'nobody knows how' if by == travel.NOBODY else 'by ' + by}"
        return {"saved": self.desk.edits.make(what, [("way", FILE, old, [new])])["id"], "note": None}

    def noride(self, asked):
        """The line at this second is no ride of this kind."""
        new = {k: asked.get(k) for k in ("video", "t", "by")}
        if not any(r["by"] == new["by"] and r["t"] == new["t"] and r["text"] for r in self.of(new["video"])):
            raise Refused(404, "There is no such ride any more.")
        return {"saved": self.desk.edits.make(f"No ride by {new['by']}", [("ride", FILE, [], [new])])["id"], "note": None}
