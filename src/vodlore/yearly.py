"""The desk's page "Year" (T-095, D-144): what only a person can say about a year. Its moments, chosen
from proposals for each month; the words that stand on its page; and what is still missing.

It reads and writes the files that a person could write by hand, moments.toml and trips.toml, through
edits.py like every page of the desk.
"""

import math
from collections import Counter

from . import edits, geo, moments, nights, places, proposals, recap, takeout
from .diary import Broken
from .door import Refused
from .export import stopwords
from .report import EFF_DATE, EFF_TITLE

SHOWN = 5                    # proposals at a time
EACH = 3                     # of one stream, one after another
WORDS = 40                   # words listed for a year
RATIO = 3                    # times as often as in other years: a year is less of its own than a trip
CERTAIN = 30                 # more often than that says no more: words of one year alone are mostly misheard
# what captions write for a sound, "[clears throat]"; nobody said it
SOUNDS = {"snorts", "clears", "throat", "singing", "sighs", "gasps", "screaming", "laughter", "laughing", "music", "applause", "cheering", "coughs", "coughing",
          "sniffles", "groans", "groaning", "whistling", "humming", "panting", "crying", "chuckles", "burps", "yawns", "barking"}


class Years:
    def __init__(self, desk):
        self.desk = desk
        self.months = None, {}                              # what was read of the archive, and what was found in it
        self.heard = {}                                     # {year: [(ratio, times, word)]}, for the same stamp

    # --- what the page shows -------------------------------------------------------------------

    def list(self, query=None):
        """The years of the archive, and one of them: its months, words, and what it lacks."""
        with self.desk.db() as conn:
            rows = conn.execute(f"SELECT youtube_id, {EFF_TITLE}, {EFF_DATE} d, EXISTS(SELECT 1 FROM tokens t WHERE t.video_id=v.id), "
                                "EXISTS(SELECT 1 FROM visits p WHERE p.video_id=v.id AND p.kind='stream') FROM videos v "
                                f"WHERE off_site=0 AND {EFF_DATE} IS NOT NULL ORDER BY d DESC, id DESC").fetchall()
            years = sorted({r[2][:4] for r in rows}, reverse=True)
            if not years:
                return {"years": []}
            year = (query or {}).get("y") or years[0]
            if year not in years:
                raise Refused(404, "The archive has no stream of that year.")
            rows = [r for r in rows if r[2][:4] == year]
            return {"years": years, "year": year, "months": self._months(rows), "words": self._words(conn, year),
                    "missing": self._missing(conn, year, rows)}

    def _chosen(self):
        """The blocks of moments.toml; a broken file is a row of its own on the page Waiting."""
        try:
            return edits.KINDS["moment"].entries(edits._text(self.desk.root / moments.FILE) or "")
        except edits.BROKEN:
            return []

    def _months(self, rows):
        streams, about = Counter(r[2][5:7] for r in rows), {r[0]: r for r in rows}
        chosen = {}
        for b in self._chosen():
            if r := about.get(b["video"]):
                chosen.setdefault(r[2][5:7], []).append({"video": b["video"], "t": moments.seconds(b["t"]), "name": b["title"], "title": r[1], "date": r[2]})
        return [{"month": f"{n:02}", "streams": streams[f"{n:02}"],
                 "chosen": sorted(chosen.get(f"{n:02}", ()), key=lambda m: (m["date"], m["t"]))} for n in range(1, 13)]

    def _words(self, conn, year):
        """[{word, times, ratio or None, on}]: those that are on, then what was said often and far
        more often than in other years."""
        (_, words), _ = self.desk.counting._read(recap)
        on, blocked = {key: word for (y, key), word in words.items() if y == int(year)}, takeout.blocked_of(conn)
        self._fresh(conn)
        if year not in self.heard:
            vids = [v for (v,) in conn.execute(f"SELECT id FROM videos WHERE off_site=0 AND substr({EFF_DATE}, 1, 4)=?", (year,))]
            found = recap.unusual(conn, vids, stopwords(self.desk.cfg(), self.desk.root) | SOUNDS, RATIO)
            self.heard[year] = sorted(found, key=lambda f: -f[1] * math.log(min(f[0], CERTAIN)))
        out = [{"word": on.get(w, w), "times": n, "ratio": round(r) if r < 1e9 else None, "on": w in on}
               for r, n, w in self.heard[year] if takeout.clean(w, blocked)][:WORDS]
        listed = {w["word"] for w in out}
        return [{"word": w, "on": True} for w in sorted(on.values()) if w not in listed] + out

    def _missing(self, conn, year, rows):
        """What a person can still bring in, each with the command that helps."""
        out, command = [], self.desk.command
        nowhere = [r for r in rows if not r[4]]
        try:
            named = [c for c in places.candidates(conn, self.desk.root) if (c["date"] or "")[:4] == year]
        except Broken as e:
            raise Refused(409, f"{places.FILE} can not be read: {e}. Correct it by hand first.")
        if named:
            world = places.world()
            out.append({"key": "named", "n": len({c["yid"] for c in named}), "command": f"{command} places suggest --alone",
                        "list": [{"video": c["yid"], "title": c["title"], "date": c["date"], "text": world[c["code"]][0] if c["code"] in world else c["code"]}
                                 for c in sorted(named, key=lambda c: (c["date"], c["code"]), reverse=True)]})
        if nowhere:
            seen = [r[2] for r in rows if r[4]]
            out.append({"key": "nowhere", "n": len(nowhere), "since": seen[0] if seen else None, "command": f"{command} places add CODE VIDEO"})
        if silent := [r for r in rows if not r[3]]:
            out.append({"key": "silent", "n": len(silent), "command": f"{command} listen"})
        return [*out, {"key": "newest", "date": rows[0][2], "command": f"{command} update"}]

    # --- proposals -------------------------------------------------------------------------------

    def _fresh(self, conn):
        stamp = proposals.stamp(conn)
        if self.months[0] != stamp:
            self.months, self.heard = (stamp, {}), {}

    def month(self, query):
        """The proposals of one month, the best first. Its streams are read once, about a second."""
        month = query.get("m") or ""
        with self.desk.db() as conn:
            self._fresh(conn)
            if month not in self.months[1]:
                self.months[1][month] = proposals.find(conn, set(), month=month, most=EACH * 100, each=EACH, pins=geo.pins(conn, nights.on(self.desk.cfg())))
        have, out = {b["video"] for b in self._chosen()}, {}
        for p in proposals.open_ones(self.months[1][month], set(self.desk.edits.left()), ()):
            if p["video"] not in have:                       # one of a stream at a time; after a no comes its next one
                out.setdefault(p["video"], p)
        out = list(out.values())
        return {"month": month, "list": out[:SHOWN], "of": len(out), "found": len(self.months[1][month])}

    def pick(self, asked):
        """Keep a proposal under the name that was typed, say no to it, or take that no back."""
        from .admin import _number, _yid
        yid, key = _yid(asked), proposals.key(_yid(asked), int(_number(asked.get("chapter"), 0, 10 ** 6)))
        saved = None
        if asked.get("keep"):
            now = self.desk.streams_page.stream(yid)
            saved = self.desk.streams_page.moment({"video": yid, "mark": now["mark"], "t": moments.clock(int(_number(asked.get("t"), 0, 10 ** 6))),
                                                   "title": asked.get("title")})["saved"]
        else:
            self.desk.edits.leave(key, not asked.get("again"))
        with self.desk.db() as conn:
            row = conn.execute(f"SELECT {EFF_DATE} FROM videos WHERE youtube_id=?", (yid,)).fetchone()
        if not row or not row[0]:
            raise Refused(404, "This stream has no date.")
        return self.list({"y": row[0][:4]}) | {"saved": saved, "proposed": self.month({"m": row[0][:7]})}

    # --- words ------------------------------------------------------------------------------------

    def word(self, asked):
        """Put a word on the page of a year, or take it off."""
        from .admin import _line_of, _short
        year, text = asked.get("year"), _line_of(asked.get("word"))
        try:
            key = recap.one_word(text)
        except ValueError:
            raise Refused(422, "One word at a time.", "year-word")
        now = self.list({"y": year})
        (_, have), file = self.desk.counting._read(recap)
        blocks, path = [b for b in edits.KINDS["words"].entries(file) if b.get("year") == int(year)], str(recap.FILE)
        if asked.get("on"):
            if (int(year), key) in have:
                return now | {"saved": None}
            with self.desk.db() as conn:
                if not conn.execute("SELECT 1 FROM words WHERE word=?", (key,)).fetchone():
                    raise Refused(422, f"\"{_short(text)}\" was never said in this archive.", "year-word")
            old = blocks[:1]
            what, changes = f"Word of {year}: \"{_short(text)}\"", [("words", path, old, [{**(old[0] if old else {"year": int(year)}), "words": [*(old[0]["words"] if old else []), text]}])]
        else:
            what, changes = f"No word of {year} any more: \"{_short(text)}\"", []
            for b in blocks:
                stay = [w for w in b["words"] if recap.one_word(w) != key]
                if stay != b["words"]:
                    changes.append(("words", path, [b], [{**b, "words": stay}] if stay else []))
            if not changes:
                return now | {"saved": None}
        item = self.desk.edits.make(what, changes)
        note = self.desk.reread()
        return self.list({"y": year}) | {"saved": item["id"], "note": note}
