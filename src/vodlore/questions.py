"""The desk's page "Check" (D-233): what nobody has answered yet, as one question after the other.

Eight kinds come out of what the desk finds anyway: the borders (borders.py), the checked streams that something
speaks against (doubts.py), the stays (stays.py), where another list says something else and the streams without a
video (differences.py), the towns of a stay, the streams without a town (townless.py), and the long ways of which
nobody knows how (rides.py). This file only puts them into one order and says what the page needs to ask one of
them. An answer goes the way it always went: where.py, differences.py and townless.py write the files, one change
with one Undo. "Later" is kept, and what was put off comes at the end.
"""

import re

from . import borders, checks, differences, doubts, places, stays, where
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

# kind -> (what it is called, what it is about)
KINDS = {"border": ("Border days", "A stream in two countries. The game leaves it out until somebody has looked."),
         "doubt": ("Checked, and the title says something else", "Somebody said yes to the country of a whole stay, and one stream of it names another one."),
         "land": ("Streams without a video", "The country comes from another list, and does not count for \"for the first time\" yet."),
         "stay": ("Countries nobody checked", "The country is a guess, out of titles, routes and words."),
         "differ": ("Another list says something else", "A country, a town or a day. One press answers for a whole stay."),
         "town": ("Towns nobody checked", "The country of each is checked."),
         "way": ("Long ways", "From one town to the next it is 600 km or more, and nothing says how the streamer got there."),
         "bare": ("Streams without a town", "What they say about hotels stays hidden until somebody writes down where it was.")}
SIDE = 2                     # pictures of one country
SHOWN = 6                    # and of a stream whose border nobody knows to the second
LINES = 5
ASKED_RE = re.compile(rf"(?:(?:country|town|day)\.)?({checks.diary.KEY_RE.pattern})")       # the key of a question, and its stream


