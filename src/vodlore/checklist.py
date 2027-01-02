"""The desk's checklist (T-115, D-160): seven questions about every stream, each with its own answer.

One "checked" for a whole stream says nothing about what was looked at. So each point has its own
tick with a name and a day (checks.py), and a tick asks for another look when what it saw changes.
"There is none" is an answer, too: a stream without a challenge can be checked for challenges.
"""

import datetime, getpass

from . import checks, edits, places, sounds
from .door import Refused
from .report import EFF_DATE, EFF_TITLE

GROUP = "checks"             # of the log, beside the 300 other changes
# point -> (what it is called, the page of the desk on which it is looked at). "where" is two ticks, countries and towns,
# which one press writes and the page shows as one (D-280). The tick "border" is not here: only a few streams ever ask for
# it (borders.py)
POINTS = {"where": ("Country and towns", "where"), "day": ("Date, day and trip", "streams"), "challenges": ("Challenges", "streams"),
          "moments": ("Moments and chapters", "streams"), "subtitles": ("Subtitles", "subtitles"), "private": ("Private places", "streams")}
BOTH = ("countries", "towns")
HERE = [p for p, (_, page) in POINTS.items() if page != "where"]      # what is ticked on the page of a stream; the rest is said on "Where"


def _countries(now):
    return ", ".join(places.world()[c.rstrip("*")][0] + (" (airport)" if c.endswith("*") else "") for c in now.split())


