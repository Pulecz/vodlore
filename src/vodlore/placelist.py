"""The desk page "Places" (T-125, D-173): what the names of the chapters gave to the page of each country, with the
moment to look at. A place of the wrong kind is moved, and what is no place is taken away.

An answer goes by the name and not by the stream: it holds wherever a chapter says so. It is one block in
data/diary/sights.toml with its Undo; the kind that the name itself says needs none."""

from . import edits, frames, places, sights
from .door import Refused
from .report import EFF_DATE, EFF_TITLE


class Placelist:
    def __init__(self, desk):
        self.desk = desk

    def _file(self):
        try:
            text = edits._text(self.desk.root / sights.FILE) or ""
            return text, sights.parse(text)
        except (sights.Broken, UnicodeDecodeError) as e:
            raise Refused(409, f"{sights.FILE} can not be read: {e}. Correct it by hand first.")

    def list(self, query=None):
        """Every country with a place; with `country` also its places, the newest visit first."""
        code = (query or {}).get("country") or ""
        if code and code not in places.world():
            raise Refused(404, "no such country")
        moved = self._file()[1]
        with self.desk.db() as conn:
            about = {vid: (y, title, date) for vid, y, title, date in conn.execute(f"SELECT id, youtube_id, {EFF_TITLE}, {EFF_DATE} FROM videos")}
            codes = {}
            for vid, c in conn.execute("SELECT video_id, country FROM visits WHERE kind='stream' ORDER BY country"):
                codes.setdefault(vid, []).append(c)
            found = sights.find(conn)
        of = {}
        for vid in sorted(found, key=lambda v: (about[v][2] or "", v), reverse=True):
            for c in codes.get(vid, ()):
                for t, kind, name in found[vid]:
                    p = of.setdefault(c, {}).setdefault(sights.key(name), {
                        "name": name, "says": kind, "kind": moved.get(sights.key(name), kind), "n": 0,
                        "video": about[vid][0], "t": t, "title": about[vid][1], "date": about[vid][2]})
                    p["n"] += 1
        out = {"countries": [{"code": c, "name": places.world()[c][0], "n": len(of[c])} for c in sorted(of, key=lambda c: places.world()[c][0])],
               "kinds": [*sights.KINDS, sights.NONE]}
        if code:
            have = frames.files(self.desk.root)
            for p in of.get(code, {}).values():
                p["pic"] = self._picture(p, have.get((p["video"], p["t"])))
            out |= {"code": code, "name": places.world()[code][0], "places": list(of.get(code, {}).values())}
        return out

    def _picture(self, p, frame):
        """The file to show: that of the moment, else that of the stream."""
        f = self.desk.root / "data/pictures" / f"{p['video']}.jpg"
        return f"at/{frame.name}" if frame else f.name if f.is_file() and f.stat().st_size else None

    def sort(self, asked):
        """This name is of that kind."""
        name, kind = asked.get("name"), asked.get("kind")
        if kind not in (*sights.KINDS, sights.NONE):
            raise Refused(400, "no such kind")
        if not isinstance(name, str) or not (says := sights.read(name)) or len(name) > sights.LONGEST:
            raise Refused(404, "no chapter names such a place")
        blocks = edits.KINDS["sight"].entries(self._file()[0])
        old = [b for b in blocks if sights.key(b["name"]) == sights.key(name)]
        new = [] if kind == says[0] else [{"name": name, "kind": kind}]
        if old == new:
            return self.list({"country": asked.get("page")}) | {"saved": None}
        what = f"No place: {name}" if kind == sights.NONE else f"{name}: {kind}"
        saved = self.desk.edits.make(what, [("sight", str(sights.FILE), old, new)])["id"]
        return self.list({"country": asked.get("page")}) | {"saved": saved}

