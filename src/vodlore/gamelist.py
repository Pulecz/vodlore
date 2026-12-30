"""The desk page "Game" (T-160, D-204): the pictures that the next thirty days of the game are going to ask with.

Nobody has to look at them. Who does can take one out of the game, because it shows the country's name or a face, or
take it off the whole site; the next best picture of that stream comes in its place, or another stream where it has
too few. An answer is one block in data/diary/game.toml with its Undo.

The days are drawn here as the next export draws them, and nothing is written down: what this page shows is what the
site will have."""

from . import borders, edits, export, fixes, geo, guess, nights, pictures, places
from .door import Refused
from .geo import fresh, place_limit
from .report import EFF_DATE, EFF_TITLE

DAYS = 5                     # shown at a time, thirty to sixty pictures


class Gamelist:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        text = edits._text(self.desk.root / guess.FILE) or ""
        try:
            return text, guess.parse(text)
        except guess.Broken as e:
            raise Refused(409, f"{guess.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        """{days: [{day, ten: [{video, title, date, country, pictures: [{t, file}]}], exact: [the same with `place`]}], left, out}: `out` what was taken out."""
        try:
            shown = max(1, min(guess.AHEAD, int((query or {}).get("days") or DAYS)))
        except ValueError:
            raise Refused(400, "not a number of days")
        root, cfg, (_, out) = self.desk.root, self.desk.cfg(), self._file()
        if cfg.features.get("guess") is False:
            return {"off": True, "days": [], "left": 0, "out": []}
        with self.desk.db() as conn:
            limit = place_limit(cfg)
            here = export.own_pictures(conn, limit, cfg, root)
            visited = places.build(conn, fresh(conn, limit)) or {"countries": []}
            game = guess.build(conn, visited["countries"], set(pictures.ready(conn, root)), set(pictures.ready(conn, root, pictures.LARGE)),
                               dry=True, seen=guess.shots(here, out, places.parts(conn)), skip=borders.waiting(conn),
                               exact=guess.spots(conn, visited, geo.build(conn, limit, nights.on(cfg)), here, out))
            about = {vid: {"video": y, "title": title, "date": date} for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
        names, days = places.world(), (game or {"days": []})["days"]
        name_of = {(about[vid]["video"], t): f"at/{path.name}" for (vid, t), path in here.items()}

        def asked(ten):
            return [about[q[0]] | {"country": names[q[1]][0], "pictures": [{"t": t, "file": name_of[about[q[0]]["video"], t]} for t in (q[2] if len(q) > 2 else [])]} | ({"place": q[4]} if len(q) > 4 else {}) for q in ten]
        exact = (game or {}).get("exact") or [[] for _ in days]
        return {"days": [{"day": guess.day_of(game, n), "ten": asked(ten), "exact": asked(exact[n])} for n, ten in enumerate(days[:shown])],
            "left": max(0, len(days) - shown), "out": self._out(out, about.values(), name_of)}

    def _out(self, out, about, name_of):
        """The pictures that somebody took out, the latest stream first."""
        by = {a["video"]: a for a in about}
        rows = [by[yid] | {"t": t, "off": off, "file": name_of.get((yid, t))} for (yid, t), off in out.items() if yid in by]
        return sorted(rows, key=lambda r: (r["date"] or "", r["video"], r["t"]), reverse=True)

    def picture(self, asked):
        """Takes the picture of that second out of the game or off the site, or (`off` = null) puts it back."""
        video, t, off = asked.get("video"), asked.get("t"), asked.get("off")
        if off not in (*guess.OFF, None):
            raise Refused(400, "no such answer")
        if not isinstance(video, str) or not guess.diary.YID_RE.fullmatch(video) or isinstance(t, bool) or not isinstance(t, int) or not 0 <= t < 10**7:
            raise Refused(404, "no such picture")
        text, _ = self._file()
        old = [b for b in edits.KINDS["picture"].entries(text) if (b["video"], guess.moments.seconds(b["t"])) == (video, t)]
        new = [{"video": video, "t": fixes.clock(t), "off": off}] if off else []
        page, saved = {"days": asked.get("days")}, None
        if [b["off"] for b in old] != [b["off"] for b in new]:
            what = {"game": "Not in the game", "site": "Off the site", None: "Back in the game"}[off]
            saved = self.desk.edits.make(f"{what}: the picture at {fixes.clock(t)} of {video}", [("picture", str(guess.FILE), old, new)])["id"]
        return self.list(page) | {"saved": saved}