class Checklist:
    def __init__(self, desk):
        self.desk = desk

    def of(self, conn, vid):
        """The points of one stream: [{point, name, page, now, state, day, by}]."""
        ticks = {point: (day, by, was) for point, day, by, was in conn.execute("SELECT point, day, by, was FROM checks WHERE video_id=?", (vid,))}

        def state(point):
            now, tick = checks.POINTS[point][1](conn).get(vid, ""), ticks.get(point)
            return {"now": _countries(now) if point == "countries" else checks.told(point, now), "none": not now,
                    "state": "none" if tick is None else "checked" if tick[2] == now else "changed"} | ({"day": tick[0], "by": tick[1]} if tick else {})
        out = []
        for point, (name, page) in POINTS.items():
            both = [state(p) for p in BOTH] if point == "where" else [state(point)]
            worst = min(both, key=lambda s: ("none", "changed", "checked").index(s["state"]))
            out.append({"point": point, "name": name, "page": page} | worst | {"now": ": ".join(s["now"] for s in both if s["now"]), "none": both[0]["none"]})
        return out

    @staticmethod
    def _done(conn, point):
        """The ids of the streams for which this point is checked."""
        return set.intersection(*(set(checks.holding(conn, p)) for p in (BOTH if point == "where" else (point,))))

    def overview(self, query=None):
        """How far one point is, year by year, and which stream comes next: the oldest one on
        "Where", where the beginning proves the rest; for all others the newest one."""
        point = (query or {}).get("point") or "where"
        point = "where" if point in BOTH else point               # what a browser remembers from before
        if point not in POINTS:
            raise Refused(404, "no such point")
        with self.desk.db() as conn:
            rows = conn.execute(f"SELECT id, youtube_id, {EFF_DATE} d FROM videos WHERE off_site=0 ORDER BY d IS NULL, d, id").fetchall()
            done = {p: self._done(conn, p) for p in POINTS}
        years = {}
        for vid, _, date in rows:
            y = years.setdefault((date or "undated")[:7 if not date else 4], [0, 0])
            y[0] += 1
            y[1] += vid in done[point]
        return {"point": point, "points": [{"point": p, "name": name, "done": sum(r[0] in done[p] for r in rows)} for p, (name, _) in POINTS.items()],
                "all": len(rows), "page": POINTS[point][1], "next": self._next(rows, done[point], point),
                "years": [{"year": y, "all": n, "done": k} for y, (n, k) in years.items()]}

    @staticmethod
    def _next(rows, done, point, after=None):
        """The next stream without this tick; `after`: from this one on, then from the beginning."""
        order = rows if POINTS[point][1] == "where" else rows[::-1]
        at = next((i for i, r in enumerate(order) if r[1] == after), -1)
        return next((r[1] for r in [*order[at + 1:], *order[:at + 1]] if r[0] not in done and r[1] != after), None)

    def after(self, conn, yid):
        """The next stream whose country and towns nobody checked: the nearest newer one, then the nearest older one,
        and those that were put off ("Later") at the end."""
        rows = [r for r in conn.execute(f"SELECT id, youtube_id, {EFF_DATE} d FROM videos WHERE off_site=0 ORDER BY d IS NULL, d, stream_ts, id")]
        at, done, left = next((i for i, r in enumerate(rows) if r[1] == yid), None), self._done(conn, "where"), set(self.desk.edits.left())
        if at is None:
            return None
        order = [r[1] for r in [*rows[at + 1:], *rows[:at][::-1]] if r[0] not in done]
        return next((y for y in order if f"check:one:{y}" not in left), order[0] if order else None)

    def tick(self, asked):
        """Say that one point of a stream is checked, or (`off`) that it is not."""
        from .admin import _short, _yid
        yid, point = _yid(asked), asked.get("point")
        if point not in HERE:
            raise Refused(400, "no such point")
        saved = self.write(yid, point, None if asked.get("off") else self.who(asked.get("who")), _short)
        with self.desk.db() as conn:
            rows = conn.execute(f"SELECT id, youtube_id, {EFF_DATE} d FROM videos WHERE off_site=0 ORDER BY d IS NULL, d, id").fetchall()
            (vid,) = conn.execute("SELECT id FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            return {"saved": saved, "checklist": self.of(conn, vid), "next": self._next(rows, checks.holding(conn, point), point, yid), "page": POINTS[point][1]}

    def write(self, yid, point, who, short):
        """The number of the change, None when it is so already. `who` None: take the tick away."""
        with self.desk.db() as conn:
            row = conn.execute(f"SELECT id, {EFF_DATE}, {EFF_TITLE} FROM videos WHERE youtube_id=?", (yid,)).fetchone()
            if not row:
                raise Refused(404, "no such stream")
            now = checks.POINTS[point][1](conn).get(row[0], "")
        kind, path = f"tick {point}", str(checks.DIR / f"{point}.toml")
        try:
            old = [e for e in edits.KINDS[kind].entries(edits._text(self.desk.root / path) or "") if e["video"] == yid]
        except edits.BROKEN as e:
            raise Refused(409, f"{path} can not be read: {e}. Correct it by hand first.")
        new = [] if who is None else [{"video": yid, "day": datetime.date.today().isoformat(), "by": who, "was": now, "#": checks.diary.comment(*row[1:])}]
        if not old and not new or old and new and old[0]["was"] == now:
            return None
        what = f"{POINTS[point][0]} {'checked' if new else 'not checked any more'}: {short(row[2] or yid)}"
        item = self.desk.edits.make(what, [(kind, path, old, new)], group=GROUP)
        self.desk.reread_ticks()
        return item["id"]

    def who(self, said):
        """The name that a tick carries. Nothing said: the last one that was used here."""
        if said is None:
            with self.desk.db() as conn:
                said = self.last(conn)
        who = " ".join("".join(c for c in said if c.isprintable()).split()) if isinstance(said, str) else ""
        if not 0 < len(who) <= 40:
            raise Refused(422, "Write your name first, at most 40 letters: every answer says who gave it.", "who")
        return who

    @staticmethod
    def last(conn):
        row = conn.execute("SELECT by FROM checks ORDER BY day DESC LIMIT 1").fetchone()
        try:
            return row[0] if row else getpass.getuser()
        except (OSError, KeyError):                       # an account without a name
            return ""

    def words(self, conn):
        """{youtube id: day} of the streams whose subtitles somebody checked, also before there was a list."""
        yid = dict(conn.execute("SELECT id, youtube_id FROM videos"))
        return sounds.checked(self.desk.root) | {yid[vid]: day for vid, (day, _) in checks.holding(conn, "subtitles").items()}
