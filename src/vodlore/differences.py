"""The desk's list "Differences" (T-189, D-228): where VODFrogs says something else than this archive, and the
towns that came from there and that nobody here looked at.

Neighbouring streams with the same question are one row and one press. "Ours" writes no file, only that it was
answered; "Theirs" changes the country, the day or the town. A town from there lifts nothing until somebody says here
that it is right. Each press is one change with its Undo."""

import datetime
import itertools
from collections import defaultdict

from . import checks, compare, edits, elsewhere, geo, overrides, places, towns, where
from .door import Refused

GROUP = "differences"
APART = 30                   # days between two streams without a video: they are two rows then


def _days(a, b):
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days if a and b else 0


class Differences:
    def __init__(self, desk):
        self.desk = desk

    def _both(self, conn):
        return compare.Both(conn, compare.kept(self.desk.root), compare.told(self.desk.edits))

    def list(self, query=None):
        """The questions, those about a country first, then towns, then days; and what came from there and nobody
        looked at: the countries of streams without a video, and the towns."""
        with self.desk.db() as conn:
            both = self._both(conn)
            pictures = self.desk.root / "data" / "pictures"

            def about(y):
                _, day, title = both.about[y]
                return {"video": y, "title": title, "date": day or ""}

            def row(kind, videos, more):
                pic = next((y for y in videos if (pictures / f"{y}.jpg").is_file()), None)
                return {"what": kind, "pic": pic, "streams": [about(y) for y in videos]} | more
            rows = [row(s["what"], s["videos"], {"ours": s["here"], "theirs": s["there"], "spot": self._spot(both, s)}) for s in both.stretches() if all(y in both.about for y in s["videos"])]
            for r in rows:
                if r["what"] == "town" and r["ours"] and r["spot"]:
                    r["far"] = self._far(both, r)
            order = {"country": 0, "town": 1, "day": 2}
            rows.sort(key=lambda r: (order[r["what"]], not r["ours"], r["streams"][0]["date"]))
            sure = checks.holding(conn, "towns")
            unseen = [(day or "", y, code, name) for vid, y, day, code, name in conn.execute(
                "SELECT v.id, v.youtube_id, COALESCE(v.date_override, v.stream_date), t.country, t.name FROM towns t JOIN videos v ON v.id=t.video_id "
                "WHERE t.source=? AND v.off_site=0 ORDER BY 3, 1", (compare.SOURCE,)) if vid not in sure]
            stays = [(key, [y for _, y, *_ in some]) for key, some in itertools.groupby(unseen, key=lambda r: r[2:])]
            new = [row("unseen", ys, {"code": code, "name": name, "country": places.world()[code][0]}) for (code, name), ys in stays]
            own = [(day or "", y, codes) for y, day, codes in conn.execute(
                "SELECT v.youtube_id, COALESCE(v.date_override, v.stream_date), (SELECT group_concat(country, ' ' ORDER BY country) FROM visits p WHERE p.video_id=v.id AND p.kind='stream') AS codes "
                f"FROM videos v WHERE v.off_site=0 AND {elsewhere.ASIDE} AND codes IS NOT NULL ORDER BY 2, v.stream_ts, v.id")]
            lands, last = [], None
            for day, y, codes in own:                      # a long time without such a stream begins a new row
                if not lands or lands[-1][0] != codes or _days(last, day) > APART:
                    lands.append((codes, []))
                lands[-1][1].append(y)
                last = day
            lands = [row("land", ys, {"codes": codes}) for codes, ys in lands]
            who = self.desk.checklist.last(conn)
        return {"rows": rows, "unseen": new, "lands": lands, "names": {c: n for c, (n, _) in places.world().items()}, "who": who, "source": compare.HOME, "loaded": bool(both.said)}

    @staticmethod
    def _spot(both, s):
        """{code, name, at} of what "Theirs" would write, None when their town is in no list of places."""
        if s["what"] == "day":
            return None
        if s["spot"]:
            return {"code": s["there"].rsplit(" ", 1)[1], "name": s["spot"][0], "at": list(s["spot"][1:])}
        if s["what"] == "country" and " " not in s["there"]:
            y = s["videos"][0]
            one = next(x for k, x in both.pairs if k == y)
            name = next((n for c, n in one["where"] if c == s["there"]), "")
            if name and (spot := both.place(s["there"], name, y, one["day"])):
                return {"code": s["there"], "name": spot[0], "at": list(spot[1:])}
        return None

    @staticmethod
    def _far(both, r):
        lat, lon = r["spot"]["at"]
        vid = both.about[r["streams"][0]["video"]][0]
        return round(min((geo._haversine_km((lon, lat), (t[3], t[2])) for t in both.names[vid]), default=0))

    # --- what a press writes ---------------------------------------------------------------

    def answer(self, asked):
        """`videos`, `what`, `theirs` as the list had them, and `do`: "ours", "theirs", or "town" with `town`
        {code, name, at} for another one or for both."""
        yids, what, theirs, do = where._videos(asked), asked.get("what"), asked.get("theirs"), asked.get("do")
        who, about = self.desk.checklist.who(asked.get("who") or ""), self.desk.where._streams()
        where._known(yids, about)
        if what not in ("country", "town", "day") or not isinstance(theirs, str) or do not in ("ours", "theirs", "town"):
            raise Refused(400, "no such question")
        with self.desk.db() as conn:
            both = self._both(conn)
            row = next((s for s in both.stretches() if s["what"] == what and s["there"] == theirs and s["videos"] == yids), None)
            spot = row and self._spot(both, row)
        if row is None:
            raise Refused(409, "This question looks different now. The list is read again.", ask="reload")
        key = "\n".join(compare.asked_of(y, what, theirs) for y in yids)
        span = where._n(len(yids)) + f", {about[yids[0]][1]}"
        if do == "ours":
            return self._saved(self.desk.edits.make(f"VODFrogs says {theirs}, ours stays: {span}", [], answer=key, group=GROUP))
        if what == "day":
            return self._saved(self._day(yids[0], theirs, key))
        if what == "country" and do == "theirs":
            said = [spot | {"videos": yids}] if spot else None
            return self._saved(self.desk.where._answer({"videos": yids, "codes": [[c, False] for c in theirs.split()], "towns": said}, who, about))
        town = spot if do == "theirs" else asked.get("town")
        if not isinstance(town, dict):
            raise Refused(422, "Which town? Look it up first.", "town-name")
        return self._saved(self._town(yids, town, do == "theirs", who, about, key))

    def _saved(self, item):
        return {"saved": item if isinstance(item, int) else item and item["id"], "note": self.desk.reread()}

    def _day(self, y, day, key):
        try:
            old = [e for e in edits.KINDS["date"].entries(edits._text(self.desk.root / overrides.FILE) or "") if e["video"] == y]
        except edits.BROKEN as e:
            raise Refused(409, f"A file can not be read: {e}. Correct it by hand first.")
        return self.desk.edits.make(f"The day of a stream is {day}", [("date", overrides.FILE, old, [{"video": y, "date": day}])], answer=key, group=GROUP)

    def _town(self, yids, town, instead, who, about, key):
        """Write a town for these streams; `instead`: in the place of the others in that country."""
        lies, ticks = self._files()
        [new] = where._chosen([town | {"videos": yids}], {where._town(e) for es in lies.values() for e in es})
        gone, came, went, told = [], [], [], []
        for y in yids:
            note = checks.diary.comment(*about[y][1:])
            stay = [e for e in lies[y] if where._town(e) != new and not (instead and e["country"] == new[0])]
            gone += [e for e in lies[y] if e not in stay]
            came.append({"video": y, "name": new[1], "country": new[0], "at": list(new[2:]), "#": note})
            went += [ticks[y]] if y in ticks else []
            told.append(self._tick(y, {(e["name"], e["country"]) for e in stay} | {(new[1], new[0])}, who, note))
        return self.desk.edits.make(f"{new[1]}, {where._name(new[0])}: {where._n(len(yids))}, {about[yids[0]][1]}",
                                    [("town", str(towns.FILE), gone, came), ("tick towns", str(checks.DIR / "towns.toml"), went, told)], answer=key, group=GROUP)

    def _files(self):
        try:
            lies = defaultdict(list)
            for e in edits.KINDS["town"].entries(edits._text(self.desk.root / towns.FILE) or ""):
                lies[e["video"]].append(e)
            return lies, {e["video"]: e for e in edits.KINDS["tick towns"].entries(edits._text(checks.path_of(self.desk.root, "towns")) or "")}
        except edits.BROKEN as e:
            raise Refused(409, f"A file can not be read: {e}. Correct it by hand first.")

    @staticmethod
    def _tick(y, names, who, note):
        return {"video": y, "day": datetime.date.today().isoformat(), "by": who, "was": checks.towns(names), "#": note}