class Questions:
    def __init__(self, desk):
        self.desk = desk
        self.last, self.sheets = (None, {}), []

    # --- which questions there are -----------------------------------------------------------------

    def _open(self, stale=False):
        """{kind: {key: row}} of everything that waits, read again when a file of the desk changed. `stale`: the last
        list will do, for a question that comes right after an answer: the page reads the list again by itself."""
        files = [self.desk.root / name for name in ("data/desk.json", "archive.db", "archive.db-wal")]
        stamp = [p.stat().st_mtime_ns if p.is_file() else 0 for p in files]
        if self.last[0] == stamp or (stale and self.last[0]):
            return self.last[1]
        with self.desk.db() as conn:
            yid = dict(conn.execute("SELECT id, youtube_id FROM videos"))
            out = {kind: {} for kind in KINDS}
            for vid, how, gone, came in borders.unseen(conn):
                out["border"][yid[vid]] = {"id": vid, "how": how, "gone": gone, "came": came}
            out["doubt"] = {yid[vid]: d for vid, d in doubts.of(conn, self.desk.edits.left()).items() if yid[vid] not in out["border"]}
            held, found = checks.holding(conn, "towns"), self.desk.where._stays(conn)
            some = {v for (v,) in conn.execute("SELECT DISTINCT video_id FROM towns")}
            for s in found:
                kind = "stay" if not s["checked"] else "town" if s["code"] and any(v in some and v not in held for v in s["videos"]) else None
                if kind:
                    out[kind][yid[s["videos"][0]]] = {"clear": s["clear"], "n": len(s["videos"])}
            # the doubtful ones first; those that are clear are on a sheet of their year, too
            out["stay"] = dict(sorted(out["stay"].items(), key=lambda x: x[1]["clear"]))
            self.sheets = self.desk.where.sheets(conn, found)
        said = self.desk.differences.list()
        out["differ"] = {f"{r['what']}.{r['streams'][0]['video']}": r for r in said["rows"]}
        out["land"] = {r["streams"][0]["video"]: r for r in said["lands"]}
        out["bare"] = {r["streams"][0]["video"]: r for r in self.desk.townless.list()["rows"]}
        out["way"] = self.desk.rides.waiting()
        self.last = stamp, out
        return out

    def list(self, query=None):
        """The kinds with their counts, and the questions in the order in which they come."""
        rows, left = self._open(), set(self.desk.edits.left())
        later = {(kind, key) for kind, some in rows.items() for key in some if _aside(kind, key) in left}
        items = [(kind, key) for kind, some in rows.items() for key in some]
        with self.desk.db() as conn:
            who = self.desk.checklist.last(conn)
        pics, first = self.desk.root / "data/pictures", {}
        for kind, key in items:                                    # a picture for the first page
            if kind not in first and (kind, key) not in later and (pics / f"{(video := ASKED_RE.fullmatch(key)[1])}.jpg").is_file():
                first[kind] = video
        return {"kinds": [{"kind": kind, "name": name, "about": about, "n": len(rows[kind]), "later": sum(k == kind for k, _ in later), "pic": first.get(kind)} for kind, (name, about) in KINDS.items()],
                "items": [i for i in items if i not in later] + [i for i in items if i in later], "who": who, "sheets": self.sheets,
                "world": [[c, n] for c, (n, _) in sorted(places.world().items(), key=lambda x: x[1][0])], "source": differences.compare.HOME}

    def later(self, asked):
        """Ask it again at the end; `off`: take that back."""
        kind, key = asked.get("kind"), asked.get("key")
        if kind not in (*KINDS, "one") or not isinstance(key, str) or not ASKED_RE.fullmatch(key):
            raise Refused(400, "no such question")
        self.desk.edits.leave(_aside(kind, key), not asked.get("off"))
        self.last = None, {}
        return {"saved": None, "note": None}

    def doubt(self, asked):
        """The country stays as it is noted, and this stream is never asked for again because of `code`; `again`: take
        that back."""
        video, code = asked.get("video"), asked.get("code") or None
        if not isinstance(video, str) or not checks.diary.KEY_RE.fullmatch(video) or code is not None and code not in places.world():
            raise Refused(400, "no such question")
        self.desk.edits.leave(doubts.key(video, code), not asked.get("again"))
        self.last = None, {}
        return {"saved": None, "note": None, "left": True}

    # --- one question ------------------------------------------------------------------------------

    def question(self, kind, key):
        """All that the page shows of one question; {"gone": True} when it is answered already."""
        if kind == "one":
            return self._one(key, None)
        row = self._open(stale=True)[kind].get(key) if kind in KINDS else None
        if row is None and kind != "stay":
            return {"kind": kind, "key": key, "gone": True}
        if kind == "border":
            return self._one(key, row)
        if kind == "doubt":
            line = [{"video": key, "t": row["t"], "text": row["text"], "by": "chapter"}] if row["t"] is not None else []
            return self._one(key, None) | {"kind": kind, "lines": line, "doubt": {"code": row["code"], "name": places.world()[row["code"]][0] if row["code"] else None, "how": row["how"]}}
        if kind in ("stay", "town"):
            s = self.desk.where.stay(key)
            if kind == "stay" and s["checked"] and row:            # another answer has settled it meanwhile
                return {"kind": kind, "key": key, "gone": True}
            return {"kind": kind, "key": key, "code": s["code"], "name": s["name"], "clear": s["clear"], "says": s["says"], "against": s["against"], "others": s["others"], "checked": s["checked"],
                    "towns": s["towns"], "streams": s["streams"], "lines": s["lines"]}
        if kind == "way":
            return self.desk.rides.question(key, row)
        more = {k: v for k, v in row.items() if k != "streams"}
        streams = [s | {"pic": (self.desk.root / f"data/pictures/{s['video']}.jpg").is_file()} for s in row["streams"]]
        return {"kind": kind, "key": key, "streams": streams} | more

    def _one(self, yid, row):
        """One stream by itself: from when on it was in which country, with its pictures on both sides."""
        root = self.desk.root
        with self.desk.db() as conn:
            video = conn.execute(f"SELECT id, {EFF_TITLE}, {EFF_DATE}, duration FROM videos WHERE youtube_id=? AND off_site=0", (yid,)).fetchone()
            if not video:
                raise Refused(404, "This stream is on no page of the site.")
            vid, title, date, length = video
            have = [c for (c,) in conn.execute("SELECT country FROM visits WHERE video_id=? AND kind='stream' ORDER BY country", (vid,))]
            airports = [c for (c,) in conn.execute("SELECT country FROM visits WHERE video_id=? AND kind='transit' ORDER BY country", (vid,))]
            known, lines, guess = places.parts(conn).get(vid), [], False
            if row:
                said = borders.propose(conn, vid, row["gone"], row["came"])
                known, lines = said["parts"], [{"video": yid, "t": t, "text": text, "by": by} for t, text, by in said["lines"]]
            elif not known:
                code = have[0] if have else ""
                if not have and vid not in checks.holding(conn, "countries"):      # nobody said anything: what "Check" would ask
                    code = next((s["code"] for s in self.desk.where._stays(conn) if vid in s["videos"]), "") or self._guess(conn, vid)
                    guess = bool(code)
                known = [(0, code)] + [(None, c) for c in have[1:]]
                lines = [{"video": yid, "t": t, "text": text, "by": "said"} for t, text in stays.lines(conn, vid, [c for _, c in known if c] or None, LINES)]
            codes = list(dict.fromkeys(c for _, c in known if c))
            towns, seen = [], set()
            for code in codes:
                for t in self.desk.where._looker(conn, [], [vid], code, closely=True)([vid]):
                    if (t["code"], t["name"], *t["at"]) not in seen:
                        seen.add((t["code"], t["name"], *t["at"]))
                        towns.append(t)
            chapters = [(int(t), name) for t, name in conn.execute("SELECT t, title FROM chapters WHERE video_id=? ORDER BY t", (vid,))]
            trip = conn.execute("SELECT c.title, m.day FROM video_collections m JOIN collections c ON c.id=m.collection_id WHERE m.video_id=? AND c.kind='trip' ORDER BY m.day IS NULL LIMIT 1", (vid,)).fetchone()
        return {"kind": "border" if row else "one", "key": yid, "guess": guess, "how": row["how"] if row else None, "length": length, "airports": airports,
                "trip": {"title": trip[0], "day": trip[1]} if trip else None,
                "streams": [{"video": yid, "title": title, "date": date, "pic": (root / f"data/pictures/{yid}.jpg").is_file()}],
                "parts": [[t, c, places.world()[c][0] if c else ""] for t, c in known], "towns": towns, "lines": lines, "pictures": self._pictures(yid, known, chapters)}

    @staticmethod
    def _guess(conn, vid):
        row = conn.execute("SELECT country FROM read_where WHERE video_id=? AND country<>''", (vid,)).fetchone()
        return row[0] if row else ""

    def _pictures(self, yid, parts, chapters):
        """[{file, t, text, part}] of the places of this stream, a few of each country, in the order of the day."""
        found = []
        for path in sorted((self.desk.root / "data/pictures/at").glob(f"{yid}_*.jpg")):
            t, _, taken = path.stem[len(yid) + 1:].partition("_")
            if path.stat().st_size and t.isdecimal():
                at = int(taken) if taken.isdecimal() else int(t)
                found.append({"file": f"at/{path.name}", "t": at, "text": next((name for begin, name in reversed(chapters) if begin <= int(t)), "") or ""})
        found.sort(key=lambda p: p["t"])
        if any(t is None for t, _ in parts):
            return [p | {"part": 0} for p in where._spread(found, SHOWN)]
        out = []
        for i, (begin, _) in enumerate(parts):
            end = parts[i + 1][0] if i + 1 < len(parts) else None
            out += [p | {"part": i} for p in where._spread([p for p in found if begin <= p["t"] and (end is None or p["t"] < end)], SHOWN if len(parts) == 1 else SIDE)]
        return out

    # --- an answer -----------------------------------------------------------------------------------

    def said(self, asked):
        saved = self.write(asked)
        return {"saved": saved, "note": self.desk.reread_ticks() if saved else None}

    def write(self, asked, **how):
        """Where these streams were: `videos`, `codes` or `parts` (where.py), `towns`, `who`. `differ`: [what, theirs] of a
        question of the other list that this answers, whatever it says. -> the id of the change, None when all of it was
        said before. `how`: whom it is from (inbox.py)."""
        w, who = self.desk.where, self.desk.checklist.who(asked.get("who") or "")
        about, settles = w._streams(), None
        yids = where._known(where._videos(asked), about)
        if parts := asked.get("parts"):
            with self.desk.db() as conn:
                (length,) = conn.execute("SELECT duration FROM videos WHERE youtube_id=?", (yids[0],)).fetchone()
            for i, (t, _) in enumerate(where._parts(parts, yids)):
                if length and t and t >= length:
                    raise Refused(422, f"The stream is only {where.takeout.clock(int(length))} long.", f"from-{i}")
        if (differ := asked.get("differ")) is not None:
            if not isinstance(differ, list) or len(differ) != 2 or differ[0] not in ("country", "town") or not isinstance(differ[1], str) or len(differ[1]) > 400:
                raise Refused(400, "no such question")
            settles = [where.compare.asked_of(y, *differ) for y in yids]
        return w._answer({"codes": [], **asked}, who, about, settles, **how)


def _aside(kind, key):
    """The name of a question that was put off. That of a stay is the one it had before there was this page."""
    return f"where:{key}" if kind == "stay" else f"check:{kind}:{key}"
